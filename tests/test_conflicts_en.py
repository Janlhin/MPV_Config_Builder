"""体检规则的英文文案：lang=en 时 17 条规则都给英文，中文分支不受影响（快照测试另外守着）。"""
import re
import unittest

from core import conflicts
from core.conflicts import detect_conflicts
from core.i18n import set_lang

CJK = re.compile(r"[　-〿一-鿿＀-￯]")

# 三组输入合起来触发全部规则（有几条互斥，所以拆开）
CASES = [
    ({"sigmoid-upscaling": "yes", "linear-upscaling": "yes", "interpolation": "yes",
      "video-sync": "audio", "deband": "yes", "deband-iterations": "0",
      "icc-profile": "x.icc", "target-prim": "bt.709", "icc-profile-auto": "yes",
      "tone-mapping": "hable", "vo": "gpu", "target-contrast": "1000",
      "cache": "no", "demuxer-max-bytes": "100MiB"},
     ["~~/shaders/Adaptive_sharpen.glsl", "~~/shaders/FSRCNNX_x2_8.glsl",
      "~~/shaders/Anime4K_Upscale_CNN_x2_M.glsl"],
     "~~/vs/MEMC_RIFE_NV.vpy"),
    ({"linear-upscaling": "yes", "interpolation": "yes", "video-sync": "display-resample",
      "deband": "yes", "deband-iterations": "6", "vo": "gpu-next", "sharpen": "1"},
     ["~~/shaders/FSRCNNX_x2_8.glsl"], "~~/vs/SR_ESRGAN.vpy"),
    ({"deband": "yes", "deband-iterations": "3", "deband-range": "40"}, [], ""),
]


def _all(lang):
    set_lang(lang)
    try:
        return [c for v, s, m in CASES for c in detect_conflicts(v, s, m)]
    finally:
        set_lang(None)


class ConflictTextsEnTest(unittest.TestCase):
    def test_cases_cover_every_rule(self):
        self.assertEqual({c["id"] for c in _all(None)}, {r.rid for r in conflicts._RULES})

    def test_english_has_no_chinese(self):
        for c in _all("en"):
            for field in ("title", "detail", "fix"):
                self.assertTrue(c[field], (c["id"], field))
                self.assertIsNone(CJK.search(c[field]), (c["id"], field, c[field]))

    def test_chinese_is_unchanged_by_language_switch(self):
        before = _all(None)
        _all("en")
        self.assertEqual(_all(None), before)


if __name__ == "__main__":
    unittest.main()
