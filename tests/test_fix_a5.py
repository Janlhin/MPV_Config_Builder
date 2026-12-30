# -*- coding: utf-8 -*-
"""A5 修复回归测试（#36 / #60 / #58 残余）—— 全程离线，仅本机回环 HTTP 与 mock。

覆盖：
  #36  Zip Slip 盘符 / UNC 绕过、卸载越界删文件、符号链接、7z/tar 成员边界
  #60  续传 ETag/Last-Modified、总量上限、.meta 伪造、复制原子性、
       分卷全量校验、archive 回滚、URL 双重转义、协议白名单、update 类型与 semver
  #58  mirror_mode 默认文案 i18n 回退
"""
import hashlib
import http.server
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import dlcenter as dc          # noqa: E402
from core import installer as ins        # noqa: E402
from core import mdrender, net, update   # noqa: E402
from core.i18n import set_lang           # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest()


def zip_blob(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in members.items():
            zf.writestr(name, body)
    return buf.getvalue()


class LoopServer:
    """本机回环 HTTP：可切 payload / ETag / Last-Modified，并记录 Range 头。"""

    def __init__(self, payload=b"", etag="", last_modified="", allow_range=True):
        self.payload = payload
        self.etag = etag
        self.last_modified = last_modified
        self.allow_range = allow_range
        self.hits = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.hits.append(self.headers.get("Range"))
                rng = self.headers.get("Range")
                if rng and outer.allow_range:
                    start = int(rng.split("=")[1].split("-")[0])
                    body = outer.payload[start:]
                    self.send_response(206)
                    self.send_header("Content-Range",
                                     f"bytes {start}-{len(outer.payload) - 1}/{len(outer.payload)}")
                else:
                    body = outer.payload
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                if outer.etag:
                    self.send_header("ETag", outer.etag)
                if outer.last_modified:
                    self.send_header("Last-Modified", outer.last_modified)
                self.end_headers()
                self.wfile.write(body)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/pkg.bin"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def serve(blob, **kw):
    srv = LoopServer(blob, **kw)
    return srv


class Issue36ZipSlipTest(unittest.TestCase):
    """#36 blocker：盘符 / UNC / 绝对路径 / 符号链接不得越出目标根。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.target = self.base / "portable_config"
        self.target.mkdir()
        self._old_la = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = str(self.base / "appdata")
        self._old_cand = dc.build_url_candidates
        dc.build_url_candidates = lambda url, mode: [""]
        self.addCleanup(self._restore)

    def _restore(self):
        dc.build_url_candidates = self._old_cand
        if self._old_la is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old_la
        self.tmp.cleanup()

    def test_members_reject_drive_unc_abs_and_ads(self):
        bad = [
            "C:/mpvcb_a5_evil.lua", "C:evil.lua", "c:\\evil.lua",
            "//server/share/evil.lua", "\\\\server\\share\\evil.lua",
            r"\\?\C:\evil.lua", "/etc/passwd", "a/../../evil.lua",
            "a.lua:stream", "NUL.lua",
        ]
        take, dropped = dc.archive_members(bad + ["scripts/ok.lua"], {"keep": ["*"]})
        self.assertEqual([r for _n, r in take], ["scripts/ok.lua"])
        self.assertEqual(len(dropped), len(bad), dropped)

    def test_strip_cannot_launder_traversal(self):
        take, dropped = dc.archive_members(
            ["top/C:/evil.lua", "top/../../evil.lua", "top/scripts/ok.lua"],
            {"keep": ["*"], "strip": 1})
        self.assertEqual([r for _n, r in take], ["scripts/ok.lua"])
        self.assertEqual(len(dropped), 2)

    def test_install_archive_drive_letter_never_escapes(self):
        drive = self.base.drive or "C:"
        evil = f"{drive}/mpvcb_a5_drive_escape.lua"
        blob = zip_blob({
            "scripts/ok.lua": "ok",
            evil.replace("\\", "/"): "pwned",
            "../../escaped.lua": "pwned",
            r"\\server\share\evil.lua": "pwned",
        })
        srv = serve(blob)
        self.addCleanup(srv.stop)
        item = {"id": "t", "name": "x", "kind": "script", "archive": True,
                "dest": "", "url": srv.url, "keep": ["*"], "sha256": sha(blob)}
        r = dc.install_archive(self.target, item)
        self.assertTrue(r["ok"], r)
        self.assertTrue((self.target / "scripts" / "ok.lua").is_file())
        self.assertFalse(Path(evil).exists(), "盘符路径写到目标外了")
        self.assertFalse((self.base / "escaped.lua").exists(), ".. 写到目标外了")
        bad_names = [s["name"] for s in r["skipped_members"]]
        self.assertTrue(any("mpvcb_a5_drive_escape" in n for n in bad_names))

    def test_install_archive_rejects_dest_rel_escape(self):
        blob = zip_blob({"a.lua": "A"})
        srv = serve(blob)
        self.addCleanup(srv.stop)
        item = {"id": "t", "name": "x", "kind": "script", "archive": True,
                "dest": "../outside", "url": srv.url, "keep": ["*"], "sha256": ""}
        r = dc.install_archive(self.target, item)
        self.assertFalse(r["ok"])
        self.assertIn("越界", r["detail"])
        self.assertFalse((self.base / "outside" / "a.lua").exists())

    def test_uninstall_refuses_out_of_root_manifest_path(self):
        victim = self.base / "victim.lua"
        victim.write_text("用户重要文件", encoding="utf-8")
        item = dc.by_id("autoload")
        dc.record_install(item, victim, actual_sha=dc._file_sha(victim))
        r = dc.uninstall(self.target, item["id"])
        self.assertFalse(r["ok"])
        self.assertTrue(victim.is_file(), "越界路径的文件被删了")
        self.assertIn(item["id"], dc.installed_map(), "拒绝卸载时不该清记录")

    def test_uninstall_archive_refuses_out_of_root_dest_and_rel(self):
        victim = self.base / "victim.lua"
        victim.write_text("用户重要文件", encoding="utf-8")
        item = dc.by_id("uosc")
        data = dc.load_manifest()
        data["items"]["uosc"] = {
            "id": "uosc", "name": "uosc", "kind": "script", "dest": "../",
            "install_kind": "archive", "installed_files": [
                {"rel": "../victim.lua", "sha256": dc._file_sha(victim)}],
        }
        self.assertTrue(dc.save_manifest(data))
        r = dc.uninstall(self.target, "uosc")
        self.assertFalse(r["ok"])
        self.assertTrue(victim.is_file(), "越界相对路径的文件被删了")

    def test_uninstall_refuses_symlink_inside_target(self):
        """无管理员权限也能验：用 mock 标记符号链接，卸载必须拒绝。"""
        item = dc.by_id("autoload")
        p = self.target / item["dest"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("链接目标在外部", encoding="utf-8")
        dc.record_install(item, p, actual_sha=dc._file_sha(p))
        real_is_symlink = Path.is_symlink
        with mock.patch.object(Path, "is_symlink",
                               lambda self: True if self == p else real_is_symlink(self)):
            r = dc.uninstall(self.target, item["id"])
        self.assertFalse(r["ok"])
        self.assertTrue(p.is_file(), "符号链接指向的文件被删了")

    def test_install_rejects_item_dest_escape(self):
        data = dc.load_manifest()
        dc.save_manifest(data)
        with mock.patch.object(dc, "CATALOG", [{
                "id": "evil", "name": "evil", "kind": "script",
                "dest": "../../evil.lua", "url": "http://127.0.0.1/pkg"}]):
            r = dc.install(self.target, "evil")
        self.assertFalse(r["ok"])
        self.assertIn("越界", r["detail"])

    def test_safe_extract_members_rejects_drive_unc(self):
        ok, bad = ins.safe_extract_members(
            ["C:/evil.txt", "C:evil.txt", "//srv/share/x", "../../x", "good/a.txt"],
            self.target)
        self.assertEqual(ok, ["good/a.txt"])
        self.assertEqual(len(bad), 4)

    def test_extract_members_refuses_symlink_parent(self):
        link = (self.target / "link").resolve()
        real_is_symlink = Path.is_symlink
        with mock.patch.object(Path, "is_symlink",
                               lambda self: True if self == link else real_is_symlink(self)):
            ok, bad = ins.safe_extract_members(["link/escape.txt", "good/b.txt"], self.target)
        self.assertIn("link/escape.txt", bad)
        self.assertEqual(ok, ["good/b.txt"])

    def test_extract_archive_refuses_zip_symlink_entry(self):
        zpath = self.base / "sym.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            info = zipfile.ZipInfo("link")
            info.create_system = 3
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, str(self.base))
            zf.writestr("good.txt", "ok")
        with self.assertRaises(RuntimeError) as ctx:
            ins.extract_archive(zpath, self.target / "out")
        self.assertIn("符号链接", str(ctx.exception))


class Issue60DownloadTest(unittest.TestCase):
    """#60：续传 ETag/Last-Modified、总量上限、.meta 伪造。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _write_meta(self, dest, url, total, **extra):
        data = {"url": url, "etag": "", "last_modified": "",
                "total": total, "start": 0}
        data.update(extra)
        dest.with_name(dest.name + ".meta").write_text(
            json.dumps(data), encoding="utf-8")

    def test_etag_change_restarts_full_download(self):
        v1 = b"OLD" * 100
        v2 = b"NEW" * 120
        srv = serve(v1, etag='"v1"')
        self.addCleanup(srv.stop)
        dest = self.dir / "part.bin"
        half = len(v1) // 2
        dest.write_bytes(v1[:half])
        self._write_meta(dest, srv.url, len(v1), etag='"v1"', size=half)
        srv.payload, srv.etag = v2, '"v2"'
        ins.download_file(srv.url, dest, resume=True)
        self.assertEqual(dest.read_bytes(), v2, "旧头接新尾，产生了坏包")
        self.assertEqual(srv.hits, [f"bytes={half}-", None],
                         "ETag 变化时应当放弃 206 尾包并整包重下")

    def test_last_modified_change_restarts_full_download(self):
        payload = b"A" * 400
        srv = serve(payload, last_modified="Mon, 01 Jan 2024 00:00:00 GMT")
        self.addCleanup(srv.stop)
        dest = self.dir / "part.bin"
        half = 200
        dest.write_bytes(payload[:half])
        self._write_meta(dest, srv.url, len(payload),
                         last_modified="Mon, 01 Jan 2024 00:00:00 GMT", size=half)
        srv.last_modified = "Tue, 02 Jan 2024 00:00:00 GMT"
        ins.download_file(srv.url, dest, resume=True)
        self.assertEqual(dest.read_bytes(), payload)
        self.assertEqual(srv.hits, [f"bytes={half}-", None])

    def test_forged_meta_start_and_size_cannot_corrupt_download(self):
        payload = bytes(range(256)) * 4
        srv = serve(payload)
        self.addCleanup(srv.stop)
        dest = self.dir / "part.bin"
        dest.write_bytes(b"X" * 512)
        # 伪造 start=999999 与 size=511（与实际 512 不符）
        self._write_meta(dest, srv.url, len(payload), start=999999, size=511)
        ins.download_file(srv.url, dest, resume=True)
        self.assertEqual(dest.read_bytes(), payload)
        # 先发 Range 探测，发现 .meta 与实际不符后立刻整包重下（不信任伪造起点）
        self.assertEqual(srv.hits, ["bytes=512-", None])

    def test_download_size_cap(self):
        srv = serve(b"x" * 200)
        self.addCleanup(srv.stop)
        dest = self.dir / "big.bin"
        old = ins.MAX_DOWNLOAD_BYTES
        ins.MAX_DOWNLOAD_BYTES = 50
        self.addCleanup(lambda: setattr(ins, "MAX_DOWNLOAD_BYTES", old))
        with self.assertRaises(RuntimeError) as ctx:
            ins.download_file(srv.url, dest)
        self.assertIn("超过上限", str(ctx.exception))
        self.assertFalse(dest.exists(), "超限时不应留下半截文件")
        self.assertFalse(dest.with_name(dest.name + ".meta").exists())

    def test_network_protocol_whitelist(self):
        secret = self.dir / "secret.txt"
        secret.write_text("绝不能读", encoding="utf-8")
        uri = secret.as_uri()
        with self.assertRaises(ValueError):
            net.http_fetch(uri)
        with self.assertRaises(ValueError):
            net.http_head(uri)
        with self.assertRaises(ValueError):
            ins.download_file(uri, self.dir / "out.bin")
        with mock.patch.object(dc, "CATALOG", [{
                "id": "x", "name": "x", "url": uri}]):
            res = dc.check_links()
        self.assertFalse(res[0]["ok"])
        self.assertFalse((self.dir / "out.bin").exists())

    def test_mirror_mode_default_uses_i18n(self):
        try:
            set_lang("en")
            en = ins.default_mirror_mode()
            self.assertNotIn("自动", en)
            self.assertGreater(len(net.build_url_candidates("https://a/b", en)), 1)
            with mock.patch.object(ins, "fetch_latest_release", return_value={
                    "tag": "v1", "name": "x",
                    "assets": [{"name": "a.zip", "size": 1,
                                "url": "https://x/a.zip", "digest": ""}]}):
                plan = ins.plan_install(self.dir / "mpv", mirror_mode=None)
            self.assertEqual(plan["mirror_mode"], en)
        finally:
            set_lang("zh")
        self.assertEqual(ins.default_mirror_mode(), "自动（直连 → 镜像）")
        self.assertGreater(len(net.build_url_candidates("https://a/b", None)), 1)
        self.assertEqual(net.build_url_candidates("https://a/b", "Auto (direct → mirror)"),
                         net.build_url_candidates("https://a/b", "自动（直连 → 镜像）"))
        self.assertEqual(net.build_url_candidates("https://a/b", "Direct GitHub"), [""])


class Issue60InstallTest(unittest.TestCase):
    """#60：复制原子性、分卷校验、archive 回滚、7z/tar 成员边界。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _serve_zip(self, members):
        blob = zip_blob(members)
        srv = serve(blob)
        self.addCleanup(srv.stop)
        return srv, blob

    def test_atomic_copytree_leaves_no_half_install(self):
        srv, blob = self._serve_zip({"portable_config/mpv.conf": "vo=gpu\n"})
        orig = ins.fetch_latest_release
        ins.fetch_latest_release = lambda repo=ins.REPO, timeout=25: {
            "tag": "v1", "name": "x",
            "assets": [{"name": "mpv-lazy.zip", "size": len(blob),
                        "url": srv.url, "digest": "sha256:" + sha(blob)}]}
        self.addCleanup(lambda: setattr(ins, "fetch_latest_release", orig))
        target = self.dir / "install"
        real_replace = ins.os.replace
        calls = []

        def flaky_replace(a, b):
            calls.append((str(a), str(b)))
            if ".portable_config." in str(a):
                raise OSError("模拟复制中断")
            return real_replace(a, b)

        with mock.patch.object(ins.os, "replace", side_effect=flaky_replace):
            r = ins.run_install(target)
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "move")
        self.assertFalse((target / "portable_config").exists())
        leftovers = [p for p in target.glob(".portable_config.*.tmp")]
        self.assertEqual(leftovers, [], "失败后留下半截目录，重跑会被拒")
        self.assertTrue(calls)

    def test_partial_volume_digest_is_not_verified(self):
        blob = b"vol1-bytes"
        srv = serve(blob)
        self.addCleanup(srv.stop)
        orig = ins.fetch_latest_release
        ins.fetch_latest_release = lambda repo=ins.REPO, timeout=25: {
            "tag": "v1", "name": "x", "assets": [
                {"name": "a.7z.001", "size": len(blob), "url": srv.url,
                 "digest": "sha256:" + sha(blob)},
                {"name": "a.7z.002", "size": len(blob), "url": srv.url,
                 "digest": ""},
            ]}
        self.addCleanup(lambda: setattr(ins, "fetch_latest_release", orig))

        def fake_extract(archive, target, progress_cb=None):
            pc = Path(target) / "portable_config"
            pc.mkdir(parents=True, exist_ok=True)
            (pc / "mpv.conf").write_text("vo=gpu\n", encoding="utf-8")
            return "fake"

        with mock.patch.object(ins, "extract_archive", side_effect=fake_extract):
            r = ins.run_install(self.dir / "install")
        self.assertTrue(r["ok"], r)
        self.assertFalse(r["verified"], "2 卷只验 1 卷不能报已校验")
        self.assertEqual(r["unchecked_volumes"], ["a.7z.002"])
        self.assertIn("未完整校验", r["detail"])

        # 两卷都给摘要时才是 verified
        ins.fetch_latest_release = lambda repo=ins.REPO, timeout=25: {
            "tag": "v1", "name": "x", "assets": [
                {"name": "a.7z.001", "size": len(blob), "url": srv.url,
                 "digest": "sha256:" + sha(blob)},
                {"name": "a.7z.002", "size": len(blob), "url": srv.url,
                 "digest": "sha256:" + sha(blob)},
            ]}
        with mock.patch.object(ins, "extract_archive", side_effect=fake_extract):
            r2 = ins.run_install(self.dir / "install2")
        self.assertTrue(r2["ok"], r2)
        self.assertTrue(r2["verified"])

    def test_archive_commit_rolls_back_on_mid_failure(self):
        target = self.dir / "portable_config"
        target.mkdir()
        scripts = target / "scripts"
        scripts.mkdir()
        old = scripts / "a.lua"
        old.write_text("旧文件", encoding="utf-8")
        blob = zip_blob({"scripts/a.lua": "NEW", "scripts/b.lua": "B"})
        srv = serve(blob)
        self.addCleanup(srv.stop)
        item = {"id": "t", "name": "x", "kind": "script", "archive": True,
                "dest": "", "url": srv.url, "keep": ["*"], "sha256": sha(blob)}
        orig = dc._move_atomic
        n = [0]

        def fail_second(src, dst):
            n[0] += 1
            if n[0] == 2:
                raise OSError("模拟第二个文件就位失败")
            return orig(src, dst)

        with mock.patch.object(dc, "_move_atomic", side_effect=fail_second):
            r = dc.install_archive(target, item, overwrite=True)
        self.assertFalse(r["ok"])
        self.assertTrue(r.get("rolled_back"))
        self.assertEqual(old.read_text(encoding="utf-8"), "旧文件", "原文件没回滚")
        self.assertFalse((scripts / "b.lua").exists(), "新文件残留")
        self.assertEqual(list(scripts.glob("*.bak-*")), [], "回滚后不该留备份")

    def test_tar_slip_is_refused_before_extraction(self):
        tpath = self.dir / "evil.tar"
        with tarfile.open(tpath, "w") as tf:
            data = b"pwned"
            info = tarfile.TarInfo("../../evil.txt")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        out = self.dir / "out"
        with mock.patch.object(ins.shutil, "which", return_value="tar"):
            with self.assertRaises(RuntimeError) as ctx:
                ins.extract_archive(tpath, out)
        self.assertIn("越界", str(ctx.exception))
        self.assertFalse((self.dir / "evil.txt").exists())

    def test_7z_listing_is_checked_before_extraction(self):
        ap = self.dir / "a.7z.001"
        ap.write_bytes(b"7z fake")
        listing = "Path = a.7z\nPath = ../../evil.txt\n"
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=listing, stderr=""))
        with mock.patch.object(ins.shutil, "which", return_value="fake7z"):
            with mock.patch.object(ins.subprocess, "run", run):
                with self.assertRaises(RuntimeError) as ctx:
                    ins.extract_archive(ap, self.dir / "out")
        self.assertIn("越界", str(ctx.exception))
        self.assertEqual(run.call_count, 1, "越界时不该执行 7z x")
        self.assertIn("l", run.call_args[0][0])

    def test_7z_clean_listing_allows_extract(self):
        ap = self.dir / "a.7z"
        ap.write_bytes(b"7z fake")
        listing = "Path = a.7z\nPath = portable_config\\mpv.conf\n"
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout=listing, stderr=""))
        with mock.patch.object(ins.shutil, "which", return_value="fake7z"):
            with mock.patch.object(ins.subprocess, "run", run):
                self.assertEqual(ins.extract_archive(ap, self.dir / "out"), "7z")
        self.assertEqual(run.call_count, 2)


class Issue60MdRenderAndUpdateTest(unittest.TestCase):
    """#60：mdrender URL 双重转义 / `<code>` 内链接；update 类型与 semver。"""

    def test_url_escaped_once_and_code_keeps_literal_link(self):
        out = mdrender.to_html("[文档](https://x.test/a?p=1&q=2)")
        self.assertIn('href="https://x.test/a?p=1&amp;q=2"', out)
        self.assertNotIn("&amp;amp;", out)
        out2 = mdrender.to_html("`[不是链接](https://x.test/)` 和 [真链接](https://x.test/)")
        self.assertIn("<code>[不是链接](https://x.test/)</code>", out2)
        self.assertEqual(out2.count("<a "), 1)
        out3 = mdrender.to_html("[本地](file:///etc/passwd)")
        self.assertNotIn("<a ", out3)
        self.assertIn("本地", out3)

    def test_update_non_object_json_does_not_crash(self):
        srv = serve(b"[]")
        self.addCleanup(srv.stop)
        self.assertIsNone(update.check_tool_update(current="0.1.0", manifest_url=srv.url))
        srv.payload = json.dumps({"version": "9.9.9", "url": "https://x",
                                  "notes": "n"}).encode()
        self.assertEqual(update.check_tool_update("0.1.0", srv.url)["version"], "9.9.9")

    def test_semver_pre_release_and_old_tag(self):
        self.assertTrue(update.is_newer("1.0.0-rc.10", "1.0.0-rc.2"))
        self.assertFalse(update.is_newer("1.0.0-rc.2", "1.0.0-rc.10"))
        self.assertTrue(update.is_newer("1.0.0", "1.0.0-rc.10"))
        self.assertFalse(update.is_newer("1.0.0-rc.1", "1.0.0"))
        with mock.patch.object(update, "fetch_latest_release",
                               return_value={"tag": "v20250101"}):
            self.assertIsNone(update.check_lazy_update("v20260510"))
        with mock.patch.object(update, "fetch_latest_release",
                               return_value={"tag": "v20260601"}):
            self.assertEqual(update.check_lazy_update("v20260510"), "v20260601")
        with mock.patch.object(update, "fetch_latest_release", return_value=[]):
            self.assertIsNone(update.check_lazy_update("v20260510"))

    def test_fetch_latest_release_rejects_non_object_json(self):
        srv = serve(b"[]")
        self.addCleanup(srv.stop)
        with mock.patch.object(ins, "http_fetch", return_value=b"[]"):
            with self.assertRaises(ValueError):
                ins.fetch_latest_release()


if __name__ == "__main__":
    unittest.main()
