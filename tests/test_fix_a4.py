# -*- coding: utf-8 -*-
"""任务 A4 回归：issues #43 / #44 / #58 / #59。"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import hardware, i18n, keys, mpv_version, uosc, vpy  # noqa: E402
from core.combos import resolve_combo  # noqa: E402
from core.i18n import TD, set_lang  # noqa: E402
from core.uosc_en import localize  # noqa: E402

CJK = "[\u4e00-\u9fff]"


def _assert_no_cjk(test, text):
    test.assertNotRegex(str(text), CJK, str(text))


class Issue43QuotedCommentSep(unittest.TestCase):
    """#43：引号内的 `#!` 是命令参数，不是工具注释分隔符。"""

    def tearDown(self):
        set_lang(None)

    def test_quoted_hash_bang_roundtrip(self):
        src = 'x  show-text "tag #! demo"  #! 提示 > 测试\n'
        rows = keys.parse_input_conf(src)
        self.assertEqual(len([r for r in rows if r["kind"] == "bind"]), 1)
        r = rows[0]
        self.assertEqual(r["cmd"], 'show-text "tag #! demo"')
        self.assertEqual(r["comment"], "提示 > 测试")
        r["comment"] = "提示 > 测试2"
        out = keys.render_rows(rows)
        again = keys.parse_input_conf(out)[0]
        self.assertEqual(again["cmd"], 'show-text "tag #! demo"')
        self.assertEqual(again["comment"], "提示 > 测试2")
        self.assertIn('#! 提示 > 测试2', out)

    def test_single_quoted_hash_bang_and_disabled_row(self):
        src = "#                  show-text 'tag #! demo'  #! 加载 > 示例\n"
        r = keys.parse_input_conf(src)[0]
        self.assertFalse(r["enabled"])
        self.assertEqual(r["cmd"], "show-text 'tag #! demo'")
        self.assertEqual(r["comment"], "加载 > 示例")

    def test_last_legal_separator_when_command_has_unquoted_hash_bang(self):
        src = 'x  show-text tag #! demo  #! 提示 > 测试\n'
        r = keys.parse_input_conf(src)[0]
        self.assertEqual(r["cmd"], "show-text tag #! demo")
        self.assertEqual(r["comment"], "提示 > 测试")


class Issue44RoleWarnings(unittest.TestCase):
    """#44：重复补帧/超分告警必须按语言无关 role 判定并三语输出。"""

    def tearDown(self):
        set_lang(None)

    def _scripts(self, stem):
        return [vpy.parse_script("clip = video_in\nclip.set_output()\n", stem)]

    def test_warns_in_en_and_de_for_duplicate_memc_and_superres(self):
        scripts = (self._scripts("MEMC_A.vpy") + self._scripts("MEMC_B.vpy")
                   + self._scripts("SR_A.vpy") + self._scripts("SR_B.vpy"))
        for lang, memc_word, res_word in (("en", "MEMC", "upscaling"),
                                          ("de", "MEMC", "Upscaling")):
            set_lang(lang)
            warns = vpy.plan_fusion(scripts)[1]
            self.assertTrue(any(memc_word in w and "MEMC" in w for w in warns), warns)
            self.assertTrue(any(res_word.lower() in w.lower() for w in warns), warns)
            for w in warns:
                _assert_no_cjk(self, w)

    def test_zh_keeps_original_warning(self):
        set_lang("zh")
        warns = vpy.plan_fusion(self._scripts("MEMC_A.vpy")
                                + self._scripts("MEMC_B.vpy"))[1]
        self.assertTrue(any("补帧" in w for w in warns), warns)


class Issue58Trilingual(unittest.TestCase):
    """#58：de→en→zh 回退链与语言无关分组/排序。"""

    def tearDown(self):
        set_lang(None)

    def test_keys_defaults_labels_trilingual(self):
        set_lang("de")
        labels = {r["label"] for r in keys.load_defaults()}
        self.assertIn("mpv integriert", labels)
        for l in labels:
            _assert_no_cjk(self, l)
        set_lang("en")
        self.assertIn("mpv built-in", {r["label"] for r in keys.load_defaults()})

    def test_effective_keymap_sorts_builtin_first_in_all_languages(self):
        defaults = [{"key": "RIGHT", "cmd": "seek 5", "label": "mpv 内置"},
                    {"key": "q", "cmd": "quit", "label": "mpv 内置"}]
        rows = keys.parse_input_conf("RIGHT seek 10\nCtrl+z quit\n")
        for lang in ("zh", "en", "de"):
            set_lang(lang)
            eff = keys.effective_keymap(rows, defaults)
            builtin = [x for x in eff if x["builtin"]]
            custom = [x for x in eff if not x["builtin"]]
            self.assertEqual(len(builtin), 2)
            self.assertEqual(len(custom), 1)
            self.assertEqual([x["key"] for x in eff[:2]], ["RIGHT", "q"])
            self.assertEqual(eff[2]["key"], "Ctrl+z")
            self.assertTrue(all(x["builtin"] for x in eff[:2]))
            self.assertFalse(eff[2]["builtin"])
            if lang == "zh":
                self.assertEqual(custom[0]["section"], "自定义")
            else:
                _assert_no_cjk(self, custom[0]["section"])
                _assert_no_cjk(self, builtin[0]["section"])

    def test_keys_warnings_trilingual(self):
        set_lang("en")
        warns = keys.conflicts(keys.parse_input_conf("a frame-step\na frame-back-step\n"))
        self.assertEqual(len(warns), 1)
        _assert_no_cjk(self, warns[0])
        set_lang("de")
        warns = keys.conflicts(keys.parse_input_conf("a frame-step\na frame-back-step\n"))
        self.assertEqual(len(warns), 1)
        _assert_no_cjk(self, warns[0])

    def test_uosc_localize_german_falls_back_to_english(self):
        rows, _ = uosc.parse("timeline_style=bar\n")
        data = {"rows": rows, "exists": True,
                "groups": [{"id": "timeline", "name": "⏱️ 时间轴", "desc": "x", "count": 1},
                           {"id": "unknown", "name": "❓ 未收录的键", "desc": "y", "count": 1}]}
        set_lang("de")
        got = localize(data)
        self.assertEqual(got["groups"][0]["label"], "Timeline")
        self.assertTrue(got["rows"][0]["desc"].startswith("Timeline style"))
        for g in got["groups"]:
            _assert_no_cjk(self, g["label"])
            _assert_no_cjk(self, g["desc"])
        _assert_no_cjk(self, got["rows"][0]["desc"])

    def test_combos_missing_separator_trilingual(self):
        combo = {"shader_slots": [["AAA", "BBB"]], "memc_slots": [["CCC", "DDD"]]}
        catalog = {"shaders": [], "memc": []}
        for lang, want in (("zh", "AAA、BBB"), ("en", "AAA or BBB"), ("de", "AAA oder BBB")):
            set_lang(lang)
            _sh, _m, missing = resolve_combo(combo, catalog)
            self.assertEqual(missing, [want, want.replace("AAA", "CCC").replace("BBB", "DDD")])

    def test_vpy_fusion_result_trilingual(self):
        scripts = [vpy.parse_script("clip = video_in\nclip.set_output()\n", "MEMC_A.vpy"),
                   vpy.parse_script("clip = video_in\nclip.set_output()\n", "MEMC_B.vpy")]
        for lang in ("en", "de"):
            set_lang(lang)
            r = vpy.build_fused(scripts)
            self.assertTrue(r["ok"])
            # MARKER 是识别「本工具生成文件」的固定标记，不属于界面文案，单独放行
            body = "\n".join(ln for ln in r["text"].splitlines() if vpy.MARKER not in ln)
            _assert_no_cjk(self, body)
            for w in r["warnings"]:
                _assert_no_cjk(self, w)
            empty = vpy.build_fused([])
            _assert_no_cjk(self, empty["detail"])

    def test_i18n_report_and_install_details(self):
        s = "没有内容可分析（空文件或只有空白）"
        set_lang("en")
        self.assertEqual(TD(s), "Nothing to analyze (empty file or only whitespace)")
        set_lang("de")
        self.assertIn("Kein Inhalt zum Analysieren", TD(s))
        for phrase in ("目标目录不能是盘符根", "只读请求不能修改可信目录",
                       "目标目录未登记为可信目录，请先在界面里选择该目录"):
            set_lang("en")
            _assert_no_cjk(self, TD(phrase))
            set_lang("de")
            _assert_no_cjk(self, TD(phrase))
        # 动态前缀：后缀是外部异常文本，可含中文，只要求前缀翻成目标语言
        set_lang("en")
        self.assertTrue(TD("准备失败：OSError").startswith("Preparation failed: "))
        set_lang("de")
        self.assertTrue(TD("准备失败：OSError").startswith("Vorbereitung fehlgeschlagen: "))

    def test_uosc_normalize_errors_trilingual(self):
        for lang in ("en", "de"):
            set_lang(lang)
            val, err = uosc.normalize("timeline_size", "nan")
            self.assertIsNone(val)
            _assert_no_cjk(self, err)
            val, err = uosc.normalize("timeline_style", "circle")
            self.assertIsNone(val)
            _assert_no_cjk(self, err)


class Issue59Robustness(unittest.TestCase):
    """#59：子进程解码、uosc 数值校验、VPY 函数名碰撞与写盘边界。"""

    def tearDown(self):
        set_lang(None)

    def test_hardware_gpu_name_gbk_bytes(self):
        fake = mock.Mock(stdout="中端显卡\r\n".encode("gb18030"))
        with mock.patch.object(hardware.subprocess, "run", return_value=fake) as run:
            self.assertEqual(hardware.gpu_name(), "中端显卡")
        self.assertNotIn("text=True", str(run.call_args))

    def test_mpv_version_with_undecodable_bytes(self):
        fake = mock.Mock(returncode=0,
                         stdout=b"mpv 0.39.0 (C) 2000-2024\n\xd6\xd0",
                         stderr=b"\xd6\xd0")
        with mock.patch.object(mpv_version.subprocess, "run", return_value=fake):
            self.assertEqual(mpv_version.detect_mpv_version("mpv"), "0.39.0")
        fake2 = mock.Mock(returncode=0,
                          stdout=b" --ab-loop-a  Time\n\xd6\xd0",
                          stderr=b"\xd6\xd0")
        with mock.patch.object(mpv_version.subprocess, "run", return_value=fake2):
            self.assertEqual(mpv_version.capture_mpv_options("mpv"), {"ab-loop-a"})
        fake3 = mock.Mock(returncode=0, stdout=None, stderr=None)
        with mock.patch.object(mpv_version.subprocess, "run", return_value=fake3):
            self.assertIsNone(mpv_version.capture_mpv_options("mpv"))

    def test_uosc_number_validation_rejects_nan_inf_negative_huge(self):
        for bad in ("nan", "NaN", "inf", "-inf", "1e999", "-1", "-0.5", "1e10"):
            val, err = uosc.normalize("timeline_size", bad)
            self.assertIsNone(val, bad)
            self.assertTrue(err, bad)
        for good in ("0", "2", "1.5", "1e9"):
            val, err = uosc.normalize("timeline_size", good)
            self.assertEqual(val, good)
            self.assertIsNone(err)

    def test_vpy_function_name_collision(self):
        body = "clip = video_in\nclip = k7f.X(clip)\nclip.set_output()\n"
        scripts = [vpy.parse_script(body, "X.vpy"),
                   vpy.parse_script(body, "X.vpy"),
                   vpy.parse_script(body, "X_2.vpy")]
        r = vpy.build_fused(scripts)
        self.assertTrue(r["ok"], r)
        defs = [ln for ln in r["text"].splitlines() if ln.startswith("def ")]
        calls = [ln for ln in r["text"].splitlines() if ln.startswith("clip = _mb_")]
        self.assertEqual(len(defs), 3, defs)
        self.assertEqual(len({ln.split("(")[0].split()[1] for ln in defs}), 3, defs)
        self.assertEqual(len(calls), 3, calls)
        self.assertEqual(len({ln.split("(")[0].split()[-1] for ln in calls}), 3, calls)

    def test_vpy_write_fused_rejects_path_escape(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            outside = base.parent / "outside_mpvb_a4.vpy"
            # 相对路径越界
            r = vpy.build_fused([vpy.parse_script("clip = video_in\nclip.set_output()\n",
                                                  "SR_X.vpy")])
            r["filename"] = "../outside_mpvb_a4.vpy"
            self.assertFalse(vpy.write_fused(base, r)["ok"])
            self.assertFalse(outside.exists())
            # 绝对路径越界
            r["filename"] = str(outside)
            self.assertFalse(vpy.write_fused(base, r)["ok"])
            self.assertFalse(outside.exists())

    def test_vpy_write_fused_backup_failure_aborts(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            r = vpy.build_fused([vpy.parse_script("clip = video_in\nclip.set_output()\n",
                                                  "SR_X.vpy")])
            r["filename"] = "_mb_x.vpy"
            target = base / "_mb_x.vpy"
            target.write_text("# " + vpy.MARKER + "\nold\n", encoding="utf-8")
            with mock.patch.object(vpy.textio, "write_atomic", side_effect=OSError("disk full")):
                res = vpy.write_fused(base, r)
            self.assertFalse(res["ok"])
            self.assertIn("old", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
