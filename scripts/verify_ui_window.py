"""P0-F 验收：起真壳窗口 → 抓图 → 点击 → 抓图。

分两个阶段，用 --stage 区分，避免一次跑两分钟看不清卡在哪：

    python scripts/verify_ui_window.py --stage shot     只起壳并抓一张（量坐标用）
    python scripts/verify_ui_window.py --stage full     完整流程：开始→停止→再跑完

壳用 ``--url`` 直连我自己起的后端，这样端口与鉴权都在我手里，
不依赖壳随机分配的 token。界面代码是真 ui.html，走的是真 WebView2。
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "standalone" / "app.py"
SHELL = ROOT / "shell" / "target" / "release" / "guangshu-shell.exe"
OPTIFLOW = Path(os.environ.get("VERIFY_OPTIFLOW_REPO", r"D:\dev\OptiFlow-p0-progress"))
PARSER_REPO = Path(os.environ.get("VERIFY_PARSER_REPO", r"D:\dev\dialux-compiler"))
OUT = ROOT / "build" / "ui_verify"
HOME = OUT / "home"
PORT = 8899
#: 示例图纸（随包携带）。直接往输入框里打，不依赖「填入示例路径」按钮。
SAMPLE_DXF = ROOT / "standalone" / "samples" / "布局图.dxf"

user32 = ctypes.windll.user32


def http(path: str, body: dict | None = None, timeout: float = 30.0):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data,
                                 headers={"content-type": "application/json"} if data else {})
    with op.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait_ping(limit: float = 90.0) -> bool:
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        try:
            if http("/api/ping", timeout=2.0).get("app") == "optiflow-plan-import":
                return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


def find_window(substr: str = "光枢", limit: float = 90.0):
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _l):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if substr in buf.value:
            found.append((hwnd, buf.value))
        return True

    found = []
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        found.clear()
        user32.EnumWindows(cb, 0)
        if found:
            return found
        time.sleep(0.5)
    return []


def shot(hwnd: int, name: str) -> str:
    out = OUT / name
    sys.path.insert(0, str(ROOT / "scripts"))
    from capture_shell_window import capture  # noqa: PLC0415

    w, h = capture(hwnd, str(out))
    print(f"  抓图 {out.name}（{w}x{h}）")
    return str(out)


def click(hwnd: int, rel_x: int, rel_y: int) -> tuple[int, int]:
    """按窗口内相对坐标点击。抓图坐标就是相对窗口左上角的，别拿屏幕坐标混用。"""
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    x, y = rect.left + int(rel_x), rect.top + int(rel_y)
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.1)
    user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
    time.sleep(0.08)
    user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
    return x, y


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def send_unicode(text: str) -> None:
    """用 SendInput + KEYEVENTF_UNICODE 打任意字符（含中文与反斜杠）。

    keybd_event 只能发虚拟键码，打不了中文路径；webview 的输入框要的是字符。
    """
    KEYEVENTF_UNICODE = 0x0004
    KEYEVENTF_KEYUP = 0x0002
    inputs = []
    for ch in text:
        for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
            item = INPUT()
            item.type = 1  # INPUT_KEYBOARD
            item.u.ki = KEYBDINPUT(0, ord(ch), flags, 0, None)
            inputs.append(item)
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(INPUT))


def type_number(text: str) -> None:
    """先 Ctrl+A 全选，再逐位敲数字（只要数字，不处理字符集）。"""
    user32.keybd_event(0x11, 0, 0, 0)          # CTRL down
    user32.keybd_event(0x41, 0, 0, 0)          # A
    user32.keybd_event(0x41, 0, 2, 0)
    user32.keybd_event(0x11, 0, 2, 0)
    time.sleep(0.12)
    for ch in text:
        vk = ord(ch)
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)
        time.sleep(0.04)


def start_backend():
    env = dict(os.environ)
    env["GUANGSHU_HOME"] = str(HOME)
    env["GUANGSHU_OPTIFLOW"] = str(OPTIFLOW)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.Popen(
        [sys.executable, str(APP), "--serve", "--no-open", "--port", str(PORT),
         "--optiflow", str(OPTIFLOW), "--repo", str(PARSER_REPO)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", env=env, cwd=str(ROOT))


def start_shell():
    env = dict(os.environ)
    env["GUANGSHU_OPTIFLOW"] = str(OPTIFLOW)
    return subprocess.Popen([str(SHELL), "--url", f"http://127.0.0.1:{PORT}/"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", env=env, cwd=str(ROOT))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["shot", "full"], default="shot")
    ap.add_argument("--click", help="x,y 点击坐标（stage=shot 时用，量坐标）")
    ap.add_argument("--wait", type=float, default=3.0)
    args = ap.parse_args(argv)

    OUT.mkdir(parents=True, exist_ok=True)
    if not SHELL.is_file():
        print(f"找不到壳：{SHELL}（先 cd shell && cargo build --release）")
        return 1

    backend = start_backend()
    shell = None
    try:
        if not wait_ping():
            print("后端起不来")
            return 1
        print(f"后端就绪 http://127.0.0.1:{PORT}")

        shell = start_shell()
        wins = find_window()
        if not wins:
            print("壳窗口没出现")
            return 1
        hwnd, title = wins[0]
        print(f"壳窗口 hwnd={hwnd} title={title!r}")

        time.sleep(2.5)           # 等 WebView2 首帧渲染
        shot(hwnd, f"{args.stage}_01_ready.png")

        if args.click:
            x, y = (int(v) for v in args.click.split(","))
            ax, ay = click(hwnd, x, y)
            print(f"点击窗口内 ({x},{y}) → 屏幕 ({ax},{ay})")
            time.sleep(args.wait)
            shot(hwnd, f"{args.stage}_02_after_click.png")

        if args.stage == "full":
            # 默认目标 500 lx 在 208（97.66 m²）上算出来 406.7，差 93 lx 不过校验，
            # plan 一步失败就看不到第二条流水。验收不是验算法，把目标改成 400。
            print("⓪ 直接往「房间布局」里打路径（示例按钮点不动，不赌它）")
            click(hwnd, 320, 170)
            time.sleep(0.4)
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x41, 0, 0, 0)
            user32.keybd_event(0x41, 0, 2, 0)
            user32.keybd_event(0x11, 0, 2, 0)
            time.sleep(0.2)
            send_unicode(str(SAMPLE_DXF))
            time.sleep(0.8)
            shot(hwnd, "full_00a_sample.png")

            print("① 把「目标 lx」改成 400")
            click(hwnd, 1025, 249)
            time.sleep(0.4)
            type_number("400")
            time.sleep(0.4)
            shot(hwnd, "full_00_target400.png")

            print("② 点「开始跑流水线」")
            click(hwnd, 1081, 285)
            time.sleep(4.0)
            shot(hwnd, "full_01_running.png")

            print("③ 等流水线跑完（plan + export，实测约 75s）")
            time.sleep(85)
            shot(hwnd, "full_02_done.png")

            print("④ 再起一条，然后点「停止」")
            click(hwnd, 1081, 285)
            time.sleep(4.0)
            ax, ay = click(hwnd, 1164, 326)
            print(f"   停止按钮 → 屏幕 ({ax},{ay})")
            time.sleep(2.5)
            shot(hwnd, "full_03_cancelled.png")
        return 0
    finally:
        if shell is not None:
            shell.terminate()
            try:
                shell.wait(timeout=10)
            except subprocess.TimeoutExpired:
                shell.kill()
        backend.terminate()
        try:
            backend.wait(timeout=15)
        except subprocess.TimeoutExpired:
            backend.kill()


if __name__ == "__main__":
    raise SystemExit(main())
