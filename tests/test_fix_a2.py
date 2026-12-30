# -*- coding: utf-8 -*-
"""#35 / #38 / #39 / #40 / #52 / #54 的定向回归测试。

断言只针对可观察行为（生成的配置文本、落盘字节、返回码、文件残留），
不复制被测实现的内部逻辑。
"""
import codecs
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import paths, presetfile as pf, schema, textio            # noqa: E402
from core.loader import parse_config_text                          # noqa: E402
from core.writer import (                                          # noqa: E402
    apply_params_to_lines, build_include_text, merge_into_file,
    write_include, write_lines,
)


class Issue35InjectionTest(unittest.TestCase):
    """选项值/键名不得注入 mpv.conf 行、未转义引号或 profile 小节。"""

    EVIL_VALUE = '50%:50%\ninclude = "~~/evil.conf"\n[evil]\nvo = null'

    def test_newline_value_rejected_on_every_write_path(self):
        with self.assertRaises(ValueError):
            schema.format_option_value("geometry", self.EVIL_VALUE)
        with self.assertRaises(ValueError):
            schema.format_option_line("geometry", self.EVIL_VALUE)
        with self.assertRaises(ValueError):
            build_include_text({"geometry": self.EVIL_VALUE})
        with self.assertRaises(ValueError):
            apply_params_to_lines(["vo = gpu"], {"geometry": self.EVIL_VALUE})
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "mpv.conf"
            conf.write_bytes(b"vo = gpu\n")
            with self.assertRaises(ValueError):
                merge_into_file(conf, {"geometry": self.EVIL_VALUE})
            self.assertEqual(conf.read_bytes(), b"vo = gpu\n", "失败时仍改动了用户文件")

    def test_cr_and_nul_rejected(self):
        for bad in ("gpu\rinclude = x", "gpu\x00include = x", "gpu\x01x"):
            with self.assertRaises(ValueError):
                schema.format_option_line("vo", bad)

    def test_invalid_key_rejected(self):
        for bad_key in ('include = "~~/evil.conf"', "[evil]", "vo # x",
                        " vo", "vo\n[evil]", "..", '"vo"'):
            with self.assertRaises(ValueError):
                schema.format_option_line(bad_key, "gpu")
            with self.assertRaises(ValueError):
                build_include_text({bad_key: "gpu"})
            with self.assertRaises(ValueError):
                apply_params_to_lines(["vo = gpu"], {bad_key: "gpu"})

    def test_embedded_quote_rejected_but_legitimate_quotes_kept(self):
        with self.assertRaises(ValueError):
            schema.format_option_line("sub-font", 'a"b # inject"')
        with self.assertRaises(ValueError):
            schema.format_option_line("sub-font", 'a"b')
        with self.assertRaises(ValueError):
            schema.format_option_line("vf", 'vapoursynth="a" # inject"')
        self.assertEqual(schema.format_option_line("sub-color", "#FFD766"),
                         'sub-color = "#FFD766"')
        self.assertEqual(schema.format_option_line("sub-font", '"#FFD766"'),
                         'sub-font = "#FFD766"')
        self.assertEqual(schema.format_option_line(
            "vf", 'vapoursynth="~~/vs/MEMC_RIFE_NV.vpy"'),
            'vf = vapoursynth="~~/vs/MEMC_RIFE_NV.vpy"')

    def test_note_newline_cannot_inject_config_line(self):
        text = build_include_text(
            {"vo": "gpu"}, note="说明\ninclude = \"~~/evil.conf\"\n[evil]")
        parsed = parse_config_text(text)
        self.assertEqual(parsed["includes"], [], "注释换行注入了 include")
        self.assertEqual(parsed["profiles"], [], "注释换行注入了 profile")
        self.assertEqual(parsed["values"]["vo"], "gpu")

    def test_validate_native_value_rejects_newline(self):
        ok, msg = schema.validate_native_value("vo", "gpu\ninclude = x")
        self.assertFalse(ok)
        self.assertIn("换行", msg)

    def test_preset_filters_injection_values(self):
        p = pf.build_preset({"values": {"vo": "gpu", "geometry": self.EVIL_VALUE},
                             "shaders": ["~~/a.glsl\ninclude = x"],
                             "memc": "~~/b.vpy\n[evil]"})
        self.assertEqual(p["state"]["values"], {"vo": "gpu"})
        self.assertEqual(p["state"]["shaders"], [], "含换行的 shader 路径应被丢弃")
        self.assertEqual(p["state"]["memc"], "", "含换行的 memc 路径应被丢弃")
        ok, _detail, clean = pf.validate_preset(
            {"kind": pf.KIND, "version": 1,
             "state": {"values": {"vo": "gpu", "geometry": self.EVIL_VALUE}}})
        self.assertTrue(ok)
        self.assertEqual(clean["state"]["values"], {"vo": "gpu"})


class Issue38Big5Test(unittest.TestCase):
    """Big5 配置不能被误判成 GB18030，且必须按原编码写回。"""

    SAMPLES = ("我的配置", "繁體中文註解", "不要改我", "繁體中文註解：這是一份設定檔")

    def test_big5_samples_detected_as_big5(self):
        for sample in self.SAMPLES:
            raw = f"# {sample}\nvo = gpu\n".encode("big5")
            enc, lossy = textio.sniff(raw)
            self.assertEqual(enc, "big5", f"{sample!r} 被误判为 {enc}")
            self.assertFalse(lossy)
            tf = textio.decode(raw)
            self.assertIn(sample, tf.text)

    def test_big5_merge_roundtrip_keeps_comment(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "mpv.conf"
            conf.write_bytes("# 繁體中文註解\nvo = gpu\n".encode("big5"))
            # 只改已有键：不引入无法用 Big5 编码的中文标记块，验证原编码写回
            merge_into_file(conf, {"vo": "gpu-next"})
            raw = conf.read_bytes()
            text = raw.decode("big5")
            self.assertIn("# 繁體中文註解", text)
            self.assertIn("vo = gpu-next", text)
            self.assertNotIn("羉砰", text, "按 gb18030 误解码写回产生乱码")

    def test_gb18030_samples_still_detected(self):
        for sample in ("中文注释：这条注释在 GBK 配置里", "用户自己的中文注释"):
            raw = f"# {sample}\nvo = gpu\n".encode("gb18030")
            enc, lossy = textio.sniff(raw)
            self.assertEqual(enc, "gb18030", f"{sample!r} 被误判为 {enc}")
            self.assertFalse(lossy)

    def test_sniff_info_exposes_ambiguity(self):
        enc, lossy, scores, ambiguous = textio.sniff_info(
            "# 繁體中文註解\n".encode("big5"))
        self.assertEqual(enc, "big5")
        self.assertFalse(lossy)
        self.assertIn("big5", scores)
        self.assertIsInstance(ambiguous, bool)


class Issue39BomTest(unittest.TestCase):
    """UTF-16/32 BOM 必须剥离正文 U+FEFF，并在写回时恢复 BOM。"""

    def test_utf16_bom_stripped_and_parseable(self):
        raw = codecs.BOM_UTF16_LE + "vo = gpu-next\nscale = bilinear\n".encode("utf-16-le")
        tf = textio.decode(raw)
        self.assertEqual(tf.encoding, "utf-16-le")
        self.assertTrue(tf.bom)
        self.assertFalse(tf.text.startswith("\ufeff"))
        self.assertEqual(parse_config_text(tf.text)["values"]["vo"], "gpu-next")

    def test_utf16_bom_encode_report_and_roundtrip(self):
        raw = codecs.BOM_UTF16_LE + "vo = gpu-next\n".encode("utf-16-le")
        tf = textio.decode(raw)
        out, used = textio.encode_report(tf.text, tf.encoding, tf.bom, tf.newline)
        self.assertEqual(used, "utf-16-le")
        self.assertTrue(out.startswith(codecs.BOM_UTF16_LE))
        self.assertEqual(textio.decode(out).text, tf.text)
        no_bom, _ = textio.encode_report(tf.text, tf.encoding, False, tf.newline)
        self.assertFalse(no_bom.startswith(codecs.BOM_UTF16_LE))

    def test_utf32_bom_roundtrip(self):
        raw = codecs.BOM_UTF32_BE + "vo = gpu-next\n".encode("utf-32-be")
        tf = textio.decode(raw)
        self.assertEqual(tf.encoding, "utf-32-be")
        self.assertTrue(tf.bom)
        self.assertFalse(tf.text.startswith("\ufeff"))
        out, _ = textio.encode_report(tf.text, tf.encoding, tf.bom, tf.newline)
        self.assertTrue(out.startswith(codecs.BOM_UTF32_BE))
        self.assertEqual(textio.decode(out).text, tf.text)

    def test_write_include_preserves_utf16_bom(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "mpv-builder.conf"
            target.write_bytes(codecs.BOM_UTF16_LE + "# old\nvo = gpu\n".encode("utf-16-le"))
            write_include(Path(d), "# new\nvo = gpu-next\n")
            raw = target.read_bytes()
            self.assertTrue(raw.startswith(codecs.BOM_UTF16_LE), "UTF-16 BOM 丢了")
            tf = textio.decode(raw)
            self.assertFalse(tf.text.startswith("\ufeff"))
            self.assertEqual(parse_config_text(tf.text)["values"]["vo"], "gpu-next")

    def test_nul_bytes_flagged_lossy(self):
        tf = textio.decode(b"vo=gpu-next\n\x00bad\n")
        self.assertTrue(tf.lossy)


class Issue40ReadonlyTest(unittest.TestCase):
    """只读目标上写盘必须成功（或干净失败），且不泄漏临时文件。"""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="mb-ro-"))
        self.p = self.dir / "mpv.conf"

    def tearDown(self):
        if self.p.exists():
            textio._make_writable(self.p)
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_readonly_target_replaced_without_tmp_leak(self):
        self.p.write_bytes(b"old")
        os.chmod(self.p, stat.S_IREAD)
        textio.write_atomic(self.p, b"new")
        self.assertEqual(self.p.read_bytes(), b"new")
        self.assertEqual([q.name for q in self.dir.iterdir()], [self.p.name])
        if os.name == "nt":
            self.assertTrue(textio._is_readonly_attr(self.p), "只读属性未恢复")

    def test_cleanup_makes_readonly_tmp_writable(self):
        self.p.write_bytes(b"old")
        os.chmod(self.p, stat.S_IREAD)
        with mock.patch.object(textio.os, "replace", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                textio.write_atomic(self.p, b"new", retries=1)
        self.assertEqual(self.p.read_bytes(), b"old")
        self.assertEqual([q.name for q in self.dir.iterdir()], [self.p.name])


class Issue52FidelityTest(unittest.TestCase):
    """CRLF 保真、utf-8-sig 回退误报、backup 同毫秒碰撞。"""

    def test_write_include_preserves_crlf(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "mpv-builder.conf"
            target.write_bytes(b"# old\r\nvo = gpu\r\n")
            write_include(Path(d), "# new\nvo = gpu-next\n")
            self.assertEqual(target.read_bytes(), b"# new\r\nvo = gpu-next\r\n")

    def test_write_include_report_utf8_sig_no_false_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "mpv-builder.conf"
            target.write_bytes(codecs.BOM_UTF8 + "# old\nvo = gpu\n".encode("utf-8"))
            report = {}
            write_include(Path(d), "# new\nvo = gpu-next\n", report=report)
            self.assertEqual(report, {"encoding": "utf-8", "fallback": False})

    def test_write_lines_report_utf8_sig_no_false_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "mpv.conf"
            report = {}
            write_lines(p, ["vo = gpu"], encoding="utf-8-sig", bom=True,
                        backup=False, report=report)
            self.assertEqual(report, {"encoding": "utf-8", "fallback": False})

    def test_backup_unique_when_clock_stands_still(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "mpv.conf"
            p.write_bytes(b"content")
            frozen = datetime(2026, 1, 1, 0, 0, 0, 123000)
            with mock.patch.object(textio, "datetime") as dt:
                dt.now.return_value = frozen
                baks = [textio.backup(p) for _ in range(4)]
            self.assertEqual(len({b.name for b in baks}), 4)
            self.assertTrue(all(b and b.read_bytes() == b"content" for b in baks))


class Issue54PresetPathTest(unittest.TestCase):
    """预设删除/路径/设置动态化/覆盖备份。"""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="mb-pf-"))
        pf.set_registry_dir(self.dir / "reg")

    def tearDown(self):
        pf.set_registry_dir(None)
        paths.set_user_data_dir(None)
        schema.set_settings_path(None)
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_delete_preset_invalid_id_does_not_delete_anything(self):
        pf.save_preset({"values": {"vo": "gpu"}}, name="preset")
        target = pf.registry_dir() / "preset.json"
        for bad in ("..", "", "../preset", "preset/", "CON", "..."):
            ok, detail = pf.delete_preset(bad)
            self.assertFalse(ok, f"非法 id {bad!r} 竟返回成功：{detail}")
            self.assertTrue(target.is_file(), f"非法 id {bad!r} 误删了预设")

    def test_settings_path_follows_user_data_dir(self):
        paths.set_user_data_dir(self.dir / "newdata")
        self.assertEqual(schema.settings_path(), self.dir / "newdata" / "settings.json")
        self.assertTrue(schema.save_settings({"target": "ok"}))
        self.assertEqual(json.loads(schema.settings_path().read_text(encoding="utf-8")),
                         {"target": "ok"})

    def test_tilde_expanded_and_relative_rejected(self):
        paths.set_user_data_dir("~/MyData")
        self.assertTrue(paths.user_data_dir().is_absolute())
        self.assertEqual(paths.user_data_dir().name, "MyData")
        with self.assertRaises(ValueError):
            paths.set_user_data_dir("relative/dir")
            paths.user_data_dir()
        old = os.environ.get("DSH_MPV_PRESET_DIR")
        pf.set_registry_dir(None)
        try:
            os.environ["DSH_MPV_PRESET_DIR"] = "~/MyPresets"
            with mock.patch("os.path.expanduser",
                            side_effect=lambda s: s.replace("~", str(self.dir / "home"), 1)):
                self.assertEqual(pf.registry_dir(), self.dir / "home" / "MyPresets")
            os.environ["DSH_MPV_PRESET_DIR"] = "relative/presets"
            with self.assertRaises(ValueError):
                pf.registry_dir()
        finally:
            if old is None:
                os.environ.pop("DSH_MPV_PRESET_DIR", None)
            else:
                os.environ["DSH_MPV_PRESET_DIR"] = old

    def test_save_preset_overwrite_creates_backup(self):
        pf.save_preset({"values": {"vo": "gpu"}}, name="同名")
        pf.save_preset({"values": {"vo": "gpu-next"}}, name="同名", overwrite=True)
        baks = list(pf.registry_dir().glob("同名.json.bak-*"))
        self.assertEqual(len(baks), 1, "覆盖预设没有备份")
        self.assertIn('"vo": "gpu"', baks[0].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
