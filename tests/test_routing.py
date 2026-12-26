import unittest
from unittest.mock import patch

from rag_training import local_ai, model_management as models, routing as r


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.rows = {name: dict(size=i*r.GIB, digest=name)
                     for i, name in enumerate(["tiny", "normal", "big"], 1)}
        self.p = models.Policy(approved={n: n for n in self.rows}, generation="normal",
                               vision="", embedding="bge", revision=1, routing={"enabled": True})
        self.hw = dict(cores=8, ram=8*r.GIB, vram=None)
        self.enterContext(patch.object(models, "policy", return_value=self.p))
        self.enterContext(patch.object(models, "tags", return_value=self.rows))
        self.enterContext(patch.object(models, "call", return_value={}))
        self.enterContext(patch.object(r, "resources", return_value=self.hw))
        self.chat = self.enterContext(patch.object(local_ai, "_chat", return_value={}))

    def run_task(self, mode="deep", selection=None):
        with r.using(mode, selection):
            return local_ai.ollama_json("", "", {})

    def test_tasks(self):
        for question, expected in [("Who owns this?", "quick"), ("Compare both", "compare"),
                                   ("Summarize", "summary"), ("Translate this", "multilingual"),
                                   ("How? Why?", "deep"), ("Explain this", "balanced")]:
            self.assertEqual(r.classify("balanced", question, "auto"), expected)
        self.assertEqual(r.classify("quick", "Help", "Hindi"), "multilingual")

    def test_capacity(self):
        def first(task):
            return r.rank(self.p, self.rows, task, self.hw)[0]
        self.assertEqual(first("deep"), "big")
        self.assertEqual(first("quick"), "tiny")
        self.assertEqual(first("balanced"), "normal")
        self.hw["cores"] = 2
        self.assertEqual(first("balanced"), "tiny")
        self.hw["vram"] = 3*r.GIB
        self.assertEqual(first("deep"), "normal")
        self.p.routing.preferred["deep"] = "tiny"
        self.assertEqual(first("deep"), "tiny")
        self.hw.update(vram=None, ram=1)
        self.assertEqual(r.rank(self.p, self.rows, "deep", self.hw), [])
        self.assertEqual(r.rank(self.p, self.rows, "deep", self.hw, {"normal"}), ["normal"])

    def test_override_and_digest(self):
        self.assertEqual(r.choices(), [])
        with self.assertRaises(RuntimeError):
            self.run_task(selection="tiny")
        self.p.routing.allow_selection = True
        self.rows["big"]["digest"] = "other"
        self.assertEqual(r.choices(), ["normal", "tiny"])
        with self.assertRaises(RuntimeError):
            self.run_task(selection="big")
        self.run_task(selection="tiny")
        self.assertEqual(self.chat.call_args.args[1], "tiny")
        self.chat.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            self.run_task(selection="tiny")
        self.assertEqual(self.chat.call_count, 2)

    def test_single_retry(self):
        self.chat.side_effect = [RuntimeError(), {}]
        self.assertEqual(self.run_task(), {})
        self.assertEqual([c.args[1] for c in self.chat.call_args_list], ["big", "normal"])

    def test_revoked_backup(self):
        def revoke(*args):
            self.rows["normal"]["digest"] = "changed"
            raise RuntimeError()
        self.chat.side_effect = revoke
        with self.assertRaises(RuntimeError):
            self.run_task()
        self.chat.assert_called_once()

    def test_stop(self):
        from rag_training.runtime import cancellation_scope

        def cancel(*args):
            stop.set()
            raise RuntimeError()

        self.chat.side_effect = cancel
        with cancellation_scope() as stop:
            with self.assertRaises(TimeoutError):
                self.run_task()
        self.chat.assert_called_once()

    def test_pipeline_keeps_explicit_route(self):
        with r.for_question("Who owns this?", None):
            self.assertEqual(next(r.candidates()), "tiny")
        with r.using("deep"):
            with r.for_question("Who owns this?", None):
                self.assertEqual(next(r.candidates()), "big")

    def test_no_retry_after_success_or_when_disabled(self):
        self.run_task()
        self.chat.assert_called_once()
        self.p.routing.fallback = False
        self.chat.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            self.run_task()
        self.assertEqual(self.chat.call_count, 2)

    def test_scope_and_legacy(self):
        with r.using("quick"):
            self.run_task()
            local_ai.ollama_json("", "", {})
        local_ai.ollama_json("", "", {})
        self.p.routing.enabled = False
        self.run_task()
        self.assertEqual([c.args[1] for c in self.chat.call_args_list], ["big", "tiny", "normal", "normal"])
