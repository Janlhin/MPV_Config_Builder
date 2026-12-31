"""下载器：内置清单、镜像线路与 HTTP 访问（只用标准库）。"""
import urllib.error
import urllib.parse
import urllib.request

from .i18n import T
from .schema import APP_TITLE  # noqa: F401  （保持包内引用一致）

# #60：协议白名单 —— 只允许 http/https，杜绝 file:// 读本地文件。
ALLOWED_SCHEMES = frozenset(("http", "https"))


# ---------- 下载器：内置清单与加速线路 ----------
# 说明：清单里的 URL 指向上游官方仓库；发布前请用「校验链接」跑一遍确认没有 404。

SHADER_DOWNLOADS = [
    # Anime4K v4（bloc97/Anime4K）
    {"name": "Anime4K Clamp_Highlights", "dest": "shaders/Anime4K/Anime4K_Clamp_Highlights.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Restore/Anime4K_Clamp_Highlights.glsl",
     "note": "压高光防过冲"},
    {"name": "Anime4K Restore_CNN_M", "dest": "shaders/Anime4K/Anime4K_Restore_CNN_M.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Restore/Anime4K_Restore_CNN_M.glsl",
     "note": "线稿修复 M 档"},
    {"name": "Anime4K Restore_CNN_Soft_M", "dest": "shaders/Anime4K/Anime4K_Restore_CNN_Soft_M.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Restore/Anime4K_Restore_CNN_Soft_M.glsl",
     "note": "柔化修复，振铃更少"},
    {"name": "Anime4K Upscale_CNN_x2_M", "dest": "shaders/Anime4K/Anime4K_Upscale_CNN_x2_M.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Upscale/Anime4K_Upscale_CNN_x2_M.glsl",
     "note": "卷积放大 M 档"},
    {"name": "Anime4K Upscale_GAN_x2_S", "dest": "shaders/Anime4K/Anime4K_Upscale_GAN_x2_S.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Upscale/Anime4K_Upscale_GAN_x2_S.glsl",
     "note": "GAN 放大 S 档"},
    {"name": "Anime4K Upscale_GAN_x2_M", "dest": "shaders/Anime4K/Anime4K_Upscale_GAN_x2_M.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Upscale/Anime4K_Upscale_GAN_x2_M.glsl",
     "note": "GAN 放大 M 档"},
    {"name": "Anime4K AutoDownscalePre_x2", "dest": "shaders/Anime4K/Anime4K_AutoDownscalePre_x2.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Upscale/Anime4K_AutoDownscalePre_x2.glsl",
     "note": "两轮放大之间的预缩放"},
    {"name": "Anime4K Deblur_DoG", "dest": "shaders/Anime4K/Anime4K_Deblur_DoG.glsl",
     "url": "https://raw.githubusercontent.com/bloc97/Anime4K/master/glsl/Deblur/Anime4K_Deblur_DoG.glsl",
     "note": "去模糊锐化"},
    # FSRCNNX（igv/FSRCNNX）
    {"name": "FSRCNNX x2_8", "dest": "shaders/FSRCNNX/FSRCNNX_x2_8-0-4-1.glsl",
     "url": "https://raw.githubusercontent.com/igv/FSRCNNX/master/FSRCNNX_x2_8-0-4-1.glsl",
     "note": "通用超分，轻量"},
    {"name": "FSRCNNX x2_16", "dest": "shaders/FSRCNNX/FSRCNNX_x2_16-0-4-1.glsl",
     "url": "https://raw.githubusercontent.com/igv/FSRCNNX/master/FSRCNNX_x2_16-0-4-1.glsl",
     "note": "通用超分，更锐更慢"},
    {"name": "FSRCNNX x1_16 distort", "dest": "shaders/FSRCNNX/FSRCNNX_x1_16-0-4-1_distort.glsl",
     "url": "https://raw.githubusercontent.com/igv/FSRCNNX/master/FSRCNNX_x1_16-0-4-1_distort.glsl",
     "note": "去伪影变体，适合低清源"},
    # RAVU（bjin/mpv-prescalers）
    {"name": "RAVU zoom-ar r3", "dest": "shaders/RAVU/ravu-zoom-ar-r3.glsl",
     "url": "https://raw.githubusercontent.com/bjin/mpv-prescalers/master/ravu/ravu-zoom-ar-r3.glsl",
     "note": "一路放大到目标分辨率"},
    {"name": "RAVU zoom-ar r4", "dest": "shaders/RAVU/ravu-zoom-ar-r4.glsl",
     "url": "https://raw.githubusercontent.com/bjin/mpv-prescalers/master/ravu/ravu-zoom-ar-r4.glsl",
     "note": "RAVU 高质量档"},
    {"name": "RAVU lite-ar r3", "dest": "shaders/RAVU/ravu-lite-ar-r3.glsl",
     "url": "https://raw.githubusercontent.com/bjin/mpv-prescalers/master/ravu/ravu-lite-ar-r3.glsl",
     "note": "RAVU 轻量档，最锐"},
]

MIRROR_PREFIXES = {
    "ghproxy.net": "https://ghproxy.net/",
    "gh-proxy.com": "https://gh-proxy.com/",
    "ghfast.top": "https://ghfast.top/",
}
MIRROR_OPTIONS = ["自动（直连 → 镜像）", "直连 GitHub"] + list(MIRROR_PREFIXES.keys())
# #58：镜像模式文案走 i18n 回退，build_url_candidates 同时认中英德三套标签。
AUTO_MODES = frozenset((
    "自动（直连 → 镜像）", "Auto (direct → mirror)",
    "Automatisch (Direkt → Mirror)", "",
))
DIRECT_MODES = frozenset((
    "直连 GitHub", "Direct GitHub", "Direkt GitHub",
))


def mirror_options():
    """按当前语言给镜像下拉项（缺翻译回退中文，与 core.i18n.T 一致）。"""
    return [
        T("自动（直连 → 镜像）", "Auto (direct → mirror)",
          "Automatisch (Direkt → Mirror)"),
        T("直连 GitHub", "Direct GitHub", "Direkt GitHub"),
    ] + list(MIRROR_PREFIXES.keys())


def build_url_candidates(url, mode):
    """按加速模式给出尝试顺序：直连 / 镜像。"""
    mode = "" if mode is None else str(mode)
    if mode in AUTO_MODES or mode.startswith("自动") or mode.startswith("Auto"):
        return [""] + list(MIRROR_PREFIXES.values())
    if mode in DIRECT_MODES or mode.startswith("直连") or mode.startswith("Direct"):
        return [""]
    prefix = MIRROR_PREFIXES.get(mode, "")
    return [prefix, ""] if prefix else [""]


def ensure_http_url(url):
    """校验 URL 只允许 http/https 且有主机名；其它协议一律拒绝。"""
    try:
        parts = urllib.parse.urlsplit(str(url or ""))
    except ValueError as e:
        raise ValueError("URL 格式不合法") from e
    if parts.scheme.lower() not in ALLOWED_SCHEMES or not parts.hostname:
        raise ValueError(f"只允许 http/https 协议（拒绝 {parts.scheme or '无协议'}）")
    return str(url)


class _StrictRedirectHandler(urllib.request.HTTPRedirectHandler):
    """重定向也不能跳到 http/https 之外（如 file:// / ftp://）。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ensure_http_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_StrictRedirectHandler())


def http_open(url, method="GET", timeout=25, headers=None):
    """唯一的 HTTP 出口：协议白名单 + 重定向白名单。"""
    ensure_http_url(url)
    hdrs = {"User-Agent": "MPVConfigBuilder/0.1"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, method=method, headers=hdrs)
    return _OPENER.open(req, timeout=timeout)


def _http_request(url, method="GET", timeout=25):
    return http_open(url, method, timeout)


def http_fetch(url, timeout=25):
    with _http_request(url, "GET", timeout) as resp:
        return resp.read()


def http_head(url, timeout=15):
    with _http_request(url, "HEAD", timeout) as resp:
        return resp.status, resp.headers.get("Content-Length")

