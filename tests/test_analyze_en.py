"""体检报告的英文分支：英文输出里没有中文，中文分支不变（设计见 docs/engineering/i18n.md）。"""
import re
import unittest

from core.analyze import analyze_config_text
from core.i18n import set_lang

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

# 尽量多触发几条：重复键、未知键、空值、bilinear、hwdec=no、插值无 tscale、shader
SAMPLES = [
    "",
    "# only a comment\n",
    "vo=gpu\nvo=gpu-next\nhwdec=no\nscale=bilinear\ninterpolation=yes\nsub-ass-override=yes\n"
    "glsl-shaders=\"~~/shaders/a.glsl\"\nnot-a-real-option=1\ndeband=\nscreenshot-format=png\n",
    "vo=gpu-next\nhwdec=auto\nscale=ewa_lanczossharp\ncscale=ewa_lanczossharp\ndscale=mitchell\n"
    "video-sync=display-resample\ninterpolation=yes\ntscale=oversample\ndeband=yes\ncache=yes\n",
]


class AnalyzeEnTest(unittest.TestCase):
    def tearDown(self):
        set_lang(None)

    def test_english_has_no_chinese(self):
        set_lang("en")
        for text in SAMPLES:
            r = analyze_config_text(text)
            for msg in list(r["issues"]) + list(r["suggestions"]) + [r["grade"]]:
                self.assertIsNone(CJK.search(msg), msg)

    def test_chinese_unchanged(self):
        r = analyze_config_text(SAMPLES[2])
        self.assertIn("hwdec=no 表示完全禁用硬件解码，CPU 压力会明显增大。", r["issues"])
        self.assertIn(r["grade"], ("极限画质", "高画质", "均衡", "轻量"))


if __name__ == "__main__":
    unittest.main()
