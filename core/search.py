# -*- coding: utf-8 -*-
"""统一搜索：一份关键词，四类东西一起找。

四类 = 配置项（813 项选项库）/ uosc 选项 / 当前键位表 / 目标目录里的脚本。
只做「找」，不做「改」；每条结果带上它属于哪个页面，界面据此给跳转提示。

为什么放核心层而不是界面里：键位要从目标目录读、选项库要查缓存，
这些都是有 I/O 的活；界面只负责把结果画出来。
"""
from pathlib import Path

from . import keys, loader, options_db, uosc, uosc_en
from .i18n import T, get_lang

LIMIT_PER_GROUP = 8


def _hit(text, needle):
    return needle in str(text or "").lower()


def _uosc_text(key, meta):
    """按当前语言取 uosc 项的标题与分组名（de → en → zh，#58）。"""
    en = get_lang() in ("en", "de")
    title = uosc_en.OPTIONS_EN.get(key, meta.get("zh", "")) if en else meta.get("zh", "")
    group = (uosc_en.GROUPS_EN.get(meta["group"], (uosc.GROUP_LABEL.get(meta["group"], ""),))[0]
             if en else uosc.GROUP_LABEL.get(meta["group"], ""))
    return title, group


def _options(needle):
    db = options_db.load_db()
    hits = options_db.search(db, needle, limit=LIMIT_PER_GROUP)
    items = []
    for e in hits:
        title, desc = options_db.option_title_detail(e)
        items.append({
            "key": e.get("key", ""),
            "title": title or e.get("key", ""),
            "detail": (desc or "")[:120],
            "page": "expert",
            "page_label": T("完全体", "Expert", "Experte"),
            "copy": e.get("key", ""),
        })
    return items


def _uosc(needle):
    items = []
    for key, meta in uosc.META.items():
        title, group = _uosc_text(key, meta)
        if _hit(key, needle) or _hit(title, needle) or _hit(meta.get("zh", ""), needle):
            default = meta["default"] or T("（空）", "(empty)", "(leer)")
            items.append({
                "key": key,
                "title": title,
                "detail": f"{T('默认', 'Default', 'Standard')} {default} · {group}",
                "page": "expert",
                "page_label": T("完全体 → uosc 设置", "Expert → uosc settings",
                                "Experte → uosc-Einstellungen"),
                "copy": key,
            })
        if len(items) >= LIMIT_PER_GROUP:
            break
    return items


def _keybinds(target, needle, roots=None):
    if not target:
        return []
    try:
        info = keys.load_keymap(target, roots=roots)
    except Exception:
        return []
    items = []
    files = info.get("files") or []
    rows = []
    for f in files:
        if f.get("active"):
            rows = f.get("rows") or []
            break
    if not rows and files:
        rows = files[0].get("rows") or []
    for row in rows:
        if row.get("kind") != "bind" or not row.get("enabled", True):
            continue
        if _hit(row.get("key"), needle) or _hit(row.get("cmd"), needle) \
                or _hit(row.get("comment"), needle):
            items.append({
                "key": row.get("key", ""),
                "title": row.get("desc") or row.get("comment") or row.get("cmd", ""),
                "detail": row.get("cmd", ""),
                "page": "keys",
                "page_label": T("快捷键", "Keybindings", "Tastenkürzel"),
                "copy": row.get("key", ""),
            })
        if len(items) >= LIMIT_PER_GROUP:
            break
    return items


def _scripts(target, needle, roots=None):
    if not target:
        return []
    base = Path(target)
    items = []
    sep = T("：", ": ", ": ")
    for sub, label in (("scripts", T("脚本", "Scripts", "Skripte")),
                       ("script-opts", T("脚本配置", "Script options", "Skriptoptionen"))):
        d = base / sub
        if not loader._inside_roots(d, roots) or not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if not loader._inside_roots(p, roots):
                continue
            if not p.is_file() or not _hit(p.name, needle):
                continue
            items.append({
                "key": p.name,
                "title": f"{label}{sep}{p.name}",
                "detail": str(p),
                "page": "downloads",
                "page_label": T("下载中心", "Downloads", "Downloads"),
                "copy": str(p),
            })
            if len(items) >= LIMIT_PER_GROUP:
                return items
    return items


def search(target, keyword, roots=None):
    """按关键词搜四类内容，返回 {ok, q, total, groups}。

    `roots` 给定时，键位与脚本结果都限制在白名单目录内（roots=None 兼容旧调用）。
    """
    q = str(keyword or "").strip()
    if not q:
        return {"ok": False, "detail": T(
            "输入几个字再搜（键名、中文说明、键位都行）",
            "Enter a keyword (option name, description or keybind)",
            "Suchbegriff eingeben (Option, Beschreibung oder Tastenkürzel)")}
    needle = q.lower()
    groups = []
    for gid, name, fn in (
        ("options", T("📖 配置项", "📖 Options", "📖 Optionen"), lambda: _options(needle)),
        ("uosc", "🎛️ uosc", lambda: _uosc(needle)),
        ("keys", T("⌨️ 键位", "⌨️ Keybindings", "⌨️ Tastenkürzel"),
         lambda: _keybinds(target, needle, roots=roots)),
        ("scripts", T("📦 脚本", "📦 Scripts", "📦 Skripte"),
         lambda: _scripts(target, needle, roots=roots)),
    ):
        items = fn()
        if items:
            groups.append({"id": gid, "name": name, "items": items})
    total = sum(len(g["items"]) for g in groups)
    return {"ok": True, "q": q, "total": total, "groups": groups,
            "target": str(target or "")}
