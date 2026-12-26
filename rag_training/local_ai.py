"""CPU embeddings and loopback-only structured Ollama inference."""
import json
import os
import time
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from threading import BoundedSemaphore, Lock
from urllib.request import urlopen

from .runtime import active_privacy, check_time, event, remaining, stage

ROOT = Path(".rag/models")
BGE = "bge-small-en-v1.5"
E5 = "e5-small-v2"
TOKENIZER = "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"
MODELS = {
    BGE: ("ea104dacec62c0de699686887e3f920caeb4f3e3",
          "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4"),
    E5: ("02af79985278377e65c724a76275707cb0333c70",
         "7d9092cb25f2bd1c023b7e8d2aa459044a02030ac880e5a59fdaf27af69f1ded"),
}
_LOAD = Lock()


def privacy_mode():
    mode = os.getenv("PRIVACY_MODE", "private").strip().lower()
    if active_privacy() not in (None, mode):
        raise RuntimeError("AI policy changed. Restart DocGems before continuing.")
    if mode not in {"private", "hybrid", "cloud"}:
        raise ValueError("PRIVACY_MODE must be private, hybrid or cloud.")
    if mode != "private" and os.getenv("ALLOW_EXTERNAL_AI", "").lower() != "true":
        raise ValueError("External providers require ALLOW_EXTERNAL_AI=true.")
    if os.getenv("ALLOW_CLOUD_FALLBACK", "false").lower() != "false":
        raise ValueError("Automatic cloud fallback is unsupported.")
    return mode


def model_name():
    from .model_management import embedding
    return embedding()


def environment_embedding():
    name = os.getenv("LOCAL_EMBEDDING_MODEL", BGE).split("/")[-1].lower()
    if name not in MODELS:
        raise ValueError("Choose bge-small-en-v1.5 or e5-small-v2.")
    return name


def artifacts(name):
    revision, checksum = MODELS[name]
    for file, digest in (("tokenizer.json", TOKENIZER), ("onnx/model_quantized.onnx", checksum)):
        yield (ROOT / name / Path(file).name, digest,
               f"https://huggingface.co/Xenova/{name}/resolve/{revision}/{file}")


def download(name):
    """Explicit setup only. Inference never downloads model files."""
    for path, expected, url in artifacts(name):
        if path.is_file() and sha256(path.read_bytes()).hexdigest() == expected:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(url, timeout=120) as response:
            data = response.read()
        if sha256(data).hexdigest() != expected:
            raise RuntimeError(f"Checksum mismatch for {path.name}.")
        path.write_bytes(data)


@lru_cache(maxsize=2)
def _load(name):
    try:
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise RuntimeError("Install the local extra for CPU embeddings.") from exc
    for path, expected, _ in artifacts(name):
        if not path.exists() or sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Run python -m rag_training.install_model {name} to install the model.")
    folder = ROOT / name
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.no_padding()
    tokenizer.enable_truncation(max_length=512)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(folder / "model_quantized.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session


class LocalEmbedder:
    def __init__(self):
        self.name = model_name()
        self.identifier = f"Xenova/{self.name}@{MODELS[self.name][0]}:int8-v1"

    def __call__(self, text, *, query=False):
        with _LOAD:
            tokenizer, session = _load(self.name)
        import numpy as np
        if self.name == E5:
            prefix = "query: " if query else "passage: "
        else:
            prefix = "Represent this sentence for searching relevant passages: " if query else ""
        encoded = tokenizer.encode(prefix + text)
        vectors = []
        # Pool every window, including overflow from long lines or headings.
        for part in [encoded, *encoded.overflowing]:
            check_time()
            fields = dict(input_ids=part.ids, attention_mask=part.attention_mask,
                          token_type_ids=part.type_ids)
            feeds = {i.name: np.array([fields[i.name]], dtype=np.int64) for i in session.get_inputs()}
            states = session.run(None, feeds)[0][0]
            event("usage", provider="Local", total_tokens=len(part.ids))
            vectors.append(states[0] if self.name == BGE else states.mean(axis=0))
        return np.mean(vectors, axis=0).tolist()


class InferenceBusy(RuntimeError):
    """Local inference capacity exhausted."""


def _limit(key, default, minimum, maximum):
    raw = os.getenv(key, str(default))
    if not raw.isdecimal() or len(raw) > 6 or not minimum <= int(raw) <= maximum:
        raise ValueError(f"{key} must be an integer from {minimum} to {maximum}.")
    return int(raw)


# Serialize first use so concurrent cold starts share exactly one pool.
_POOL_LOCK = Lock()


@lru_cache(maxsize=1)
def _pool():
    return BoundedSemaphore(_limit("DOCGEMS_INFERENCE_SLOTS", 1, 1, 32))


def ollama_json(prompt, content, schema, *, image=None):
    with _POOL_LOCK:
        pool = _pool()
    wait = _limit("DOCGEMS_INFERENCE_WAIT_MS", 2000, 0, 60000) / 1000
    acquired = False
    try:
        with stage("inference_wait"):
            deadline = time.monotonic() + wait
            while True:
                check_time()
                left = max(0, deadline - time.monotonic())
                acquired = pool.acquire(timeout=max(0, min(left, remaining(), 0.05)))
                if acquired:
                    break
                check_time()
                if time.monotonic() >= deadline:
                    event("inference_busy")
                    raise InferenceBusy("Local AI is busy. Retry shortly or use matching passages.")
        with stage("inference"):
            return _infer(prompt, content, schema, image)
    finally:
        if acquired:
            pool.release()


def _infer(prompt, content, schema, image):
    # No proxy environment, redirects or remote hosts for private inference.
    from .model_management import inference_model, port
    endpoint = port()
    from .routing import candidates
    check_time()
    models = (inference_model(True),) if image is not None else candidates()
    failure = RuntimeError("No local model available.")
    for index, model in enumerate(models):
        check_time()
        if index:
            event("fallback", reason="local_model")
        try:
            return _chat(endpoint, model, prompt, content, schema, image)
        except RuntimeError as exc:
            check_time()
            failure = exc
    raise failure


def _chat(endpoint, model, prompt, content, schema, image):
    from .model_management import local
    if not local(model):
        raise ValueError("Choose a local Ollama model.")
    message = {"role": "user", "content": content}
    if image is not None:
        message["images"] = [image]
    # Keep chart descriptions within the CPU inference deadline on Qwen3-VL.
    fast_vision = image is not None and model.lower().split(":")[0] == "qwen3-vl"
    stream = image is None
    body = json.dumps({"model": model, "stream": stream, "format": schema,
                       "keep_alive": f"{_limit('DOCGEMS_KEEP_ALIVE_MINUTES', 5, 0, 60)}m",
                       **({"think": False} if fast_vision else {}),
                       "options": {"temperature": 0, "num_ctx": 8192, "num_predict": _limit(
                           "DOCGEMS_OUTPUT_TOKENS", 2048, 128, 2048)},
                       "messages": [{"role": "system", "content": prompt},
                                    message]})
    check_time()
    conn = HTTPConnection("127.0.0.1", endpoint, timeout=min(120, remaining()))
    try:
        started = time.monotonic()
        conn.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Ollama unavailable. Check the installed model and service.")
        if stream:
            parts = []
            budget = 2**20
            while True:
                check_time()
                line = response.readline(budget + 1)
                budget -= len(line)
                if not line or budget < 0:
                    raise RuntimeError("Incomplete or oversized Ollama stream.")
                result = json.loads(line)
                content = result["message"]["content"]
                if content:
                    if not parts:
                        event("ttft", elapsed_ms=round((time.monotonic() - started) * 1000, 2))
                    parts.append(content)
                if result.get("done") is True:
                    break
            result["message"]["content"] = "".join(parts)
        else:
            result = json.loads(response.read(2**20))
        counts = [result.get(key) for key in ("prompt_eval_count", "eval_count")]
        event("usage", provider="Ollama", total_tokens=sum(n for n in counts if type(n) is int and n >= 0))
        if result.get("done_reason") == "length":
            raise RuntimeError("Local answer exceeded the output budget.")
        answer = json.loads(result["message"]["content"])
        if not isinstance(answer, dict):
            raise RuntimeError("Ollama returned an invalid structured response.")
        return answer
    except (HTTPException, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise RuntimeError("No usable local answer. Check Ollama or use matching passages.") from exc
    finally:
        conn.close()
