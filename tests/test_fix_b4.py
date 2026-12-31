# -*- coding: utf-8 -*-
"""B4 定向回归：#51 选项库英文说明、#67 文档数字与路径、#68 i18n 词典。"""
from __future__ import annotations

import hashlib
import json
import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mpv_options_zh.json"
STATIC = ROOT / "webui" / "static"


def _js_entries(text: str, start_marker: str) -> list[tuple[str, str]]:
    """解析扁平 JS 对象字面量里的 string: string 条目（跳过注释与字符串）。"""
    text = text[text.index(start_marker) + len(start_marker):]
    i = text.index("{") + 1
    n = len(text)
    pairs: list[tuple[str, str]] = []
    depth = 1
    while i < n and depth:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == "{":
            depth += 1
            i += 1
            continue
        if c == "}":
            depth -= 1
            i += 1
            continue
        if c not in ("'", '"'):
            i += 1
            continue
        q = c
        j = i + 1
        while j < n:
            if text[j] == "\\":
                j += 2
                continue
            if text[j] == q:
                break
            j += 1
        key = text[i + 1:j]
        k = j + 1
        m = re.match(r"\s*:\s*", text[k:])
        if not m:
            i = k
            continue
        s2 = k + m.end()
        if s2 >= n or text[s2] not in ("'", '"'):
            i = s2
            continue
        q2 = text[s2]
        p = s2 + 1
        buf: list[str] = []
        while p < n:
            if text[p] == "\\":
                buf.append(text[p:p + 2])
                p += 2
                continue
            if text[p] == q2:
                break
            buf.append(text[p])
            p += 1
        pairs.append((key, "".join(buf)))
        i = p + 1
    return pairs


def _i18n_tables() -> dict[str, dict[str, str]]:
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    d0 = i18n.index("var DICT = {")
    block = i18n[d0:i18n.index("\n  };", d0)]
    zh_at = re.search(r"^\s*'zh-CN'\s*:\s*\{", block, re.M).start()
    en_at = re.search(r"^\s*'en'\s*:\s*\{", block, re.M).start()
    return {
        "zh-CN": dict(_js_entries(block[zh_at:], "")),
        "en": dict(_js_entries(block[en_at:], "")),
        "de": dict(_js_entries((STATIC / "i18n-de.js").read_text(encoding="utf-8"),
                               "window.I18N_DE =")),
    }


class FixB4DataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = json.loads(DB_PATH.read_text(encoding="utf-8"))

    def test_en_desc_clean_of_cjk_period_and_rst_backticks(self):
        bad = []
        for key, item in self.db["options"].items():
            s = item.get("en_desc", "")
            if "。" in s or "`" in s:
                bad.append(f"{key}: CJK 句号/RST 反引号")
            if re.search(r"(?<=[.!?])(?=[A-Z])", s):
                bad.append(f"{key}: 句末缺空格")
        self.assertEqual(bad, [], bad[:10])

    def test_meta_counts_match_options(self):
        opts = self.db["options"]
        meta = self.db["meta"]
        self.assertEqual(meta["count"], len(opts))
        self.assertEqual(meta["with_zh"], sum(1 for v in opts.values() if v.get("zh_desc")))
        self.assertEqual(meta["with_en"], sum(1 for v in opts.values() if v.get("en_desc")))
        from core.options_db import load_db
        live = load_db()
        self.assertEqual(live["meta"]["count"], 813)
        self.assertEqual(live["meta"]["with_zh"], 715)
        self.assertEqual(live["meta"]["with_en"], 789)
        self.assertEqual(live["meta"]["filtered"], 16)

    def test_zh_desc_misattributions_removed(self):
        o = self.db["options"]
        self.assertNotIn("（默认： yes）", o["ordered-chapters-files"]["zh_desc"])
        self.assertIn("将给定文件作为播放列表加载", o["ordered-chapters-files"]["zh_desc"])
        self.assertNotIn("--cdda-", o["bluray-device"]["zh_desc"])
        self.assertNotIn("您也可以使用--target-g", o["target-trc"]["zh_desc"])
        self.assertNotIn("--sub-filter-regex-...=...",
                         o["sub-filter-sdh-enclosures"]["zh_desc"])

    def test_defaults_consistent_with_descriptions(self):
        o = self.db["options"]
        self.assertIn("（默认： no）", o["opengl-early-flush"]["zh_desc"])
        self.assertIn("(default: no)", o["opengl-early-flush"]["en_desc"])
        self.assertIn("默认：lanczos", o["sws-scaler"]["zh_desc"])
        self.assertIn("Default: lanczos.", o["sws-scaler"]["en_desc"])
        self.assertIn("默认值为 auto", o["hdr-reference-white"]["zh_desc"])
        self.assertNotIn("100（默认值）", o["hdr-peak-percentile"]["zh_desc"])
        self.assertNotIn("100 (default)", o["hdr-peak-percentile"]["en_desc"])
        self.assertIn("（默认： 6）", o["hwdec-extra-frames"]["zh_desc"])
        self.assertIn("(default: 6)", o["hwdec-extra-frames"]["en_desc"])

    def test_compliance_hashes_match_shipped_files(self):
        sums = (ROOT / "docs" / "compliance" / "SHA256SUMS").read_text(encoding="utf-8")
        lines = [ln for ln in sums.splitlines() if ln and not ln.startswith("#")]
        self.assertEqual(len(lines), 6)
        for ln in lines:
            digest, rel = ln.split("  ", 1)
            rel = rel.split("  #", 1)[0]
            self.assertEqual(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(),
                             digest, rel)


class FixB4I18nTest(unittest.TestCase):
    def test_no_duplicate_keys(self):
        i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
        d0 = i18n.index("var DICT = {")
        block = i18n[d0:i18n.index("\n  };", d0)]
        zh_at = re.search(r"^\s*'zh-CN'\s*:\s*\{", block, re.M).start()
        en_at = re.search(r"^\s*'en'\s*:\s*\{", block, re.M).start()
        sources = {
            "i18n.js/zh-CN": _js_entries(block[zh_at:], ""),
            "i18n.js/en": _js_entries(block[en_at:], ""),
            "i18n-de.js": _js_entries((STATIC / "i18n-de.js").read_text(encoding="utf-8"),
                                      "window.I18N_DE ="),
            "i18n-zh2en.js": _js_entries((STATIC / "i18n-zh2en.js").read_text(encoding="utf-8"),
                                         "window.I18N_ZH2EN ="),
        }
        for name, pairs in sources.items():
            counts = Counter(k for k, _ in pairs)
            self.assertEqual([k for k, v in counts.items() if v > 1], [], name)

    def test_three_language_keysets_and_placeholders(self):
        tables = _i18n_tables()
        self.assertEqual(len(tables["zh-CN"]), 941)
        self.assertEqual(set(tables["zh-CN"]), set(tables["en"]))
        self.assertEqual(set(tables["zh-CN"]), set(tables["de"]))
        ph = lambda s: set(re.findall(r"\{\w+\}", s))
        for key, zh in tables["zh-CN"].items():
            self.assertEqual(ph(zh), ph(tables["en"][key]), key + " zh/en")
            self.assertEqual(ph(zh), ph(tables["de"][key]), key + " zh/de")


class FixB4DocsTest(unittest.TestCase):
    def test_live_numbers_and_paths(self):
        def read(p):
            return (ROOT / p).read_text(encoding="utf-8")

        from webui import api
        routes = len(api.ROUTES_GET) + len(api.ROUTES_QUERY) + len(api.ROUTES_POST)
        pages = len(list((STATIC).glob("*.html")))
        modules = len([p for p in (ROOT / "core").glob("*.py") if p.name != "__init__.py"])
        self.assertEqual((pages, modules), (10, 31))

        zh_road = read("docs/user/zh-CN/roadmap.md")
        en_road = read("docs/user/en/roadmap.md")
        self.assertIn("**715 条带中文说明**（原始 727 条", zh_road)
        self.assertIn("**715 have Chinese descriptions** (727 originally", en_road)
        self.assertIn(f"{routes} 接口不动", zh_road)
        self.assertIn(f"{routes} endpoints alone", en_road)
        self.assertIn("十个页面各能干什么", zh_road)
        self.assertIn("What Each of the Ten Pages Does", en_road)

        self.assertIn("中 / 英 / 德三套", read("docs/user/zh-CN/README.md"))
        self.assertIn("813 个可写进配置的选项", read("docs/user/zh-CN/getting-started.md"))
        self.assertIn("813 config-writable options", read("docs/user/en/getting-started.md"))
        self.assertIn("tauri/src-tauri/Cargo.lock", read("AGENTS.md"))
        self.assertIn("(i18n.md)", read("docs/engineering/goal-first-ui.md"))
        self.assertIn("en_desc", read("docs/compliance/NOTICE.txt"))
        self.assertTrue((ROOT / "docs" / "README.zh-CN.md").is_file())


if __name__ == "__main__":
    unittest.main()
