"""mpv.conf 解析与分析。"""
from pathlib import Path
import re

from .loader import parse_config_text
from .schema import (COMMON_OPTIONS, PARAMS, SHADER_OPTION_KEYS, db_known_keys,
                     get_param_meta, strip_inline_comment)
from .score import score_active, overall_score, grade_of
from .i18n import T

SECTION_RE = re.compile(r"^\[(?P<name>[^\]]+)\]\s*$")
INCLUDE_KEYS = ("include", "include-append")
PROFILE_META = ("profile-desc", "profile-cond", "profile-restore")

# 全量选项数据库里的键：用来区分「标准选项但没做界面」和「真的不认识」
DB_KEYS = db_known_keys()


def active_values_from_parsed(data):
    """从 loader 的解析结果构造给 `score_active` 的 `{key: value}`。

    体检面板（webui/server.py:api_analyze）与体检报告（core/report.py）共用这一套
    口径：全局生效选项 + `shader:<stem>` + `memc:<stem>`；显式关掉的值由
    `score_active` 跳过。
    """
    out = {}
    for key, val in (data.get("values") or {}).items():
        if str(val).strip():
            out[str(key).lower()] = val
    for path in (data.get("shaders") or []):
        if str(path).strip():
            out.setdefault("shader:" + Path(str(path)).stem, "yes")
    for path in (data.get("shader_appends") or []):
        if str(path).strip():
            out.setdefault("shader:" + Path(str(path)).stem, "yes")
    if data.get("memc"):
        out["memc:" + Path(str(data["memc"])).stem] = "yes"
    return out


def analyze_config_text(text):
    """解析一段 mpv.conf 文本并返回分析结果（纯函数，可独立测试）。

    只统计**全局区**的选项：
      · `[name]` 小节里的内容属于 profile，单独收集，不参与评分与未知项统计
      · `include` 是文件引用而不是选项，单独收集，不算「重复」也不算「不认识」
    """
    # issue #55：直传文本可能带 UTF-8 BOM，不剥掉会让首行键名变成 "\ufeffvo"
    lines = str(text).lstrip("\ufeff").splitlines()
    parsed = []
    comment_count = 0
    empty_count = 0
    includes = []
    profiles = []                 # [{name, keys: [(no, k, v)], desc, cond}]
    current = None
    for no, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s:
            empty_count += 1
            continue
        if s.startswith("#") or s.startswith(";"):
            comment_count += 1
            continue
        sec = SECTION_RE.match(s)
        if sec:
            current = {"name": sec.group("name").strip(), "keys": [],
                       "desc": "", "cond": ""}
            profiles.append(current)
            continue
        if s.startswith("--"):
            s = s[2:]
        if "=" in s:
            k, v = s.split("=", 1)
            k = k.strip()
            # issue #55：与 loader / 冲突检测共用同一套行尾注释剥离规则
            v = strip_inline_comment(v)
        else:
            k = s
            v = "yes"
        if not k:
            continue
        lk = k.lower()
        if lk in INCLUDE_KEYS:
            includes.append(v.strip().strip('"').strip("'"))
            continue
        if current is not None:
            if lk in PROFILE_META:
                if lk == "profile-desc":
                    current["desc"] = v
                elif lk == "profile-cond":
                    current["cond"] = v
                continue
            current["keys"].append((no, k, v))
            continue
        parsed.append((no, k, v))

    known = []
    shaders = []
    unlisted = []
    unknown = []
    blanks = []                   # 值留空的占位行（`vo=` 这种）
    seen = {}
    duplicates = []
    dup_lines = {}                # 键 → 出现过的所有行号（给界面画 ×N 用）
    active = []
    values = {}

    for no, k, v in parsed:
        lk = k.lower()
        dup_lines.setdefault(lk, []).append(no)
        if lk in seen:
            duplicates.append((k, seen[lk], no))
        else:
            seen[lk] = no

        # 空值占位行：mpv 读不到空值，本工具也不会写出去。
        # 不参与评分 —— 否则一份「全是 vo= / scale= 空壳」的教学模板
        # 会被算成"所有高档选项都开着"，报出"GPU 负载等级较高"这种胡话。
        if not v.strip():
            blanks.append((k, no))
            continue

        # issue #55：大小写全链路统一到小写（重复项按小写判重，查表/存值也必须按小写，
        # 否则 `VO=gpu` 会同时被判重复和未知）。
        meta = get_param_meta(lk)
        if meta:
            _, name, desc, opts, q, load = meta
            ok = v.lower() in [o.lower() for o in opts]
            if lk not in active:
                active.append(lk)
            values[lk] = v
            known.append({
                "key": lk, "value": v, "name": name, "ok": ok,
                "note": "可选值正常" if ok else "非工具预设值（可能仍有效，请确认）",
            })
        elif lk in SHADER_OPTION_KEYS:
            shaders.append({"line": no, "key": lk, "value": v})
        elif lk in COMMON_OPTIONS:
            unlisted.append((lk, v))
        elif lk in DB_KEYS:
            # 全量数据库认识它：是标准 mpv 选项，只是本工具还没做界面
            unlisted.append((lk, v))
        else:
            unknown.append((k, v, no))

    # issue #56：与体检面板 api_analyze 共用 active 口径，把 shader / memc 也计入评分
    active_values = active_values_from_parsed(parse_config_text(str(text).lstrip("\ufeff")))
    for token in active_values:
        if (token.startswith("shader:") or token.startswith("memc:")) and token not in active:
            active.append(token)
    scores = score_active(active_values)
    quality = scores["quality"]
    sharp = scores["sharp"]
    smooth = scores["smooth"]
    color = scores["color"]
    stability = scores["stability"]
    load = scores["load"]
    overall = overall_score(scores)
    grade = grade_of(overall)

    issues = []
    suggestions = []

    if not parsed:
        issues.append(T("配置为空：只有空白/注释行，没有可用的配置项。",
                         "The config is empty: only blank lines and comments, no options."))
        suggestions.append(T("点击主界面『高质量预设』生成基础配置，或导入一份已有的 mpv.conf。",
                              "Start from a goal page or a preset, or load an existing mpv.conf."))

    if "vo" not in active:
        issues.append(T("未设置 vo（视频输出）：MPV 将使用默认输出；建议显式使用 gpu-next 或 gpu。",
                         "vo (video output) is not set: mpv uses its default; consider setting gpu-next or gpu."))
    if "hwdec" not in active:
        issues.append(T("未设置 hwdec（硬件解码）：高分辨率/高码率内容可能占用更多 CPU。",
                         "hwdec (hardware decoding) is not set: high-resolution or high-bitrate video may use more CPU."))
    if values.get("hwdec", "").lower() == "no":
        issues.append(T("hwdec=no 表示完全禁用硬件解码，CPU 压力会明显增大。",
                         "hwdec=no turns hardware decoding off completely; CPU load goes up noticeably."))
    if "scale" not in active:
        suggestions.append(T("未设置 scale（缩放算法）：可根据画质/负载选择 ewa_lanczossharp、spline36 等。",
                              "scale (upscaler) is not set: pick ewa_lanczossharp, spline36 or similar for your quality and load."))
    if values.get("scale", "").lower() == "bilinear":
        suggestions.append(T("scale=bilinear 画质偏低，建议至少 spline36 或 ewa_lanczossharp。",
                              "scale=bilinear looks soft; consider at least spline36 or ewa_lanczossharp."))
    if "video-sync" not in active:
        suggestions.append(T("未设置 video-sync；高刷新率显示可考虑 display-resample。",
                              "video-sync is not set; on high refresh rate displays consider display-resample."))
    if "interpolation" in active and values.get("interpolation", "").lower() == "yes" and "tscale" not in active:
        issues.append(T("interpolation=yes 已启用，但未设置 tscale；建议显式选择时间缩放算法（如 mitchell、catmull_rom）。",
                         "interpolation=yes is on but tscale is not set; consider choosing one (e.g. mitchell, catmull_rom)."))
    if values.get("sub-ass-override", "").lower() == "yes":
        suggestions.append(T("sub-ass-override=yes 会覆盖原始字幕样式；如需保留原设计建议 no 或 strip。",
                              "sub-ass-override=yes overrides the original subtitle styling; use no or strip to keep it."))
    if "cache" not in active:
        suggestions.append(T("本地播放可不设 cache；网络流/慢速存储场景建议启用。",
                              "cache isn't needed for local files; turn it on for network streams or slow storage."))
    if "deband" not in active:
        suggestions.append(T("未启用 deband；渐变区域可能出现色带，可按需开启。",
                              "deband is off; gradients may show banding. Turn it on if you see it."))

    if duplicates:
        dup_text = T("、".join(f"{k}(第{first}与{second}行)" for k, first, second in duplicates[:6]),
                     ", ".join(f"{k} (lines {first} and {second})" for k, first, second in duplicates[:6]))
        issues.append(T(f"发现 {len(duplicates)} 处重复配置项：{dup_text}；MPV 通常以后出现的值为准。",
                        f"{len(duplicates)} duplicate option(s): {dup_text}; mpv uses the later one."))
    if unknown:
        unk_text = T("、", ", ").join(k for k, v, no in unknown[:8])
        issues.append(T(f"发现 {len(unknown)} 个未识别的选项：{unk_text}；"
                        f"请确认拼写，或是否属于脚本/扩展选项。",
                        f"{len(unknown)} unknown option(s): {unk_text}; check the spelling, "
                        f"or whether they belong to a script."))
    if blanks:
        bl_text = T("、", ", ").join(k for k, no in blanks[:8])
        suggestions.append(T(
            f"{len(blanks)} 行只写了选项名、没填值（{bl_text}"
            f"{'…' if len(blanks) > 8 else ''}）：mpv 读不到空值，本工具也不会把它们写进配置。"
            f"这些行留空对播放没有任何影响 —— 要么填上值，要么删掉。",
            f"{len(blanks)} line(s) have an option name but no value ({bl_text}"
            f"{'…' if len(blanks) > 8 else ''}): mpv ignores them and this tool won't write them. "
            f"Fill in a value or delete them."))
    if shaders:
        suggestions.append(T(f"检测到 {len(shaders)} 条 Shader 配置；Windows 路径含盘符时请确认列表分隔符解析正确。",
                              f"{len(shaders)} shader(s) found; with Windows drive letters in paths, check the list separator."))
    if unlisted:
        suggestions.append(T(f"{len(unlisted)} 个标准 mpv 选项本工具还没做界面（数据来自全量选项库），"
                             f"它们会原样保留在文件里。",
                             f"{len(unlisted)} standard mpv option(s) have no control in this tool yet; "
                             f"they stay in the file as they are."))

    if load >= 85:
        issues.append(T("GPU 负载等级较高，强烈建议实测 render time / dropped frames。",
                         "GPU load is high; measure render time and dropped frames."))
    elif load >= 65:
        suggestions.append(T("GPU 负载中等偏高，中高端显卡更稳。",
                              "GPU load is medium-high; mid- to high-end graphics cards handle it better."))
    else:
        suggestions.append(T("GPU 负载较轻量，日常播放较稳。",
                              "GPU load is light; everyday playback should be steady."))

    if active:
        if overall >= 92:
            suggestions.append(T("配置较接近极限画质组合，务必以实测性能为准。",
                                  "This is close to a maximum-quality setup; check real performance."))
        elif overall >= 82:
            suggestions.append(T("画质组合较好，可按需微调。",
                                  "Good quality combination; fine-tune as needed."))
        elif overall >= 70:
            suggestions.append(T("配置整体均衡，可进一步优化画质或负载。",
                                  "Balanced overall; you can push quality or reduce load further."))
        else:
            suggestions.append(T("配置偏轻量，可考虑补充缩放、硬件解码等关键项。",
                                  "A light setup; consider adding key options like scaling and hardware decoding."))
    else:
        suggestions.append(T("未识别到构建器支持的参数；可点击『导入到构建器』后使用预设。",
                              "No options this tool knows were found; start from a goal page or a preset."))

    suggestions.append(T("评分是启发式指标，不代表实际 FPS 或 Render Time；最终应以 MPV stats、GPU Render Time、dropped frames 实测为准。",
                          "Scores are estimates, not real FPS or render time; check mpv's stats, GPU render time and dropped frames."))

    dup_groups = [{"key": next((k for k, f, s in duplicates if k.lower() == lk), lk),
                   "lines": nos, "count": len(nos)}
                  for lk, nos in dup_lines.items() if len(nos) > 1]

    return {
        "line_count": len(lines),
        "comment_count": comment_count,
        "empty_count": empty_count,
        "option_count": len(parsed),
        "known": known,
        "shaders": shaders,
        "unlisted": unlisted,
        "unknown": unknown,
        "blanks": blanks,
        "duplicates": duplicates,
        "duplicate_groups": dup_groups,
        "active": active,
        "includes": includes,
        "profiles": profiles,
        "scores": scores,
        "overall": overall,
        "grade": grade,
        "load": load,
        "issues": issues,
        "suggestions": suggestions,
    }


