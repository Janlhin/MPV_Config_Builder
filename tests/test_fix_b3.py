# -*- coding: utf-8 -*-
"""B3 静态守护：#47 启动.ps1 参数集 / #64 Rust 后端桥与 CLI 版本对齐。

Rust 侧无法在本机编译（无 cargo/rustc），这里只做控制流关键不变量与字节级
格式检查；真正的编译与实机窗口行为仍属未验证项。
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "scripts" / "启动.ps1"
MAIN_RS = ROOT / "tauri" / "src-tauri" / "src" / "main.rs"
CARGO_TOML = ROOT / "tauri" / "src-tauri" / "Cargo.toml"
PACKAGE_JSON = ROOT / "tauri" / "package.json"
DEPENDABOT = ROOT / ".github" / "dependabot.yml"


class Issue47LauncherTest(unittest.TestCase):
    def test_bom_and_crlf(self):
        raw = LAUNCHER.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "启动.ps1 缺 UTF-8 BOM")
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), "启动.ps1 存在裸 LF")

    def test_no_illegal_split_path_literal_parent(self):
        text = LAUNCHER.read_text(encoding="utf-8-sig")
        self.assertNotIn("Split-Path -LiteralPath", text)
        self.assertIn("Join-Path -Path $PSScriptRoot -ChildPath '..'", text)


class Issue64RustBridgeTest(unittest.TestCase):
    def setUp(self):
        self.src = MAIN_RS.read_text(encoding="utf-8")

    def test_spawn_failure_marks_dead(self):
        self.assertIn("mark_backend_dead(err);", self.src)
        spawn = self.src.split("fn spawn_backend", 1)[1].split("\nfn ", 1)[0]
        self.assertIn("mark_backend_dead(msg.clone());", spawn)

    def test_eof_wakes_pending(self):
        self.assertIn("pending.drain()", self.src)
        self.assertIn('mark_backend_dead("后端已退出".to_string())', self.src)
        call = self.src.split("fn call_backend", 1)[1].split("\nfn ", 1)[0]
        idx_dead = call.find("let dead = be.dead.lock().unwrap();")
        idx_insert = call.find("be.pending.lock().unwrap().insert(id, tx)")
        self.assertGreater(idx_insert, 0)
        self.assertGreater(idx_dead, 0)
        self.assertGreater(idx_insert, idx_dead)   # 在 dead 锁内登记 pending，避免退出竞态

    def test_non_utf8_does_not_disconnect(self):
        self.assertIn("for_each_lossy_line", self.src)
        self.assertIn(r"read_until(b'\n'", self.src)
        self.assertIn("String::from_utf8_lossy", self.src)
        self.assertNotIn("reader.lines()", self.src)

    def test_shutdown_grace_and_reap(self):
        m = re.search(r"SHUTDOWN_GRACE: Duration = Duration::from_millis\((\d+)\)", self.src)
        self.assertIsNotNone(m)
        # 宽限要够在途写操作收尾（300ms 会打断备份/原子替换 mpv.conf），但必须有上限
        self.assertGreaterEqual(int(m.group(1)), 1500)
        self.assertLessEqual(int(m.group(1)), 2000)
        shutdown = self.src.split("fn shutdown_backend", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("pending", shutdown)
        self.assertIn("SHUTDOWN_POLL", shutdown)
        kill_wait = self.src.split("fn kill_and_wait", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("child.kill()", kill_wait)
        self.assertIn("child.wait()", kill_wait)
        self.assertIn("kill_and_wait(child)", self.src)


class Issue64CliVersionTest(unittest.TestCase):
    def test_cli_matches_pinned_tauri(self):
        cargo = CARGO_TOML.read_text(encoding="utf-8")
        m = re.search(r'^tauri = \{ version = "([^"]+)"', cargo, re.M)
        self.assertIsNotNone(m)
        pkg = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
        self.assertEqual(pkg["devDependencies"]["@tauri-apps/cli"], m.group(1))

    def test_dependabot_covers_npm(self):
        text = DEPENDABOT.read_text(encoding="utf-8")
        self.assertIn('package-ecosystem: "npm"', text)
        self.assertIn('directory: "/tauri"', text)


if __name__ == "__main__":
    unittest.main()
