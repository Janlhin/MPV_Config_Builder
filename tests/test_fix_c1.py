# -*- coding: utf-8 -*-
"""收口任务 C1：#51 / #53 / #58 / #68 核心残余的可观察行为回归测试。

只针对外部行为（解析结果、生成文本、落盘字节、搜索命中），不复制实现细节。
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import annotate, builder, goals, i18n, keys, options_db, schema, uosc, writer
from core import textio


class TestIssue51EnDesc(unittest.TestCase):
    EN_RST = (
        "``--deband=<yes|no>``\n"
        "  Enable the debanding algorithm.\n"
        "  This reduces visible banding ``--deband-iterations``\n"
        "  and **other** settings `列表选项`_.\n"
    )
    ZH_RST = (
        "选项\n"
        "====\n"
        "\n"
        "视频\n"
        "----\n"
        "\n"
        "``--deband=<yes|no>``\n"
        "    启用去色带算法。\n"
    )
    RAW = " --deband                        Flag (default: no)\n"

    def test_en_rst_strips_inline_and_joins_with_spaces(self):
        parsed = options_db._parse_en_rst_text(self.EN_RST)
        desc = parsed["deband"]["zh_desc"]
        self.assertNotIn("。", desc)
        self.assertNotIn("``", desc)
        self.assertNotIn("**", desc)
        self.assertNotIn("`_", desc)
        self.assertIn("algorithm. This reduces visible banding", desc)
        self.assertIn("--deband-iterations and other settings", desc)

    def test_join_en_independent_from_join_zh(self):
        long_en = "Sentence one. " * 60
        self.assertEqual(options_db._join_en(long_en.strip()), long_en.strip())
        self.assertNotIn("。", options_db._join_en(["Enable the debanding algorithm.This"]))
        self.assertIn("算法。启用", options_db._join_zh(["启用去色带算法", "启用"]))

    def test_build_db_twice_keeps_en_desc_identical(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw.txt"
            zh = Path(d) / "options.rst"
            en = Path(d) / "en.rst"
            raw.write_bytes(self.RAW.encode("utf-8"))
            zh.write_bytes(self.ZH_RST.encode("utf-8"))
            en.write_bytes(self.EN_RST.encode("utf-8"))
            first = options_db.build_db(raw, zh, en)["options"]["deband"]["en_desc"]
            second = options_db.build_db(raw, zh, en)["options"]["deband"]["en_desc"]
            self.assertEqual(first, second)
            self.assertNotIn("。", first)
            self.assertNotIn("``", first)
            self.assertIn("algorithm. This reduces visible banding", first)


class TestIssue53MarkerAndCatalog(unittest.TestCase):
    def test_marker_block_inside_profile_is_not_global(self):
        src = [
            "[anime]",
            "####################",
            "# 由 MPV Config Builder 写入 #",
            "####################",
            "",
            " gpu-api = d3d11",
            "",
        ]
        inside, span = writer.marker_block_span(src)
        self.assertEqual(inside, set())
        self.assertIsNone(span)

    def test_new_global_key_created_before_profile_not_inside(self):
        src = [
            "[anime]",
            "####################",
            "# 由 MPV Config Builder 写入 #",
            "####################",
            "",
            " gpu-api = d3d11",
            "",
        ]
        out, changes = writer.apply_params_to_lines(src, {"vo": "gpu-next"})
        self.assertEqual(changes, ["vo: 新增 gpu-next"])
        self.assertIn(" vo = gpu-next", out)
        self.assertLess(out.index(" vo = gpu-next"), out.index("[anime]"))
        self.assertIn(" gpu-api = d3d11", out)
        self.assertLess(out.index(" gpu-api = d3d11"), out.index("[anime]"))
        # profile 内不应凭空多出全局键，也不该再留第二个抬头块
        self.assertNotIn("vo = gpu-next", out[out.index("[anime]"):])
        self.assertEqual(sum(1 for ln in out if "由 MPV Config Builder 写入" in ln), 1)
        inside, span = writer.marker_block_span(out)
        self.assertIsNotNone(span)
        self.assertIn(" vo = gpu-next", [out[i] for i in inside])

    def test_catalogs_survive_external_scan_dirs(self):
        with tempfile.TemporaryDirectory() as d:
            pc = Path(d) / "portable_config"
            external = Path(d) / "extra_shaders"
            (pc / "shaders").mkdir(parents=True)
            external.mkdir()
            (pc / "shaders" / "inner.glsl").write_text("//x", encoding="utf-8")
            (external / "my.glsl").write_text("//x", encoding="utf-8")
            (external / "my.vpy").write_text("#x", encoding="utf-8")
            with mock.patch.object(schema, "load_settings",
                                   return_value={"scan_dirs": [str(external)]}):
                shaders = schema.build_shader_catalog(pc)
                memc = schema.build_memc_catalog(pc)
        ext_posix = str(external).replace("\\", "/")
        by_name_s = {x["name"]: x["path"] for x in shaders}
        by_name_m = {x["name"]: x["path"] for x in memc}
        self.assertEqual(by_name_s["my"], ext_posix + "/my.glsl")
        self.assertEqual(by_name_m["my"], ext_posix + "/my.vpy")
        self.assertEqual(by_name_s["inner"], "~~/shaders/inner.glsl")


class TestIssue58EnSearch(unittest.TestCase):
    DB = {"options": {
        "deband": {"key": "deband", "group": "视频", "zh_sig": "--deband=<yes|no>",
                   "zh_desc": "启用去色带算法",
                   "en_desc": "Enable the debanding algorithm. This reduces visible banding."},
    }, "groups": ["视频"], "meta": {}}

    def test_search_matches_english_description(self):
        hits = options_db.search(self.DB, "banding")
        self.assertEqual([h["key"] for h in hits], ["deband"])

    def test_title_detail_follows_language(self):
        entry = self.DB["options"]["deband"]
        old = i18n.get_lang()
        try:
            i18n.set_lang("en")
            title, detail = options_db.option_title_detail(entry)
            self.assertEqual(title, "--deband=<yes|no>")
            self.assertIn("banding", detail)
            i18n.set_lang("de")
            self.assertIn("banding", options_db.option_title_detail(entry)[1])
            i18n.set_lang("zh")
            self.assertIn("去色带", options_db.option_title_detail(entry)[1])
        finally:
            i18n.set_lang(old)


class TestIssue68Core(unittest.TestCase):
    def test_scientific_ranges_and_bracket_defaults(self):
        text = (
            " --demuxer-max-bytes              ByteSize (0 to 4.6116860184274e+18) "
            "(default: 150.000 MiB)\n"
            " --cache-pause-wait               Float (0 to 3.4028234663853e+38) "
            "(default: 1)\n"
            " --sub-filter-sdh-enclosures      String list (default: (),[],（）)\n"
            " --term-osd-bar-chars             String (default: [-+-])\n"
            " --deband                         Flag [file] (default: no)\n"
        )
        opts = options_db._parse_raw_text(text)[0]["options"]
        self.assertEqual(opts["demuxer-max-bytes"]["range"], "0 to 4.6116860184274e+18")
        self.assertEqual(opts["cache-pause-wait"]["range"], "0 to 3.4028234663853e+38")
        self.assertEqual(opts["sub-filter-sdh-enclosures"]["default"], "(),[],（）")
        self.assertEqual(opts["term-osd-bar-chars"]["default"], "[-+-]")
        self.assertEqual(opts["term-osd-bar-chars"]["flags"], [])
        self.assertEqual(opts["deband"]["flags"], ["file"])

    def test_annotate_with_hint_false(self):
        src = "vo=gpu-next\n"
        with_hint = annotate.annotate_text(src, with_hint=True)["text"]
        without = annotate.annotate_text(src, with_hint=False)["text"]
        self.assertIn("gpu-next / gpu / null", with_hint)
        self.assertNotIn("gpu-next / gpu / null", without)
        self.assertIn("选择 MPV 视频输出驱动", without)
        prof = "[anime]\nvo=gpu-next\n"
        above = annotate.annotate_text(prof, style="above", with_hint=False)["text"]
        self.assertNotIn("# ← profile", above)
        self.assertNotIn("在此 profile 内生效", above)

    def test_new_binding_keeps_aligned_column(self):
        src = "Ctrl+Shift+v      update-clipboard\n"
        rows = keys.parse_input_conf(src)
        rows.append({"kind": "bind", "enabled": True, "key": "a", "cmd": "frame-step",
                     "comment": "", "line": 2, "raw": ""})
        rendered = keys.render_rows(rows)
        lines = rendered.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[1], r"^a\s{2,}frame-step$")
        self.assertEqual(lines[0].index("update-clipboard"), lines[1].index("frame-step"))

    def test_modifier_conflict_is_case_insensitive(self):
        rows = keys.parse_input_conf("Ctrl+a frame-step\nctrl+a frame-back-step\n")
        self.assertEqual(len(keys.conflicts(rows)), 1)
        rows = keys.parse_input_conf("Ctrl+Shift+a frame-step\nSHIFT+ctrl+a frame-back-step\n")
        self.assertEqual(len(keys.conflicts(rows)), 1)
        rows = keys.parse_input_conf("a frame-step\nA frame-back-step\n")
        self.assertEqual(keys.conflicts(rows), [])

    def test_uosc_duplicate_keys_merged_on_apply(self):
        text, changes, errors = uosc.apply_text(
            "timeline_size=40\ntimeline_size=50\n", {"timeline_size": "60"})
        self.assertEqual(errors, [])
        self.assertEqual(text, "timeline_size=60\n")
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["merged"], 1)

    def test_uosc_save_honors_encoding_bom_newline(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "uosc.conf"
            p.write_bytes("# 中文注释\nscale=1\n".encode("gb18030"))
            res = uosc.save(p, {"scale": "1.2"},
                            encoding="gb18030", bom=False, newline="\r\n")
            self.assertTrue(res["ok"], res)
            raw = p.read_bytes()
            self.assertIn("scale=1.2\r\n".encode("gb18030"), raw)
            self.assertEqual(textio.read(p).encoding, "gb18030")
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            res = uosc.save(p, {"scale": "1.3"},
                            encoding="utf-8-sig", bom=True, newline="\n")
            self.assertTrue(res["ok"], res)
            raw = p.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            self.assertIn("scale=1.3\n".encode("utf-8"), raw)
            self.assertNotIn(b"\r\n", raw)

    def test_semicolon_path_not_split_in_builder(self):
        st = {"shaders": ["~~/s/a;b.glsl", "~~/s/c.glsl"]}
        lines = builder.build_config_text(st).splitlines()
        shader_lines = [ln for ln in lines if ln.startswith(("glsl-shaders =", "glsl-shader ="))]
        appended = [ln.split(" = ", 1)[1].strip('"') for ln in shader_lines
                    if ln.startswith("glsl-shader =")]
        self.assertEqual(appended, ["~~/s/a;b.glsl"])
        replace = [ln.split(" = ", 1)[1] for ln in shader_lines
                   if ln.startswith("glsl-shaders =")]
        self.assertEqual(schema.split_mpv_list(replace[0]) if replace else [], ["~~/s/c.glsl"])

    def test_goals_semicolon_path_excluded_from_list(self):
        catalog = [
            {"name": "Anime4K Restore_CNN_Soft_M", "path": "~~/s/a;b.glsl", "q": 4, "load": 4},
            {"name": "QCOM SGEDS", "path": "~~/s/c.glsl", "q": 4, "load": 4},
        ]
        with mock.patch.object(goals, "build_shader_catalog", return_value=catalog):
            sharp = goals.goal_catalog(None, "anime")[0]
        opts = [o for o in sharp["options"] if o["id"] in ("balanced", "max")]
        self.assertTrue(opts)
        for opt in opts:
            val = opt["values"].get("glsl-shaders", "")
            self.assertNotIn("a;b.glsl", val)
            self.assertEqual(schema.split_mpv_list(val) if val else [], ["~~/s/c.glsl"])
            self.assertEqual(opt["values"].get("glsl-shader"), "~~/s/a;b.glsl")

    def test_mixed_state_emits_each_key_once(self):
        st = {"values": {"glsl-shaders": '"~~/shaders/a.glsl"',
                         "vf": 'vapoursynth="~~/vs/x.vpy"'},
              "shaders": ["~~/shaders/a.glsl"], "memc": "~~/vs/x.vpy"}
        lines = builder.build_config_text(st).splitlines()
        self.assertEqual([ln for ln in lines if ln.startswith("glsl-shaders =")],
                         ['glsl-shaders = "~~/shaders/a.glsl"'])
        self.assertEqual([ln for ln in lines if ln.startswith("vf =")],
                         ['vf = vapoursynth="~~/vs/x.vpy"'])


if __name__ == "__main__":
    unittest.main()
