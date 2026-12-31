# -*- coding: utf-8 -*-
"""PR #70 审查后续：路径守卫缺口回归。

覆盖三处：
  1. /api/keys -> load_keymap -> resolve_input_files 的 input-conf 越界读取；
  2. /api/keys/promote -> promote_to_user_file 的 name 越界写入；
  3. /api/search -> global_search.search -> _keybinds / _scripts 的越界读取。

核心层用 roots 约束，HTTP 层走真实 Handler，断言针对外部可观察行为
（响应体、磁盘文件），不依赖内部辅助函数。
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import installer, keys, loader, paths, schema, search   # noqa: E402
from webui import server                                          # noqa: E402

SECRET = "TOP_SECRET_KEYS_GUARD"
ROWS = [{"kind": "bind", "enabled": True, "key": "q", "cmd": "quit",
         "comment": "", "line": 1, "raw": "q quit\n"}]


class ResolveInputFilesRootsTest(unittest.TestCase):
    """resolve_input_files / load_keymap 的 roots 约束（向后兼容 roots=None）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        # base 往里嵌套两层，方便用 `~~/../../` 精确指到 victim
        self.base = root / "target" / "sub"
        self.base.mkdir(parents=True)
        self.victim = root / "victim"
        self.victim.mkdir()
        self.secret = self.victim / "secret.conf"
        self.secret.write_text(f"q quit  #! 播放 > 绝密 {SECRET}\n", encoding="utf-8")
        (self.base / "input.conf").write_text("a frame-step\n", encoding="utf-8")
        (self.base / "input-local.conf").write_text("b frame-back-step\n", encoding="utf-8")
        (self.base / "mpv.conf").write_text("vo=gpu-next\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _set_input_conf(self, value):
        (self.base / "mpv.conf").write_text(
            f"vo=gpu-next\ninput-conf = \"{value}\"\n", encoding="utf-8")

    def test_absolute_input_conf_rejected_by_roots(self):
        abs_value = str(self.secret).replace("\\", "/")
        self._set_input_conf(abs_value)
        info = keys.resolve_input_files(self.base, roots=[self.base])
        self.assertNotIn(self.secret.resolve(), info["active"])
        self.assertNotIn(self.secret.resolve(), info["available"])
        data = keys.load_keymap(self.base, roots=[self.base])
        self.assertNotIn(SECRET, json.dumps(data, ensure_ascii=False))
        # 默认 input.conf 仍在
        self.assertIn((self.base / "input.conf").resolve(), info["active"])

    def test_tilde_tilde_dotdot_escape_rejected_by_roots(self):
        self._set_input_conf("~~/../../victim/secret.conf")
        info = keys.resolve_input_files(self.base, roots=[self.base])
        self.assertNotIn(self.secret.resolve(), info["active"])
        self.assertNotIn(self.secret.resolve(), info["available"])
        data = keys.load_keymap(self.base, roots=[self.base])
        self.assertNotIn(SECRET, json.dumps(data, ensure_ascii=False))

    def test_normal_tilde_tilde_and_relative_paths_still_work(self):
        self._set_input_conf("~~/input-local.conf")
        info = keys.resolve_input_files(self.base, roots=[self.base])
        self.assertIn((self.base / "input-local.conf").resolve(), info["active"])
        data = keys.load_keymap(self.base, roots=[self.base])
        self.assertIn("frame-back-step", json.dumps(data, ensure_ascii=False))

        self._set_input_conf("input-local.conf")
        info = keys.resolve_input_files(self.base, roots=[self.base])
        self.assertIn((self.base / "input-local.conf").resolve(), info["active"])

    def test_roots_none_keeps_legacy_behavior(self):
        """roots=None 时不改变既有调用方行为（绝对路径仍按原样解析）。"""
        abs_value = str(self.secret).replace("\\", "/")
        self._set_input_conf(abs_value)
        info = keys.resolve_input_files(self.base)
        self.assertIn(self.secret.resolve(), info["active"])

    def test_case_and_drive_difference_in_roots(self):
        """roots 大小写 / 盘符与写法不同也能正确判定越界（跨平台语义等价）。"""
        self._set_input_conf("~~/../../victim/secret.conf")
        raw = str(self.base)
        # 1) 同一目录的等价写法（POSIX / Windows 都成立）：末尾多余 `.` 分量
        equivalent = os.path.join(raw, ".")
        self.assertEqual(os.path.normcase(Path(equivalent).resolve()),
                         os.path.normcase(Path(raw).resolve()))
        info = keys.resolve_input_files(self.base, roots=[equivalent])
        self.assertNotIn(self.secret.resolve(), info["active"])
        self.assertIn((self.base / "input.conf").resolve(), info["active"])

        # 2) 大小写/盘符语义按平台区分：Windows 不敏感，POSIX 敏感
        flipped = raw[:1].lower() + raw[1:].upper() if raw[:1].isalpha() else raw.upper()
        info = keys.resolve_input_files(self.base, roots=[flipped])
        self.assertNotIn(self.secret.resolve(), info["active"])
        if os.name == "nt":
            self.assertEqual(os.path.normcase(flipped), os.path.normcase(raw))
            self.assertIn((self.base / "input.conf").resolve(), info["active"])
        else:
            self.assertNotEqual(os.path.normcase(flipped), os.path.normcase(raw))
            self.assertNotIn((self.base / "input.conf").resolve(), info["active"])


class PromoteNameGuardTest(unittest.TestCase):
    """promote_to_user_file 的 name 纯文件名校验。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / "target"
        self.base.mkdir()
        (self.base / "mpv.conf").write_text("vo=gpu-next\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_rejects_parent_traversal(self):
        evil = self.base.parent / "evil.conf"
        r = keys.promote_to_user_file(self.base, ROWS, name="../evil.conf")
        self.assertFalse(r["ok"])
        self.assertTrue(r["detail"])
        self.assertFalse(evil.exists(), "越界文件被写出")

    def test_rejects_windows_absolute_name(self):
        """Windows 盘符绝对路径（POSIX 上为含反斜杠的非法文件名）被拒绝且不落盘。"""
        r = keys.promote_to_user_file(self.base, ROWS, name="C:\\evil.conf")
        self.assertFalse(r["ok"])
        self.assertTrue(r["detail"])
        if os.name == "nt":
            self.assertFalse(Path("C:/evil.conf").exists(), "绝对路径文件被写出")
        else:
            self.assertFalse((self.base / "C:\\evil.conf").exists(), "非法文件名被写出")
        self.assertFalse((self.base.parent / "evil.conf").exists())

    def test_rejects_other_unsafe_names(self):
        for name in ("", ".", "..", "sub/evil.conf", "sub\\evil.conf", 123):
            with self.subTest(name=name):
                r = keys.promote_to_user_file(self.base, ROWS, name=name)
                self.assertFalse(r["ok"])
                self.assertTrue(r["detail"])

    def test_normal_name_still_works(self):
        r = keys.promote_to_user_file(self.base, ROWS, name="input-custom.conf")
        self.assertTrue(r["ok"], r)
        self.assertTrue((self.base / "input-custom.conf").is_file())


class SearchRootsTest(unittest.TestCase):
    """core.search.search 的 roots 约束（键位 + 脚本，兼容 roots=None）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.base = root / "target"
        self.victim = root / "victim"
        (self.base / "scripts").mkdir(parents=True)
        (self.victim / "scripts").mkdir(parents=True)
        (self.base / "scripts" / "normal.lua").write_text("-- normal\n", encoding="utf-8")
        (self.victim / "scripts" / "secret.lua").write_text("-- secret\n", encoding="utf-8")
        self.secret = self.victim / "secret.conf"
        self.secret.write_text(f"q quit  #! 播放 > 绝密 {SECRET}\n", encoding="utf-8")
        (self.base / "input.conf").write_text("a frame-step\n", encoding="utf-8")
        (self.base / "mpv.conf").write_text(
            f'input-conf = "{str(self.secret).replace(chr(92), "/")}"\n',
            encoding="utf-8")
        self.link = None
        try:
            self.link = self.base / "scripts" / "escape.lua"
            self.link.symlink_to(self.victim / "scripts" / "secret.lua")
        except OSError:
            self.link = None

    def tearDown(self):
        self.tmp.cleanup()

    def test_roots_blocks_outside_keys_and_scripts(self):
        r = search.search(self.base, "绝密", roots=[self.base])
        self.assertNotIn(SECRET, json.dumps(r, ensure_ascii=False))
        self.assertNotIn("keys", [g["id"] for g in r["groups"]])
        r = search.search(self.base, "secret.lua", roots=[self.base])
        scripts = next((g for g in r["groups"] if g["id"] == "scripts"), None)
        self.assertIsNone(scripts)
        r = search.search(self.base, "normal.lua", roots=[self.base])
        scripts = next((g for g in r["groups"] if g["id"] == "scripts"), None)
        self.assertIsNotNone(scripts)
        self.assertIn("normal.lua", json.dumps(scripts, ensure_ascii=False))

    def test_roots_blocks_symlink_escape_in_scripts(self):
        if self.link is None:
            self.skipTest("当前平台不允许创建符号链接")
        r = search.search(self.base, "escape.lua", roots=[self.base])
        scripts = next((g for g in r["groups"] if g["id"] == "scripts"), None)
        self.assertIsNone(scripts)

    def test_roots_none_keeps_legacy_behavior(self):
        r = search.search(self.base, "secret.lua")
        self.assertIn("secret.lua", json.dumps(r, ensure_ascii=False))
        # 键位侧 roots=None 的旧行为见 ResolveInputFilesRootsTest；
        # _keybinds 只展示第一个 active 文件，故这里核验脚本侧。


class ApiKeysGuardTest(unittest.TestCase):
    """HTTP 层：/api/keys、/api/search 不泄漏白名单外文件，/api/keys/promote 不越界写。"""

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
        root = Path(self.tmp.name)
        self.target = root / "target"
        self.victim = root / "victim"
        self.target.mkdir()
        self.victim.mkdir()
        server._trust_target(str(self.target))
        (self.target / "input.conf").write_text("a frame-step\n", encoding="utf-8")
        self.secret = self.victim / "secret.conf"
        self.secret.write_text(f"q {SECRET}\n", encoding="utf-8")

    def tearDown(self):
        server._TRUSTED_TARGETS.clear()
        self.tmp.cleanup()

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            headers = {}
            data = None
            if body is not None:
                data = json.dumps(body, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
            conn.request(method, path, body=data, headers=headers)
            resp = conn.getresponse()
            return resp.status, resp.read().decode("utf-8", "replace")
        finally:
            conn.close()

    def get(self, route, **params):
        path = route + ("?" + urllib.parse.urlencode(params) if params else "")
        return self.request("GET", path)

    def post(self, route, body):
        return self.request("POST", route, body)

    def test_api_keys_refuses_absolute_input_conf(self):
        (self.target / "mpv.conf").write_text(
            "input-conf = \"" + str(self.secret).replace("\\", "/") + "\"\n",
            encoding="utf-8")
        status, text = self.get("/api/keys", target=str(self.target))
        self.assertEqual(status, 200, text[:300])
        self.assertTrue(json.loads(text)["ok"])
        self.assertNotIn(SECRET, text)
        self.assertNotIn(str(self.secret), text)

    def test_api_keys_refuses_tilde_tilde_traversal(self):
        (self.target / "mpv.conf").write_text(
            'input-conf = "~~/../victim/secret.conf"\n', encoding="utf-8")
        status, text = self.get("/api/keys", target=str(self.target))
        self.assertEqual(status, 200, text[:300])
        self.assertTrue(json.loads(text)["ok"])
        self.assertNotIn(SECRET, text)
        self.assertNotIn("secret.conf", text)

    def test_api_keys_serves_normal_input_conf(self):
        (self.target / "input-user.conf").write_text(
            "q quit  #! 播放 > 退出\n", encoding="utf-8")
        (self.target / "mpv.conf").write_text(
            'input-conf = "~~/input-user.conf"\n', encoding="utf-8")
        status, text = self.get("/api/keys", target=str(self.target))
        self.assertEqual(status, 200, text[:300])
        data = json.loads(text)
        self.assertTrue(data["ok"])
        self.assertIn("input-user.conf", text)
        self.assertIn("quit", text)

    def test_api_keys_promote_rejects_unsafe_name(self):
        for name in ("../evil.conf", "C:\\evil.conf"):
            with self.subTest(name=name):
                status, text = self.post("/api/keys/promote", {
                    "target": str(self.target), "rows": ROWS, "name": name})
                self.assertEqual(status, 200, text[:300])
                data = json.loads(text)
                self.assertFalse(data["ok"], text[:300])
                self.assertTrue(data.get("detail"))
        self.assertFalse((self.target.parent / "evil.conf").exists())
        if os.name == "nt":
            self.assertFalse(Path("C:/evil.conf").exists())

    def test_api_keys_promote_accepts_normal_name(self):
        status, text = self.post("/api/keys/promote", {
            "target": str(self.target), "rows": ROWS, "name": "input-custom.conf"})
        self.assertEqual(status, 200, text[:300])
        self.assertTrue(json.loads(text)["ok"], text[:300])
        self.assertTrue((self.target / "input-custom.conf").is_file())

    def test_api_search_refuses_absolute_input_conf(self):
        (self.target / "mpv.conf").write_text(
            "input-conf = \"" + str(self.secret).replace("\\", "/") + "\"\n",
            encoding="utf-8")
        status, text = self.get("/api/search", q="绝密", target=str(self.target))
        self.assertEqual(status, 200, text[:300])
        data = json.loads(text)
        self.assertTrue(data["ok"])
        self.assertNotIn(SECRET, text)
        self.assertNotIn(str(self.secret), text)
        self.assertNotIn("keys", [g["id"] for g in data["groups"]])
        # 白名单内默认 input.conf 仍可正常搜到
        status, text = self.get("/api/search", q="frame-step", target=str(self.target))
        self.assertEqual(status, 200, text[:300])
        keys_group = next((g for g in json.loads(text)["groups"]
                           if g["id"] == "keys"), None)
        self.assertIsNotNone(keys_group, text[:300])
        self.assertIn("frame-step", json.dumps(keys_group, ensure_ascii=False))

    def test_api_search_refuses_tilde_tilde_traversal(self):
        (self.target / "mpv.conf").write_text(
            'input-conf = "~~/../victim/secret.conf"\n', encoding="utf-8")
        status, text = self.get("/api/search", q="绝密", target=str(self.target))
        self.assertEqual(status, 200, text[:300])
        data = json.loads(text)
        self.assertTrue(data["ok"])
        self.assertNotIn(SECRET, text)
        self.assertNotIn("secret.conf", text)
        self.assertNotIn("keys", [g["id"] for g in data["groups"]])

    def test_api_search_serves_normal_input_conf(self):
        (self.target / "input-user.conf").write_text(
            "q quit  #! 播放 > 退出 SEARCH_MARKER\n", encoding="utf-8")
        (self.target / "mpv.conf").write_text(
            'input-conf = "~~/input-user.conf"\n', encoding="utf-8")
        status, text = self.get("/api/search", q="SEARCH_MARKER", target=str(self.target))
        self.assertEqual(status, 200, text[:300])
        data = json.loads(text)
        self.assertTrue(data["ok"])
        keys_group = next((g for g in data["groups"] if g["id"] == "keys"), None)
        self.assertIsNotNone(keys_group, text[:300])
        self.assertTrue(any("SEARCH_MARKER" in (it.get("title") or "")
                            for it in keys_group["items"]), text[:300])


@unittest.skipUnless(os.name == "nt", "8.3 短名只在 Windows 上有")
class ShortPathNameTest(unittest.TestCase):
    """Windows 8.3 短名（如 CI runner 的 C:\\Users\\RUNNER~1）下守卫不得误判越界。

    旧实现用 Path.resolve() 比较：尚不存在的子路径保留短名、已存在的根目录
    展开成长名，relative_to 失败 → 合法路径被判越界（PR #70 CI 红灯的根因）。
    """

    def _short_name(self, p):
        """取 p 的 8.3 短名；卷上没生成短名时返回原路径。"""
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, 1024)
        except Exception:
            return str(p)
        return buf.value if n else str(p)

    def test_short_name_child_not_treated_as_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            long_root = root.resolve()
            short_root = Path(self._short_name(root))
            if os.path.normcase(str(short_root)) == os.path.normcase(str(long_root)):
                self.skipTest("当前卷未生成 8.3 短名")
            # 两种写法指向同一目录
            self.assertEqual(paths.path_key(root), paths.path_key(short_root))
            # 还没落盘的新文件：旧实现这里会误判越界
            child_short = short_root / "portable_config" / "scripts" / "new.lua"
            child_long = long_root / "portable_config" / "scripts" / "new.lua"
            self.assertTrue(installer.inside_root(long_root, child_short))
            self.assertTrue(installer.inside_root(short_root, child_long))
            self.assertTrue(loader.inside_roots(child_short, [long_root]))
            self.assertTrue(installer._dirs_have_no_symlink(long_root, child_short))
            # 越界仍然必须被拒
            self.assertFalse(installer.inside_root(long_root, long_root.parent / "other.lua"))
            self.assertFalse(loader.inside_roots(long_root.parent / "other.lua", [long_root]))


if __name__ == "__main__":
    unittest.main()
