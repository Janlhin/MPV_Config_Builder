"""六维启发式评分。"""
from .schema import PARAMS, SHADERS, get_param_meta


# issue #56：显式关掉的选项不算「已启用」，不该按启用计分（interpolation=no /
# deband=no 之类）。mpv 的布尔关值就是 no/false/0/off；空值同样不生效。
_DISABLED_VALUES = {"", "no", "false", "0", "off"}


def _enabled(value):
    return str(value).strip().lower() not in _DISABLED_VALUES


def score_active(active):
    """根据启用的配置项计算六维启发式得分。

    `active` 推荐传 `{key: value}`（值被关掉的键直接跳过）；兼容旧的键名列表
    （列表元素一律视为启用，供尚未迁移的调用方使用）。
    """
    if isinstance(active, dict):
        pairs = list(active.items())
    else:
        pairs = [(k, "yes") for k in (active or [])]
    quality = 55
    sharp = 50
    smooth = 45
    color = 50
    stability = 90
    load = 20
    for k, val in pairs:
        if not _enabled(val):
            continue
        if k.startswith("shader:"):
            meta = SHADERS.get(k[7:])
            if meta:
                q, l = meta[1], meta[2]
            else:
                q, l = 4, 4
            quality += q
            sharp += q + 1
            load += l * 2
        elif k.startswith("memc:"):
            # 外部 MEMC 模板：提高流畅度评分，同时视为高负载
            smooth += 20
            load += 12
        else:
            meta = get_param_meta(k)
            if meta:
                _, _, _, opts, q, l = meta
                quality += q * 2
                sharp += q
                load += l * 3
                if k == "interpolation":
                    smooth += 25
                if k == "tscale":
                    smooth += 10
                if k == "deband":
                    color += 10
    return {
        "quality": min(100, quality),
        "sharp": min(100, sharp),
        "smooth": min(100, smooth),
        "color": min(100, color),
        "stability": min(100, stability),
        "load": min(100, load),
    }


# 总分权重：**只在这里定义一次**。
# 以前 analyze.py 与 webui/server.py 各写了一遍一模一样的 0.28/0.22/0.18/0.12/0.20，
# 改权重必然漏改一处，两处结果就会不一致。
OVERALL_WEIGHTS = {
    "quality": 0.28,
    "sharp": 0.22,
    "smooth": 0.18,
    "color": 0.12,
    "stability": 0.20,
}


def overall_score(scores):
    """六维 → 一个总分（0–100 整数）。"""
    return round(sum(scores.get(k, 0) * w for k, w in OVERALL_WEIGHTS.items()))


def grade_of(overall):
    """总分 → 档位（中文分支逐字不变，英文按请求语言）。"""
    from .i18n import T
    if overall >= 92:
        return T("极限画质", "Maximum quality")
    if overall >= 82:
        return T("高画质", "High quality")
    if overall >= 70:
        return T("均衡", "Balanced")
    return T("轻量", "Light")


__all__ = ["score_active", "overall_score", "grade_of", "OVERALL_WEIGHTS"]


