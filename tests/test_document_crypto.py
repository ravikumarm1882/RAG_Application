import base64
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from rag_training import migrate_documents as migration
from rag_training.document_crypto import DocumentKeyError, MARKER, PENDING, keys, name_hash
from rag_training.media import fingerprint
from rag_training.pipeline import read_document


def new_key():
    return base64.b64encode(os.urandom(32)).decode()


class EncryptionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / "example.txt"
        self.file.write_bytes(b"confidential report")
        self.old = new_key()
        env = patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS=self.old)
        env.start()
        self.addCleanup(env.stop)

    def test_history_rotation_and_dry_run(self):
        history = self.root / ".docgems" / name_hash(self.root, self.file) / "12-abc.version"
        history.parent.mkdir(parents=True)
        history.write_bytes(b"earlier report")
        digest = fingerprint(self.file)
        self.assertEqual(migration.migrate([self.root]), (2, 2))
        self.assertFalse((self.root / MARKER).exists())
        self.assertEqual(migration.migrate([self.root], apply=True), (2, 2))
        self.assertNotIn(b"confidential report", self.file.read_bytes())
        self.assertNotIn(b"earlier report", history.read_bytes())
        original = self.file.read_bytes()
        self.assertEqual(migration.migrate([self.root], apply=True), (2, 0))
        self.assertEqual(self.file.read_bytes(), original)
        replacement = new_key()
        os.environ["DOCGEMS_DOCUMENT_KEYS"] = replacement + "," + self.old
        migration.migrate([self.root], apply=True)
        self.assertNotEqual(self.file.read_bytes(), original)
        os.environ["DOCGEMS_DOCUMENT_KEYS"] = replacement
        self.assertEqual(fingerprint(self.file), digest)
        self.assertEqual(read_document(history, suffix=".txt"), "earlier report")
        os.environ["DOCGEMS_DOCUMENT_KEYS"] = self.old
        with self.assertRaises(DocumentKeyError):
            read_document(self.file)

    def test_invalid_key_missing_key_and_tamper(self):
        with patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="invalid"):
            with self.assertRaises(DocumentKeyError):
                keys()
        migration.migrate([self.root], apply=True)
        original = self.file.read_bytes()
        with patch.dict(os.environ, clear=True):
            with self.assertRaises(DocumentKeyError):
                read_document(self.file)
        other = self.root / "other.txt"
        other.write_bytes(original)
        with self.assertRaises(DocumentKeyError):
            read_document(other)
        other.unlink()
        for corrupt in [original[:-1], b"X" + original[1:], b"plaintext replacement"]:
            self.file.write_bytes(corrupt)
            with self.assertRaises(DocumentKeyError):
                migration.migrate([self.root], apply=True)
            self.assertEqual(self.file.read_bytes(), corrupt)

    def test_interruption_resumes_without_double_encryption(self):
        second = self.root / "second.txt"
        second.write_bytes(b"second")
        replace = migration.replace

        def interrupt(path, payload):
            if path == second:
                raise OSError("disk full")
            replace(path, payload)

        with patch.object(migration, "replace", interrupt), self.assertRaises(OSError):
            migration.migrate([self.root], apply=True)
        self.assertTrue((self.root / PENDING).exists())
        with self.assertRaises(DocumentKeyError):
            read_document(second)
        self.assertEqual(migration.migrate([self.root], apply=True), (2, 1))
        self.assertEqual(read_document(self.file), "confidential report")
        self.assertEqual(read_document(second), "second")

    def test_accounts_only_migrates_workspace_sources(self):
        owner = self.root / str(uuid4())
        for folder in [owner, owner / "workspaces" / str(uuid4())]:
            root = folder / "documents"
            root.mkdir(parents=True)
            (root / "source.txt").write_bytes(b"secret")
        self.assertEqual(migration.migrate(migration.libraries(self.root), apply=True), (2, 2))
        self.assertEqual(self.file.read_bytes(), b"confidential report")
        first, second = list(migration.libraries(self.root))
        (second / "source.txt").write_bytes((first / "source.txt").read_bytes())
        with self.assertRaises(DocumentKeyError):
            read_document(second / "source.txt")
