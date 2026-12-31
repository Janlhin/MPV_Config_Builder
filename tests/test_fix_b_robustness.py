# -*- coding: utf-8 -*-
"""后端健壮性定向回归（退出时序 / HTTP 唯一出口 / API 边界 / 引号平衡）。

仅用标准库与本机回环 HTTP，全程离线：
  · check_links 必须走 core.net.http_open（含 _StrictRedirectHandler），
    HEAD 不受支持时降级 GET 也不得绕过；
  · config / basic 的预览与写入接口把 ValueError 转成可读的中文错误，而非 500；
  · format_option_value 拦住首尾引号不成对的已加引号值。
"""
import http.client
import http.server
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import dlcenter as dc, net, schema       # noqa: E402
from webui import server                            # noqa: E402


class _LinkHandler(http.server.BaseHTTPRequestHandler):
    """回环 HTTP：覆盖 HEAD、404、HEAD 405 降级、站内与 file:// 重定向。"""

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", headers=None, reason=None):
        self.send_response(code, reason)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def do_HEAD(self):
        self._dispatch()

    def do_GET(self):
        self._dispatch()

    def _dispatch(self):
        if self.path == "/ok":
            self._send(200, b"hello")
        elif self.path == "/404":
            self._send(404)
        elif self.path == "/nohead":
            if self.command == "HEAD":
                self._send(405)
            else:
                self._send(200, b"payload")
        elif self.path == "/to-ok":
            self._send(302, headers={"Location": "/ok"})
        elif self.path == "/to-file":
            self._send(302, headers={"Location": "file:///etc/passwd"})
        else:
            self._send(404)


class CheckLinksHttpExitTest(unittest.TestCase):
    """check_links 只能用 core.net.http_open 这一条 HTTP 出口。"""

    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _LinkHandler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _check(self, path):
        item = {"id": "probe", "name": "probe", "kind": "script", "url": self.base + path}
        with mock.patch.object(dc, "CATALOG", [item]):
            return dc.check_links(timeout=7)[0]

    def test_uses_http_open_head_and_keeps_semantics(self):
        with mock.patch.object(dc, "http_open", wraps=net.http_open) as spy, \
                mock.patch.object(urllib.request, "urlopen",
                                  side_effect=AssertionError("绕过 http_open")):
            row = self._check("/ok")
        self.assertTrue(row["ok"])
        self.assertEqual(row["status"], 200)
        self.assertEqual(row["detail"], "200 · 5 B")
        self.assertEqual(row["url"], self.base + "/ok")
        self.assertEqual(spy.call_args.kwargs["method"], "HEAD")
        self.assertEqual(spy.call_args.kwargs["timeout"], 7)

    def test_http_error_code_and_detail_preserved(self):
        with mock.patch.object(urllib.request, "urlopen",
                               side_effect=AssertionError("绕过 http_open")):
            row = self._check("/404")
        self.assertFalse(row["ok"])
        self.assertEqual(row["status"], 404)
        self.assertIn("404", row["detail"])

    def test_head_405_falls_back_to_get_through_http_open(self):
        with mock.patch.object(dc, "http_open", wraps=net.http_open) as spy, \
                mock.patch.object(urllib.request, "urlopen",
                                  side_effect=AssertionError("绕过 http_open")):
            row = self._check("/nohead")
        self.assertTrue(row["ok"])
        self.assertEqual(row["status"], 200)
        self.assertEqual(row["detail"], "200 · 7 B（HEAD 不支持，已用 GET 校验）")
        self.assertEqual([c.kwargs["method"] for c in spy.call_args_list], ["HEAD", "GET"])

    def test_redirect_to_http_allowed_via_strict_handler(self):
        with mock.patch.object(urllib.request, "urlopen",
                               side_effect=AssertionError("绕过 http_open")):
            row = self._check("/to-ok")
        self.assertTrue(row["ok"])
        self.assertEqual(row["status"], 200)

    def test_redirect_to_file_rejected_by_strict_handler(self):
        with mock.patch.object(urllib.request, "urlopen",
                               side_effect=AssertionError("绕过 http_open")):
            row = self._check("/to-file")
        self.assertFalse(row["ok"])
        self.assertIn("not allowed", row["detail"])
        self.assertIn("file:///etc/passwd", row["detail"])
        self.assertNotIn("root:", row["detail"])

    def test_budget_exhausted_sends_no_request(self):
        item = {"id": "probe", "name": "probe", "kind": "script", "url": self.base + "/ok"}
        with mock.patch.object(dc, "CATALOG", [item]), \
                mock.patch.object(dc, "http_open", side_effect=AssertionError("预算耗尽还发请求")):
            row = dc.check_links(total_budget=0)[0]
        self.assertFalse(row["ok"])
        self.assertEqual(row["detail"], "check budget exhausted")


class ApiValueErrorBoundaryTest(unittest.TestCase):
    """非法选项键/值在 API 边界返回可读中文提示，不冒成 500。"""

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

    BAD_STATES = (
        ({"values": {"include = \"~~/evil.conf\"": "gpu"}}, "非法选项名"),
        ({"values": {"geometry": "50%\ninclude = \"~~/evil.conf\""}}, "控制字符"),
        ({"values": {"sub-font": '"a\\"'}}, "未转义引号"),
    )

    def test_config_preview_returns_readable_error(self):
        for state, want in self.BAD_STATES:
            with self.subTest(state=state):
                for mode in ("include", "merge"):
                    status, data = self.post("/api/config/preview", {
                        "target": str(self.target), "write_mode": mode,
                        "state": state})
                    self.assertEqual(status, 200)
                    self.assertFalse(data["ok"])
                    self.assertIn("预览失败", data["detail"])
                    self.assertIn(want, data["detail"])

    def test_config_apply_returns_readable_error_without_writing(self):
        before = (self.target / "mpv.conf").read_bytes()
        for state, want in self.BAD_STATES:
            with self.subTest(state=state):
                for mode in ("include", "merge"):
                    status, data = self.post("/api/config/apply", {
                        "target": str(self.target), "write_mode": mode,
                        "state": state})
                    self.assertEqual(status, 200)
                    self.assertFalse(data["ok"])
                    self.assertIn("写入失败", data["detail"])
                    self.assertIn(want, data["detail"])
                    self.assertEqual((self.target / "mpv.conf").read_bytes(), before)
                    self.assertFalse((self.target / "mpv-builder.conf").exists())

    def test_basic_preview_and_apply_also_catch_value_error(self):
        # 基础模式的参数来自内置预设；用猴补制造非法键，验证同一条 API 边界防线
        bad_preset = {"note": "bad", "params": {"bad key": "gpu"}, "shaders": []}
        with mock.patch.object(server, "get_basic_preset", return_value=bad_preset):
            for route, hint in (("/api/basic/preview", "预览失败"),
                                ("/api/basic/apply", "写入失败")):
                status, data = self.post(route, {"target": str(self.target)})
                self.assertEqual(status, 200)
                self.assertFalse(data["ok"])
                self.assertIn(hint, data["detail"])
                self.assertIn("非法选项名", data["detail"])
        self.assertEqual((self.target / "mpv.conf").read_text(encoding="utf-8"),
                         "vo = gpu-next\n")


class FormatOptionQuoteBalanceTest(unittest.TestCase):
    """已加引号的值也必须首尾成对、内部转义合法。"""

    def test_unbalanced_escaped_closing_quote_rejected(self):
        # `"a\"` —— 末尾引号被反斜杠转义，开头引号其实没闭合
        for bad in ('"a\\"', '"\\"', '"#FFD766\\"'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    schema.format_option_value("sub-font", bad)
                with self.assertRaises(ValueError):
                    schema.format_option_line("sub-font", bad)

    def test_legitimate_quoted_values_still_accepted(self):
        cases = (
            ("sub-color", "#FFD766", '"#FFD766"'),
            ("sub-font", '"LXGW WenKai Lite"', '"LXGW WenKai Lite"'),
            ("sub-font", '"a\\"b"', '"a\\"b"'),
            ("sub-font", '"a\\\\"', '"a\\\\"'),
            ("sub-font", '""', '""'),
            ("vf", 'vapoursynth="~~/vs/x.vpy"', 'vapoursynth="~~/vs/x.vpy"'),
            ("sub-font", "LXGW WenKai Lite", "LXGW WenKai Lite"),
        )
        for key, value, want in cases:
            with self.subTest(key=key, value=value):
                self.assertEqual(schema.format_option_value(key, value), want)
                self.assertEqual(schema.format_option_line(key, value),
                                 f"{key} = {want}")


if __name__ == "__main__":
    unittest.main()
