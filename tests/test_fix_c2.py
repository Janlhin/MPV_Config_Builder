# -*- coding: utf-8 -*-
"""收口 C2：跨文件残余修复的可观察行为回归（#56 / #58 / #67 / #68）。

只做定向断言，不访问外网，不跑全量 verify.py --offline。
"""
import io
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import dlcenter, presets, search                    # noqa: E402
from core.i18n import set_lang                                # noqa: E402
from core.report import build_report                          # noqa: E402
from tools import gen_compliance, translate_docs              # noqa: E402
from webui import api, server, stdio                          # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")


class Issue56ResidualTest(unittest.TestCase):
    def setUp(self):
        set_lang(None)

    def tearDown(self):
        set_lang(None)

    def test_analyze_matches_report_with_disabled_values(self):
        base = "vo=gpu-next\nscale=ewa_lanczossharp\nvideo-sync=display-resample\n"
        disabled = base + "interpolation=no\ndeband=no\n"
        rep = build_report(text=disabled, name="x.conf")
        panel = server.api_analyze({"text": disabled})
        self.assertTrue(rep["ok"] and panel["ok"])
        self.assertEqual(rep["scores"], panel["scores"])
        self.assertEqual(rep["overall"], panel["overall"])
        # 显式关掉的值不该按启用计分
        base_panel = server.api_analyze({"text": base})
        self.assertEqual(base_panel["scores"], panel["scores"])
        self.assertEqual(base_panel["overall"], panel["overall"])

    def test_analyze_matches_report_with_append_shaders(self):
        text = ('vo=gpu-next\n'
                'glsl-shader="~~/shaders/FSRCNNX_x2_16.glsl"\n'
                'glsl-shader="~~/shaders/RAVU_r4.glsl"\n')
        rep = build_report(text=text, name="x.conf")
        panel = server.api_analyze({"text": text})
        self.assertEqual(rep["scores"], panel["scores"])
        self.assertEqual(rep["overall"], panel["overall"])


class Issue58ResidualTest(unittest.TestCase):
    def setUp(self):
        set_lang(None)

    def tearDown(self):
        set_lang(None)

    def _assert_no_cjk(self, text):
        self.assertNotRegex(str(text), CJK, str(text))

    def test_search_options_group_and_labels_trilingual(self):
        for lang in ("en", "de"):
            with self.subTest(lang=lang):
                set_lang(lang)
                r = search.search(None, "deband")
                self.assertTrue(r["ok"])
                g = r["groups"][0]
                self._assert_no_cjk(g["name"])
                for item in g["items"]:
                    self._assert_no_cjk(item["title"])
                    self._assert_no_cjk(item["detail"])
                    self._assert_no_cjk(item["page_label"])
                # 英文说明检索（_match_rank 的 en_desc 命中）
                en_hits = search.search(None, "banding")
                self.assertGreater(en_hits["total"], 0)
                self._assert_no_cjk(search.search(None, "")["detail"])

    def test_search_uosc_and_scripts_trilingual(self):
        set_lang("en")
        r = search.search(None, "timeline_style")
        self.assertIn("uosc", [g["id"] for g in r["groups"]])
        uosc_item = [g for g in r["groups"] if g["id"] == "uosc"][0]["items"][0]
        self._assert_no_cjk(uosc_item["title"])
        self._assert_no_cjk(uosc_item["detail"])
        self._assert_no_cjk(uosc_item["page_label"])
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "scripts").mkdir()
            (Path(d) / "scripts" / "uosc.lua").write_text("-- x\n", encoding="utf-8")
            r2 = search.search(d, "uosc")
            sc = [g for g in r2["groups"] if g["id"] == "scripts"][0]
            self._assert_no_cjk(sc["name"])
            self._assert_no_cjk(sc["items"][0]["title"])
            self._assert_no_cjk(sc["items"][0]["page_label"])

    def test_report_source_name_and_read_error_trilingual(self):
        for lang in ("en", "de"):
            with self.subTest(lang=lang):
                set_lang(lang)
                r = build_report(text="vo=gpu-next\n")
                self._assert_no_cjk(r["source"]["name"])
                bad = build_report(path=ROOT / "no-such-file.conf")
                self.assertFalse(bad["ok"])
                self._assert_no_cjk(bad["detail"])

    def test_presets_de_falls_back_to_en_and_separator(self):
        set_lang("en")
        self._assert_no_cjk(presets.get_basic_preset("真人影视", "均衡")["note"])
        self.assertEqual(presets.resolve_shader_slots([["A", "B"]], [])[1], ["A or B"])
        set_lang("de")
        self._assert_no_cjk(presets.get_basic_preset("真人影视", "均衡")["note"])
        self.assertEqual(presets.resolve_shader_slots([["A", "B"]], [])[1], ["A oder B"])
        set_lang("zh")
        self.assertEqual(presets.resolve_shader_slots([["A", "B"]], [])[1], ["A、B"])


class Issue67ResidualTest(unittest.TestCase):
    def test_license_points_to_compliance_notice(self):
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("docs/compliance/NOTICE.txt", text)
        self.assertNotIn("docs/NOTICE.txt", text)
        self.assertTrue((ROOT / "docs" / "compliance" / "NOTICE.txt").is_file())


class Issue68StdioLimitTest(unittest.TestCase):
    def test_handle_line_rejects_oversized_line(self):
        huge = '{"id":1,"path":"status","body":"' + ("x" * (stdio.MAX_LINE_BYTES + 1)) + '"}'
        out = stdio.handle_line(huge)
        self.assertEqual(out["ok"], False)
        self.assertEqual(out["status"], 413)
        self.assertIn("4 MB", out["error"])

    def test_serve_stays_jsonl_on_oversized_line(self):
        big = "x" * (stdio.MAX_LINE_BYTES + 1)
        stdin, stdout = io.StringIO(big + '\n{"id":2,"path":"status"}\n'), io.StringIO()
        rc = stdio.serve(stdin=stdin, stdout=stdout, stderr=io.StringIO())
        self.assertEqual(rc, 0)
        lines = [json.loads(x) for x in stdout.getvalue().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["status"], 413)
        self.assertTrue(lines[1]["ok"])


class Issue68DownloadCheckTest(unittest.TestCase):
    def test_budget_bounds_per_link_timeout(self):
        items = [{"id": f"i{n}", "name": f"n{n}", "url": f"https://example.invalid/{n}"}
                 for n in range(9)]
        seen = []

        class FakeResp:
            status = 200
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_http_open(url, method="HEAD", timeout=25, headers=None):
            seen.append(timeout)
            return FakeResp()

        with mock.patch.object(dlcenter, "catalog_for", return_value=items), \
                mock.patch.object(dlcenter, "http_open", fake_http_open):
            r = server.api_download_check({})
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["results"]), 9)
        self.assertEqual(len(seen), 9)
        self.assertTrue(all(0 < t <= 15 for t in seen), seen)
        self.assertLessEqual(sum(seen), server.CHECK_BUDGET_SECONDS + 0.1)
        self.assertLess(sum(seen), 120)

    def test_exhausted_budget_stops_network(self):
        items = [{"id": f"i{n}", "name": f"n{n}", "url": f"https://example.invalid/{n}"}
                 for n in range(4)]
        clock = [0.0]
        calls = []

        def fake_monotonic():
            return clock[0]

        def fake_http_open(url, method="HEAD", timeout=25, headers=None):
            calls.append(timeout)
            clock[0] += 50          # 第一次耗光预算
            raise OSError("timeout")

        with mock.patch.object(dlcenter, "catalog_for", return_value=items), \
                mock.patch.object(dlcenter.time, "monotonic", fake_monotonic), \
                mock.patch.object(dlcenter, "http_open", fake_http_open):
            r = server.api_download_check({"budget": "10"})
        self.assertEqual(len(calls), 1)
        self.assertEqual(r["results"][1]["detail"], "check budget exhausted")
        self.assertFalse(r["results"][3]["ok"])


class Issue68PickdirRaceTest(unittest.TestCase):
    def tearDown(self):
        with server._PICK_LOCK:
            server._PICK.update(thread=None, path=None, error=None, token=0, done=None)
        server._PICK_DONE.clear()

    def test_stale_dialog_result_does_not_leak_to_new_round(self):
        first_gate, second_gate = threading.Event(), threading.Event()
        calls = []

        def fake_ask(initial, title):
            calls.append(title)
            if len(calls) == 1:
                first_gate.wait(3)
                return "C:/stale_first"
            second_gate.wait(3)
            return "C:/fresh_second"

        with mock.patch.object(server, "_ask_directory", fake_ask):
            first = server.api_pickdir({"start": True})
            self.assertEqual(first["done"], False)
            # 模拟旧对话框线程被判死/超时后由新一轮 start 替换
            with server._PICK_LOCK:
                server._PICK["thread"] = None
            second = server.api_pickdir({"start": True})
            self.assertEqual(second["done"], False)
            first_gate.set()             # 旧对话框迟到，结果必须被 token 丢弃
            time.sleep(0.05)
            second_gate.set()
            deadline = time.monotonic() + 3
            got = None
            while time.monotonic() < deadline:
                got = server.api_pickdir({})
                if got.get("done"):
                    break
                time.sleep(0.05)
        self.assertTrue(got and got["done"], got)
        self.assertTrue(got["path"].endswith("fresh_second"), got)
        self.assertNotIn("stale", got["path"])


class Issue68ApiDispatchTest(unittest.TestCase):
    def setUp(self):
        self.saved = {k: dict(v) for k, v in
                      (("G", api.ROUTES_GET), ("Q", api.ROUTES_QUERY),
                       ("P", api.ROUTES_POST))}
        self.added = []

    def tearDown(self):
        set_lang(None)
        api.ROUTES_GET.clear(); api.ROUTES_GET.update(self.saved["G"])
        api.ROUTES_QUERY.clear(); api.ROUTES_QUERY.update(self.saved["Q"])
        api.ROUTES_POST.clear(); api.ROUTES_POST.update(self.saved["P"])
        for name in self.added:
            if hasattr(server, name):
                delattr(server, name)

    def fake(self, name, fn):
        setattr(server, name, fn)
        self.added.append(name)
        return name

    def test_error_scrubs_windows_and_posix_paths(self):
        def boom():
            raise OSError("cannot open 'C:\\Users\\secret\\mpv.conf' "
                          "or /home/secret/a.conf\nsecond line")
        name = self.fake("_c2_boom", boom)
        api.ROUTES_GET["/api/_c2_boom"] = name
        r = api.dispatch(api.Request(path="/api/_c2_boom", method="GET"))
        self.assertEqual(r.status, 500)
        detail = r.payload["detail"]
        self.assertIn("<path>", detail)
        self.assertNotIn("secret", detail)
        self.assertNotIn("\n", detail)
        self.assertTrue(detail.startswith("OSError: "))

    def test_translate_does_not_rewrite_business_payload(self):
        biz = "找不到文件：C:\\用户\\a.conf"
        name = self.fake("_c2_biz", lambda: {
            "ok": True, "detail": "准备中…",
            "items": [{"detail": biz, "error": biz}], "error": biz})
        api.ROUTES_GET["/api/_c2_biz"] = name
        r = api.dispatch(api.Request(path="/api/_c2_biz", method="GET",
                                     query={"lang": "en"}))
        self.assertEqual(r.payload["detail"], "Preparing…")
        self.assertEqual(r.payload["items"][0]["detail"], biz)
        self.assertEqual(r.payload["items"][0]["error"], biz)
        self.assertEqual(r.payload["error"], biz)

    def test_translate_still_translates_top_level_error_detail(self):
        name = self.fake("_c2_err", lambda: {"ok": False, "detail": "找不到文件：C:\\用户\\a.conf"})
        api.ROUTES_GET["/api/_c2_err"] = name
        r = api.dispatch(api.Request(path="/api/_c2_err", method="GET",
                                     query={"lang": "en"}))
        self.assertTrue(r.payload["detail"].startswith("File not found: "))
        self.assertIn("C:\\用户\\a.conf", r.payload["detail"])


class Issue68ToolsTest(unittest.TestCase):
    def test_translate_doc_writes_lf_only(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "zh.md", Path(d) / "en.md"
            src.write_text("# 标题\n\n正文\n", encoding="utf-8", newline="\n")
            with mock.patch.object(translate_docs, "translate_unit",
                                   side_effect=lambda body, kind: body):
                n = translate_docs.translate_doc(src, dst, 0)
            self.assertGreaterEqual(n, 1)
            raw = dst.read_bytes()
            self.assertNotIn(b"\r\n", raw)
            self.assertIn("标题".encode("utf-8"), raw)

    def test_translate_only_no_match_is_nonzero(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = translate_docs.main(["--only", "绝对不存在的文档名"])
        self.assertEqual(rc, 2)
        self.assertIn("没有匹配", buf.getvalue())

    def test_gen_compliance_check_detects_good_and_bad(self):
        with tempfile.TemporaryDirectory() as d:
            sums = Path(d) / "SHA256SUMS"
            lines = ["# Generated by tools/gen_compliance.py; do not edit by hand."]
            for rel in gen_compliance.FILES:
                p = ROOT / rel
                lines.append(f"{gen_compliance.sha256(p)}  {rel}  # {p.stat().st_size} bytes")
            sums.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
            with mock.patch.object(gen_compliance, "SUMS", sums):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    self.assertEqual(gen_compliance.main(["--check"]), 0)
                self.assertIn("check: OK", buf.getvalue())
                bad = sums.read_text(encoding="utf-8").replace(
                    gen_compliance.sha256(ROOT / "LICENSE"), "0" * 64)
                sums.write_text(bad, encoding="utf-8", newline="\n")
                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    self.assertEqual(gen_compliance.main(["--check"]), 1)
                self.assertIn("mismatch: LICENSE", buf2.getvalue())

    def test_gen_compliance_check_covers_prose_ledger(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(gen_compliance.check_ledger(), 0)
        self.assertIn("ledger: OK", buf.getvalue())
        with tempfile.TemporaryDirectory() as d:
            ledger = Path(d) / "third-party.md"
            ledger.write_text(
                gen_compliance.LEDGER.read_text(encoding="utf-8").replace(
                    "8,926", "8,925", 1), encoding="utf-8")
            with mock.patch.object(gen_compliance, "LEDGER", ledger):
                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    self.assertEqual(gen_compliance.main(["--check"]), 1)
                self.assertIn("ledger mismatch:", buf2.getvalue())


class Issue68DataAndDocsTest(unittest.TestCase):
    def test_commands_sig_field_is_consistent(self):
        data = json.loads((ROOT / "data" / "mpv_commands.json").read_text(encoding="utf-8"))
        cmds = data["commands"]
        self.assertEqual(len(cmds), 86)
        by_name = {c["name"]: c for c in cmds}
        self.assertEqual(by_name["delete-watch-later-config"]["sig"], "[filename=String]")
        self.assertEqual(by_name["seek"]["sig"],
                         "target=Time [flags=Flags] [legacy=Choice]")
        self.assertEqual(by_name["seek"]["desc"], "")
        # 参数签名一律落在 sig，desc 不再残留签名串
        self.assertGreater(sum(1 for c in cmds if c["sig"]), 70)
        self.assertFalse(any(c["desc"] for c in cmds))

    def test_docs_index_points_to_goal_first_app(self):
        html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        self.assertIn("webui/static/app.html", html)
        self.assertNotIn("webui/static/index.html", html)
        self.assertTrue((ROOT / "webui" / "static" / "app.html").is_file())


if __name__ == "__main__":
    unittest.main()
