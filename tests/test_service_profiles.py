import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from rag_training.server import configure
from rag_training.diagnostics import Timings


class Profiles(TestCase):
    def test_profiles(self):
        with patch("rag_training.server.load_dotenv"), patch("pathlib.Path.exists",return_value=False), patch.dict(os.environ,{},clear=True):
            self.assertEqual(configure(),"development")
            os.environ["DOCGEMS_PROFILE"]="production"
            with self.assertRaises(ValueError):
                configure()
            os.environ["APP_ENV"]="supabase"
            for name in ("production","staging"):
                os.environ["DOCGEMS_PROFILE"]=name
                self.assertEqual(configure(),name)
            os.environ["DOCGEMS_CACHE_SIZE"]="4097"
            with self.assertRaises(ValueError):
                configure()

    def test_secrets(self):
        with TemporaryDirectory() as tmp, patch("rag_training.server.load_dotenv"), patch.dict(os.environ,{},clear=True):
            file=Path(tmp)/"secret"
            file.write_text("fixture\n")
            os.environ["DATABASE_URL_FILE"]=str(file)
            configure()
            self.assertEqual(os.environ["DATABASE_URL"],"fixture")
            with self.assertRaises(ValueError):
                configure()
            del os.environ["DATABASE_URL_FILE"]
            del os.environ["DATABASE_URL"]
            with patch("rag_training.server.vault_value",return_value="current"):
                os.environ["DATABASE_URL_OCID"]="test"
                configure()
                self.assertEqual(os.environ["DATABASE_URL"],"current")

    def test_timings(self):
        meter=Timings()
        for i in range(1000):
            meter.add(i/1000)
        self.assertEqual(meter.report(),dict(samples=512,p50_ms=743,p95_ms=974,p99_ms=994))
