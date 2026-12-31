# -*- coding: utf-8 -*-
"""配置体检报告：把「这份配置到底是什么状况」整理成一份能直接渲染的数据。

数据来源都是现成的模块，这里只负责汇总：
    textio    编码 / BOM / 换行 / 是否有损
    loader    include 链、生效值、来源、profile 小节
    analyze   已知/未收录/未知选项、重复项、问题与建议、六维评分
    conflicts 选项之间的冲突
"""
from pathlib import Path

from . import textio
from .analyze import active_values_from_parsed, analyze_config_text
from .builder import full_check
from .loader import effective_config, inside_roots, parse_config_text
from .score import grade_of, overall_score, score_active
from .i18n import T


def _merged_shaders(data, profiles=()):
    """issue #56：glsl-shaders 与 append 型按 loader 的展开口径合给计数与冲突检测；
    profile 小节内的 shader 也一并计入（#41）。"""
    out = []
    chunks = [(data.get("shaders") or []), (data.get("shader_appends") or [])]
    for prof in profiles or ():
        chunks.append(prof.get("shaders_replace") or [])
        chunks.append(prof.get("shaders") or [])
    for chunk in chunks:
        for s in chunk:
            s = str(s).strip()
            if s and s not in out:
                out.append(s)
    return out


def build_report(path=None, text=None, name=None, roots=None):
    """给一份配置出体检报告。path 与 text 至少给一个。

    `roots` 给定时，入口文件与 include 链每一跳都锁在根集合内；
    None 保持旧调用方行为（不限制）。
    """
    if path and roots is not None and not inside_roots(path, roots):
        return {"ok": False, "detail": T(
            "文件不在允许的目标配置目录内，拒绝读取（安全限制）。",
            "The file is outside the allowed config folders; refusing to read "
            "(safety restriction).",
            "Die Datei liegt außerhalb der erlaubten Konfigurationsordner; "
            "Lesen verweigert (Sicherheitsbeschränkung).")}
    source = {"path": str(path) if path else "", "name": name or "", "size": 0,
              "encoding": "UTF-8", "newline": "LF", "bom": False, "lossy": False,
              "lines": 0}
    if path:
        tf = textio.read(path)
        if tf is None:
            return {"ok": False, "detail": T(
                f"读不了这个文件：{path}",
                f"Cannot read this file: {path}",
                f"Diese Datei kann nicht gelesen werden: {path}")}
        text = tf.text
        source.update({
            "name": Path(path).name, "size": tf.size, "encoding": tf.encoding_label,
            "newline": "CRLF" if tf.newline == "\r\n" else "LF",
            "bom": tf.bom, "lossy": tf.lossy,
        })
    if text is None or not text.strip():
        return {"ok": False, "detail": "没有内容可分析（空文件或只有空白）"}
    # issue #55：text= 直传路径也要剥 BOM，否则首行键名会变成 "\ufeffvo"
    text = text.lstrip("\ufeff")
    if not source["name"]:
        source["name"] = T("（粘贴 / 上传的文本）", "(pasted / uploaded text)",
                           "(eingefügter / hochgeladener Text)")
    source["lines"] = len(text.splitlines())
    source["size"] = source["size"] or len(text.encode("utf-8"))

    # 1) 基础解析与静态分析
    analysis = analyze_config_text(text)
    parsed = parse_config_text(text)

    # 2) include 链（只有真实文件才有）
    chain = {"files": [], "profiles": [], "sources": {}}
    values, all_values, memc, memc_label = parsed["values"], parsed["all_values"], \
        parsed["memc"], parsed["memc_label"]
    profiles = parsed["profiles"]
    shaders = _merged_shaders(parsed, profiles)
    scores, overall, grade = analysis["scores"], analysis["overall"], analysis["grade"]
    if path and Path(path).is_file():
        try:
            eff = effective_config(path, roots=roots)
        except OSError:
            eff = None
        if eff:
            chain = {"files": eff["files"], "profiles": eff["profiles"],
                     "sources": eff["sources"]}
            values = eff["values"]
            all_values = eff["all_values"]
            profiles = eff["profiles"] or profiles
            shaders = _merged_shaders(eff, profiles)
            memc = eff["memc"] or memc
            memc_label = eff["memc_label"] or memc_label
            # 评分也按展开后的生效配置算，避免 include 里的 shader/选项不进评分
            scores = score_active(active_values_from_parsed(eff))
            overall = overall_score(scores)
            grade = grade_of(overall)

    # 3) 冲突检测（看全量键，界面不认识不代表 mpv 不认识；带 profile 覆盖方向）
    issues, conflicts = full_check({"values": all_values, "shaders": shaders,
                                    "memc": memc, "profiles": profiles})

    # analyze 自己的问题与建议也一起并进来，去重后按级别排
    merged = []
    for text_item in analysis["issues"]:
        merged.append(("warn", text_item))
    for level, msg in issues:
        merged.append((level, msg))
    seen, final_issues = set(), []
    for level, msg in merged:
        key = msg.strip()
        if key in seen:
            continue
        seen.add(key)
        final_issues.append((level, msg))
    order = {"error": 0, "warn": 1, "info": 2}
    final_issues.sort(key=lambda x: order.get(x[0], 3))

    counts = {
        "options": analysis["option_count"],
        "known": len(analysis["known"]),
        "unlisted": len(analysis["unlisted"]),
        "unknown": len(analysis["unknown"]),
        "blanks": len(analysis.get("blanks") or []),
        "duplicates": len(analysis["duplicates"]),
        "profiles": len(profiles),
        "shaders": len(shaders),
        "effective": len(values),
        "files": len(chain["files"]),
    }
    return {
        "ok": True,
        "source": source,
        "counts": counts,
        "scores": scores,
        "overall": overall,
        "grade": grade,
        "issues": final_issues,
        "suggestions": analysis["suggestions"],
        "conflicts": conflicts,
        "values": values,
        "all_values": all_values,
        "sources": chain["sources"],
        "shaders": shaders,
        "memc": memc,
        "memc_label": memc_label,
        "profiles": profiles,
        "chain": chain,
        "detail": {
            "known": analysis["known"],
            "unlisted": analysis["unlisted"],
            "unknown": analysis["unknown"],
            "blanks": analysis.get("blanks") or [],
            "duplicates": analysis["duplicates"],
            "duplicate_groups": analysis.get("duplicate_groups") or [],
        },
    }


__all__ = ["build_report"]
