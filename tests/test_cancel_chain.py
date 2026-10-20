# -*- coding: utf-8 -*-
"""项7 · 取消链接线（2026-10-19 E 阶段2）：杀树之后要清 DIALux 遗留文件对话框。

回执实测 2/2 轮：只杀进程时打开着的导入/保存对话框原样留下（人工 PostMessage
id=2 才收掉）。修法＝接 dc 现成的 `uia.driver.cancel_file_dialogs`，本仓不写第二份。

这里用**假模块**验接线与顺序（不碰真机、不需要 Windows）：把
`src.executor.uia.driver` 换成 spy，把 `sys.platform` 换成 win32，看调用是否发生、
参数是否对；再验非 Windows 时干净短路、无进程时不误报「已取消」。
"""
from __future__ import annotations

import os
import sys
import types

import pytest


@pytest.fixture()
def app_real_mod(monkeypatch):
    """app_real import 依赖平台（optiflow.commands）与壳（core）：两条路都铺好。

    平台定位与 test_summary_shell 同一套：env GUANGSHU_OPTIFLOW → 同级检出。
    """
    from pathlib import Path
    here = Path(__file__).resolve().parent.parent
    if str(here / "standalone") not in sys.path:
        sys.path.insert(0, str(here / "standalone"))
    opt = os.environ.get("GUANGSHU_OPTIFLOW") or str(
        here.parent / "dialux-compiler-received" / "optiflow")
    if not Path(opt, "src", "optiflow").is_dir():
        pytest.skip(f"缺平台仓（设 GUANGSHU_OPTIFLOW）：{opt}")
    os.environ.setdefault("GUANGSHU_OPTIFLOW", opt)
    if str(Path(opt, "src")) not in sys.path:
        sys.path.append(str(Path(opt, "src")))
    import app_real
    return app_real


def _install_fake_driver(monkeypatch, spy: dict):
    """把 src.executor.uia.driver 换成带 spy 的假模块（父包一并塞，import 会先查 sys.modules）。"""
    fake = types.ModuleType("src.executor.uia.driver")

    def cancel_file_dialogs(process_name: str = "DIALux_x64") -> int:
        spy["called"] = spy.get("called", 0) + 1
        spy["process_name"] = process_name
        return spy.get("return", 0)

    fake.cancel_file_dialogs = cancel_file_dialogs
    for name in ("src", "src.executor", "src.executor.uia"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "src.executor.uia.driver", fake)


def test_cancel_calls_dc_cleanup_with_default_process(app_real_mod, monkeypatch):
    """Windows 上取消 → 必须调 dc 的 cancel_file_dialogs（默认进程名）。"""
    spy: dict = {"return": 2}
    _install_fake_driver(monkeypatch, spy)
    monkeypatch.setattr(sys, "platform", "win32")
    assert app_real_mod._cancel_leftover_dialogs() == 2
    assert spy["called"] == 1 and spy["process_name"] == "DIALux_x64"


def test_cancel_active_kills_tree_then_cleans(app_real_mod, monkeypatch):
    """杀树与清理都要发生，且返回值只反映「是否真发起取消」（不被清理结果绑架）。"""
    spy: dict = {"return": 1}
    _install_fake_driver(monkeypatch, spy)
    monkeypatch.setattr(sys, "platform", "win32")

    killed: dict = {}

    class _RunningProc:
        def poll(self):
            return None                       # 还活着 → 该杀

    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", _RunningProc())
    monkeypatch.setattr(app_real_mod.core, "kill_tree", lambda p: killed.update(hit=True))

    assert app_real_mod.cancel_active() is True
    assert killed.get("hit") is True, "杀树必须在取消链里"
    assert spy["called"] == 1, "清遗留对话框必须在取消链里（项7）"


def test_cancel_without_process_still_cleans_but_returns_false(app_real_mod, monkeypatch):
    """没进程可杀：返回 False（界面文案不变），但遗留对话框仍清一次。"""
    spy: dict = {"return": 1}
    _install_fake_driver(monkeypatch, spy)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", None)
    assert app_real_mod.cancel_active() is False
    assert spy["called"] == 1


def test_cancel_is_noop_off_windows(app_real_mod, monkeypatch):
    """非 Windows：干净短路，不 import dc、不报错（离线链/开发机不受影响）。"""
    spy: dict = {}
    _install_fake_driver(monkeypatch, spy)
    monkeypatch.setattr(sys, "platform", sys.platform if sys.platform != "win32" else "darwin")
    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", None)
    assert app_real_mod._cancel_leftover_dialogs() == 0
    assert app_real_mod.cancel_active() is False
    assert "called" not in spy


def test_cleanup_failure_never_raises(app_real_mod, monkeypatch):
    """清理失败（缺仓/缺 pywin32…）吞异常回 0——进程已杀，不能反手变报错。"""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(app_real_mod.core, "REPO", "/nonexistent/repo")
    assert app_real_mod._cancel_leftover_dialogs() == 0


def test_cancel_step_event_reaches_sink(app_real_mod, monkeypatch):
    """清理结果进 STEP 流（Tk 日志窗看得到），且不改契约参数。"""
    events: list = []
    app_real_mod.set_step_sink(events.append)
    monkeypatch.setattr(sys, "platform", "win32")

    class _RunningProc:
        def poll(self):
            return None

    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", _RunningProc())
    monkeypatch.setattr(app_real_mod.core, "kill_tree", lambda p: None)
    monkeypatch.setattr(app_real_mod, "_cancel_leftover_dialogs", lambda: 1)

    assert app_real_mod.cancel_active() is True
    assert [e["name"] for e in events] == ["cancel-dialogs"]
    assert events[0]["ok"] is True and "1 个" in events[0]["detail"]
    app_real_mod.set_step_sink(None)
