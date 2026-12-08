"""壳侧：所有控制台子进程必须带 CREATE_NO_WINDOW（回归闸）。

背景（2026-12-08，用户实测）：窗口版是 PyInstaller ``--noconsole``，界面上
``setInterval(refreshReal, 8000)`` 每 8 秒请求一次 ``/api/real/status``，
后端那一下 ``tasklist`` 没有隐藏标志 → 每 8 秒闪一个黑框，只要窗口开着就一直在闪。
修法：``standalone/core.py`` 的 ``NO_WINDOW``，app.py 用 ``**core.NO_WINDOW``。

DIALux 本体、Chrome 这类真窗口程序不加（隐藏等于把界面藏了）。
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = [ROOT / "standalone" / "app.py", ROOT / "standalone" / "core.py"]

ACCEPT_NAMES = {"NO_WINDOW", "no_window_kwargs"}


def _is_hidden(node: ast.Call) -> bool:
    for k in node.keywords:
        if k.arg == "creationflags":
            return True
        if k.arg is not None:
            continue
        v = k.value
        if isinstance(v, ast.Call):
            name = getattr(v.func, "id", None) or getattr(v.func, "attr", None)
        elif isinstance(v, ast.Name):
            name = v.id
        elif isinstance(v, ast.Attribute):
            name = v.attr
        else:
            name = None
        if name in ACCEPT_NAMES:
            return True
    return False


def test_subprocess_calls_hide_console():
    missing: list[str] = []
    for f in FILES:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            if not (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)
                    and fn.value.id == "subprocess"):
                continue
            if not _is_hidden(node):
                missing.append(f"{f.relative_to(ROOT).as_posix()}:{node.lineno} subprocess.{fn.attr}")

    assert not missing, (
        "以下子进程没带 **NO_WINDOW，窗口版会闪黑框：\n  " + "\n  ".join(missing)
    )
