import unittest
from unittest.mock import Mock, patch

from scripts import launch_docgems as launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        with patch.object(launcher.ssl, "create_default_context"):
            self.services = launcher.Services({})
        self.browser = self.patch(launcher.webbrowser, "open")
        self.ollama = self.patch(launcher, "start_ollama")
        self.existing = self.patch(launcher, "stop_existing_portable")
        self.probe = self.patch(launcher, "ready")

    def patch(self, obj, name):
        p = patch.object(obj, name)
        self.addCleanup(p.stop)
        return p.start()

    def test_reuse_and_close_leave_external_services_running(self):
        self.probe.return_value = True
        self.services.start(Mock())
        self.browser.assert_called_once_with("https://localhost:8000")
        self.services.stop()
        self.existing.assert_not_called()
        self.ollama.assert_not_called()

    def test_confirmed_stop_existing_portable(self):
        self.probe.return_value = True
        self.services.stop(include_existing=True)
        self.existing.assert_called_once_with(11434)

    def test_rollback_stops_only_new_ollama(self):
        self.probe.side_effect = [False, True, RuntimeError("invalid origin")]
        process = self.ollama.return_value
        process.poll.return_value = None
        with self.assertRaisesRegex(RuntimeError, "invalid origin"):
            self.services.start(Mock())
        self.browser.assert_not_called()
        process.terminate.assert_called_once()
        self.existing.assert_not_called()

    def test_wait_for_api_then_stop_both(self):
        self.probe.side_effect = [False, True, False, False, True]
        self.ollama.return_value.poll.return_value = None
        with patch("uvicorn.Server") as server, patch.object(launcher.threading, "Thread") as thread, \
                patch.object(launcher.time, "sleep") as sleep:
            server.return_value.started = True
            thread.return_value.is_alive.side_effect = [True, True, True, False]
            sleep.side_effect = lambda _: self.browser.assert_not_called()
            self.services.start(Mock())
            sleep.assert_called_once()
            self.browser.assert_called_once_with(self.services.origin)
            self.services.stop()
            self.assertTrue(server.return_value.should_exit)
            self.ollama.return_value.terminate.assert_called_once()

    def test_restart_only_owned_api(self):
        with self.assertRaises(RuntimeError):
            self.services.restart(Mock())
        self.services.server = Mock()
        thread = self.services.thread = Mock()
        thread.is_alive.side_effect = [True, False]
        process = self.services.process = Mock()
        with patch.object(self.services, "_start") as start:
            self.services.restart(Mock())
            start.assert_called_once()
        process.terminate.assert_not_called()
        thread.join.assert_called_once_with(1)

    def test_health_is_independent(self):
        self.probe.side_effect = [RuntimeError(), True]
        self.assertEqual(self.services.health(), "DocGems unavailable  |  Ollama ready")

    def test_timeout_and_unexpected_exit(self):
        with self.assertRaisesRegex(RuntimeError, "too long"):
            launcher.wait_ready(lambda: False, lambda: True, "test", timeout=0)
        with self.assertRaisesRegex(RuntimeError, "exited"):
            launcher.wait_ready(lambda: False, lambda: False, "test")

    def test_reject_nonlocal_or_unencrypted_api(self):
        for origin in ("https://example.com:8000", "http://localhost:8000",
                       "https://localhost:8000/path", "https://user@localhost:8000"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                launcher.Services({"DOCGEMS_ORIGIN": origin})
