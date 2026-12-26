"""Run via docker compose exec as the staging application user."""
import http.client
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


def request(connection, path, body=None, headers=None):
    try:
        connection.request("POST" if body else "GET", path,
                           json.dumps(body) if body else None,
                           {"Content-Type": "application/json", **(headers or {})})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Unexpected HTTP status")
        return json.loads(response.read(65536))
    finally:
        connection.close()


def marker(root, action, nonce):
    if not re.fullmatch(r"[a-f0-9-]{36}", nonce):
        raise ValueError("Invalid marker")
    path = root / (".staging-" + nonce)
    if action == "write":
        with path.open("x") as stream:
            stream.write(nonce)
            stream.flush()
            os.fsync(stream.fileno())
    elif action == "read" and not path.is_symlink() and path.read_text() == nonce:
        path.unlink()
    else:
        raise ValueError("Persistence check failed")


def verify(env):
    origin = urlsplit(env["DOCGEMS_ORIGIN"])
    if origin.scheme != "https" or not origin.hostname or origin.username is not None:
        raise ValueError("Invalid origin")
    # Test the local TLS terminator using the public certificate and SNI, even
    # on Oracle networks without public IP hairpin routing.
    import socket
    import ssl
    connection = http.client.HTTPSConnection(origin.hostname, timeout=10)
    with socket.create_connection(("127.0.0.1", 443), timeout=10) as raw:
        connection.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=origin.hostname)
        if request(connection, "/health") != {"status": "ok"}:
            raise ValueError("Health check failed")
    print("HTTPS and API health passed", flush=True)
    endpoint = urlsplit(env.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"))
    if endpoint.scheme != "http" or endpoint.hostname != "127.0.0.1":
        raise ValueError("Require loopback inference")
    result = request(http.client.HTTPConnection("127.0.0.1", endpoint.port or 11434, timeout=180),
                     "/api/generate", {"model": env.get("OLLAMA_MODEL") or "qwen2.5:3b",
                                       "prompt": "Say hello.", "stream": False,
                                       "options": {"num_predict": 32}})
    if result.get("done") is not True or not result.get("response", "").strip():
        raise ValueError("Inference failed")
    print("Local inference passed")


def main(action, *args):
    if os.environ.get("DOCGEMS_PROFILE") != "staging":
        raise ValueError("Staging only")
    if action == "verify":
        verify(os.environ)
    else:
        marker(Path("/var/lib/docgems"), action, *args)
        print("Storage marker", action, "passed")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception as error:
        sys.exit("Staging probe failed (" + type(error).__name__ + "). Check storage, TLS and Ollama.")
