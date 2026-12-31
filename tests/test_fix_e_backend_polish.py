# -*- coding: utf-8 -*-
"""三轮审查后端/核心层改进项回归（polish-e）。

覆盖：
  1. shutdown_backend 的 pending 轮询与退出后排空（Rust 源码静态不变量）；
  2. config / basic 预览与写入入口的 state / note / rows 类型校验；
  3. check_links 的 HEAD→GET 降级共享总 deadline 与 detail 本地化；
  4. build_report(roots=...) 透传与入口守卫；
  5. core.loader.inside_roots 公开化、跳过空 root、webui 统一复用。
"""
import http.client
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import dlcenter as dc, i18n, loader, report, schema  # noqa: E402
from webui import server                                        # noqa: E402

SECRET = "TOP_SECRET_REPORT_ROOTS"


class ShutdownBackendSourceGuard(unittest.TestCase):
    """本机无 Rust 工具链：以静态不变量守住 shutdown_backend 的退出时序。"""

    @classmethod
    def setUpClass(cls):
        cls.src = (ROOT / "tauri" / "src-tauri" / "src" / "main.rs").read_text(encoding="utf-8")
        start = cls.src.index("fn shutdown_backend()")
        end = cls.src.index("fn kill_and_wait(", start)
        cls.body = cls.src[start:end]

    def test_pending_rechecked_each_round(self):
        self.assertIn("if be.pending.lock().unwrap().is_empty()", self.body)
        self.assertLess(self.body.index("if be.pending.lock().unwrap().is_empty()"),
                        self.body.index("thread::sleep(SHUTDOWN_POLL)"))

    def test_exited_branch_drains_stdout_before_waking_pending(self):
        self.assertIn("SHUTDOWN_EXIT_DRAIN", self.src)
        import re
        m = re.search(r"const SHUTDOWN_EXIT_DRAIN: Duration = Duration::from_millis\((\d+)\)",
                      self.src)
        self.assertIsNotNone(m)
        self.assertTrue(100 <= int(m.group(1)) <= 200)
        self.assertIn("exited_deadline", self.body)
        self.assertLess(self.body.index("if exited {"),
                        self.body.index("mark_backend_dead"))
        self.assertNotIn("在途请求未清空时绝不 kill", self.src)


class ApiPayloadTypeBoundaryTest(unittest.TestCase):
    """非法 state / note / rows 在 API 边界回可读中文提示，不冒成 500。"""

    @classmethod
    def setUpClass(cls):
        cls._settings_tmp = tempfile.TemporaryDirectory()
        schema.set_settings_path(Path(cls._settings_tmp.name) / "settings.json")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        schema.set_settings_path(None)
        cls._settings_tmp.cleanup()

    def setUp(self):
        server._TRUSTED_TARGETS.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "target"
        self.target.mkdir()
        server._trust_target(str(self.target))
        (self.target / "mpv.conf").write_text("vo = gpu-next\n", encoding="utf-8")

    def tearDown(self):
        server._TRUSTED_TARGETS.clear()
        self.tmp.cleanup()

    def post(self, path, body):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            conn.request("POST", path,
                         body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read().decode("utf-8"))
        finally:
            conn.close()

    BAD_PAYLOADS = (
        ({"state": "abc"}, "state 不是对象"),
        ({"state": ["vo"]}, "state 不是对象"),
        ({"state": {"values": []}}, "state.values 不是对象"),
        ({"state": {"disable": {}}}, "state.disable 不是数组"),
        ({"state": {"shaders": "x"}}, "state.shaders 不是数组"),
        ({"note": []}, "note 必须是字符串"),
        ({"note": {"a": 1}}, "note 必须是字符串"),
        ({"rows": 123}, "rows 不是数组"),
    )

    def test_config_preview_and_apply_reject_bad_types(self):
        before = (self.target / "mpv.conf").read_bytes()
        for route in ("/api/config/preview", "/api/config/apply"):
            for body, want in self.BAD_PAYLOADS:
                with self.subTest(route=route, body=body):
                    payload = dict(body, target=str(self.target))
                    status, data = self.post(route, payload)
                    self.assertEqual(status, 200)
                    self.assertFalse(data["ok"])
                    self.assertIn(want, data["detail"])
            self.assertEqual((self.target / "mpv.conf").read_bytes(), before)
            self.assertFalse((self.target / "mpv-builder.conf").exists())

    def test_basic_preview_and_apply_reject_bad_types(self):
        before = (self.target / "mpv.conf").read_bytes()
        for route in ("/api/basic/preview", "/api/basic/apply"):
            for body, want in self.BAD_PAYLOADS:
                with self.subTest(route=route, body=body):
                    payload = dict(body, target=str(self.target))
                    status, data = self.post(route, payload)
                    self.assertEqual(status, 200)
                    self.assertFalse(data["ok"])
                    self.assertIn(want, data["detail"])
            self.assertEqual((self.target / "mpv.conf").read_bytes(), before)
            self.assertFalse((self.target / "mpv-builder.conf").exists())

    def test_rows_elements_must_be_objects(self):
        for route, extra in (("/api/keys/save", {"path": str(self.target / "input.conf")}),
                             ("/api/keys/promote", {"name": "input-user.conf"})):
            with self.subTest(route=route):
                status, data = self.post(route, dict(extra, target=str(self.target),
                                                     rows=["not", "objects"]))
                self.assertEqual(status, 200)
                self.assertFalse(data["ok"])
                self.assertIn("rows 里的每一项必须是对象", data["detail"])

    def test_type_error_messages_localized(self):
        status, data = self.post("/api/config/preview",
                                 {"target": str(self.target), "state": "abc", "lang": "en"})
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertEqual(data["detail"], "state is not an object")
        status, data = self.post("/api/config/preview",
                                 {"target": str(self.target), "note": [], "lang": "en"})
        self.assertFalse(data["ok"])
        self.assertEqual(data["detail"], "note must be a string")


class ProbeDeadlineAndLocalizationTest(unittest.TestCase):
    """HEAD→GET 降级共享剩余预算；detail 契约不被硬编码中文破坏。"""

    def tearDown(self):
        i18n.set_lang(None)

    @staticmethod
    def _http_error_405(url, method="GET", timeout=None, **kw):
        if method == "HEAD":
            raise urllib.error.HTTPError(url, 405, "Method Not Allowed", {}, None)
        return mock.MagicMock()

    def test_get_fallback_uses_remaining_deadline(self):
        """HEAD 用了 4s，总预算 5s，GET 只拿 1s，不会重新拿满 per=5s。"""
        times = iter([100.0, 104.0])
        calls = []

        def fake_open(url, method="GET", timeout=None, **kw):
            calls.append((method, timeout))
            return self._http_error_405(url, method, timeout, **kw)

        with mock.patch.object(dc.time, "monotonic", side_effect=lambda: next(times)), \
                mock.patch.object(dc, "http_open", side_effect=fake_open):
            status, _size, method = dc._probe_url("http://x", 5, deadline=105.0)
        self.assertEqual(method, "GET")
        self.assertEqual(calls, [("HEAD", 5.0), ("GET", 1.0)])

    def test_no_get_when_deadline_exhausted_by_head(self):
        times = iter([100.0, 105.0])
        with mock.patch.object(dc.time, "monotonic", side_effect=lambda: next(times)), \
                mock.patch.object(dc, "http_open",
                                  side_effect=self._http_error_405) as spy:
            with self.assertRaises(TimeoutError):
                dc._probe_url("http://x", 5, deadline=105.0)
        self.assertEqual([c.kwargs["method"] for c in spy.call_args_list], ["HEAD"])

    def test_check_links_passes_deadline_and_localizes_fallback(self):
        item = {"id": "p", "name": "p", "kind": "script", "url": "http://example.invalid/p"}
        calls = []

        def fake_open(url, method="GET", timeout=None, **kw):
            calls.append((method, timeout))
            if method == "HEAD":
                raise self._http_error_405(url, method, timeout)
            resp = mock.MagicMock()
            resp.__enter__.return_value.status = 200
            resp.__enter__.return_value.headers = {"Content-Length": "7"}
            return resp

        with mock.patch.object(dc, "CATALOG", [item]), \
                mock.patch.object(dc, "http_open", side_effect=fake_open):
            row = dc.check_links(total_budget=2)[0]
        self.assertTrue(row["ok"])
        self.assertEqual(row["method"], "GET")
        self.assertEqual(row["detail"], "200 · 7 B（HEAD 不支持，已用 GET 校验）")
        self.assertEqual([m for m, _ in calls], ["HEAD", "GET"])
        self.assertLessEqual(calls[1][1], calls[0][1])  # 同轮预算共享，未翻倍
        self.assertLess(calls[1][1], 2 * calls[0][1])

        i18n.set_lang("en")
        with mock.patch.object(dc, "CATALOG", [item]), \
                mock.patch.object(dc, "http_open", side_effect=fake_open):
            row_en = dc.check_links(total_budget=2)[0]
        self.assertEqual(row_en["method"], "GET")
        self.assertEqual(row_en["detail"], "200 · 7 B (HEAD unsupported; verified with GET)")
        self.assertNotIn("HEAD 不支持", row_en["detail"])


class BuildReportRootsTest(unittest.TestCase):
    """build_report 的 roots 透传与默认兼容。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.target = root / "target"
        self.victim = root / "victim"
        self.target.mkdir()
        self.victim.mkdir()
        (self.target / "mpv.conf").write_text(
            'vo=gpu-next\ninclude = "~~/../victim/secret.conf"\n', encoding="utf-8")
        self.secret = self.victim / "secret.conf"
        self.secret.write_text(f"scale=spline36  # {SECRET}\n", encoding="utf-8")
        server._TRUSTED_TARGETS.clear()
        server._trust_target(str(self.target))

    def tearDown(self):
        server._TRUSTED_TARGETS.clear()
        self.tmp.cleanup()

    def test_roots_blocks_include_escape(self):
        r = report.build_report(path=self.target / "mpv.conf", roots=[self.target])
        self.assertTrue(r["ok"])
        self.assertNotIn(SECRET, json.dumps(r, ensure_ascii=False))
        self.assertNotIn("spline36", r["values"])

    def test_roots_blocks_direct_outside_path(self):
        r = report.build_report(path=self.secret, roots=[self.target])
        self.assertFalse(r["ok"])
        self.assertIn("安全限制", r["detail"])

    def test_roots_none_keeps_legacy_behavior(self):
        r = report.build_report(path=self.target / "mpv.conf")
        self.assertTrue(r["ok"])
        self.assertEqual(r["values"]["scale"], "spline36")
        self.assertEqual([f["name"] for f in r["chain"]["files"]],
                         ["mpv.conf", "secret.conf"])

    def test_api_report_passes_allowed_roots(self):
        blocked = server.api_report({"path": str(self.target / "mpv.conf")})
        self.assertFalse(blocked["ok"])
        self.assertIn("include 链", blocked["detail"])
        (self.target / "clean.conf").write_text("vo=gpu-next\n", encoding="utf-8")
        with mock.patch.object(server, "build_report",
                               wraps=server.build_report) as spy:
            r = server.api_report({"path": str(self.target / "clean.conf")})
        self.assertTrue(r["ok"])
        self.assertEqual(spy.call_args.kwargs["roots"], server._allowed_write_roots())


class InsideRootsPublicTest(unittest.TestCase):
    """公开 inside_roots：跳过空/空白 root，webui 统一复用。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "target"
        self.target.mkdir()
        (self.target / "mpv.conf").write_text("vo=gpu-next\n", encoding="utf-8")
        self.outside = Path(self.tmp.name) / "outside.conf"
        self.outside.write_text("vo=gpu\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_public_name_and_alias(self):
        self.assertIs(loader._inside_roots, loader.inside_roots)
        self.assertIs(server.inside_roots, loader.inside_roots)
        self.assertFalse(hasattr(server, "_inside"))

    def test_blank_roots_skipped_no_fail_open(self):
        roots = ["", "   ", None, str(self.target)]
        self.assertFalse(loader.inside_roots(self.outside, roots))
        self.assertTrue(loader.inside_roots(self.target / "mpv.conf", roots))
        self.assertFalse(loader.inside_roots(self.outside, ["", "   "]))
        self.assertFalse(loader.inside_roots(self.outside, [Path("")]))
        self.assertTrue(loader.inside_roots(self.outside, None))  # 兼容旧行为

    def test_load_chain_and_webui_guard_skip_blank_roots(self):
        chain, count = loader.load_chain(self.target / "mpv.conf", roots=["", "   "])
        self.assertEqual((chain, count), ([], 0))
        err = server._require_inside(self.target / "mpv.conf", roots=["", "  "])
        self.assertIsNotNone(err)
        self.assertFalse(err["ok"])
        self.assertIsNone(server._require_inside(self.target / "mpv.conf",
                                                 roots=["", str(self.target)]))


if __name__ == "__main__":
    unittest.main()
