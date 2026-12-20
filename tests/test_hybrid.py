import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from rag_training.cli import main
from rag_training.pipeline import RAGPipeline


class HybridTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.dataset = root / "cases.jsonl"
        self.dataset.write_text(json.dumps(
            dict(question="billing", file="b.txt", lines=[1])
        ))
        self.embed = Mock(return_value=[1., 0.])
        self.rag = RAGPipeline(root / "index", top_k=1, embedder=self.embed,
                               embedding_model="fixture", generator=Mock())
        # Dense ranks A B C D. BM25 ranks D B. B wins by appearing second twice.
        rows = [
            ("a.txt", "invoice dates", [1., 0.]),
            ("b.txt", "billing terms", [.8, .6]),
            ("c.txt", "support hours", [0., 1.]),
            ("d.txt", "billing billing", [-1., 0.]),
        ]
        self.rag.store.replace([
            dict(file=file, text=text, start=1, end=1, vector=vector)
            for file, text, vector in rows
        ])

    def test_scoped_index_matches_uncached(self):
        other = RAGPipeline(self.rag.index_path, top_k=1, embedder=self.embed,
                            embedding_model="fixture", cache_size=0)
        for mode in ("dense", "bm25", "hybrid"):
            for files in (None, ["b.txt", "d.txt"], ["missing.txt"]):
                with self.subTest(mode=mode, files=files):
                    self.assertEqual(self.rag.retrieve("billing", mode=mode, files=files),
                                     other.retrieve("billing", mode=mode, files=files))

    def test_compare_all(self):
        args = ["rag-training", "evaluate", "--compare-all", "--k", "1",
                "--results-dir", str(self.dataset.parent / "reports"),
                "--dataset", str(self.dataset)]
        with (patch("sys.argv", args), patch("rag_training.cli.load_dotenv"),
              patch("rag_training.cli.RAGPipeline", return_value=self.rag),
              patch("sys.stdout", new_callable=io.StringIO) as output):
            self.assertEqual(main(), 0)
        reports = json.loads(output.getvalue())
        self.assertEqual({r["mode"]: r["mrr_at_k"] for r in reports},
                         dict(bm25=0, dense=0, fallback=0, hybrid=1))
        self.rag.generator.assert_not_called()

    def test_unique_citations_after_fusion(self):
        self.rag.top_k = 6
        self.rag.generator.return_value = {"claims": [
            {"text": "Billing terms", "evidence": [{"id": "S1", "quote": "billing terms"}]}
        ]}
        claims = self.rag.ask("billing", mode="hybrid")
        self.assertEqual(claims[0]["citations"][0]["file"], "b.txt")
        passages = self.rag.generator.call_args.args[1]
        self.assertEqual([p["id"] for p in passages], ["S1", "S2", "S3", "S4"])
        self.assertEqual(len({p["file"] for p in passages}), 4)

    def test_single_available_ranking(self):
        self.assertEqual(self.rag.retrieve("fees", mode="hybrid")[0]["file"], "a.txt")
        self.embed.side_effect = TimeoutError
        with self.assertLogs("rag_training.store", level="WARNING"):
            result = self.rag.retrieve("billing", mode="hybrid")
        self.assertEqual([p["file"] for p in result], ["d.txt"])
