# -*- coding: utf-8 -*-
"""修复批次 B2 的回归测试（issues #37 #48 #49 #50 #65 #66）。

所有断言都尽量打**真实行为**而非与被测实现同源的静态字符串：
  · #48 四态 Result / Checker、stderr 诊断、脚本基线 target 跳过；
  · #49 把 TOP_SPY 抽出来在 Node 里对「绑定 / onclick=null」两种 DOM 实跑；
  · #50 用假 mpv 调用 build.py keybindings，断言退出非零且真实数据库零改动；
  · #65 docs 以实测测试数为基准、未知参数拒绝、SKIP_DIRS；
  · #66 总门禁接线、ui 自起后端、多线程并发写同一 mpv.conf。
"""
import ast
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import uidriver  # noqa: E402
import verify  # noqa: E402


class Issue48GateStatusTest(unittest.TestCase):
    """#48：跳过 / 警告不得显示为 ✅，且不计入 passed。"""

    def test_checker_four_states(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            c = uidriver.Checker()
            c("真实通过", True)
            c.skip("缺件跳过", "没有浏览器")
            c.warn("网络不可判断", "连不上网")
            rc = c.done()
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertEqual(c.passed, ["真实通过"])
        self.assertEqual(c.skipped, ["缺件跳过"])
        self.assertEqual(c.warned, ["网络不可判断"])
        self.assertEqual(c.fails, [])
        self.assertIn("⏭", out)
        self.assertIn("⚠", out)
        self.assertIn("通过 1 · 跳过 1 · 警告 1 · 失败 0", out)
        self.assertNotIn("✅ 全部通过", out)

    def test_checker_failure_still_blocks(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            c = uidriver.Checker()
            c("真实失败", False)
            c.skip("跳过项", "")
            rc = c.done()
        self.assertEqual(rc, 1)
        self.assertIn("❌", buf.getvalue())

    def test_all_result_four_states(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            r = verify.AllResult()
            r.add("ok", True)
            r.skip("skipped", "离线")
            r.warn("warned", "连不上网")
            self.assertEqual([x[0] for x in r.passed], ["ok"])
            self.assertEqual([x[0] for x in r.skipped], ["skipped"])
            self.assertEqual([x[0] for x in r.warned], ["warned"])
            self.assertEqual(r.failed, [])
        out = buf.getvalue()
        self.assertIn("⏭  skipped", out)
        self.assertIn("⚠  warned", out)
        self.assertNotIn("✅ skipped", out)

    def test_find_browser_returns_none_instead_of_exiting(self):
        old = uidriver.BROWSER_CANDIDATES
        try:
            uidriver.BROWSER_CANDIDATES = ("C:/definitely/not/a/browser.exe",)
            self.assertIsNone(uidriver.find_browser())
            with self.assertRaises(RuntimeError):
                uidriver.launch(9222)
        finally:
            uidriver.BROWSER_CANDIDATES = old

    def test_subproc_detail_keeps_stderr(self):
        class P:
            stdout = b"\xe6\x9c\x80\xe5\x90\x8e\xe4\xb8\x80\xe8\xa1\x8c"
            stderr = b"RuntimeError: boom\nTraceback (most recent call last):"

        detail = verify.subproc_detail(P())
        self.assertIn("stderr", detail)
        self.assertIn("RuntimeError: boom", detail)


class Issue49ApplyTopTest(unittest.TestCase):
    """#49：applyTop 断言必须 detecting `applyConfig` 是否真的被绑定。"""

    @staticmethod
    def _top_spy():
        src = (ROOT / "tools" / "verify.py").read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "TOP_SPY" for t in node.targets):
                return ast.literal_eval(node.value)
        raise AssertionError("没找到 TOP_SPY")

    def test_spy_detects_unbinding_regression(self):
        if not shutil.which("node"):
            self.skipTest("本机没有 Node.js，跳过 TOP_SPY 行为验证")
        spy = self._top_spy()
        self.assertNotIn("addEventListener('click'", spy,
                         "不能自己挂 click 监听再自己派发点击（同源假通过）")
        self.assertIn("/api/config/apply", spy, "必须探真实生产提交路径")

        harness = r"""
const TOP_SPY = %s;
function run(bound) {
  const at = { click(){ if (typeof this.onclick === 'function') this.onclick(); } };
  global.window = {};
  global.document = { getElementById(id){ return id === 'applyTop' ? at : null; } };
  global.APP = { target: '', loaded: false };
  global.API = { post(p){ return Promise.resolve({ok:true, detail:'stub'}); } };
  global.applyConfig = (btn) => API.post('/api/config/apply', {});
  at.onclick = bound ? () => applyConfig(at) : null;
  return eval(TOP_SPY);
}
console.log(JSON.stringify({bound: run(true), unbound: run(false)}));
""" % json.dumps(spy, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "top_spy.js"
            p.write_text(harness, encoding="utf-8", newline="\n")
            res = subprocess.run([shutil.which("node"), str(p)],
                                 capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertEqual(got["bound"], 1, "正常绑定时 applyConfig 应触发一次 /api/config/apply")
        self.assertEqual(got["unbound"], 0,
                         "把 at.onclick 改成 null（#49 的原始回归）必须被判失败")


class Issue50KeybindingsTest(unittest.TestCase):
    """#50：探测失败退出非零，且绝不覆盖真实数据库、不写 CRLF。"""

    def test_fake_mpv_does_not_clobber_existing_database(self):
        import build

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            data = base / "data"
            data.mkdir()
            # 与 issue #50 一致：无效 Win32 程序
            fake = base / "fake_mpv.com"
            fake.write_bytes(b"this is not a valid Win32 executable")
            kb = data / "mpv_keybindings.json"
            cm = data / "mpv_commands.json"
            sentinel_kb = '{\n  "bindings": [{"key": "SPACE"}]\n}\n'
            sentinel_cm = '{\n  "commands": [{"name": "seek"}]\n}\n'
            kb.write_text(sentinel_kb, encoding="utf-8", newline="\n")
            cm.write_text(sentinel_cm, encoding="utf-8", newline="\n")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = build.cmd_keybindings(argv=[str(fake)], data_dir=str(data))
            self.assertEqual(rc, 1, buf.getvalue())
            self.assertEqual(kb.read_text(encoding="utf-8"), sentinel_kb)
            self.assertEqual(cm.read_text(encoding="utf-8"), sentinel_cm)
            self.assertEqual(list(data.glob("*.tmp")), [], "不该留下 .tmp")

    def test_lua_refuses_to_write_empty_json(self):
        lua = (ROOT / "tools" / "_dump_bindings.lua").read_text(encoding="utf-8")
        self.assertIn("not ok or not ok2", lua)
        self.assertIn("#bindings == 0", lua)
        self.assertNotIn("ok and bindings or {}", lua)


class Issue65WiringTest(unittest.TestCase):
    """#65：docs 测试数派生、未知参数拒绝、SKIP_DIRS 含 target。"""

    def test_docs_test_number_derived_from_actual_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "docs" / "user" / "zh-CN" / "README.md"
            doc.parent.mkdir(parents=True)
            doc.write_text("本仓库有 1007 项通过；测试已覆盖。\n",
                           encoding="utf-8", newline="\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit) as e:
                    verify.cmd_docs(root=tmp, tests_override=1007)
            self.assertEqual(e.exception.code, 0, buf.getvalue())
            self.assertIn("一致 ✓", buf.getvalue())

            # 错误数字与旧数字都要拦住（issue #65 复现）
            doc.write_text("871 项通过；错误数字：999 项通过\n",
                           encoding="utf-8", newline="\n")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit) as e:
                    verify.cmd_docs(root=tmp, tests_override=1007)
            self.assertEqual(e.exception.code, 1, "错值未被 docs 门禁拦住")
            self.assertIn("不一致处: 2", buf.getvalue())

    def test_unknown_flag_is_rejected(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = verify.main(["verify.py", "--unknown-flag"])
        self.assertEqual(rc, 2)
        self.assertNotIn("发布前自检", buf.getvalue(), "未知参数不该跑全量门禁")

    def test_target_build_dir_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dummy = base / "tauri" / "src-tauri" / "target" / "debug" / "dummy.bat"
            dummy.parent.mkdir(parents=True)
            dummy.write_bytes(b"@echo off\r\n")
            old = verify.ROOT
            try:
                verify.ROOT = base
                bad, _st = verify.script_baseline_problems()
            finally:
                verify.ROOT = old
        self.assertEqual(bad, [], f"cargo 产物触发门禁误报：{bad}")


class Issue66GatingTest(unittest.TestCase):
    """#66：总门禁接线 + 并发原子写。"""

    def test_all_wires_stdio_and_conflicts(self):
        src = (ROOT / "tools" / "verify.py").read_text(encoding="utf-8")
        body = src[src.index("def cmd_all():"):src.index("def cmd_docs(")]
        self.assertIn("check_stdio(r)", body)
        self.assertIn("check_conflicts(r)", body)
        ui = src[src.index("def cmd_ui():"):src.index("def cmd_tauri():")]
        self.assertNotIn("127.0.0.1:8765", ui, "cmd_ui 不该硬编码 8765")
        self.assertIn("start_server(WEB_PORT)", ui)

    def test_concurrent_write_same_mpv_conf_leaves_no_temporary_or_corrupt_backup(self):
        """#66：6 线程并发写同一 mpv.conf —— 无 .tmp 残留、无撕裂、备份可用。"""
        from core import textio

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "mpv.conf"
            target.write_text("# init\n", encoding="utf-8", newline="\n")
            payloads = [f"# writer-{i:02d} " + ("x" * 120) + "\n" for i in range(6)]
            errors = []

            def worker(tid):
                for n in range(12):
                    try:
                        textio.write_atomic(target, payloads[(tid + n) % len(payloads)])
                    except OSError as e:
                        errors.append((tid, n, type(e).__name__, str(e)))

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=60)
                self.assertFalse(t.is_alive(), "并发写线程超时")

            self.assertEqual(errors, [], f"并发写报错：{errors[:3]}")
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [], "有 .tmp 残留")
            before_backup = target.read_text(encoding="utf-8")
            self.assertIn(before_backup, payloads, f"最终文件撕裂：{before_backup[:60]!r}")
            # 备份链：并发写完成后再做带备份的写入，备份必须完整可读
            bak = textio.write(target, payloads[0], do_backup=True)
            self.assertIsNotNone(bak)
            self.assertEqual(bak.read_text(encoding="utf-8"), before_backup,
                             "备份内容不完整/与写前内容不一致")
            self.assertEqual(textio.backup(target).read_text(encoding="utf-8"), payloads[0])
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [], "带备份写后仍有 .tmp 残留")


if __name__ == "__main__":
    unittest.main(verbosity=2)
