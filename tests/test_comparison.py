import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from rag_training.answer_modes import configure
from rag_training.comparison import compare
from rag_training.pipeline import RAGPipeline


def matrix(*texts):
    return compare({str(i): [dict(text=t, file=str(i), start=1, end=len(t.splitlines()), page=2)]
                    for i, t in enumerate(texts)})


class ComparisonTests(unittest.TestCase):
    def test_qualification_and_date(self):
        data = matrix("Leave: 20 days for employees\nRenewal: 2025-11-01",
                      "Leave: 12 days for interns\nRenewal: 2025-10-01")
        self.assertEqual([r["status"] for r in data["rows"]], ["Possible conflict", "Different"])
        self.assertEqual(data["rows"][0]["cells"][1][0]["page"], 2)

    def test_complementary_values(self):
        rows = matrix("Remote work is allowed.\nLimit: 4 days\nOffice: North",
                      "Remote work is not allowed.\nLimit: 4 weeks\nOffice: north.")["rows"]
        self.assertEqual([r["status"] for r in rows], ["Possible conflict", "Different", "Same"])

    def test_limit_and_duplicates(self):
        block = "\n".join(f"Fee {i}: 10" for i in range(70))
        data = matrix(block, block, block)
        self.assertTrue(data["partial"])
        self.assertEqual(len(data["rows"]), 60)
        self.assertEqual(len(matrix("Fee: 10\nFee: 10", "Fee: 20")["rows"][0]["cells"][0]), 1)

    def test_multiple_values_do_not_resolve_authority(self):
        result = matrix("Hours: 4\nHours: 6", "Hours: 6", "Office: North")
        self.assertEqual(result["rows"][0]["status"], "Different")
        self.assertFalse(result["rows"][0]["cells"][2])

    def pipeline(self):
        root = self.enterContext(TemporaryDirectory())
        p = RAGPipeline(Path(root)/"index", embedder=lambda _: [1., 0.],
                        embedding_model="fixture", strategy="auto", top_k=2)
        p.store.replace([dict(file=name, start=i, end=i, text="Leave policy "+name+str(i),
                              vector=[1., 0.]) for name in ["a", "b", "c", "other"] for i in range(1, 4)])
        return configure(p, "balanced", "Compare leave policies")

    def test_round_robin_and_scope(self):
        p = self.pipeline()
        rows = p._comparison_sources("Compare leave", "hybrid", ["a", "b", "c"])
        self.assertEqual([(r["id"], r["file"]) for r in rows], [("S1","a"), ("S2","b"), ("S3","c")])
        p.top_k = 4
        rows = p._comparison_sources("Compare leave", "bm25", ["a", "b"])
        self.assertEqual([r["file"] for r in rows], ["a", "b", "a", "b"])

    def test_partial_comparison_is_withheld(self):
        p = self.pipeline()
        p.answer_passages = Mock(return_value=[dict(citations=[dict(file="a")])])
        self.assertEqual(p.ask("Compare leave", files=["a", "b"]), [])
        p.answer_passages.return_value[0]["citations"].append(dict(file="b"))
        self.assertTrue(p.ask("Compare leave", files=["a", "b"]))

    def test_independent_line_selection(self):
        p = self.pipeline()
        rows = [dict(id=f"S{i}", file=name, text=f"Leave: {days} days", start=1, end=1, _comparison=True)
                for i, (name, days) in enumerate([("first", 18), ("second", 21)], 1)]
        with patch("rag_training.providers.ollama_json") as model:
            model.return_value = {"document_1": 1, "document_2": 1}
            claims = p.answer_passages("Compare leave", rows)
            self.assertEqual([c["text"] for c in claims], ["Leave: 18 days", "Leave: 21 days"])
            self.assertEqual([c["citations"][0]["file"] for c in claims], ["first", "second"])
            for invalid in [0, 2, True, None]:
                model.return_value = {"document_1": 1, "document_2": invalid}
                self.assertEqual(p.answer_passages("Compare leave", rows), [])
            model.return_value = {"document_1": 1, "document_2": 1}
            rows.append(dict(rows[0], id="S3", text="Leave: 30 days"))
            self.assertEqual(p.answer_passages("Compare leave", rows), [])

    def test_index_change(self):
        p = self.pipeline()
        p.store.generation = Mock(side_effect=["a", "b"])
        with self.assertRaisesRegex(RuntimeError, "Index changed"):
            p.ask("Compare leave", files=["a", "b"])
