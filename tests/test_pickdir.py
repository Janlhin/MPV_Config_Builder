"""/api/pickdir：对话框在线程里跑，接口轮询取结果，不堵请求（设计见 docs/engineering/goal-first-ui.md）。"""
import threading
import unittest
from unittest import mock

from webui import server


class PickDirTest(unittest.TestCase):
    def setUp(self):
        server._PICK.update(thread=None, path=None, error=None)
        server._PICK_DONE.clear()

    def test_poll_without_start_is_an_error(self):
        self.assertFalse(server.api_pickdir({})["ok"])

    def test_returns_not_done_while_dialog_is_open_then_the_path(self):
        gate = threading.Event()

        def fake(initial, title):
            gate.wait(5)
            return "C:/mpv/portable_config"

        with mock.patch.object(server, "_ask_directory", fake):
            r = server.api_pickdir({"start": True})
            self.assertEqual(r, {"ok": True, "done": False})
            # 再按一次「浏览」不会开第二个对话框
            self.assertEqual(server.api_pickdir({"start": True}), {"ok": True, "done": False})
            gate.set()
            r = server.api_pickdir({})
        self.assertTrue(r["ok"] and r["done"])
        self.assertTrue(r["path"].endswith("portable_config"))

    def test_cancel_gives_empty_path(self):
        with mock.patch.object(server, "_ask_directory", lambda i, t: ""):
            server._PICK_DONE.clear()
            r = server.api_pickdir({"start": True})
            if not r.get("done"):
                r = server.api_pickdir({})
        self.assertEqual(r, {"ok": True, "done": True, "path": ""})

    def test_missing_tk_reports_why(self):
        def boom(i, t):
            raise ImportError("No module named '_tkinter'")
        with mock.patch.object(server, "_ask_directory", boom):
            r = server.api_pickdir({"start": True})
            if r.get("ok") and not r.get("done"):
                r = server.api_pickdir({})
        self.assertFalse(r["ok"])
        self.assertIn("_tkinter", r["detail"])


if __name__ == "__main__":
    unittest.main()
