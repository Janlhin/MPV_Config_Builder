# -*- coding: utf-8 -*-
"""前端不许绕过 API 层直连 HTTP（W-4 第③步的结构性防线）。

## 为什么需要这条测试

第③步把传输换成 stdio 之后，**页面里任何一处 `fetch('/api/...')` 都会在
外壳（Tauri）下静默失效** —— 因为 stdio 模式下根本没有 HTTP 服务。
而这种错**在浏览器里开发时完全看不出来**（浏览器下 fetch 照样通）。

实测：改传输时有 4 处直连被漏掉 ——
`index.html`（status）、`state.js`（catalog）、`expert.html`（db/options）、
`guide.html`（guide）。是 `tools/verify.py stdio`（真浏览器 + 真 stdio 后端）
逮出来的。但那个脚本要本机有 Edge/Chrome，不是每次都会跑。

所以这里补一条**零依赖的静态检查**：解析源码里所有 `fetch(...)` /
`XMLHttpRequest.open(...)` 的调用目标（含变量赋值、字符串拼接、模板串、
XHR），看它是否指向 `/api/`。它不需要浏览器、不需要起服务，跑测试就会带上。

## 为什么只拦 `/api/` 而不拦所有 fetch

`api.js` 自己**必须**用 fetch（HTTP 模式就是它的实现）。所以规则是：
**除了 `api.js`（传输层本身），任何地方都不许直接请求 `/api/`。**
只查 `/api/` 前缀，别的一律不管 —— 判据窄一点才不会变成"天天误报然后被无视"。

#66：旧版只搜 `fetch\\(\\s*['`"]/api/`，变量拼串
（`const u="/api/"+"status"; return fetch(u);`）和 XHR 都能绕过。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "webui" / "static"

# 传输层自己：它就是干这个的
ALLOWED = {"api.js"}

# 旧形状（保留自检用）
PATTERN = re.compile(r"""fetch\(\s*[`'"]/api/""")

# 排除掉注释行 —— 我在几处改动里写了「不要直接 fetch」的注释，
# 里面带着这个形状的字样（比如 state.js 那句"不能直接 fetch"）。
COMMENT_LINE = re.compile(r"^\s*(//|/\*|\*|<!--)")

# 调用入口：fetch(...) 与 XMLHttpRequest 的 .open(...)
CALL_RE = re.compile(r"\b(?:fetch|\.open)\s*\(")
# 可被静态求值的变量声明：const / let / var NAME = expr;
DECL_RE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([^;\n]+)")


def strip_comments(src):
    """去掉 JS // 与 /* */ 注释，保留字符串/模板字面量里的文本。

    逐字符扫描，避免把 `'http://...'` 里的 // 当成注释。
    """
    out = []
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        if ch in ("'", '"', "`"):
            q = ch
            out.append(ch)
            i += 1
            while i < n:
                c = src[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    out.append(src[i + 1])
                    i += 2
                    continue
                i += 1
                if c == q:
                    break
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            if j < 0:
                break
            out.append("\n")
            i = j + 1
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                break
            out.append("\n" * src[i:j].count("\n"))
            i = j + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _literal(text):
    """把单个 JS 字符串字面量解码成 Python str；不是字面量返回 None。"""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        body = text[1:-1]
        try:
            return bytes(body, "utf-8").decode("unicode_escape")
        except (UnicodeDecodeError, ValueError):
            return body
    if len(text) >= 2 and text[0] == text[-1] == "`":
        # 模板串：只取第一个 ${ 之前的静态前缀（后面可能是表达式）
        body = text[1:-1]
        cut = body.find("${")
        return body if cut < 0 else body[:cut]
    return None


def _split_concat(expr):
    """按顶层 `+` 切表达式（跳过括号/字符串内部）。"""
    parts, cur, depth, i, n = [], [], 0, 0, len(expr)
    quote = None
    while i < n:
        c = expr[i]
        if quote:
            cur.append(c)
            if c == "\\" and i + 1 < n:
                cur.append(expr[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if c in ("'", '"', "`"):
            quote = c
            cur.append(c)
        elif c in "([{":
            depth += 1
            cur.append(c)
        elif c in ")]}":
            depth -= 1
            cur.append(c)
        elif c == "+" and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    parts.append("".join(cur))
    return parts


def _static_prefix(expr, decls, seen=frozenset()):
    """尽力求出表达式的静态字符串前缀；无法完全确定时返回已知前缀或 None。"""
    expr = expr.strip()
    if not expr:
        return None
    lit = _literal(expr)
    if lit is not None:
        return lit
    # 纯标识符 → 查声明表
    if re.fullmatch(r"[A-Za-z_$][\w$]*", expr):
        if expr in decls and expr not in seen:
            return _static_prefix(decls[expr], decls, seen | {expr})
        return None
    parts = _split_concat(expr)
    if len(parts) > 1:
        acc = []
        for p in parts:
            v = _static_prefix(p, decls, seen)
            if v is None:
                break
            acc.append(v)
        if acc:
            return "".join(acc)
    return None


def _call_args(src, pos):
    """取 `pos` 处左括号对应的整个调用参数串（按括号深度配对）。"""
    assert src[pos] == "("
    depth, quote, i, n = 0, None, pos, len(src)
    while i < n:
        c = src[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in ("'", '"', "`"):
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return src[pos + 1:i]
        i += 1
    return ""


def _top_level_args(argstr):
    """按顶层逗号拆调用参数。"""
    args, cur, depth, quote, i, n = [], [], 0, None, 0, len(argstr)
    while i < n:
        c = argstr[i]
        if quote:
            cur.append(c)
            if c == "\\" and i + 1 < n:
                cur.append(argstr[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if c in ("'", '"', "`"):
            quote = c
            cur.append(c)
        elif c in "([{":
            depth += 1
            cur.append(c)
        elif c in ")]}":
            depth -= 1
            cur.append(c)
        elif c == "," and depth == 0:
            args.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    args.append("".join(cur))
    return args


def find_direct_api_calls(text):
    """返回源码里所有绕过 API 层直连 `/api/...` 的调用描述列表。"""
    code = strip_comments(text)
    decls = {m.group(1): m.group(2) for m in DECL_RE.finditer(code)}
    offenders = []
    for m in CALL_RE.finditer(code):
        argstr = _call_args(code, m.end() - 1)
        args = _top_level_args(argstr)
        is_fetch = m.group(0).lstrip().startswith("fetch")
        idx = 0 if is_fetch else 1        # fetch(url, ...) / xhr.open(method, url, ...)
        if len(args) <= idx:
            continue
        prefix = _static_prefix(args[idx], decls)
        if prefix is not None and prefix.startswith("/api/"):
            line = code[:m.start()].count("\n") + 1
            offenders.append(f"第 {line} 行 {m.group(0).strip()}{argstr[:80]}) → {prefix!r}")
    return offenders


class NoDirectApiFetchTest(unittest.TestCase):
    def test_pages_do_not_fetch_api_directly(self):
        offenders = []
        for f in sorted(list(STATIC.glob("*.js")) + list(STATIC.glob("*.html"))):
            if f.name in ALLOWED:
                continue
            src = f.read_text(encoding="utf-8")
            for hit in find_direct_api_calls(src):
                offenders.append(f"{f.name}:{hit}")
        if offenders:
            self.fail(
                "有代码绕过 API 层直连 `/api/...` —— 这在外壳的 stdio "
                "通道下会静默失效（那种模式下没有 HTTP 服务）。请改用 API.xxx()：\n  "
                + "\n  ".join(offenders))

    def test_allowlist_file_still_uses_fetch(self):
        """反向验证：规则不是把 api.js 整个排除掉就完事 —— HTTP 模式仍要能用。

        如果哪天 api.js 里连 fetch 都没有了，这条会红，提醒我这条 allowlist
        已经失去意义（说明传输层被换掉了，规则也该跟着改）。
        """
        src = (STATIC / "api.js").read_text(encoding="utf-8")
        self.assertIn("fetch(", src, "api.js 里居然没有 fetch —— HTTP 传输是不是被删了？")

    def test_the_guard_actually_matches_this_shape(self):
        """自检：防线确实认得出我们要拦的写法（含 #66 的变量拼串与 XHR 绕过）。"""
        samples = (
            "const r = await fetch('/api/status')",
            'await fetch("/api/keys?target=x")',
            "fetch(`/api/guide?doc=${d}`)",
            'const u="/api/"+"status"; return fetch(u);',
            "let p = '/api/'; p += 'presets'; fetch(p);",
            "const xhr = new XMLHttpRequest(); xhr.open('GET', '/api/status');",
            "const u = '/api/' + 'backups'; xhr.open('POST', u, true);",
            "function go(url) { return fetch('/api/' + url); }",
        )
        for sample in samples:
            self.assertTrue(find_direct_api_calls(sample), f"没认出来：{sample}")
        # 负样本：非 /api 的 fetch 与注释不该被拦
        for sample in ("fetch('https://example.com/x')",
                       "fetch('/__bridge__')",
                       "fetch('data.json')",
                       "// 别直接 fetch('/api/status')",
                       "const u = '/__bridge__'; fetch(u);"):
            self.assertEqual(find_direct_api_calls(sample), [], f"误报：{sample}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
