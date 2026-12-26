import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from rag_training import cloud_check as cloud
from rag_training.migrate_documents import libraries


class CloudChecks(unittest.TestCase):
    def setUp(self):
        env = dict(APP_ENV="supabase", DOCGEMS_ORIGIN="https://docs.example.org",
                   SUPABASE_URL="https://project.supabase.co", SUPABASE_PUBLISHABLE_KEY="fixture",
                   DOCGEMS_INVITES="member@example.org",
                   DATABASE_URL="postgresql://docgems_app:secret@db.example.org/postgres?sslmode=verify-full",
                   DOCGEMS_DOCUMENT_KEYS=base64.b64encode(b"a"*32).decode(),
                   DOCGEMS_DATABASE_KEYS=base64.b64encode(b"b"*32).decode())
        env_patch = patch.dict(os.environ, env, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_offline(self):
        with patch.object(cloud, "storage", return_value=True), patch("psycopg.connect") as connect:
            result = cloud.report()
            self.assertTrue(result["passed"], result)
            connect.assert_not_called()
            self.assertNotIn("secret", json.dumps(result))

    def test_fail_closed(self):
        os.environ.update(DATABASE_URL="invalid-secret", DOCGEMS_ORIGIN="http://localhost",
                          OLLAMA_BASE_URL="https://external.example.org",
                          DOCGEMS_DATABASE_KEYS=os.environ["DOCGEMS_DOCUMENT_KEYS"])
        with patch.object(cloud, "storage", return_value=False), patch("psycopg.connect") as connect:
            result = cloud.report(True)
            self.assertFalse(any(result["checks"].values()), result)
            connect.assert_not_called()
            self.assertNotIn("secret", json.dumps(result))

    @patch.object(cloud, "storage", return_value=True)
    def test_profile_origin_rules(self, storage):
        for origin in ("https://localhost:8000", "https://127.0.0.1:8000"):
            os.environ["DOCGEMS_ORIGIN"] = origin
            self.assertTrue(cloud.report()["passed"])
            for profile in ("staging", "production"):
                self.assertFalse(cloud.report(profile=profile)["checks"]["supabase"])
        for origin in ("http://localhost", "https://192.168.1.1", "https://dev.localhost"):
            os.environ["DOCGEMS_ORIGIN"] = origin
            self.assertFalse(cloud.report(profile="production")["passed"])
        os.environ.update(DOCGEMS_ORIGIN="https://localhost:8000", SUPABASE_URL="https://localhost")
        self.assertFalse(cloud.report()["passed"])

    @patch.object(cloud, "storage", return_value=True)
    def test_recommendations_and_invalid_configuration(self, storage):
        os.environ["DOCGEMS_PROFILE"] = "staging"
        self.assertTrue(cloud.report()["passed"])
        self.assertTrue(cloud.report()["warnings"])
        del os.environ["DOCGEMS_DOCUMENT_KEYS"]
        del os.environ["DOCGEMS_DATABASE_KEYS"]
        self.assertFalse(cloud.report()["passed"])
        result = cloud.report(profile="development")
        self.assertTrue(result["passed"])
        self.assertTrue(result["warnings"])
        os.environ["DOCGEMS_SMTP_HOST"] = "smtp.example.org"
        self.assertFalse(cloud.report(profile="development")["passed"])
        os.environ["DOCGEMS_PROFILE"] = "unknown"
        self.assertFalse(cloud.report()["passed"])

    @patch.object(cloud, "storage", return_value=True)
    def test_online_checks_are_scoped(self, storage):
        with patch.object(cloud, "database", return_value=True) as database, patch(
                "rag_training.vector_cloud.validate", return_value=True) as validate:
            self.assertTrue(cloud.report(True, vectors=True)["passed"])
            database.assert_called_once()
            validate.assert_not_called()
            os.environ.update(APP_ENV="development", DOCGEMS_VECTOR_STORE="qdrant-cloud")
            self.assertTrue(cloud.report(True, vectors=True)["passed"])
            database.assert_called_once()
            validate.assert_called_with(probe=True)
            validate.side_effect = RuntimeError("private-key")
            result = cloud.report(vectors=True)
            self.assertFalse(result["passed"])
            self.assertNotIn("private-key", json.dumps(result))

    def test_forwarded_scheme(self):
        import asyncio
        import shlex
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

        unit = Path("deploy/docgems.service").read_text()
        args = shlex.split(unit.split("ExecStart=")[1].splitlines()[0])
        self.assertEqual(args[args.index("--host")+1], "127.0.0.1")
        self.assertEqual(args[args.index("--workers")+1], "1")
        self.assertIn("--proxy-headers", args)
        trusted = next(a.split("=")[1] for a in args if a.startswith("--forwarded-allow-ips="))

        async def endpoint(scope, receive, send):
            return scope["scheme"]

        proxy = ProxyHeadersMiddleware(endpoint, trusted_hosts=trusted)
        for ip, scheme in (("127.0.0.1", "https"), ("192.0.2.1", "http")):
            scope = dict(type="http", client=(ip, 5000), scheme="http",
                         headers=[(b"x-forwarded-proto", b"https")])
            self.assertEqual(asyncio.run(proxy(scope, None, None)), scheme)

    def test_storage_and_libraries(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with patch.object(cloud, "Path", return_value=root):
                self.assertTrue(cloud.storage())
                (root / "accounts").touch()
                self.assertFalse(cloud.storage())
            shared = root / ("org-" + str(uuid4())) / "documents"
            shared.mkdir(parents=True)
            (root / "org-invalid" / "documents").mkdir(parents=True)
            self.assertEqual(list(libraries(root)), [shared])
            from rag_training.migrate_documents import migrate
            from rag_training.document_crypto import MAGIC
            source = shared / "sample.txt"
            source.write_bytes(b"shared text")
            self.assertEqual(migrate(libraries(root), apply=True), (1, 1))
            self.assertTrue(source.read_bytes().startswith(MAGIC))
