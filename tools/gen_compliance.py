# -*- coding: utf-8 -*-
"""Regenerate docs/compliance/SHA256SUMS from the files that ship with the repo.

Why a script: hand-copied hashes drift. The checksum file is the machine-readable
source; the prose ledger is generated/updated separately and should never be
trusted over this output.

Usage:
    python tools/gen_compliance.py            # regenerate SHA256SUMS
    python tools/gen_compliance.py --check    # verify only, no write (exit 0 = match)
"""
import argparse
from pathlib import Path
import hashlib
import re

ROOT = Path(__file__).resolve().parent.parent

# Files that are distributed with the repository and must be traceable.
# Add a file here only when it is part of the shipped artifact, not a dev-only
# document.
FILES = (
    "LICENSE",
    "docs/compliance/NOTICE.txt",
    "data/mpv_options_zh.json",
    "data/mpv_keybindings.json",
    "data/mpv_commands.json",
    "data/_mpv_options_raw.txt",
)
SUMS = ROOT / "docs" / "compliance" / "SHA256SUMS"
LEDGER = ROOT / "docs" / "compliance" / "third-party.md"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SLICE = re.compile(r"^(first|last) ([\d,]+) bytes$")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sums(text: str) -> dict:
    """解析 `<sha256>  <rel>  # <size> bytes` 行，返回 rel -> (sha256, size|None)。"""
    out = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("  ")
        if len(parts) < 2:
            continue
        size = None
        if len(parts) >= 3 and parts[2].startswith("# "):
            tail = parts[2][2:].split()
            if tail and tail[0].isdigit():
                size = int(tail[0])
        out[parts[1]] = (parts[0], size)
    return out


def _cell(text: str) -> str:
    return text.strip().strip("*").strip().strip("`").strip()


def check_ledger() -> int:
    """校验散文台账 `third-party.md` 的字节数 / SHA-256 与实际文件一致。

    同时核对整文件行与 `first/last N bytes` 切片行；`—` 行（运行时下载清单）
    没有本地哈希，跳过。返回问题数，不写盘。
    """
    if not LEDGER.is_file():
        print(f"missing: {LEDGER.relative_to(ROOT)}")
        return 1
    errors, rows = 0, 0
    full_rows = set()
    current_rel = None
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [_cell(c) for c in line.strip().strip("|").split("|")]
        if len(cells) < 6:
            continue
        file_cell, size_cell, hash_cell = cells[1], cells[4], cells[5]
        if not _HEX64.match(hash_cell):
            continue
        try:
            size = int(size_cell.replace(",", ""))
        except ValueError:
            print(f"ledger mismatch: {file_cell} (invalid size {size_cell!r})")
            errors += 1
            continue
        rel, label = file_cell, file_cell
        if rel in FILES:
            path = ROOT / rel
            if not path.is_file():
                continue  # check_sums() 已经报告过缺文件
            blob = path.read_bytes()
            full_rows.add(rel)
            current_rel = rel
        else:
            m = _SLICE.match(rel)
            if not m or current_rel is None:
                continue
            path = ROOT / current_rel
            if not path.is_file():
                continue
            n = int(m.group(2).replace(",", ""))
            raw = path.read_bytes()
            blob = raw[:n] if m.group(1) == "first" else raw[-n:]
            label = f"{current_rel} [{rel}]"
        actual_size, actual_hash = len(blob), hashlib.sha256(blob).hexdigest()
        if size != actual_size or hash_cell != actual_hash:
            print(f"ledger mismatch: {label} (recorded {size} B / {hash_cell}, "
                  f"actual {actual_size} B / {actual_hash})")
            errors += 1
        rows += 1
    for rel in FILES:
        if rel not in full_rows:
            print(f"ledger missing: {rel}")
            errors += 1
    print(f"ledger: {'OK' if not errors else 'FAIL'} ({rows} rows, {errors} problems)")
    return errors


def check_sums() -> int:
    """只校验不写盘：缺项、多余项、哈希或字节数不符都返回 1（#68）。"""
    if not SUMS.is_file():
        print(f"missing: {SUMS.relative_to(ROOT)}")
        return 1
    recorded = parse_sums(SUMS.read_text(encoding="utf-8"))
    failed = 0
    for rel in FILES:
        path = ROOT / rel
        if not path.is_file():
            print(f"missing: {rel}")
            failed += 1
            continue
        want, want_size = recorded.get(rel, (None, None))
        got = sha256(path)
        if want is None:
            print(f"not listed: {rel}")
            failed += 1
        elif got != want or (want_size is not None and path.stat().st_size != want_size):
            print(f"mismatch: {rel} (expected {want}, got {got})")
            failed += 1
        else:
            print(f"ok: {rel}")
    for rel in recorded:
        if rel not in FILES:
            print(f"extra: {rel}")
            failed += 1
    failed += check_ledger()
    print(f"check: {'FAIL' if failed else 'OK'} ({len(FILES)} files, {failed} problems)")
    return 1 if failed else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="verify SHA256SUMS without writing")
    args = ap.parse_args(argv)
    if args.check:
        return check_sums()
    lines = ["# Generated by tools/gen_compliance.py; do not edit by hand."]
    for rel in FILES:
        path = ROOT / rel
        if not path.is_file():
            print(f"missing: {rel}")
            return 1
        lines.append(f"{sha256(path)}  {rel}  # {path.stat().st_size} bytes")
    out = SUMS
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out.relative_to(ROOT)} ({len(FILES)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
