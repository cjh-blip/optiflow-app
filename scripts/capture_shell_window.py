"""PrintWindow 抓壳窗口（不许屏幕级截图）。

用法：

    python scripts/capture_shell_window.py --out shot.png [--title 光枢] [--pid 1234]

为什么用 PrintWindow 而不是屏幕截图：屏幕抓图会把别的窗口、任务栏、以及
cjh 桌面上的任何东西一起拍进去；PrintWindow 只向目标窗口要一份它自己渲染的
位图。PW_RENDERFULLCONTENT(2) 是 WebView2 这类 GPU 合成窗口能出图的必需标志，
普通模式抓出来是全黑。
"""
from __future__ import annotations

import argparse
import ctypes
import sys
from ctypes import wintypes

from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

PW_RENDERFULLCONTENT = 0x00000002
DIB_RGB_COLORS = 0
BI_RGB = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def find_windows(title_substr: str, pid: int | None = None):
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if title_substr and title_substr not in title:
            return True
        if pid is not None:
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value != pid:
                return True
        found.append((hwnd, title))
        return True

    user32.EnumWindows(cb, 0)
    return found


def capture(hwnd: int, out_path: str) -> tuple[int, int]:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise OSError("GetWindowRect 失败")
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise OSError(f"窗口尺寸不合法：{width}x{height}")

    hdc_win = user32.GetWindowDC(hwnd)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_win, width, height)
    gdi32.SelectObject(hdc_mem, hbmp)

    ok = user32.PrintWindow(hwnd, hdc_mem, PW_RENDERFULLCONTENT)
    if not ok:
        # 有些窗口拒绝 PrintWindow：退到 BitBlt（仍是窗口内容，不是屏幕）
        gdi32.BitBlt(hdc_mem, 0, 0, width, height, hdc_win, 0, 0, 0x00CC0020)

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = width
    bmi.bmiHeader.biHeight = -height          # 负数 = 自上而下
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = BI_RGB

    buf = ctypes.create_string_buffer(width * height * 4)
    got = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)

    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_win)

    if got == 0:
        raise OSError("GetDIBits 没取到像素")

    img = Image.frombuffer("RGB", (width, height), buf, "raw", "BGRX", 0, 1)
    img.save(out_path)
    return width, height


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="光枢")
    ap.add_argument("--pid", type=int)
    args = ap.parse_args(argv)

    targets = find_windows(args.title, args.pid)
    if not targets:
        print(f"没找到标题含 {args.title!r} 的可见窗口")
        return 1
    for hwnd, title in targets:
        print(f"窗口 hwnd={hwnd} title={title!r}")
    hwnd, title = targets[0]
    width, height = capture(hwnd, args.out)
    print(f"已抓 {args.out}（{width}x{height}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
