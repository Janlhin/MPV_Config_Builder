"""uosc 说明的英文表：逐键对应中文原表，英文里不残留中文（设计见 core/uosc_en.py）。"""
import re
import unittest

from core import uosc
from core.i18n import set_lang
from core.uosc_en import GROUPS_EN, OPTIONS_EN, localize

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")


class UoscEnTest(unittest.TestCase):
    def test_every_option_and_group_has_english(self):
        self.assertEqual(set(OPTIONS_EN), {o[0] for o in uosc.OPTIONS})
        self.assertEqual(set(GROUPS_EN), {g[0] for g in uosc.GROUPS})

    def test_english_has_no_chinese(self):
        for text in list(OPTIONS_EN.values()) + [t for pair in GROUPS_EN.values() for t in pair]:
            self.assertIsNone(CJK.search(text), text)

    def test_localize_picks_language(self):
        rows, _ = uosc.parse("timeline_style=bar\nnew_key=1\n")
        data = {"rows": rows, "exists": True,
                "groups": [{"id": "timeline", "name": "⏱️ 时间轴", "desc": "x", "count": 1},
                           {"id": "unknown", "name": "❓ 未收录的键", "desc": "y", "count": 1}]}
        try:
            set_lang("en")
            en = localize({**data, "rows": [dict(r) for r in rows], "groups": [dict(g) for g in data["groups"]]})
        finally:
            set_lang(None)
        zh = localize({**data, "rows": [dict(r) for r in rows], "groups": [dict(g) for g in data["groups"]]})
        self.assertEqual(en["groups"][0]["label"], "Timeline")
        self.assertEqual(zh["groups"][0]["label"], "时间轴")
        self.assertTrue(en["rows"][0]["desc"].startswith("Timeline style"))
        self.assertEqual(zh["rows"][0]["desc"], zh["rows"][0]["zh"])


if __name__ == "__main__":
    unittest.main()
