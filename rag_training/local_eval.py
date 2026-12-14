"""Optional CPU-only evaluation models. No network during inference."""

from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlopen


ROOT = Path(".rag/models")
EMBED = "all-MiniLM-L6-v2"
NLI = "nli-deberta-v3-xsmall"
REVISIONS = {
    EMBED: "751bff37182d3f1213fa05d7196b954e230abad9",
    NLI: "2a4f614a701367a02d51389039afc998faeda637",
}


def download():
    for name, revision in REVISIONS.items():
        folder = ROOT / name
        folder.mkdir(parents=True, exist_ok=True)
        for file in ("config.json", "tokenizer.json", "onnx/model_quantized.onnx"):
            target = folder / Path(file).name
            if not target.exists():
                url = f"https://huggingface.co/Xenova/{name}/resolve/{revision}/{file}"
                tmp = target.with_suffix(".part")
                with urlopen(url, timeout=90) as response, tmp.open("wb") as out:
                    copyfileobj(response, out)
                tmp.replace(target)


class Model:
    def __init__(self, name):
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as error:
            raise RuntimeError("Install the evaluation extra first.") from error
        folder = ROOT / name
        if not all((folder / file).exists() for file in ("tokenizer.json", "model_quantized.onnx")):
            raise RuntimeError("Run python -m rag_training.local_eval to download evaluation models.")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(max_length=256 if name == EMBED else 512)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(folder / "model_quantized.onnx"), options,
                                            providers=["CPUExecutionProvider"])

    def run(self, text, pair=None):
        import numpy as np
        enc = self.tokenizer.encode(text, pair)
        fields = dict(input_ids=enc.ids, attention_mask=enc.attention_mask, token_type_ids=enc.type_ids)
        inputs = {i.name: np.array([fields[i.name]], dtype=np.int64) for i in self.session.get_inputs()}
        return self.session.run(None, inputs)[0][0]


class LocalModels:
    def __init__(self, answers):
        self.encoder = Model(EMBED)
        if answers:
            self.nli = Model(NLI)

    def embed(self, text):
        vector = self.encoder.run(text).mean(axis=0)
        return vector / max(float((vector @ vector) ** .5), 1e-12)

    def similarity(self, left, right):
        return float(self.embed(left) @ self.embed(right))

    def entails(self, premise, claim):
        # Xenova/nli-deberta-v3-xsmall config maps class 1 to entailment.
        return int(self.nli.run(premise, claim).argmax()) == 1

    def extract(self, question, passages):
        """Reference-free sentence selection for the offline baseline only."""
        if passages and all(p.get("_chain") for p in passages):
            # Preserve every bridge in short linked records, quoting the raw Markdown.
            from .graph import visible_text
            from .grounding import terms

            claims = []
            missing = terms(question)
            for p in passages:
                lines = [line.strip() for line in p["text"].splitlines()
                         if line.strip() and not line.lstrip().startswith("#")]
                if p.get("_bridge"):
                    lines = [line for line in lines if p["_bridge"] in line]
                else:
                    lines = [line for line in lines if missing & terms(visible_text(line))]
                if len(lines) != 1:
                    return {"claims": []}
                quote = lines[0]
                missing -= terms(visible_text(quote))
                claims.append({"text": quote, "evidence": [{"id": p["id"], "quote": quote}]})
            return {"claims": claims}
        query = self.embed(question)
        rows = []
        for p in passages:
            for line in p["text"].splitlines():
                line = line.strip().removeprefix("- ")
                if line and not line.startswith("#"):
                    rows.append((float(query @ self.embed(line)), line, p["id"]))
        rows.sort(reverse=True)
        return {"claims": [
            {"text": text, "evidence": [{"id": source, "quote": text}]}
            for score, text, source in rows[:2] if score >= 0.35 and score >= rows[0][0] - .1
        ]}


if __name__ == "__main__":
    download()
