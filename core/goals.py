"""目标优先（goal-first）界面的数据：用户说「想要什么」，这里给出写哪些键。

每个目标（goal）有 2–4 个选项（option）。选项只描述「要写的键值」和「要注释掉的键」，
真正写盘仍走 `/api/config/apply` 的 merge 路径（备份、原编码、只动全局段 —— 规矩不变）。

Shader / 补帧脚本按目标目录里**实际存在的文件**解析（与基础模式同一套槽位）；
本机缺文件的选项照样列出，但标 `available: False` 并说明缺什么，不偷偷换成别的东西。
"""
from pathlib import Path

from .i18n import T
from .presets import (_ANIME_HIGH_SHADERS, _ANIME_MID_SHADERS,
                      _REAL_HIGH_SHADERS, _REAL_MID_SHADERS, resolve_shader_slots)
from .schema import build_memc_catalog, build_shader_catalog

CONTENTS = ("anime", "live")

# 「更好的缩放」是锐化三档的共同底子
_SCALING = {
    "scale": "ewa_lanczossharp",
    "cscale": "ewa_lanczossharp",
    "dscale": "hermite",
    "sigmoid-upscaling": "yes",
    "correct-downscaling": "yes",
}

# 补帧脚本按优先级挑第一个本机存在的
_MEMC_ORDER = ("RIFE_NV", "RIFE_DML", "RIFE_STD", "MVT_MQ", "MVT_LQ")


def _shader_values(slots, catalog):
    """槽位 → (glsl-shaders 值或 None, 缺失说明列表, 含 `;` 的单值路径列表)。

    含 `;` 的合法 Windows 文件名不能进 `;` 分隔的 glsl-shaders 列表
    （mpv 会拆坏路径，issue #68 / R3-I9），改由单值追加键 `glsl-shader` 写出。
    """
    picked, missing = resolve_shader_slots(slots, [x["name"] for x in catalog])
    paths, semi = [], []
    for name in picked:
        for item in catalog:
            if item["name"] == name and item.get("path"):
                path = item["path"]
                (semi if ";" in path else paths).append(path)
                break
    return ('"' + ";".join(paths) + '"') if paths else None, missing, semi


def _opt(oid, label, desc, cost, values=None, disable=None, heavy=False,
         available=True, note=""):
    return {"id": oid, "label": label, "desc": desc, "cost": cost, "heavy": heavy,
            "values": values or {}, "disable": disable or [],
            "available": available, "note": note}


def _leave():
    return _opt("leave", T("保持不变", "Leave as is", "Beibehalten"),
                T("不改这一项，沿用现在的设置。", "Don't touch this; keep what you have now.",
                  "Diese Option nicht ändern; die aktuelle Einstellung bleibt."),
                T("不增加负载", "No extra load", "Keine zusätzliche Last"))


def _sharp(content, shaders):
    anime = content == "anime"
    mid_slots = _ANIME_MID_SHADERS if anime else _REAL_MID_SHADERS
    high_slots = _ANIME_HIGH_SHADERS if anime else _REAL_HIGH_SHADERS
    opts = [_leave(),
            _opt("light", T("轻度", "Light", "Leicht"),
                 T("换更好的缩放算法，边缘更清楚，几乎不增加负载。",
                   "Better scaling filter. Crisper edges, almost free.",
                   "Besseres Skalierungsverfahren, schärfere Kanten, fast ohne zusätzliche Last."),
                 T("任何电脑", "Any PC", "Jeder PC"), dict(_SCALING), disable=["glsl-shaders"])]
    for oid, slots, label, desc, cost, heavy, extra in (
        ("balanced", mid_slots, T("均衡", "Balanced", "Ausgewogen"),
         T("轻度修复压缩痕迹并放大线条。", "Cleans up compression and upscales line art.",
           "Repariert kleine Kompressionsartefakte und skaliert Linien hoch.") if anime
         else T("放大时找回细节。", "Recovers fine detail when upscaling.",
                "Gewinnt beim Hochskalieren feine Details zurück."),
         T("中端显卡", "Mid-range GPU", "Mittelklasse-GPU"), False, {}),
        ("max", high_slots, T("最强", "Maximum", "Maximal"),
         T("完整的 Anime4K 修复 + 放大链。", "Full Anime4K restore + upscale chain.",
           "Vollständige Anime4K-Reparatur plus Hochskalierungskette.") if anime
         else T("强力放大 + 自适应锐化。", "Strong upscaler plus adaptive sharpening.",
                "Starke Hochskalierung plus adaptive Schärfung."),
         T("高端显卡", "High-end GPU", "High-End-GPU"), True, {"deband": "yes"}),
    ):
        value, missing, semi = _shader_values(slots, shaders)
        values = dict(_SCALING, **extra)
        if value:
            values["glsl-shaders"] = value
        if semi:
            # 单值追加键：路径里的 `;` 不会被当成列表分隔符
            values["glsl-shader"] = semi[0]
        note = ""
        if missing:
            # resolve_shader_slots 用「、」连同一槽位的候选；英文界面换成 " or "
            note = T("本机没找到：", "Not found on this PC: ",
                     "Auf diesem Rechner nicht gefunden: ") + "; ".join(
                m.replace("、", T("、", " or ", " oder ")) for m in missing)
        if len(semi) > 1:
            extra_note = T("路径含分号无法写入列表，已跳过：",
                           "Paths containing ';' cannot go into a list; skipped: ",
                           "Pfade mit ';' können nicht in eine Liste; übersprungen: ") + "; ".join(semi[1:])
            note = (note + " " + extra_note).strip()
        opts.append(_opt(oid, label, desc, cost, values, heavy=heavy,
                         available=bool(value or semi), note=note))
    return {"id": "sharp", "title": T("画面更清晰", "Sharper picture", "Schärferes Bild"),
            "tile": T("动画或真人，放大更干净", "Cleaner upscaling for anime or live action",
                      "Anime oder Realfilm, sauberer hochskaliert"),
            "sub": T("要让 mpv 额外做多少处理来让画面更清晰？",
                     "How much extra processing should mpv do to sharpen video?",
                     "Wie viel zusätzliche Verarbeitung soll mpv für ein schärferes Bild leisten?"),
            "has_content": True, "group": "scale", "options": opts}


def _smooth(memc):
    names = {x["name"]: x["path"] for x in memc}
    script = next((names[n] for n in _MEMC_ORDER if n in names), None)
    interp = _opt("interp", T("补帧", "Frame interpolation", "Bildinterpolation"),
                  T("生成中间帧，动作接近 60 帧。", "Creates in-between frames for 60 fps motion.",
                    "Erzeugt Zwischenbilder; Bewegungen wirken nahe 60 fps."),
                  T("高端显卡", "High-end GPU", "High-End-GPU"),
                  {"video-sync": "display-resample", "interpolation": "no",
                   "vf": 'vapoursynth="' + script + '"'} if script else {},
                  heavy=True, available=bool(script),
                  note="" if script else T("本机没找到补帧脚本（vs 目录）。",
                                           "No interpolation script found (vs folder).",
                                           "Kein Interpolationsskript gefunden (vs-Ordner)."))
    return {"id": "smooth", "title": T("动作更流畅", "Smoother motion", "Flüssigere Bewegung"),
            "tile": T("镜头平移时不再一顿一顿", "Less judder when the camera pans",
                      "Kein Ruckeln bei Kameraschwenks"),
            "sub": T("让平移镜头看起来不那么卡顿。", "Make panning shots look less jerky.",
                     "Lass Kameraschwenks flüssiger aussehen."),
            "group": "sync", "options": [
                _leave(),
                _opt("sync", T("跟上屏幕刷新率", "Match my screen", "An mein Display anpassen"),
                     T("让视频跟随显示器刷新率，并轻微混合相邻帧。",
                       "Syncs video to your refresh rate and blends frames slightly.",
                       "Video an die Bildwiederholrate des Monitors anpassen und benachbarte "
                       "Frames leicht mischen."),
                     T("任何电脑", "Any PC", "Jeder PC"),
                     {"video-sync": "display-resample", "interpolation": "yes",
                      "tscale": "oversample"}),
                interp]}


def _subs():
    return {"id": "subs", "title": T("字幕", "Subtitles", "Untertitel"),
            "tile": T("大小、字体与易读性", "Size, font and readability",
                      "Größe, Schrift und Lesbarkeit"),
            "sub": T("字幕要怎么显示？", "How should subtitles look?",
                     "Wie sollen Untertitel aussehen?"),
            "group": "sub", "options": [
                _leave(),
                _opt("large", T("更大、更好认", "Larger and easier to read",
                                "Größer und leichter lesbar"),
                     T("字号更大，描边更粗。", "Bigger text with a thicker outline.",
                       "Größere Schrift, dickere Kontur."),
                     T("易读", "Readability", "Lesbarkeit"),
                     {"sub-font-size": "46", "sub-border-size": "3.2"}),
                _opt("keep", T("保留字幕自带样式", "Keep the file's own style",
                               "Eigenen Stil der Untertitel behalten"),
                     T("不改写特效字幕 / 字幕组样式。", "Never restyle fansubs or styled subtitles.",
                       "Effekt-Untertitel und Fansub-Stil nicht verändern."),
                     T("特效字幕", "Styled subs", "Effekt-Untertitel"),
                     {"sub-ass-override": "no"})]}


def _power():
    return {"id": "power", "title": T("性能与续航", "Performance & battery",
                                      "Leistung & Akku"),
            "tile": T("不卡顿，或者让笔记本更省电", "Stop stutter, or save power on a laptop",
                      "Kein Ruckeln oder weniger Stromverbrauch unterwegs"),
            "sub": T("在画质与发热、续航之间取舍。",
                     "Balance picture quality against heat and battery life.",
                     "Zwischen Bildqualität und Wärme bzw. Akkulaufzeit abwägen."),
            "group": "perf", "options": [
                _leave(),
                _opt("battery", T("省电", "Save battery", "Akku sparen"),
                     T("硬件解码 + 简单缩放，更凉更安静。",
                       "Hardware decoding and simple scaling. Cooler and quieter.",
                       "Hardware-Dekodierung und einfache Skalierung: kühler und leiser."),
                     T("笔记本", "Laptops", "Laptops"),
                     {"hwdec": "auto-safe", "profile": "fast"},
                     disable=["glsl-shaders"]),
                _opt("quality", T("画质优先", "Prefer quality", "Qualität zuerst"),
                     T("新渲染器，色彩处理更好。", "Newer renderer with better colour handling.",
                       "Neuer Renderer, bessere Farbverarbeitung."),
                     T("台式机显卡", "Desktop GPU", "Desktop-GPU"),
                     {"vo": "gpu-next", "hwdec": "auto-copy", "profile": "high-quality"})]}


# 体检（core.conflicts）里能「一键修好」的规则：只收改法唯一、不需要用户判断的。
# 其余规则照样显示原因与建议，但不给按钮 —— 猜错一次比多点一下更伤信任。
CONFLICT_FIXES = {
    "interp_needs_sync": {"values": {"video-sync": "display-resample"}, "disable": []},
    "interp_with_memc": {"values": {"interpolation": "no"}, "disable": []},
    "sigmoid_vs_linear": {"values": {}, "disable": ["linear-upscaling"]},
    "deband_zero_iterations": {"values": {"deband-iterations": "1"}, "disable": []},
}


def goal_catalog(target, content="anime"):
    """返回目标列表。target 为 None 时按通用模板解析（shader 全部视为可用）。"""
    content = content if content in CONTENTS else "anime"
    pc = Path(target) if target and Path(target).is_dir() else None
    return [_sharp(content, build_shader_catalog(pc)), _smooth(build_memc_catalog(pc)),
            _subs(), _power()]


__all__ = ["goal_catalog", "CONTENTS", "CONFLICT_FIXES"]
