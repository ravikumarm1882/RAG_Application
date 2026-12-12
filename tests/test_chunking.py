import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from rag_training.chunking import CHUNK_SIZE, chunk_document
from rag_training.pipeline import RAGPipeline


class ChunkingTests(unittest.TestCase):
    def test_heading_paths_and_exact_ranges(self):
        text = "# Guide\n\n## PTO\nFive days\n\n### Rules\nA\n\nB\n## PTO\nC\n"
        chunks = list(chunk_document(text, "guide.MD"))
        self.assertEqual([c["section"] for c in chunks],
                         ["Guide > PTO", "Guide > PTO > Rules", "Guide > PTO"])
        self.assertEqual([(c["start"], c["end"]) for c in chunks], [(3, 4), (6, 9), (10, 11)])
        self.assertEqual(len({c["parent_id"] for c in chunks}), 3)
        for c in chunks:
            self.assertEqual(c["text"], "\n".join(text.splitlines()[c["start"]-1:c["end"]]))
        self.assertEqual(chunks, list(chunk_document(text, "guide.MD")))

    def test_fences_and_plain_text(self):
        for fence in ("~~~", "```"):
            text = f"# Intro\n{fence}python\n# comment\n{fence}\n## End\nDone"
            first, last = chunk_document(text, "a.md")
            self.assertIn("# comment", first["text"])
            self.assertEqual(last["start"], 5)
            plain, = chunk_document(text, "a.txt")
            self.assertEqual(plain["text"], text)

    def test_long_line_children(self):
        body = "x" * (2 * CHUNK_SIZE + 8)
        chunks = list(chunk_document("# Plan\n" + body, "a.md"))
        self.assertEqual(len({c["parent_id"] for c in chunks}), 1)
        self.assertEqual(len({c["chunk_id"] for c in chunks}), len(chunks))
        self.assertEqual("".join(c["text"] for c in chunks[1:]), body)
        for i, c in enumerate(chunks):
            self.assertEqual(c["child_index"], i)
            self.assertLessEqual(len(c["text"]), CHUNK_SIZE)
            self.assertEqual((c["parent_start"], c["parent_end"]), (1, 2))

    def test_metadata_round_trip_and_citation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "rules.md").write_text("# Policies\n## Leave\nFive days\n## Pay\nMonthly")
            embed = Mock(return_value=[1., 0.])
            generator = Mock(return_value={"claims": [
                {"text": "Five days", "evidence": [{"id": "S1", "quote": "Five days"}]}
            ]})
            rag = RAGPipeline(root / ".index", embedder=embed,
                              embedding_model="test", generator=generator)
            self.assertEqual(rag.index(root), 2)
            self.assertIn("Policies > Leave", embed.call_args_list[0].args[0])
            claim, = rag.ask("Leave", mode="bm25")
            self.assertEqual(claim["citations"][0]["start"], 2)
            passage, = generator.call_args.args[1]
            self.assertEqual(passage["section"], "Policies > Leave")
            self.assertEqual(passage["chunk_id"], passage["parent_id"] + ":0")
            self.assertNotIn("Policies", passage["text"])
