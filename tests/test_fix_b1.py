# -*- coding: utf-8 -*-
"""前端修复 B1 的静态守护（issues #45 #46 #62 #63 及 #68 前端部分）。

这些检查只用标准库，钉住「改完容易悄悄烂掉」的结构约束：
编译产物与 TS/SCSS 同步、LF 行尾、i18n 键引用、CSS 变量与对比度、
外链 rel、键盘可达性、离线面板与目录选择 handler。
行为级复现（jsdom + fetch 桩）见临时目录的验证脚本，不进仓库测试套件。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "webui" / "static"
TS = ROOT / "webui" / "src" / "ts"
SCSS = ROOT / "webui" / "src" / "scss"

I18N_ENTRY = re.compile(r"^\s*'([^']+)':\s+'", re.M)


def i18n_keys():
    src = (STATIC / "i18n.js").read_text(encoding="utf-8")
    body = src[src.index("'zh-CN': {"):src.index("var current")]
    return set(I18N_ENTRY.findall(body))


def contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]
    hi, lo = sorted([lum(a), lum(b)], reverse=True)
    return (hi + .05) / (lo + .05)


class FixB1StaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = i18n_keys()

    def test_lf_line_endings_on_owned_files(self):
        owned = list(TS.rglob("*.ts")) + list(SCSS.glob("*.scss")) + \
            list(STATIC.glob("*.js")) + list(STATIC.glob("*.html")) + list(STATIC.glob("*.css"))
        bad = [str(p.relative_to(ROOT)) for p in owned if b"\r\n" in p.read_bytes()]
        self.assertEqual(bad, [], f"LF 红线：这些文件含 CRLF：{bad}")

    def test_no_direct_fetch_api_outside_api_js(self):
        pat = re.compile(r"""fetch\(\s*[`'"]/api/""")
        bad = []
        for p in sorted(list(STATIC.glob("*.js")) + list(STATIC.glob("*.html"))):
            if p.name == "api.js":
                continue
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if re.match(r"^\s*(//|/\*|\*|<!--)", line):
                    continue
                if pat.search(line):
                    bad.append(f"{p.name}:{i}")
        self.assertEqual(bad, [], f"不许绕过 API 层直连 /api/：{bad}")

    def test_i18n_literal_keys_exist(self):
        bad = []
        for p in sorted(list(STATIC.glob("*.html")) + list(TS.glob("*.ts"))):
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                for m in re.finditer(r"(?:\bI18N\.t|\bTXT|\bSBT|\bL)\(\s*'([a-zA-Z0-9_.-]+)'", line):
                    key = m.group(1)
                    if m.group(0).startswith("L("):
                        key = "app." + key          # app.ts 的 L() 统一加 app. 前缀
                    if key.endswith(".") or "." not in key:
                        continue                     # 动态前缀拼接
                    if key not in self.keys:
                        bad.append(f"{p.name}:{i}:{key}")
        self.assertEqual(bad, [], f"未知 i18n 键：{bad}")

    def test_i18n_key_decl_is_strict(self):
        src = (TS / "types" / "i18n-keys.d.ts").read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
        self.assertNotIn("(string & {})", code, "i18n-keys.d.ts 不得放宽为任意字符串")
        self.assertIn("`app.${string}`", code)
        self.assertNotIn("`st.${string}`", code, "st.* 通配会让固定键检查失效")

    def test_external_links_have_noopener(self):
        bad = []
        for p in sorted(STATIC.glob("*.html")):
            lines = p.read_text(encoding="utf-8").splitlines()
            for i, line in enumerate(lines, 1):
                if 'target="_blank"' in line and 'rel="noopener"' not in line:
                    window = " ".join(lines[i - 1:i + 2])
                    if 'rel="noopener"' not in window:
                        bad.append(f"{p.name}:{i}")
        self.assertEqual(bad, [], f"外链缺 rel=noopener：{bad}")

    def test_no_undefined_css_variables(self):
        for name in ("style.css", "app.css"):
            txt = (STATIC / name).read_text(encoding="utf-8")
            defs = set(re.findall(r"(--[a-z0-9-]+)\s*:", txt))
            uses = set(re.findall(r"var\(\s*(--[a-z0-9-]+)", txt))
            self.assertEqual(sorted(uses - defs), [], f"{name} 有未定义 CSS 变量")

    def test_light_theme_status_colors_contrast(self):
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        block = css[css.index(":root[data-theme=light]"):css.index(":root[data-theme=light]") + 700]
        found = dict(re.findall(r"--(ok|warn|danger):\s*(#[0-9a-fA-F]{6})", block))
        self.assertEqual(set(found), {"ok", "warn", "danger"}, "浅色主题漏定义状态色")
        for k, col in found.items():
            self.assertGreaterEqual(contrast(col, "#ffffff"), 4.5, f"--{k} 在白底上对比度不足")
            self.assertGreaterEqual(contrast(col, "#f4f6fb"), 4.5, f"--{k} 在浅灰底上对比度不足")

    def test_pickdir_bound_on_all_legacy_pages(self):
        for name in ("advanced.html", "expert.html", "analyze.html", "downloads.html", "keys.html"):
            txt = (STATIC / name).read_text(encoding="utf-8")
            self.assertIsNotNone(
                re.search(r"(?:pd|el\('pickDir'\)|document\.getElementById\('pickDir'\))\.onclick\s*=\s*\(\)\s*=>\s*promptTarget\(\)", txt),
                f"{name} 未绑定 #pickDir -> promptTarget()")
        # state.js 的公共兜底绑定
        self.assertIn("function initPickDir()", (TS / "state.ts").read_text(encoding="utf-8"))

    def test_offline_panel_and_retry(self):
        app = (TS / "app.ts").read_text(encoding="utf-8")
        self.assertIn("function showBootError", app)
        self.assertIn("data-act=\"boot-retry\"", app)
        self.assertIn("status.offline", app)
        self.assertIn("status.retry", app)
        api = (TS / "api.ts").read_text(encoding="utf-8")
        self.assertIn("initBackendWatch();", api)
        self.assertIn(".offline-banner", (SCSS / "app.scss").read_text(encoding="utf-8"))

    def test_robustness_guards_present(self):
        app = (TS / "app.ts").read_text(encoding="utf-8")
        api = (TS / "api.ts").read_text(encoding="utf-8")
        state = (TS / "state.ts").read_text(encoding="utf-8")
        self.assertIn("!Array.isArray(v)", app, "localStorage 结构校验")
        self.assertIn("let saveBusy = false", app, "保存并发锁")
        self.assertIn("let previewSeq = 0", state, "预览请求序号")
        self.assertIn("let applyBusy = false", state, "写入并发锁")
        self.assertIn("sub.style.fontFamily = safeFont", state, "字体 CSSOM 赋值")
        self.assertIn("const IS_STATIC_HOST", api, "静态模式宿主判定")
        self.assertIn("let gsearchSeq = 0", api, "全站搜索序号")
        self.assertNotIn("@ts-ignore: 历史遗留的同名函数", api, "重复的 copyText 应已合并")

    def test_html_fixes(self):
        basic = (STATIC / "basic.html").read_text(encoding="utf-8")
        self.assertNotIn("onclick=\"toast('一键安装目前只在旧版界面里", basic)
        self.assertIn("I18N.t('basic.p1Sub')", basic)
        self.assertEqual(len(re.findall(r'class="pick[^"]*"[^>]*aria-pressed=', basic)), 7)
        self.assertIn("<button type=\"button\" class=\"pick", basic)
        guide = (STATIC / "guide.html").read_text(encoding="utf-8")
        self.assertIn("I18N.lang() !== 'zh-CN'", guide)
        adv = (STATIC / "advanced.html").read_text(encoding="utf-8")
        self.assertIn("!Array.isArray(ps)", adv)
        self.assertIn("try { hash = decodeURIComponent(hash); }", adv)
        expert = (STATIC / "expert.html").read_text(encoding="utf-8")
        self.assertIn('data-i18n-html="ex.customNote"', expert)
        self.assertIn("function paintCustomNote()", expert)
        self.assertIn("if (bk) bk.onclick = loadBackups;", expert)

    def test_poll_has_retry_and_bound(self):
        dl = (STATIC / "app-downloads.js").read_text(encoding="utf-8")
        self.assertIn("let fails = 0", dl)
        self.assertIn("if (fails >= 3)", dl)
        sh = (STATIC / "app-shaders.js").read_text(encoding="utf-8")
        self.assertIn("i < 120", sh)
        app = (TS / "app.ts").read_text(encoding="utf-8")
        self.assertIn("i < 120", app)


if __name__ == "__main__":
    unittest.main(verbosity=2)
