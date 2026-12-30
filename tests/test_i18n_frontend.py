"""Frontend i18n data parity: zh-CN / en / de (issue #14).

The three tables are plain JS data files. This test reads them as text so it
runs with the stdlib only, without Node.js: key sets, {placeholder} sets and
the system-language priority table are all checked here. The real browser
switch/reload check lives in `tools/verify.py i18n`.
"""
import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "webui" / "static"
ENTRY = re.compile(r"^\s*'([^']+)':\s+'((?:[^'\\]|\\.)*)'", re.M)
HAN = re.compile(r"[\u4e00-\u9fff]")


def read_table(text, start, end=None):
    body = text[text.index(start) + len(start):]
    if end:
        body = body[:body.index(end)]
    out = {}
    for key, raw in ENTRY.findall(body):
        try:
            out[key] = json.loads('"' + raw + '"')
        except ValueError:                             # pragma: no cover
            out[key] = raw.replace("\\'", "'")
    return out


def holes(value):
    return set(re.findall(r"\{(\w+)\}", value))


class I18nTableParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = (STATIC / "i18n.js").read_text(encoding="utf-8")
        cls.zh = read_table(src, "'zh-CN': {", "'en': {")
        cls.en = read_table(src, "'en': {", "var current")
        cls.de = read_table((STATIC / "i18n-de.js").read_text(encoding="utf-8"),
                            "window.I18N_DE = {")

    def test_all_tables_nonempty(self):
        self.assertTrue(self.zh and self.en and self.de)

    def test_key_sets_match(self):
        self.assertEqual(set(self.zh), set(self.en))
        self.assertEqual(set(self.zh), set(self.de))

    def test_placeholders_match(self):
        for key in self.zh:
            self.assertEqual(holes(self.zh[key]), holes(self.en[key]), key)
            self.assertEqual(holes(self.zh[key]), holes(self.de[key]), key)

    def test_german_has_no_chinese_ui_text(self):
        # app.grp.* 的 key 名本身是中文（后端分类名），value 必须是德语；
        # 启动.bat 是文件名，原样保留。
        for key, value in self.de.items():
            if "启动.bat" in value:
                self.assertEqual(sorted(HAN.findall(value)), sorted(HAN.findall("启动.bat")), key)
            else:
                self.assertIsNone(HAN.search(value), (key, value))

    def test_german_names_itself(self):
        self.assertEqual(self.de["lang.name"], "Deutsch")
        self.assertEqual(self.zh["lang.name"], "中文")
        self.assertEqual(self.en["lang.name"], "English")

    def test_chooser_art_label(self):
        # #13 的静态「模式示意」改成 data-i18n 时用这个键。
        self.assertEqual(self.zh["index.art.label"], "模式示意")
        self.assertEqual(self.en["index.art.label"], "Illustration")
        self.assertEqual(self.de["index.art.label"], "Illustration")

    def test_html_i18n_attributes_all_pages(self):
        """#68：data-i18n-aria-label 等属性也要覆盖，且范围扩到全部静态页。"""
        pat = re.compile(r"data-i18n(?:-html|-title|-ph|-aria-label)?=\"([^\"]+)\"")
        bad = []
        for page in sorted(STATIC.glob("*.html")):
            for key in pat.findall(page.read_text(encoding="utf-8")):
                if key not in self.zh:
                    bad.append(f"{page.name}:{key}")
        self.assertEqual(bad, [], f"页面 data-i18n* 引用了不存在的键：{bad}")
        # 反向自检：正则确实认得出 aria-label
        self.assertIn("index.art.aria.basic", pat.findall(
            (STATIC / "index.html").read_text(encoding="utf-8")))


class SystemDetectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = (STATIC / "i18n.js").read_text(encoding="utf-8")

    def test_priority_order(self):
        m = re.search(r"var LANG_PRIORITY = (\[.*?\]);", self.src, re.S)
        self.assertTrue(m, "i18n.js 缺少 LANG_PRIORITY 表")
        table = ast.literal_eval(m.group(1))
        self.assertEqual(table, [["zh", "zh-CN"], ["de", "de"], ["en", "en"]])

    def test_saved_choice_checked_first(self):
        self.assertIn("SUPPORTED.indexOf(saved) >= 0", self.src)
        self.assertIn("else current = detectSystemLang()", self.src)

    def test_locale_prefix_matching(self):
        # detectSystemLang 必须按 LANG_PRIORITY 遍历，并用「xx」/「xx-」前缀匹配，
        # 于是 de-DE / zh-CN / en-US / fr-FR 分别落到 de / zh-CN / en / en。
        self.assertIn("l === code || l.indexOf(code + '-') === 0", self.src)

    def test_three_state_switch(self):
        m = re.search(r"var SUPPORTED = (\[.*?\]);", self.src, re.S)
        self.assertEqual(ast.literal_eval(m.group(1)), ["zh-CN", "en", "de"])
        self.assertIn("var d = window.I18N_ZH2DE || window.I18N_ZH2EN || {}", self.src)


class ScriptOrderTest(unittest.TestCase):
    def test_pages_load_german_data(self):
        pages = [p for p in STATIC.glob("*.html") if p.name != "index.html"]
        self.assertTrue(pages)
        for page in pages:
            html = page.read_text(encoding="utf-8")
            if "i18n.js" not in html:
                continue                              # 原型页等无关 HTML
            order = [html.index(s) for s in
                     ('<script src="i18n.js"></script>',
                      '<script src="i18n-de.js"></script>',
                      '<script src="i18n-zh2en.js"></script>')]
            self.assertEqual(order, sorted(order), page.name)

    def test_i18n_js_can_inject_for_index(self):
        src = (STATIC / "i18n.js").read_text(encoding="utf-8")
        self.assertIn("s.src = 'i18n-de.js'", src)
        self.assertIn("ensureGerman(function ()", src)


if __name__ == "__main__":
    unittest.main()
