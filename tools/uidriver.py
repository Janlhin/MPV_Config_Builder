# -*- coding: utf-8 -*-
"""实机验证用的浏览器驱动（零依赖：手写 WebSocket + Chrome DevTools Protocol）。

抽出来是因为现在有两个验证脚本要用它：
  · `tools/verify.py ui`       候选值下拉
  · `tools/verify.py presets`  我自己的预设

**不装 Playwright / Selenium** —— 这个项目"零第三方依赖"的约束在验证工具上
一样成立。Edge / Chrome 本身就能开调试端口，用 stdlib 的 socket 讲 WebSocket
足够了（只用到文本帧）。

用法：
    from uidriver import find_browser, launch, connect, wait_page
    proc = launch(9222)                 # 起一个 headless 浏览器
    c = connect(9222)                   # 连上，拿到 CDP 客户端
    wait_page(c, "http://127.0.0.1:8765/advanced.html")
    c.js("document.title")
    c.click(100, 200)
    proc.terminate()
"""
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

BROWSER_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def find_browser():
    """返回浏览器路径；没有就返回 None，由调用方决定跳过还是失败。

    旧版在这里 sys.exit，会把 `verify.py all` 整个中断（#48）：缺浏览器是
    「未验证」，应该记成 ⏭ 跳过并继续跑后面的检查，而不是让门禁崩溃。
    """
    for c in BROWSER_CANDIDATES:
        if os.path.exists(c):
            return c
    return None


class CDP:
    """极简 WebSocket 客户端（只够用 CDP：文本帧、无分片、服务端帧不掩码）。"""

    def __init__(self, ws_url):
        u = urlparse(ws_url)
        s = socket.create_connection((u.hostname, u.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\n"
                   "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
                   ).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += s.recv(4096)
        assert b"101" in buf.split(b"\r\n")[0], buf[:200]
        self.sock, self.buf, self.n = s, buf.split(b"\r\n\r\n", 1)[1], 0

    def _frame(self, payload):
        data, mask = payload.encode(), os.urandom(4)
        n = len(data)
        hdr = b"\x81"
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + n.to_bytes(2, "big")
        else:
            hdr += bytes([0x80 | 127]) + n.to_bytes(8, "big")
        self.sock.sendall(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _exact(self, n):
        out = self.buf
        while len(out) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError
            out += chunk
        self.buf = out[n:]
        return out[:n]

    def _read(self):
        _, b1 = self._exact(2)
        ln = b1 & 0x7F
        if ln == 126:
            ln = int.from_bytes(self._exact(2), "big")
        elif ln == 127:
            ln = int.from_bytes(self._exact(8), "big")
        return self._exact(ln).decode("utf-8", "replace")

    def call(self, method, **params):
        self.n += 1
        mid = self.n
        self._frame(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self._read())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def js(self, expr):
        """在页面里求值，返回可 JSON 化的结果。页面里抛异常会在这里抛出来。"""
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True,
                      awaitPromise=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(str(r["exceptionDetails"])[:400])
        return r.get("result", {}).get("value")

    def click(self, x, y):
        for t in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=t, x=x, y=y,
                      button="left", clickCount=1)

    def key(self, name, vk):
        self.call("Input.dispatchKeyEvent", type="rawKeyDown", key=name, code=name,
                  windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
        self.call("Input.dispatchKeyEvent", type="keyUp", key=name, code=name,
                  windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)

    def shot(self, path):
        r = self.call("Page.captureScreenshot", format="png")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(base64.b64decode(r["data"]))
        return path


def launch(port, window="1440,900", headless=True):
    """起一个浏览器进程，调试端口开在 `port`。返回 Popen（用完记得 terminate）。

    固定 `--lang=zh-CN`：界面断言按中文写，测试只要一个确定的环境；
    真实桌面壳首启仍跟随系统（见 i18n.js 的 detectSystemLang）。
    """
    browser = find_browser()
    if not browser:
        raise RuntimeError("没找到 Edge / Chrome —— 这个验证需要本机有一个 Chromium 内核浏览器")
    profile = tempfile.mkdtemp(prefix="dsh-cdp-")
    args = [browser]
    if headless:
        args.append("--headless=new")
    args += [f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
             "--no-first-run", "--no-default-browser-check", "--lang=zh-CN",
             f"--window-size={window}", "--hide-scrollbars",
             "--force-device-scale-factor=1", "about:blank"]
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def connect(port, timeout_s=30):
    """等浏览器起来并连上第一个 page。"""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/list", timeout=1) as f:
                tabs = json.load(f)
            page = next((t for t in tabs if t["type"] == "page"), None)
            if page:
                c = CDP(page["webSocketDebuggerUrl"])
                # 验证脚本不测首次引导：它是 600ms 后弹出的遮罩，会把所有
                # 「初始状态」断言弄脏。每个新文档先标记已看过，生产行为不变。
                c.call("Page.addScriptToEvaluateOnNewDocument", source=(
                    "try{localStorage.setItem('mpvcb-onboarded','1')}catch(e){}"))
                return c
        except Exception:
            pass
        time.sleep(0.5)
    sys.exit(f"等不到浏览器调试端口 {port}")


def wait_page(c, url, wait_s=4.0):
    """导航过去并等一会儿（页面 boot() 要读 options / catalog）。"""
    c.call("Page.enable")
    c.call("Runtime.enable")
    c.call("Page.navigate", url=url)
    time.sleep(wait_s)
    return c


def wait_for(c, js, timeout_s=10.0, interval_s=0.25):
    """轮询执行 js 直到返回真值（原样返回），超时返回 None。

    为什么要有它：页面 JS 注入完成的时刻是随机的，固定 sleep 在快机器上
    只是浪费、在慢机器（CI）上则**不够** —— 2026-10-09 实测：topnav 检查
    在 CI 上间歇红（5 次运行红 1），根因就是固定等 2.2s 后顶栏可能还没注入。
    等「条件成立」，不要猜一个时长。
    """
    deadline = time.time() + timeout_s
    while True:
        try:
            v = c.js(js)
        except Exception:
            v = None
        if v:
            return v
        if time.time() >= deadline:
            return None
        time.sleep(interval_s)


def stop(proc):
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()


class Checker:
    """把 ✅/❌/⏭/⚠ 四类结果收集起来，最后统一判定。

    #48：跳过与警告**不计入 passed**，也不得显示为 ✅ 通过；
    只有真实失败（❌）才让 done() 返回非零。汇总按「通过 N · 跳过 M ·
    警告 K · 失败 J」逐类列出，让门禁的绿灯能区分「验证通过」与「未验证」。
    """

    def __init__(self):
        self.passed = []
        self.skipped = []
        self.warned = []
        self.fails = []

    def add(self, label, ok, detail=""):
        ok = bool(ok)
        print(("  ✅ " if ok else "  ❌ ") + label + (f"  {detail}" if detail else ""))
        (self.passed if ok else self.fails).append(label)
        return ok

    def __call__(self, label, cond, detail=""):
        return self.add(label, cond, detail)

    def skip(self, label, detail=""):
        print("  ⏭  " + label + (f"  {detail}" if detail else ""))
        self.skipped.append(label)
        return False

    def warn(self, label, detail=""):
        print("  ⚠  " + label + (f"  {detail}" if detail else ""))
        self.warned.append(label)
        return False

    def done(self):
        print()
        counts = (f"通过 {len(self.passed)} · 跳过 {len(self.skipped)} · "
                  f"警告 {len(self.warned)} · 失败 {len(self.fails)}")
        if self.fails:
            print(f"❌ {counts}：")
            for f in self.fails:
                print("   - " + f)
            return 1
        if self.warned:
            print(f"⚠ {counts}（警告不得视为通过）")
            return 0
        if self.skipped:
            print(f"⏭ {counts}（跳过项未验证）")
            return 0
        print(f"✅ {counts}")
        return 0
