from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from deploy import staging_probe as probe
from deploy.validate_staging import exercise, validate_target


class OracleStaging(unittest.TestCase):
    origin = "https://stage.example.org"
    space = "org-12345678-1234-1234-1234-123456789012"

    def test_target(self):
        validate_target(self.origin, self.space)
        for origin, key in [("http://stage.example.org", self.space), (self.origin, "default"),
                            (self.origin + "/auth", self.space)]:
            with self.assertRaises(RuntimeError):
                validate_target(origin, key)

    def test_storage(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            nonce = self.space[4:]
            probe.marker(root, "write", nonce)
            with self.assertRaises(FileExistsError):
                probe.marker(root, "write", nonce)
            probe.marker(root, "read", nonce)
            self.assertEqual(list(root.iterdir()), [])
            with self.assertRaises(OSError):
                probe.marker(root, "read", nonce)

    def test_profile(self):
        with patch.dict("os.environ", DOCGEMS_PROFILE="production"):
            with self.assertRaises(ValueError):
                probe.main("verify")

    @patch("socket.create_connection")
    @patch("ssl.create_default_context")
    @patch("deploy.staging_probe.request")
    def test_inference(self, request, tls, connect):
        env = {"DOCGEMS_ORIGIN": self.origin}
        request.side_effect = [{"status": "ok"}, {"done": True, "response": "hello"},
                               {"status": "ok"}, {"done": False}, {"status": "ok"}]
        probe.verify(env)
        self.assertEqual(request.call_args.args[1], "/api/generate")
        with self.assertRaises(ValueError):
            probe.verify(env)
        with self.assertRaises(ValueError):
            probe.verify(dict(env, OLLAMA_BASE_URL="https://other.example.org"))

    def test_permissions(self):
        api = Mock()
        api.get.return_value.status = api.post.return_value.status = 404
        exercise(api, self.origin, self.space, False)
        api.post.return_value.status = 200
        with self.assertRaises(RuntimeError):
            exercise(api, self.origin, self.space, False)
        api.get.return_value.status = 200
        api.get.return_value.json.return_value = {"count": 1}
        api.post.return_value.json.side_effect = [
            [{"text": "CORAL742"}], {"status": "answered", "claims": [{"text": "CORAL742", "citations": [{}]}]}, []]
        exercise(api, self.origin, self.space, True)
        with self.assertRaises(RuntimeError):
            exercise(api, self.origin, self.space, True)
