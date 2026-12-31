# -*- coding: utf-8 -*-
"""Issue #33 / #34 回归：Web API 同源校验与路径白名单。

用真实 HTTP 服务（进程内 ThreadingHTTPServer + server.Handler）复现：
  #33  GET /api/* 跨源无防线、Host 被忽略、GET 借 _trust_target 污染白名单并写 settings.json；
  #34  多个读写端点未做 _inside(_allowed_write_roots()) 校验，include 链与 fuse 脚本越界。

所有断言都针对**可观察的外部行为**（HTTP 状态、响应体、磁盘文件正文、settings.json、
白名单集合），不依赖被测实现内部的辅助函数。
"""
import http.client
import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import schema                                     # noqa: E402
from core.loader import load_config_file                     # noqa: E402
from webui import server                                     # noqa: E402

SECRET = "TOP_SECRET_CONTENT"
VICTIM_ONLY = "VICTIM_ONLY_DO_NOT_LEAK"
VICTIM_MARKER = "VICTIM_SCRIPT_MARKER"


class ApiOriginPathGuardTest(unittest.TestCase):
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
        self.target = Path(self.tmp.name) / "target"
        self.victim = Path(self.tmp.name) / "victim"
        self.target.mkdir()
        self.victim.mkdir()
        # 只登记合法目标；victim 绝不能靠请求参数进入白名单
        server._trust_target(str(self.target))
        (self.target / "mpv.conf").write_text("vo=gpu-next\n", encoding="utf-8")
        (self.target / "input.conf").write_text("# target keys\n", encoding="utf-8")
        (self.target / "vs").mkdir()
        (self.target / "vs" / "MEMC_MVT_LQ.vpy").write_text(
            "# target script\nimport vapoursynth as vs\nclip = video_in\nclip.set_output()\n",
            encoding="utf-8")
        self.victim_conf = self.victim / "victim.conf"
        self.victim_conf.write_text(f"{VICTIM_ONLY}=1\n", encoding="utf-8")
        self.victim_keys = self.victim / "input.conf"
        self.victim_keys.write_text("# victim keys\n", encoding="utf-8")
        self.victim_secret = self.victim / "secret.conf"
        self.victim_secret.write_text(f"secret={SECRET}\n", encoding="utf-8")
        self.victim_vpy = self.victim / "victim.vpy"
        self.victim_vpy.write_text(
            f"# {VICTIM_MARKER}\nimport vapoursynth as vs\nclip = video_in\n"
            "clip.set_output()\n", encoding="utf-8")

    def tearDown(self):
        server._TRUSTED_TARGETS.clear()
        self.tmp.cleanup()

    # ---------- HTTP 工具 ----------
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

    # ---------- #33：同源 / Host / GET 只读 ----------

    def test_get_foreign_origin_is_rejected(self):
        """GET /api/* 必须拒绝外部 Origin，且不能污染白名单 / settings.json。"""
        before = self.saved_target()
        url = self.q("/api/catalog", target=str(self.victim))
        status, body = self.get(url, {"Origin": "http://evil.example",
                                      "Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(status, 403, body[:300])
        self.assertNotIn(str(self.victim.resolve()), server._TRUSTED_TARGETS)
        self.assertEqual(self.saved_target(), before)

        status, body = self.get(
            self.q("/api/raw", path=str(self.victim_secret)),
            {"Origin": "http://evil.example", "Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(status, 403, body[:300])
        self.assertNotIn(SECRET, body)

    def test_get_without_origin_cannot_pollute_allowlist_or_read_secret(self):
        """<img src> 简单 GET 不带 Origin：get 路由本身不得登记目标或写 settings。"""
        before = self.saved_target()
        status, body = self.get(self.q("/api/catalog", target=str(self.victim)))
        self.assertEqual(status, 200, body[:300])
        self.assertNotIn(str(self.victim.resolve()), server._TRUSTED_TARGETS,
                         "GET /api/catalog 把外部目录加进了白名单")
        self.assertEqual(self.saved_target(), before, "GET 改写了 settings.json")

        status, body = self.get(self.q("/api/raw", path=str(self.victim_secret)))
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertFalse(data.get("ok"), "跨站污染白名单后读到了目标目录外文件")
        self.assertNotIn(SECRET, body)

    def test_host_must_match_loopback_listening_port(self):
        """Host 必须是 127.0.0.1:<实际端口> 或 localhost:<实际端口>。"""
        status, body = self.get("/api/status", {"Host": f"evil.example:{self.port}"})
        self.assertEqual(status, 403, body[:300])
        status, body = self.get("/api/status", {"Host": f"127.0.0.1:{self.port + 1}"})
        self.assertEqual(status, 403, body[:300])
        status, body = self.post(
            "/api/scan", {"dir": str(self.target)},
            {"Origin": f"http://127.0.0.1:{self.port}",
             "Host": f"evil.example:{self.port}"})
        self.assertEqual(status, 403, body[:300])

    def test_portless_origin_is_rejected(self):
        """不带端口的 Origin 不再放行（DNS rebinding 防线）。"""
        status, body = self.get("/api/status", {"Origin": "https://127.0.0.1"})
        self.assertEqual(status, 403, body[:300])
        status, body = self.post(
            "/api/scan", {"dir": str(self.target)},
            {"Origin": "https://127.0.0.1", "Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(status, 403, body[:300])

    def test_same_origin_get_and_post_allowed(self):
        status, body = self.get("/api/status", {
            "Origin": f"http://127.0.0.1:{self.port}",
            "Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(status, 200, body[:300])
        status, body = self.get("/api/status", {
            "Origin": f"http://localhost:{self.port}",
            "Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200, body[:300])
        status, body = self.post(
            "/api/scan", {"dir": str(self.target)},
            {"Origin": f"http://localhost:{self.port}", "Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200, body[:300])
        self.assertTrue(json.loads(body)["ok"])

    # ---------- #34：逐端点路径白名单 ----------

    def test_keys_save_refuses_outside_path(self):
        status, body = self.post("/api/keys/save", {
            "path": str(self.victim_keys), "rows": []})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertEqual(self.victim_keys.read_text(encoding="utf-8"), "# victim keys\n")
        new_file = self.victim / "created_by_api.conf"
        status, body = self.post("/api/keys/save", {"path": str(new_file), "rows": []})
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertFalse(new_file.exists(), "凭空在目标目录外新建了文件")

    def test_config_apply_merge_refuses_outside_source(self):
        status, body = self.post("/api/config/apply", {
            "target": str(self.target), "write_mode": "merge",
            "source": str(self.victim_conf),
            "state": {"values": {"vo": "gpu"}, "disable": []}})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertEqual(self.victim_conf.read_text(encoding="utf-8"), f"{VICTIM_ONLY}=1\n")
        self.assertFalse(list(self.victim.glob("*.bak-*")))

    def test_config_preview_merge_refuses_outside_source(self):
        status, body = self.post("/api/config/preview", {
            "target": str(self.target), "write_mode": "merge",
            "source": str(self.victim_conf),
            "state": {"values": {"vo": "gpu"}, "disable": []}})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertNotIn(VICTIM_ONLY, body)

    def test_config_tidy_refuses_outside_path(self):
        from core.writer import MERGE_MARKER
        blk = ["", "####################", f"# {MERGE_MARKER} #",
               "####################", "", " a = 1", ""]
        self.victim_conf.write_text("\n".join(["vo = gpu"] + blk + blk) + "\n",
                                    encoding="utf-8")
        before = self.victim_conf.read_text(encoding="utf-8")
        status, body = self.post("/api/config/tidy", {"path": str(self.victim_conf),
                                                      "write": True})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertEqual(self.victim_conf.read_text(encoding="utf-8"), before)

    def test_annotate_refuses_outside_path_and_derived_output(self):
        before = self.victim_conf.read_text(encoding="utf-8")
        status, body = self.post("/api/annotate", {"path": str(self.victim_conf),
                                                   "write": True})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertEqual(self.victim_conf.read_text(encoding="utf-8"), before)
        self.assertFalse(list(self.victim.glob("*说明版*")), "在目标目录外生成了派生文件")

    def test_config_load_refuses_outside_path(self):
        status, body = self.post("/api/config/load", {
            "path": str(self.victim_conf), "deep": True})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertNotIn(VICTIM_ONLY, body)

    def test_config_load_deep_include_cannot_escape_root(self):
        """deep=True 的 include 链每一跳都必须落在已登记根集合内。"""
        (self.target / "mpv.conf").write_text(
            f"vo=gpu-next\ninclude={self.victim_secret}\n", encoding="utf-8")
        status, body = self.post("/api/config/load", {
            "path": str(self.target / "mpv.conf"), "deep": True})
        self.assertEqual(status, 200, body[:300])
        self.assertTrue(json.loads(body).get("ok"), body[:300])
        self.assertNotIn(SECRET, body, "include 链越界读到了外部文件内容")
        self.assertNotIn(str(self.victim), body)

        # core 层直接约束：根集合之外的 include 不得进入 chain
        data = load_config_file(self.target / "mpv.conf", deep=True,
                                roots=[self.target])
        self.assertTrue(data["ok"])
        self.assertEqual([f["path"] for f in data["chain"]["files"]],
                         [str((self.target / "mpv.conf").resolve())])

    def test_report_refuses_outside_path(self):
        status, body = self.post("/api/report", {"path": str(self.victim_conf)})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertNotIn(VICTIM_ONLY, body)

    def test_report_deep_include_cannot_escape_root(self):
        (self.target / "mpv.conf").write_text(
            f"vo=gpu-next\ninclude={self.victim_secret}\n", encoding="utf-8")
        status, body = self.post("/api/report", {"path": str(self.target / "mpv.conf")})
        self.assertEqual(status, 200, body[:300])
        self.assertNotIn(SECRET, body, "体检报告的 include 链越界读到了外部文件")

    def test_vpy_fuse_refuses_outside_scripts(self):
        status, body = self.post("/api/vpy/fuse", {
            "target": str(self.target), "scripts": [str(self.victim_vpy)]})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        self.assertNotIn(VICTIM_MARKER, body)

    def test_vpy_fuse_rejects_oversized_script(self):
        big = self.target / "vs" / "MEMC_BIG.vpy"
        big.write_text("# " + "x" * (3 * 1024 * 1024) + "\n", encoding="utf-8")
        status, body = self.post("/api/vpy/fuse", {
            "target": str(self.target), "scripts": [str(big)]})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])

    def test_presets_load_refuses_outside_path(self):
        from core.presetfile import build_preset
        raw = json.dumps(build_preset({"values": {"vo": "gpu"},
                                       "shaders": [], "memc": ""}, name="x"),
                         ensure_ascii=False)
        p = self.victim / "preset.json"
        p.write_text(raw, encoding="utf-8")
        status, body = self.post("/api/presets/load", {"path": str(p)})
        self.assertEqual(status, 200, body[:300])
        self.assertFalse(json.loads(body).get("ok"), body[:300])
        # 合法目标内的同一份预设仍应可读（证明拦的是越界，不是内容）
        good = self.target / "preset.json"
        good.write_text(raw, encoding="utf-8")
        status, body = self.post("/api/presets/load", {"path": str(good)})
        self.assertTrue(json.loads(body).get("ok"), body[:300])


if __name__ == "__main__":
    unittest.main()
