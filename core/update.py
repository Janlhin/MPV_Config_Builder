# -*- coding: utf-8 -*-
"""版本检测。

两类检查：
    check_tool_update()  工具自身（需要填 TOOL_MANIFEST_URL，没有就静默跳过）
    check_lazy_update()  已安装的 mpv-lazy（对比本地记录的 tag 与最新 release）

#60：改用语义化版本比较 —— 纯数字提取会把 `rc.10` 和 `rc.2` 判成相等，
也会把更旧的 release tag 当成"有新版本"。
"""
import json
import re

from .installer import REPO, fetch_latest_release
from .net import http_fetch
from .schema import VERSION

# 发布后填这里：一个返回 {"version": "0.2.0", "url": "...", "notes": "..."} 的地址
TOOL_MANIFEST_URL = ""

_VERSION = re.compile(r"^v?(\d+(?:\.\d+)*)(?:[-._+]?([A-Za-z0-9][A-Za-z0-9._+-]*))?$", re.I)


def parse_version(text):
    """拆成 (核心数字元组, 预发布标记元组)；无法解析返回 (None, ())。

    预发布标记按 SemVer 2.0 规则编号：数字 < 字母数字，数字按数值比较
    （于是 rc.2 < rc.10），同前缀时短的小于长的。
    """
    s = str(text or "").strip()
    if not s:
        return None, ()
    if s[0] in "vV":
        s = s[1:]
    m = _VERSION.match(s)
    if not m:
        return None, ()
    core = tuple(int(x) for x in m.group(1).split("."))
    raw = m.group(2) or ""
    pre = tuple((0, int(t)) if t.isdigit() else (1, t.lower())
                for t in re.split(r"[.\-_+]", raw) if t)
    return core, pre


def version_tuple(text):
    core, _pre = parse_version(text)
    if core is None:
        return (0, 0, 0)
    nums = list(core[:3])
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def _version_key(text):
    core, pre = parse_version(text)
    if core is None:
        return None
    # 正式版 (1) > 同核心号的预发布版 (0)
    return core, 0 if pre else 1, pre


def is_newer(latest, current):
    new, old = _version_key(latest), _version_key(current)
    if new is None or old is None:
        return False
    return new > old


def check_tool_update(current=VERSION, manifest_url=TOOL_MANIFEST_URL, timeout=15):
    """有新版本返回 {'version','url','notes'}，否则返回 None。未配置地址时始终 None。"""
    if not manifest_url:
        return None
    try:
        raw = http_fetch(manifest_url, timeout).decode("utf-8", "replace")
        data = json.loads(raw)
    except Exception:
        return None
    if not isinstance(data, dict):          # body=[] / "x" / 123 不能再抛 AttributeError
        return None
    latest = str(data.get("version", "") or "").strip()
    if not latest or not is_newer(latest, current):
        return None
    url = data.get("url", "")
    notes = data.get("notes", "")
    return {"version": latest,
            "url": url if isinstance(url, str) else "",
            "notes": notes if isinstance(notes, str) else ""}


def check_lazy_update(known_tag, repo=REPO):
    """本地记录的 tag **旧于**最新 release 时返回最新 tag，否则 None。"""
    if not known_tag:
        return None
    try:
        rel = fetch_latest_release(repo)
    except Exception:
        return None
    tag = str((rel or {}).get("tag") or "").strip()
    if tag and is_newer(tag, known_tag):
        return tag
    return None

