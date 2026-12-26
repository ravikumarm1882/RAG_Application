import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from rag_training import local_ai as ai
from rag_training.runtime import cancellation_scope, measure


class InferenceTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, DOCGEMS_INFERENCE_SLOTS="1",
                         DOCGEMS_INFERENCE_WAIT_MS="0")
        env.start()
        self.addCleanup(env.stop)
        ai._pool.cache_clear()
        self.addCleanup(ai._pool.cache_clear)

    @patch("rag_training.local_ai._infer")
    def test_text_and_vision_share_capacity(self, infer):
        entered, release = Event(), Event()

        def hold(*args):
            entered.set()
            return release.wait(5)

        infer.side_effect = hold
        with ThreadPoolExecutor(1) as workers:
            first = workers.submit(ai.ollama_json, "", "", {})
            try:
                self.assertTrue(entered.wait(2))
                with measure() as stats, self.assertRaisesRegex(RuntimeError, "busy"):
                    ai.ollama_json("", "", {}, image="photo")
                self.assertEqual(stats["inference_busy"], 1)
                self.assertIn("inference_wait_ms", stats)
                infer.assert_called_once()
            finally:
                release.set()
            self.assertTrue(first.result())

    @patch("rag_training.local_ai._infer")
    def test_release_after_error(self, infer):
        infer.side_effect = [RuntimeError(), {"ok": True}]
        with self.assertRaises(RuntimeError):
            ai.ollama_json("", "", {})
        with measure() as stats:
            self.assertTrue(ai.ollama_json("", "", {})["ok"])
        self.assertIn("inference_ms", stats)

    def test_slots_and_cancel(self):
        os.environ["DOCGEMS_INFERENCE_SLOTS"] = "2"
        with ai._pool(), ai._pool(), cancellation_scope() as stop:
            stop.set()
            with self.assertRaises(TimeoutError):
                ai.ollama_json("", "", {})
            self.assertFalse(ai._pool().acquire(False))

    def test_invalid_capacity(self):
        for value in ("-1", "0", "33", "1.2"):
            os.environ["DOCGEMS_INFERENCE_SLOTS"] = value
            with self.assertRaisesRegex(ValueError, "SLOTS"):
                ai.ollama_json("", "", {})

    @patch("rag_training.local_ai.HTTPConnection")
    def test_resource_options(self, connection):
        os.environ.update(DOCGEMS_OUTPUT_TOKENS="512", DOCGEMS_KEEP_ALIVE_MINUTES="0")
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.readline.return_value = b'{"message":{"content":"{}"},"done":true}'
        ai._chat(11434, "qwen2.5:3b", "", "", {}, None)
        body = json.loads(connection.return_value.request.call_args.args[2])
        self.assertEqual(body["options"]["num_predict"], 512)
        self.assertEqual(body["keep_alive"], "0m")
