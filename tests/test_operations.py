import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from rag_training import recovery
from rag_training.operations import Monitor


class OperationsTests(unittest.TestCase):
    def test_transitions_and_delivery_retry(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, DOCGEMS_ALERT_TO="ops@example.org",
                DOCGEMS_BACKUPS="false"), patch("rag_training.operations.notify") as notify:
            monitor = Monitor(Path(tmp))
            notify.side_effect = [OSError(), None, None, None]
            for cpu in (82, 82, 82, 97, 50):
                if not notify.called:
                    with self.assertLogs("rag_training.operations", level="WARNING"):
                        monitor.evaluate({}, {"CPU": cpu}, 0)
                else:
                    monitor.evaluate({}, {"CPU": cpu}, 0)
            self.assertEqual(notify.call_count, 4)
            report = Monitor(Path(tmp)).report()
            self.assertEqual(report["undelivered"], 0)
            self.assertEqual(report["active"], {})
            self.assertEqual([i["level"] for i in report["history"]], ["recovered", "critical", "warning"])

    def test_metrics_and_stale_backup(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, DOCGEMS_BACKUPS="true", DOCGEMS_ALERT_TO=""):
            monitor = Monitor(Path(tmp))
            for _ in range(5):
                monitor.record(31, 503)
            monitor.evaluate({"PostgreSQL": False}, {}, 1)
            self.assertEqual(set(monitor.report()["active"]),
                             {"PostgreSQL", "API errors", "Response time", "Indexing", "Backup"})

    def test_sample_services_and_privacy(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from rag_training import runtime
        with TemporaryDirectory() as tmp, patch.dict(os.environ, DOCGEMS_ALERT_TO="", DOCGEMS_BACKUPS="false",
                DOCGEMS_VECTOR_STORE="qdrant-cloud"), patch("rag_training.vector_cloud.validate", side_effect=OSError("hidden")):
            monitor = Monitor(Path(tmp))
            app = SimpleNamespace(state=SimpleNamespace(libraries={}))
            monitor.sample(app, MagicMock(), False)
            handle = runtime._operations.set(monitor.times)
            try:
                runtime.event("ttft", elapsed_ms=23, detail="private")
            finally:
                runtime._operations.reset(handle)
            report = monitor.report()
            self.assertTrue(report["latest"]["services"]["PostgreSQL"])
            self.assertFalse(report["latest"]["services"]["Qdrant"])
            self.assertIn("Disk", report["latest"]["resources"])
            self.assertEqual(report["timings"]["ttft"]["p95_ms"], 23)
            self.assertNotIn("hidden", str(report))
            self.assertNotIn("private", str(report))

    def test_archive_integrity(self):
        key = os.urandom(32)
        clear = b"confidential" * 100000
        encrypted = io.BytesIO()
        recovery.seal(io.BytesIO(clear), encrypted, key)
        raw = encrypted.getvalue()
        self.assertNotIn(b"confidential", raw)
        result = io.BytesIO()
        recovery.unseal(io.BytesIO(raw), result, key)
        self.assertEqual(result.getvalue(), clear)
        for broken in (raw[:-1], raw + b"x", raw[:60] + bytes([raw[60] ^ 1]) + raw[61:]):
            with self.assertRaises((InvalidTag, ValueError)):
                recovery.unseal(io.BytesIO(broken), None, key)
        with self.assertRaises(InvalidTag):
            recovery.unseal(io.BytesIO(raw), None, os.urandom(32))

    def test_retention_and_failed_backup(self):
        with TemporaryDirectory() as tmp, patch.object(recovery, "postgres") as pg, patch.object(recovery, "upload") as upload:
            root = Path(tmp) / ".rag"
            root.mkdir()
            (root / "doc").write_text("fixture")
            out = Path(tmp) / "out"
            key = os.urandom(32)
            def run(tool, dsn, *args):
                if tool == "pg_dump":
                    Path(args[-1]).write_bytes(b"PGDMP")
            pg.side_effect = run
            first = recovery.backup(root, out, "", key)
            upload.side_effect = RuntimeError()
            with self.assertRaises(RuntimeError):
                recovery.backup(root, out, "", key, keep=1, bucket="test")
            self.assertTrue(first.exists())
            current = recovery.backup(root, out, "", key, keep=1)
            self.assertEqual(list(out.glob("*.dgb")), [current])
            history = Monitor(root / "operations").report()["backup"]["history"]
            self.assertEqual([event["ok"] for event in history], [True, False, True])
            self.assertFalse((root / "operations/requested").exists())

    def test_refuse_live_target(self):
        for dsn in ("host=localhost dbname=docgems_restore_demo", "host=127.0.0.1 dbname=postgres"):
            with self.assertRaises(ValueError):
                recovery.restore(None, None, None, dsn)
