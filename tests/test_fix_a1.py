# -*- coding: utf-8 -*-
"""修复任务 A1 回归：#33 / #34 / #61 剩余入口与边界。

所有断言都针对可观察行为：HTTP 状态与响应体、磁盘文件正文、settings.json、
stdio 协议行与子进程退出码，不依赖被测实现内部的辅助函数。
全程离线：涉及安装接口的成功路径用 stub 替换下载器，绝不发起外网请求。
"""
import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import schema                                     # noqa: E402
from webui import api, server, stdio                         # noqa: E402

SECRET = "TOP_SECRET_CONTENT"


class FixA1Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._settings_tmp = tempfile.TemporaryDirectory()
        schema.set_settings_path(Path(cls._settings_tmp.name) / "settings.json")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        schema.set_settings_path(None)
        cls._settings_tmp.cleanup()

    def setUp(self):
        server._TRUSTED_TARGETS.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.target = self.root / "target"
        self.victim = self.root / "victim"
        self.target.mkdir()
        self.victim.mkdir()
        server._trust_target(str(self.target))
        (self.target / "mpv.conf").write_text("vo=gpu-next\n", encoding="utf-8")
        (self.target / "vs").mkdir()
        self.victim_secret = self.victim / "secret.conf"
        self.victim_secret.write_text(f"secret={SECRET}\n", encoding="utf-8")
        self.victim_conf = self.victim / "victim.conf"
        self.victim_conf.write_text("vo=gpu\n", encoding="utf-8")

    def tearDown(self):
        server._TRUSTED_TARGETS.clear()
        self.tmp.cleanup()

    # ---------- HTTP / 设置 工具 ----------
    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            conn.request(method, path, body=body, headers=dict(headers or {}))
            resp = conn.getresponse()
            return resp.status, resp.read().decode("utf-8", "replace")
        finally:
            conn.close()

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def post(self, path, body, headers=None):
        hdrs = {"Content-Type": "application/json"}
        hdrs.update(headers or {})
        return self.request("POST", path, body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                            headers=hdrs)

    def q(self, route, **params):
        return route + "?" + urllib.parse.urlencode(params)

    def saved_target(self):
        return (schema.load_settings() or {}).get("target")

    # ---------- #33：分发层 GET 只读 / stdio 一致性 ----------

    def test_dispatch_get_never_pollutes_allowlist_or_settings(self):
        before = self.saved_target()
        r1 = api.dispatch(api.Request(
            path="/api/catalog", method="GET",
            query={"target": str(self.victim)}))
        self.assertEqual(r1.status, 200)
        with mock.patch("core.installer.fetch_latest_release",
                        side_effect=AssertionError("不得发起外网请求")):
            r2 = api.dispatch(api.Request(
                path="/api/install/plan", method="GET",
                query={"target": "C:\\Windows\\System32"}))
        self.assertEqual(r2.status, 200)
        self.assertFalse(r2.payload.get("ok"), "危险目标的安装计划被接受")
        self.assertEqual(self.saved_target(), before)
        # 白名单未被污染：同样请求参数读 victim 文件必须失败
        r3 = api.dispatch(api.Request(
            path="/api/raw", method="GET",
            query={"path": str(self.victim_secret), "target": str(self.victim)}))
        self.assertFalse(r3.payload.get("ok"))
        self.assertNotIn(SECRET, json.dumps(r3.payload, ensure_ascii=False))

    def test_stdio_get_matches_http_and_never_writes_settings(self):
        before = self.saved_target()
        got1 = stdio.handle_line(json.dumps({
            "id": 1, "path": "catalog", "query": {"target": str(self.victim)}}))
        self.assertTrue(got1["ok"])
        got2 = stdio.handle_line(json.dumps({
            "id": 2, "path": "raw",
            "query": {"path": str(self.victim_secret), "target": str(self.victim)}}))
        self.assertTrue(got2["ok"])                  # 传输层成功
        self.assertFalse(got2["data"]["ok"])         # 业务层拒绝越界读取
        self.assertNotIn(SECRET, json.dumps(got2, ensure_ascii=False))
        self.assertEqual(self.saved_target(), before)
        # HTTP 同源结果一致
        status, body = self.get(self.q("/api/raw", path=str(self.victim_secret)))
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["ok"])

    def test_foreign_origin_and_host_rejected_on_get_routes(self):
        cases = [
            ("/api/status", {"Origin": "http://evil.example"}),
            ("/api/status", {"Host": f"evil.example:{self.port}"}),
            ("/api/status", {"Origin": "https://127.0.0.1"}),
            ("/api/catalog", {"Origin": f"http://localhost:{self.port}",
                              "Host": f"127.0.0.1:{self.port}"}),
        ]
        for path, hdrs in cases:
            with self.subTest(path=path, hdrs=hdrs):
                status, body = self.get(path, hdrs)
                self.assertEqual(status, 403, body[:200])

    def test_non_dict_body_is_400_on_http_and_stdio(self):
        status, body = self.request(
            "POST", "/api/config/apply", body=b"[]",
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400, body[:200])
        detail = json.loads(body)["detail"]
        self.assertIn("JSON 对象", detail)
        got = stdio.handle_line(json.dumps({
            "id": 7, "path": "config/apply", "method": "POST", "body": []}))
        self.assertFalse(got["ok"])
        self.assertEqual(got["status"], 400)
        self.assertEqual(got["error"], detail)

    # ---------- #34：路径白名单剩余边界 ----------

    def test_config_load_and_report_reject_relative_escape(self):
        status, body = self.post("/api/config/load", {
            "path": str(self.target / ".." / "victim" / "victim.conf"),
            "deep": True})
        self.assertFalse(json.loads(body).get("ok"), body[:200])
        self.assertNotIn("vo=gpu\n", body)

        inc = self.target / "mpv.conf"
        inc.write_text(f"vo=gpu-next\ninclude=../victim/secret.conf\n", encoding="utf-8")
        status, body = self.post("/api/config/load", {"path": str(inc), "deep": True})
        self.assertTrue(json.loads(body).get("ok"), body[:200])
        self.assertNotIn(SECRET, body)
        status, body = self.post("/api/report", {"path": str(inc)})
        self.assertEqual(status, 200)
        self.assertNotIn(SECRET, body)

    def test_raw_io_enforces_size_cap_inside_target(self):
        big = self.target / "big.conf"
        big.write_text("x" * (3 * 1024 * 1024), encoding="utf-8")
        status, body = self.get(self.q("/api/raw", path=str(big)))
        self.assertFalse(json.loads(body).get("ok"), body[:200])
        status, body = self.post("/api/raw/save", {"path": str(big), "text": "pwned\n"})
        self.assertFalse(json.loads(body).get("ok"), body[:200])
        self.assertEqual(big.read_text(encoding="utf-8"), "x" * (3 * 1024 * 1024))

    def test_vpy_fuse_rejects_non_string_script_name(self):
        status, body = self.post("/api/vpy/fuse", {
            "target": str(self.target), "scripts": [{"path": "x.vpy"}]})
        self.assertFalse(json.loads(body).get("ok"), body[:200])

    def test_annotate_writes_derived_file_inside_target(self):
        status, body = self.post("/api/annotate", {
            "path": str(self.target / "mpv.conf"), "write": True})
        data = json.loads(body)
        self.assertTrue(data.get("ok"), body[:200])
        out = Path(data["out_path"])
        self.assertEqual(out.parent.resolve(), self.target.resolve())
        self.assertTrue(out.is_file())

    # ---------- #61：安装目标 / 畸形帧 / 静态 unquote / restore 边界 ----------

    def test_install_plan_and_start_refuse_dangerous_targets_offline(self):
        cases = [
            ("C:\\Windows\\System32", ("Windows 系统目录",)),
            ("C:\\", ("盘符根",)),
            (str(ROOT), ("仓库目录",)),
            # 用户主目录本身同时是仓库上级，命中哪条先看 _looks_safe_target 顺序
            (str(Path.home()), ("用户主目录", "仓库目录")),
        ]
        with mock.patch("core.installer.fetch_latest_release",
                        side_effect=AssertionError("不得发起外网请求")):
            for bad, words in cases:
                with self.subTest(bad=bad):
                    status, body = self.get(self.q("/api/install/plan", target=bad))
                    self.assertEqual(status, 200)
                    self.assertFalse(json.loads(body).get("ok"), body[:200])
                    self.assertTrue(any(w in body for w in words), body[:200])
                    status, body = self.post("/api/install/lazy", {"target": bad})
                    self.assertEqual(status, 200)
                    self.assertFalse(json.loads(body).get("ok"), body[:200])
                    self.assertTrue(any(w in body for w in words), body[:200])

    def test_install_start_accepts_safe_target_with_stubbed_installer(self):
        new_dir = self.root / "fresh-install"
        with mock.patch("core.installer.run_install",
                        return_value={"ok": True, "detail": "stub"}) as fake:
            status, body = self.post("/api/install/lazy", {"target": str(new_dir)})
            data = json.loads(body)
            self.assertEqual(status, 200, body[:200])
            self.assertTrue(data.get("ok"), body[:200])
            jid = data["job"]
            deadline = time.time() + 10
            state = ""
            while time.time() < deadline:
                _, job_body = self.get(self.q("/api/download/job", id=jid))
                state = json.loads(job_body).get("job", {}).get("state")
                if state != "running":
                    break
                time.sleep(0.05)
            self.assertEqual(state, "ok", body[:200])
            self.assertEqual(Path(fake.call_args.args[0]).resolve(), new_dir.resolve())

    def test_http_deep_json_frame_does_not_disconnect(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        deep = (b"[" * 5000) + (b"]" * 5000)
        try:
            conn.request("POST", "/api/config/apply", body=deep,
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            body = resp.read().decode("utf-8", "replace")
            self.assertEqual(resp.status, 200, body[:200])
            # 连接未断，下一条请求仍能正常响应
            conn.request("GET", "/api/status")
            resp2 = conn.getresponse()
            self.assertEqual(resp2.status, 200)
            self.assertIn("version", json.loads(resp2.read().decode("utf-8")))
        finally:
            conn.close()

    def test_stdio_malformed_frames_do_not_kill_process(self):
        payload = "\n".join([
            "[" * 5000 + "]" * 5000,
            json.dumps({"id": 2, "path": "status", "method": 123}),
            json.dumps({"id": 3, "path": "config/apply", "method": "POST", "body": []}),
            json.dumps({"id": 4, "path": "status"}),
        ]) + "\n"
        out, err = io.StringIO(), io.StringIO()
        rc = stdio.serve(stdin=io.StringIO(payload), stdout=out, stderr=err)
        self.assertEqual(rc, 0)
        rows = [json.loads(l) for l in out.getvalue().splitlines() if l.strip()]
        self.assertEqual([r["id"] for r in rows], [None, 2, 3, 4])
        self.assertFalse(rows[0]["ok"])
        self.assertFalse(rows[1]["ok"])
        self.assertIn("method", rows[1]["error"])
        self.assertFalse(rows[2]["ok"])
        self.assertEqual(rows[2]["status"], 400)
        self.assertTrue(rows[3]["ok"])

        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        p = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "webui" / "server.py"), "--stdio"],
            input=payload.encode("utf-8"), capture_output=True, cwd=str(ROOT),
            env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace")[-500:])
        proc_rows = [json.loads(l) for l in
                     p.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
        self.assertEqual([r["id"] for r in proc_rows], [None, 2, 3, 4])
        self.assertTrue(proc_rows[3]["ok"])

    def test_static_path_is_unquoted_and_traversal_blocked(self):
        static_dir = self.root / "static"
        static_dir.mkdir()
        named = static_dir / "中文 空格.txt"
        named.write_text("STATIC_OK", encoding="utf-8")
        secret = self.root / "secret.txt"
        secret.write_text("STATIC_SECRET", encoding="utf-8")
        orig_static = server.STATIC
        server.STATIC = static_dir
        try:
            status, body = self.get("/" + urllib.parse.quote("中文 空格.txt"))
            self.assertEqual(status, 200, body[:200])
            self.assertEqual(body, "STATIC_OK")
            for bad in ("/%2e%2e/secret.txt", "/%2e%2e%2fsecret.txt",
                        "/subdir/%2e%2e/%2e%2e/secret.txt"):
                status, body = self.get(bad)
                self.assertEqual(status, 404, (bad, status, body[:200]))
                self.assertNotIn("STATIC_SECRET", body)
        finally:
            server.STATIC = orig_static

    def test_restore_rejects_dotdot_and_oversized_backup(self):
        parent = self.target.parent
        sentinel = parent / "sentinel.conf"
        sentinel.write_text("KEEP_ME\n", encoding="utf-8")
        for weird in ("...bak-20260913-194801", "..bak-20260913-194801"):
            p = self.target / weird
            p.write_text("EVIL\n", encoding="utf-8")
            status, body = self.post("/api/restore", {"path": str(p)})
            self.assertFalse(json.loads(body).get("ok"), body[:200])
            self.assertNotIn("回滚失败", body, "不应尝试向父目录写入")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP_ME\n")
            self.assertEqual(len(list(parent.glob("*.bak-*"))), 0,
                             "不得在父目录产生回滚备份")

        main = self.target / "mpv.conf"
        main.write_text("ORIGINAL\n", encoding="utf-8")
        big = self.target / "mpv.conf.bak-20260913-194801"
        big.write_text("B" * (3 * 1024 * 1024), encoding="utf-8")
        status, body = self.post("/api/restore", {"path": str(big)})
        self.assertFalse(json.loads(body).get("ok"), body[:200])
        self.assertEqual(main.read_text(encoding="utf-8"), "ORIGINAL\n")


if __name__ == "__main__":
    unittest.main()
