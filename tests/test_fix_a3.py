# -*- coding: utf-8 -*-
"""修复任务 A3 回归：issues #41 #42 #53(管辖内) #55 #56 #57。

全部断言只针对可观察行为（解析结果、体检报告、冲突列表、评分、warning），
全程离线，不访问外网。
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.analyze import analyze_config_text               # noqa: E402
from core.builder import full_check                         # noqa: E402
from core.conflicts import (                                # noqa: E402
    _legacy_detect_conflicts, _shader_families, detect_conflicts,
)
from core.loader import (                                   # noqa: E402
    effective_config, load_config_file, parse_config_text, resolve_include_path,
)
from core.report import build_report                        # noqa: E402
from core.score import score_active                         # noqa: E402
from webui.server import api_analyze                        # noqa: E402


def cids(conflicts):
    return [c["id"] for c in conflicts]


class Issue41Test(unittest.TestCase):
    """profile 内 glsl-shader 不再让 build_report / 体检接口崩溃。"""

    def test_build_report_with_profile_shader_append(self):
        r = build_report(text="[anime]\nglsl-shader=a.glsl\n", name="p.conf")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["shaders"], ["a.glsl"])
        self.assertEqual(r["counts"]["shaders"], 1)
        self.assertEqual(len(r["profiles"]), 1)

    def test_parse_profile_shader_keys(self):
        data = parse_config_text(
            "[anime]\nglsl-shader=a.glsl\nglsl-shaders-append=b.glsl\n"
            "glsl-shaders=c.glsl;d.glsl\n")
        prof = data["profiles"][0]
        self.assertEqual(prof["shaders"], ["a.glsl", "b.glsl"])
        self.assertEqual(prof["shaders_replace"], ["c.glsl", "d.glsl"])
        self.assertEqual(data["values"], {})

    def test_build_report_with_profile_shader_replace(self):
        r = build_report(text="[anime]\nglsl-shaders=a.glsl;b.glsl\n", name="p.conf")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["shaders"], ["a.glsl", "b.glsl"])


class Issue42Test(unittest.TestCase):
    """激活 profile 的值必须覆盖全局值，不能再漏报冲突。"""

    def test_profile_overrides_global_and_reports_source(self):
        state = {
            "values": {"interpolation": "yes", "video-sync": "display-resample"},
            "profiles": [{"name": "anime", "values": {"video-sync": "audio"}}],
        }
        issues, conflicts = full_check(state)
        self.assertIn("interp_needs_sync", cids(conflicts))
        hits = [msg for lv, msg in issues if lv == "error" and "interpolation=yes" in msg]
        self.assertTrue(hits, issues)
        self.assertIn("anime", hits[0])

    def test_global_kept_when_profile_does_not_override(self):
        state = {
            "values": {"interpolation": "yes", "video-sync": "audio"},
            "profiles": [{"name": "scale_only", "values": {"scale": "spline36"}}],
        }
        _issues, conflicts = full_check(state)
        self.assertIn("interp_needs_sync", cids(conflicts))

    def test_profile_enable_overrides_global_disable(self):
        state = {
            "values": {"interpolation": "no", "video-sync": "display-resample"},
            "profiles": [{"name": "on", "values": {"interpolation": "yes"}}],
        }
        _issues, conflicts = full_check(state)
        self.assertIn("interp_no_tscale", cids(conflicts))
        self.assertNotIn("interp_needs_sync", cids(conflicts))

    def test_report_detects_profile_override_conflict(self):
        text = "interpolation=yes\nvideo-sync=display-resample\n[anime]\nvideo-sync=audio\n"
        r = build_report(text=text, name="p.conf")
        self.assertIn("interp_needs_sync", cids(r["conflicts"]))
        self.assertTrue(any("anime" in msg for _lv, msg in r["issues"]))


class Issue53OwnedTest(unittest.TestCase):
    """#53 落在管辖文件内的修复：chain hash_keys / 空 glsl-shaders / ~/ 与越界 warning。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "main.conf").write_text('include = "~~/inc.conf"\nvo=gpu-next\n',
                                            encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_chain_carries_included_hash_keys(self):
        (self.dir / "inc.conf").write_text("sub-color=#FFD766\n", encoding="utf-8")
        data = load_config_file(self.dir / "main.conf")
        self.assertIn("sub-color", data["chain"]["hash_keys"])
        self.assertTrue(any("没加引号的 #" in w for w in data["warnings"]))

    def test_empty_glsl_shaders_clears_chain(self):
        (self.dir / "inc.conf").write_text('glsl-shaders="~~/a.glsl"\n', encoding="utf-8")
        eff = effective_config(self.dir / "main.conf")
        self.assertEqual(eff["shaders"], ["~~/a.glsl"])
        (self.dir / "inc.conf").write_text('glsl-shaders="~~/a.glsl"\nglsl-shaders=\n',
                                           encoding="utf-8")
        eff2 = effective_config(self.dir / "main.conf")
        self.assertEqual(eff2["shaders"], [])

    def test_tilde_slash_expands_to_home(self):
        got = resolve_include_path("~/outside.conf", self.dir, self.dir)
        self.assertEqual(got, (Path.home() / "outside.conf").resolve())

    def test_tilde_tilde_traversal_warns_and_roots_still_block(self):
        outside = self.dir.parent / "outside_53.conf"
        (self.dir / "main.conf").write_text('include = "~~/../outside_53.conf"\nvo=gpu-next\n',
                                            encoding="utf-8")
        eff = effective_config(self.dir / "main.conf")
        self.assertTrue(any("越过了 ~~ 配置根目录" in w for w in eff["warnings"]))
        guarded = effective_config(self.dir / "main.conf", roots=[self.dir])
        self.assertTrue(any(m.get("blocked") for m in guarded["files"][0]["missing"]))
        self.assertEqual(len(guarded["files"]), 1)
        self.assertFalse(outside.is_file())


class Issue55Test(unittest.TestCase):
    """行尾注释 / 大小写归一化 / BOM 口径一致。"""

    def test_inline_comments_do_not_break_analysis(self):
        text = ("vo=gpu-next  # 视频输出\n"
                "hwdec=no  # 硬解关闭\n"
                "scale=bilinear  # 低画质\n"
                "interpolation=yes  # 补帧\n")
        r = analyze_config_text(text)
        values = {x["key"]: x["value"] for x in r["known"]}
        self.assertEqual(values["vo"], "gpu-next")
        self.assertEqual(values["hwdec"], "no")
        self.assertEqual(values["scale"], "bilinear")
        self.assertEqual(values["interpolation"], "yes")
        self.assertEqual(r["unknown"], [])
        joined = " ".join(r["issues"])
        self.assertIn("hwdec=no", joined)
        self.assertIn("scale=bilinear", " ".join(r["suggestions"]))
        rep = build_report(text=text, name="x.conf")
        self.assertIn("interp_no_tscale", cids(rep["conflicts"]))

    def test_case_insensitive_duplicates_and_lookup(self):
        text = "vo=gpu-next\nVO=gpu\nscale=spline36\nSCALE=spline36\n"
        r = analyze_config_text(text)
        self.assertEqual(len(r["duplicates"]), 2)
        self.assertEqual(r["unknown"], [])
        self.assertEqual(set(r["active"]), {"vo", "scale"})
        self.assertEqual({x["key"] for x in r["known"]}, {"vo", "scale"})

    def test_bom_stripped_on_direct_text_paths(self):
        text = "\ufeffvo=gpu-next\nscale=spline36\n"
        r = build_report(text=text, name="x.conf")
        self.assertEqual(r["detail"]["unknown"], [])
        self.assertEqual(r["counts"]["unknown"], 0)
        self.assertEqual(r["values"]["vo"], "gpu-next")
        a = analyze_config_text(text)
        self.assertEqual(a["unknown"], [])
        self.assertIn("vo", a["active"])
        self.assertEqual(parse_config_text(text)["values"]["vo"], "gpu-next")


class Issue56Test(unittest.TestCase):
    """报告与体检面板的评分 / 冲突 / shader 口径一致。"""

    def test_score_skips_disabled_values(self):
        base = score_active({"vo": "gpu-next", "scale": "ewa_lanczossharp"})
        for off in ("no", "false", "0", "off", ""):
            with self.subTest(off=off):
                got = score_active({"vo": "gpu-next", "scale": "ewa_lanczossharp",
                                    "interpolation": off, "deband": off})
                self.assertEqual(got, base)

    def test_report_matches_api_analyze_scores(self):
        text = ("vo=gpu-next\nscale=ewa_lanczossharp\nvideo-sync=display-resample\n"
                'glsl-shaders="~~/shaders/FSRCNNX_x2_16.glsl"\n'
                'vf=vapoursynth="~~/vs/MEMC_RIFE_NV.vpy"\n')
        rep = build_report(text=text, name="x.conf")
        panel = api_analyze({"text": text})
        self.assertTrue(panel["ok"])
        self.assertEqual(rep["scores"], panel["scores"])
        self.assertEqual(rep["overall"], panel["overall"])

    def test_report_does_not_score_disabled_options(self):
        base = build_report(text="vo=gpu-next\nscale=spline36\n")
        off = build_report(text="vo=gpu-next\nscale=spline36\ninterpolation=no\ndeband=no\n")
        self.assertEqual(base["scores"], off["scores"])
        self.assertEqual(base["overall"], off["overall"])

    def test_report_includes_append_shaders_and_their_conflicts(self):
        text = ('glsl-shader="~~/shaders/FSRCNNX_x2_16.glsl"\n'
                'glsl-shader="~~/shaders/RAVU_r4.glsl"\n')
        r = build_report(text=text, name="x.conf")
        self.assertEqual(r["shaders"], ["~~/shaders/FSRCNNX_x2_16.glsl",
                                        "~~/shaders/RAVU_r4.glsl"])
        self.assertEqual(r["counts"]["shaders"], 2)
        self.assertIn("double_upscale_shaders", cids(r["conflicts"]))


class Issue57Test(unittest.TestCase):
    """冲突规则误报：未设 cache 与单路径多家族名。"""

    def test_cache_unset_is_not_cache_no(self):
        self.assertEqual(detect_conflicts({"demuxer-max-bytes": "150MiB"}), [])
        self.assertEqual(_legacy_detect_conflicts({"demuxer-max-bytes": "150MiB"}), [])
        got = detect_conflicts({"cache": "no", "demuxer-max-bytes": "150MiB"})
        self.assertIn("cache_off_but_buffer", cids(got))

    def test_single_multi_name_shader_is_one_family(self):
        self.assertEqual(set(_shader_families(["Ani4Kv2 ArtCNN"])), {"Ani4Kv2"})
        self.assertEqual(detect_conflicts({}, ["Ani4Kv2 ArtCNN"]), [])
        self.assertEqual(_legacy_detect_conflicts({}, ["Ani4Kv2 ArtCNN"]), [])
        got = detect_conflicts({}, ["Ani4Kv2 ArtCNN", "~~/shaders/FSRCNNX_x2_16.glsl"])
        self.assertIn("double_upscale_shaders", cids(got))


if __name__ == "__main__":
    unittest.main(verbosity=2)
