# -*- coding: utf-8 -*-
"""文本读写：编码探测 + 按原编码写回。

mpv.conf 在 Windows 上不保证是 UTF-8：老配置常见 GBK/GB18030，偶尔 Big5。
以前全程 utf-8 读、utf-8 写，结果是「读进来是乱码，写回去还把文件改成 UTF-8」——
用户的注释就这么毁了。这个模块负责：

    1. 读：BOM → UTF-8 → GB18030 → Big5 → 最后才 utf-8 + replace（并标记有损）
    2. 记住原编码 / BOM / 换行风格
    3. 写：按原编码写回（新文件默认 UTF-8 无 BOM）
"""
import codecs
import os
import stat
import tempfile
import time
from datetime import datetime
from pathlib import Path

try:                                    # Python 3.8+
    from typing import NamedTuple
except ImportError:                     # pragma: no cover
    NamedTuple = None

BOMS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)

# 无 BOM 时的候选顺序（(解码 codec, 对外报告的编码)）：
# 先用 gb2312 验证「常见简体」，再试 Big5，最后才回退覆盖面最广的 gb18030。
# gb2312 / gb18030 解出来的都按 gb18030 报告（超集，写回时不会丢字）。
FALLBACKS = (("gb2312", "gb18030"), ("big5", "big5"), ("gb18030", "gb18030"))

# 这些控制字符出现在纯文本配置里基本说明解错了
_BAD_CHARS = set(range(0x00, 0x09)) | {0x0b, 0x0c} | set(range(0x0e, 0x20)) | {0xfffd}

# UTF-16/32 的 LE/BE 编码本身不产 BOM，必须按 bom 参数显式补
_ENC_BOMS = {
    "utf-16-le": codecs.BOM_UTF16_LE,
    "utf-16-be": codecs.BOM_UTF16_BE,
    "utf-32-le": codecs.BOM_UTF32_LE,
    "utf-32-be": codecs.BOM_UTF32_BE,
}


def _common_hanzi():
    """GB2312 一级字 + Big5 常用字：用来识别「罕见字/错解出的生僻字」。"""
    chars = set()
    for hi in range(0xb0, 0xd8):
        for lo in range(0xa1, 0xff):
            try:
                chars.add(bytes((hi, lo)).decode("gb2312"))
            except UnicodeDecodeError:
                pass
    for hi in range(0xa4, 0xc7):
        for lo in range(0x40, 0x7f):
            try:
                chars.add(bytes((hi, lo)).decode("big5"))
            except UnicodeDecodeError:
                pass
    return frozenset(chars)


_COMMON_HANZI = _common_hanzi()


class TextFile:
    """一个读进来的文本文件：内容 + 还原它需要知道的全部信息。"""

    def __init__(self, text, encoding="utf-8", bom=False, newline="\n",
                 lossy=False, size=0, path="", raw=None):
        self.text = text
        self.encoding = encoding
        self.bom = bom
        self.newline = newline
        self.lossy = lossy          # True = 有字节没能正确解码（会丢内容）
        self.size = size
        self.path = path
        self.raw = raw if raw is not None else text.encode("utf-8", "replace")

    def __repr__(self):
        return (f"<TextFile {Path(self.path).name if self.path else '?'} "
                f"{self.encoding}{'+bom' if self.bom else ''} "
                f"{'有损 ' if self.lossy else ''}{self.size}B>")

    @property
    def encoding_label(self):
        name = {"utf-8-sig": "UTF-8 (BOM)", "utf-8": "UTF-8",
                "gb18030": "GBK / GB18030", "big5": "Big5"}.get(self.encoding, self.encoding)
        if self.lossy:
            name += " · 有字节无法解码"
        return name


def _score(text):
    """解出来的文本有多可疑：可疑字符越少越好。

    GB18030 能无异常解出绝大多数 Big5 字节，但解出来常是假名 / 西里尔 /
    私用区 / 罕见汉字；只数控制字符会把这些假字当成「无损」，所以这里对
    错解特征加权，再结合 GB2312 / Big5 常用字集做区分（issue #38）。
    """
    bad = 0
    for ch in text:
        o = ord(ch)
        if o in _BAD_CHARS:
            bad += 4
        elif (0xe000 <= o <= 0xf8ff            # 私用区
              or 0x3040 <= o <= 0x30ff         # 假名
              or 0x0400 <= o <= 0x04ff         # 西里尔
              or 0x3100 <= o <= 0x312f         # 注音
              or 0x0370 <= o <= 0x03ff         # 希腊
              or 0xac00 <= o <= 0xd7af):       # 韩文
            bad += 4
        elif 0x4e00 <= o <= 0x9fff and ch not in _COMMON_HANZI:
            bad += 1
    return bad


def sniff_info(raw):
    """编码探测的完整结果：(编码, 是否有损, 各候选得分, 是否难以区分)。

    得分按对外编码聚合，供界面在两种候选极为接近时提示用户确认编码；
    `sniff()` 只取前两项，保持原有 API 契约。
    """
    for bom, enc in BOMS:
        if raw.startswith(bom):
            try:
                raw.decode(enc)
                return enc, False, {}, False
            except UnicodeDecodeError:
                continue
    try:
        text = raw.decode("utf-8")
        if not any(ord(ch) in _BAD_CHARS for ch in text):
            return "utf-8", False, {}, False
    except UnicodeDecodeError:
        pass
    scores = {}
    for enc, label in FALLBACKS:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        bad = _score(text)
        if label not in scores or bad < scores[label]:
            scores[label] = bad
    if not scores:
        return "utf-8", True, scores, False
    ranked = sorted(scores.items(), key=lambda kv: kv[1])
    best_enc, best_score = ranked[0]
    ambiguous = len(ranked) > 1 and ranked[1][1] - best_score <= 1
    try:
        best_text = raw.decode(best_enc)
    except UnicodeDecodeError:
        return "utf-8", True, scores, ambiguous
    # NUL 等控制字符即使严格解码成功也说明字节流不是正常文本（issue #39）
    if any(ord(ch) in _BAD_CHARS for ch in best_text):
        return best_enc, True, scores, ambiguous
    return best_enc, False, scores, ambiguous


def sniff(raw):
    """猜编码，返回 (编码, 是否有损)。永远不抛异常。"""
    enc, lossy, _scores, _ambiguous = sniff_info(raw)
    return enc, lossy


def decode(raw, encoding=None):
    """按指定或猜出来的编码解码，返回 TextFile。"""
    if encoding:
        lossy = False
        bom = False
        if encoding == "utf-8-sig":
            bom, encoding = True, "utf-8"
            raw = raw[len(codecs.BOM_UTF8):] if raw.startswith(codecs.BOM_UTF8) else raw
        elif encoding in _ENC_BOMS and raw.startswith(_ENC_BOMS[encoding]):
            bom = True
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            text, lossy = raw.decode(encoding or "utf-8", "replace"), True
        if bom and text.startswith("\ufeff"):
            # BOM 已由 bom 标志记录，不能残留在正文首行键名里（issue #39）
            text = text[1:]
    else:
        encoding, lossy = sniff(raw)
        bom = encoding == "utf-8-sig" or encoding in _ENC_BOMS
        if bom:
            # utf-8-sig 会顺手把 BOM 吃掉；UTF-16/32 的 LE/BE codec 不会，
            # 必须显式剥离 text[0]，否则首行 `\ufeffvo = ...` 键名匹配失败
            text = raw.decode(encoding, "replace" if lossy else "strict")
            if text.startswith("\ufeff"):
                text = text[1:]
            if encoding == "utf-8-sig":
                encoding = "utf-8"
        else:
            text = raw.decode(encoding, "replace" if lossy else "strict")
    newline = "\r\n" if "\r\n" in text else "\n"
    return TextFile(text, encoding, bom, newline, lossy, len(raw), raw=raw)


def read(path, encoding=None):
    """读文件；文件不存在或读不了返回 None。"""
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError:
        return None
    tf = decode(raw, encoding)
    tf.path = str(p)
    return tf


def read_text(path, encoding=None, default=""):
    """只要文本内容时的快捷方式。"""
    tf = read(path, encoding)
    return tf.text if tf is not None else default


def encode_report(text, encoding="utf-8", bom=False, newline=None):
    """把文本编回字节，并报告**实际使用**的编码。

    返回 (bytes, used_encoding)。used_encoding 与请求的 encoding 不同，
    说明原文编码表示不了新内容（例如 GBK 里加了 emoji），已回退到 UTF-8 ——
    调用方应当把这件事告诉用户，而不是假装"按原编码写回"。
    """
    if newline:
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)
    if encoding == "utf-8" and bom:
        return codecs.BOM_UTF8 + text.encode("utf-8"), "utf-8"
    if encoding == "utf-8-sig":
        return codecs.BOM_UTF8 + text.encode("utf-8"), "utf-8"
    if encoding in _ENC_BOMS:
        # LE/BE codec 不产 BOM，必须按 bom 参数显式加（issue #39）
        prefix = _ENC_BOMS[encoding] if bom else b""
        return prefix + text.encode(encoding), encoding
    try:
        return text.encode(encoding), encoding
    except (UnicodeEncodeError, LookupError):
        # 原文是 Big5 / GBK 这类窄编码，但用户新加了它编不出来的字（比如 emoji）：
        # 退回 utf-8 更安全。gb18030 覆盖全部 Unicode，通常不会走到这里。
        # 但**必须让上层知道**：否则界面写着"按原编码写回"，实际整篇换了编码。
        return text.encode("utf-8"), "utf-8"


def encode(text, encoding="utf-8", bom=False, newline=None):
    """把文本编回字节。newline 只影响换行归一化。"""
    return encode_report(text, encoding, bom, newline)[0]


def _is_readonly_attr(path):
    """Windows 上目标是否带 READONLY 属性（POSIX 一律 False，issue #40）。"""
    if os.name != "nt":
        return False
    try:
        st = path.stat()
        return bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_READONLY)
    except (OSError, AttributeError):
        return False


def _make_writable(path):
    """清理失败前先把只读临时文件改成可写，否则 Windows 上 unlink 也 WinError 5。"""
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def write_atomic(path, data, *, fsync=True, retries=10, tmp_suffix=".tmp"):
    """原子写字节：同目录临时文件 → flush/fsync → os.replace。

    为什么必须这样：直接 write_bytes 是「先截断目标再写」，写到一半崩溃/断电，
    用户的 mpv.conf 就变成半截 —— 备份文件在，也救不了"原文件已毁"。
    同目录 + os.replace 保证替换是原子动作（Windows 同卷同样成立）。

    返回写入的 Path；失败抛 OSError，并**保证不留下临时文件**。
    目标被 mpv / 编辑器占用时 os.replace 会抛 PermissionError，按 retries 重试。
    Windows 上只读目标先临时清除 READONLY，替换后恢复；绝不把只读权限复制到
    临时文件上（那会让替换与清理双双 WinError 5，issue #40）。
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):          # 容错：允许直接给 str（按 utf-8）
        data = data.encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=str(p.parent),
                               prefix="." + p.name + ".", suffix=tmp_suffix)
    readonly = _is_readonly_attr(p)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            if fsync:
                os.fsync(f.fileno())
        if os.name != "nt" and p.exists():   # 只在 POSIX 复制权限位
            try:
                os.chmod(tmp, stat.S_IMODE(p.stat().st_mode))
            except OSError:
                pass
        if readonly:
            _make_writable(p)           # 临时清掉目标的 READONLY
        try:
            last = None
            for i in range(max(1, retries)):
                try:
                    os.replace(tmp, p)
                    if readonly:
                        try:
                            os.chmod(p, stat.S_IREAD)
                        except OSError:
                            pass
                    return p
                except PermissionError as e:   # Windows：目标被 mpv / 编辑器占用
                    last = e
                    time.sleep(min(0.02 * (i + 1), 0.15))
            raise last
        finally:
            if readonly and p.exists():
                try:
                    os.chmod(p, stat.S_IREAD)   # 失败时恢复目标原只读属性
                except OSError:
                    pass
    finally:
        if os.path.exists(tmp):        # 成功替换后 tmp 已不存在，这里是失败清理
            _make_writable(tmp)
            try:
                os.unlink(tmp)
            except OSError:
                pass                   # 不能因为清理失败盖掉真正的错误


def backup(path):
    """备份文件（*.bak-时间戳），返回备份路径；文件不存在返回 None。

    时间戳用**毫秒**精度，并用 `O_CREAT|O_EXCL` 原子预留唯一文件名：
    同毫秒并发写时碰撞就递增序号，绝不覆盖已有备份（issue #52）。
    """
    p = Path(path)
    if not p.is_file():
        return None
    try:
        data = p.read_bytes()
    except OSError:
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]   # 到毫秒
    n = 1
    while n < 10000:
        suffix = f".bak-{stamp}" + (f"-{n}" if n > 1 else "")
        dst = p.with_name(p.name + suffix)
        try:
            fd = os.open(str(dst), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            n += 1
            continue
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            try:
                dst.unlink()
            except OSError:
                pass
            raise
        return dst
    raise OSError(f"无法为 {p} 预留唯一备份文件名")


def write(path, text, encoding="utf-8", bom=False, newline="\n", do_backup=True,
          report=None):
    """按指定编码写回，返回备份路径（没备份就是 None）。

    report 传一个 dict 时，写入 {"encoding": 实际编码, "fallback": 是否回退}，
    供上层在"原文编码表示不了新内容、已改存 UTF-8"时如实告知用户。
    """
    p = Path(path)
    bak = backup(p) if do_backup else None
    data, used = encode_report(text, encoding, bom, newline)
    if report is not None:
        report["encoding"] = used
        report["fallback"] = used != ("utf-8" if encoding == "utf-8-sig" else encoding)
    write_atomic(p, data)
    return bak
