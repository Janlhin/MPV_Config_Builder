"""German conflict-rule texts: all 17 rules, zero Chinese left (issue #14)."""
import re
import unittest

from core import conflicts
from core.conflicts import detect_conflicts
from core.i18n import set_lang
from tests.test_conflicts_en import CASES

CJK = re.compile(r"[\u4e00-\u9fff]")


def german_rules():
    set_lang("de")
    try:
        return [c for values, shaders, memc in CASES
                for c in detect_conflicts(values, shaders, memc)]
    finally:
        set_lang(None)


class ConflictTextsDeTest(unittest.TestCase):
    def test_cases_cover_every_rule(self):
        self.assertEqual({c["id"] for c in german_rules()},
                         {r.rid for r in conflicts._RULES})

    def test_german_has_no_chinese(self):
        for c in german_rules():
            for field in ("title", "detail", "fix"):
                self.assertTrue(c[field], (c["id"], field))
                self.assertIsNone(CJK.search(c[field]), (c["id"], field, c[field]))

    def test_german_is_not_english_copy(self):
        # 至少标题要是德语：避免「忘了加第三个参数」时静默退回英文。
        titles = " ".join(c["title"] for c in german_rules())
        for marker in ("sigmoid-upscaling und linear-upscaling", "hochskalierung",
                       "schärfe-shader", "deband ist aktiv"):
            self.assertIn(marker.lower(), titles.lower())

    def test_language_switch_does_not_mutate_chinese(self):
        before = [c for values, shaders, memc in CASES
                  for c in detect_conflicts(values, shaders, memc)]
        german_rules()
        set_lang(None)
        after = [c for values, shaders, memc in CASES
                 for c in detect_conflicts(values, shaders, memc)]
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
