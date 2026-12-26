"""Windows desktop launcher for a local DocGems installation."""
import json
import os
from pathlib import Path
from queue import Queue
import shutil
import ssl
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
PORTABLE = ROOT / ".rag/ollama/ollama.exe"
CERT = ROOT / ".rag/certs/localhost.pem"
KEY = ROOT / ".rag/certs/localhost-key.pem"


def endpoint(url, scheme):
    parsed = urlsplit(url)
    if (parsed.scheme != scheme or parsed.hostname not in ("localhost", "127.0.0.1")
            or not parsed.port or parsed.username is not None or parsed.path.strip("/")
            or parsed.query or parsed.fragment):
        raise ValueError(f"Expected a local {scheme.upper()} URL with a port. Check .env.")
    return parsed


def ready(address, context=None):
    if context:
        conn = HTTPSConnection(address.hostname, address.port, timeout=1, context=context)
    else:
        conn = HTTPConnection("127.0.0.1", address.port, timeout=1)
    try:
        conn.request("GET", "/health" if context else "/api/version")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Port {address.port} returned HTTP {response.status}. Check the service and origin.")
        data = json.loads(response.read(4096))
        if isinstance(data, dict) and (data.get("status") == "ok" if context else data.get("version")):
            return True
        raise RuntimeError(f"Unexpected service on port {address.port}.")
    except ssl.SSLError as error:
        raise RuntimeError("Check the localhost certificate, hostname and expiry.") from error
    except (ConnectionRefusedError, TimeoutError):
        return False
    except (ValueError, HTTPException) as error:
        raise RuntimeError(f"Unexpected response on port {address.port}.") from error
    finally:
        conn.close()


def wait_ready(probe, running, label, timeout=90):
    deadline = time.monotonic() + timeout
    while running():
        if probe():
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{label} took too long to start. Check .rag/launcher.log.")
        time.sleep(.4)
    raise RuntimeError(f"{label} exited during startup. Check .rag/launcher.log.")


def start_ollama(port):
    binary = str(PORTABLE) if PORTABLE.is_file() else shutil.which("ollama")
    if not binary:
        raise RuntimeError("Install Ollama or restore .rag/ollama/ollama.exe.")
    env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{port}", OLLAMA_NO_CLOUD="1", OLLAMA_NUM_PARALLEL="1")
    if PORTABLE.is_file():
        env["OLLAMA_MODELS"] = str(PORTABLE.parent / "models")
    return subprocess.Popen([binary, "serve"], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)


def stop_existing_portable(port):
    # Never kill an arbitrary listener or a system-wide Ollama installation.
    script = r"""
    $ErrorActionPreference = "Stop"
    $listener = Get-NetTCPConnection -LocalPort $env:DG_PORT -LocalAddress 127.0.0.1 -State Listen
    $service = Get-Process -Id $listener.OwningProcess
    if ($service.Path -ne $env:DG_BINARY) {exit 1}
    $service.Kill()
    if (-not $service.WaitForExit(10000)) {exit 1}
    """
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            env=dict(os.environ, DG_PORT=str(port), DG_BINARY=str(PORTABLE)),
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=25)
    if result.returncode:
        raise RuntimeError("Stop Ollama from its own terminal or system tray. Only this project's portable copy can be stopped here.")


class Services:
    def __init__(self, config):
        self.origin = config.get("DOCGEMS_ORIGIN", "https://localhost:8000").rstrip("/")
        self.api = endpoint(self.origin, "https")
        self.ollama = endpoint(config.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"), "http")
        self.process = self.server = self.thread = None
        self.context = ssl.create_default_context(cafile=str(CERT))
        self.context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN

    def start(self, report):
        try:
            self._start(report)
        except Exception:
            self.stop()
            raise

    def _start(self, report):
        report("Checking Ollama…")
        if not ready(self.ollama):
            report("Starting Ollama…")
            self.process = start_ollama(self.ollama.port)
            wait_ready(lambda: ready(self.ollama), lambda: self.process.poll() is None, "Ollama")
        report("Checking DocGems…")
        if not ready(self.api, self.context):
            import uvicorn
            report("Starting DocGems…")
            self.server = uvicorn.Server(uvicorn.Config(
                "rag_training.api:create_app", factory=True, host="127.0.0.1", port=self.api.port,
                workers=1, proxy_headers=False, access_log=False, use_colors=False,
                timeout_keep_alive=3, timeout_graceful_shutdown=15,
                ssl_certfile=str(CERT), ssl_keyfile=str(KEY)))
            self.thread = threading.Thread(target=self.server.run, daemon=True)
            self.thread.start()
            wait_ready(lambda: self.server.started and ready(self.api, self.context),
                       self.thread.is_alive, "DocGems")
        webbrowser.open(self.origin)

    def health(self):
        checks = []
        for name, endpoint_url, context in (("DocGems", self.api, self.context), ("Ollama", self.ollama, None)):
            try:
                available = ready(endpoint_url, context)
            except (OSError, RuntimeError):
                available = False
            checks.append(name + (" ready" if available else " unavailable"))
        return "  |  ".join(checks)

    def stop_api(self, report):
        if self.thread and self.thread.is_alive():
            self.server.should_exit = True
            deadline = time.monotonic() + 30
            while True:
                self.thread.join(1)
                if not self.thread.is_alive():
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("Shutdown is pending. Wait for requests to finish and retry.")
                report("Waiting for DocGems to finish active requests…")
        # Index writers are non-daemon and can outlive the HTTP server.
        if any(t.name == "document-index" and t.is_alive() for t in threading.enumerate()):
            raise RuntimeError("Indexing is still running. Wait for it to finish, then retry.")
        self.server = self.thread = None

    def restart(self, report):
        if not self.thread:
            raise RuntimeError("Restart the existing server from its original launcher.")
        report("Restarting DocGems…")
        self.stop_api(report)
        self._start(report)

    def stop(self, include_existing=False, report=lambda message: None):
        self.stop_api(report)
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
                self.process.wait(timeout=15)
        elif include_existing and ready(self.ollama):
            stop_existing_portable(self.ollama.port)


def desktop(window, services):
    import tkinter as tk
    from tkinter import messagebox
    import traceback

    window.title("DocGems Launcher")
    window.configure(bg="#f5f8f6", padx=26, pady=22)
    window.resizable(False, False)
    status = tk.StringVar(value="Starting…")
    tk.Label(window, text="DocGems", bg="#f5f8f6", fg="#102d33",
             font=("Segoe UI", 20, "bold")).pack(anchor="w")
    tk.Label(window, textvariable=status, bg="#f5f8f6", fg="#056d60", justify="left",
             font=("Segoe UI", 11), height=3, wraplength=405).pack(anchor="w")
    events = Queue()
    busy = True
    probing = False
    failures = 0

    def progress(text):
        events.put(("status", text))

    def monitor():
        nonlocal probing
        if not busy and not probing:
            probing = True
            def check():
                events.put(("health", services.health()))
            threading.Thread(target=check, daemon=True).start()
        window.after(15000, monitor)

    def restart():
        if not busy and messagebox.askyesno("Restart DocGems", "Restart the web server? Active requests and local password sessions may end."):
            run(lambda: services.restart(progress), "ready")

    def run(task, success):
        nonlocal busy
        busy = True
        for button in buttons:
            button.configure(state="disabled")

        def work():
            try:
                task()
                events.put((success, ""))
            except Exception as exc:
                traceback.print_exc()
                events.put(("error", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def stop(both=False):
        if busy:
            return
        existing = both and services.process is None
        if existing and not messagebox.askyesno("Stop shared Ollama?",
                "Ollama was already running. Stopping it may interrupt other applications. "
                "Stop the project's portable Ollama and DocGems?"):
            return
        status.set("Stopping services…")
        run(lambda: services.stop(existing, progress), "exit")

    def close():
        if not busy and messagebox.askokcancel("Close DocGems?",
                "Stop services started by this launcher and exit? Minimize to keep running."):
            stop()

    def poll():
        nonlocal busy, probing, failures
        while not events.empty():
            event, text = events.get()
            if event == "health":
                probing = False
                if not busy:
                    failures = failures+1 if "DocGems unavailable" in text else 0
                    status.set(text + "\n" + services.origin)
                    if failures == 3 and services.thread:
                        if messagebox.askyesno("DocGems unresponsive",
                                "Three health checks failed. Try a graceful restart? Active requests may stop."):
                            run(lambda: services.restart(progress), "ready")
                continue
            if event == "exit":
                window.destroy()
                return
            if event == "status":
                status.set(text)
                continue
            busy = False
            if event == "error":
                status.set("Check .rag/launcher.log for details.")
                messagebox.showerror("DocGems", text)
                close_button.configure(state="normal")
                if services.thread:
                    restart_button.configure(state="normal")
                continue
            status.set("Ready  •  " + services.origin + "\nMinimize this window to keep DocGems running.")
            for button in buttons:
                button.configure(state="normal")
            if not services.thread:
                status.set("Existing DocGems server reused.\nStop it from its original window.")
                both_button.configure(state="disabled")
                restart_button.configure(state="disabled")
        window.after(150, poll)

    bar = tk.Frame(window, bg="#f5f8f6")
    bar.pack(pady=(12, 0))
    def button(title, action, color):
        item = tk.Button(bar, text=title, command=action, bg=color, fg="white", relief="flat",
                         font=("Segoe UI", 10, "bold"), padx=14, pady=8)
        item.pack(side="left", padx=3)
        return item

    open_button = button("Open browser", lambda: webbrowser.open(services.origin), "#056d60")
    both_button = button("Stop both", lambda: stop(True), "#953d36")
    close_button = button("Close launcher", close, "#36555c")
    restart_button = button("Restart API", restart, "#36555c")
    buttons = (open_button, both_button, close_button, restart_button)
    window.protocol("WM_DELETE_WINDOW", close)
    run(lambda: services.start(lambda text: events.put(("status", text))), "ready")
    poll()
    monitor()
    window.mainloop()


def main():
    import tkinter as tk
    from tkinter import messagebox
    import traceback

    os.chdir(ROOT)
    window = tk.Tk()
    window.withdraw()
    try:
        (ROOT / ".rag").mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(ROOT / ".rag/launcher.log", "a", encoding="utf-8", buffering=1)
        from dotenv import dotenv_values
        import portalocker
        services = Services({**dotenv_values(ROOT / ".env"), **os.environ})
        try:
            with portalocker.Lock(ROOT / ".rag/launcher.lock", timeout=0):
                window.deiconify()
                desktop(window, services)
        except portalocker.exceptions.LockException:
            messagebox.showinfo("DocGems", "DocGems Launcher is already open. Check your taskbar.")
    except Exception as exc:
        traceback.print_exc()
        messagebox.showerror("Cannot start DocGems", str(exc))


if __name__ == "__main__":
    main()
