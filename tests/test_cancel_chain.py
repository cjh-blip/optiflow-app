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
    assert app_real_mod._cancel_leftover_dialogs() == (2, "found")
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
    assert app_real_mod._cancel_leftover_dialogs() == (0, "non-win32")
    assert app_real_mod.cancel_active() is False
    assert "called" not in spy


def test_cleanup_failure_never_raises(app_real_mod, monkeypatch):
    """清理失败（缺仓/缺 pywin32…）吞异常回 0——进程已杀，不能反手变报错。

    2026-10-20 改：失败必须**带原因码回来**（不再只是 logger.warning），
    因为真机那轮就是静默 0，日志里看不出是没清到还是没跑起来。
    """
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(app_real_mod.core, "REPO", "/nonexistent/repo")
    n, note = app_real_mod._cancel_leftover_dialogs()
    assert n == 0
    assert isinstance(note, str) and note, "原因码不能空（静默零已废）"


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
    monkeypatch.setattr(app_real_mod, "_cancel_leftover_dialogs", lambda: (1, "found"))

    assert app_real_mod.cancel_active() is True
    assert [e["name"] for e in events] == ["input-cancel", "cancel-residual", "cancel-dialogs"]
    dlg = events[2]
    assert dlg["ok"] is True and "1 个" in dlg["detail"]
    app_real_mod.set_step_sink(None)


# ------------------------------------------------------------ 2026-10-20 真机零信号
# 回执：Tk 日志窗、GUI 控制台、回执正文三处都没有 cancel-dialogs ——
# 上面六项过了，真机却零信号。以下三项把「静默」本身钉死。

def test_cancel_step_emits_even_when_nothing_was_cleaned(app_real_mod, monkeypatch):
    """清到 0 个也必须发一行（ok=false + 原因），不能跟『没跑起来』长得一样。"""
    _install_fake_driver(monkeypatch, {"return": 0})
    monkeypatch.setattr(sys, "platform", "win32")
    events: list = []
    app_real_mod.set_step_sink(events.append)
    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", None)

    app_real_mod.cancel_active()

    assert [e["name"] for e in events] == ["input-cancel", "cancel-residual", "cancel-dialogs"], "零清理也要有信号"
    dlg = events[2]
    assert dlg["ok"] is False
    assert "0 个" in dlg["detail"]
    app_real_mod.set_step_sink(None)


def test_cancel_step_carries_the_error_when_cleanup_raises(app_real_mod, monkeypatch):
    """清理抛异常：不外传、但**原因进 detail**（2026-10-20 只剩 logger.warning 的教训）。"""
    fake = types.ModuleType("src.executor.uia.driver")

    def boom(process_name: str = "DIALux_x64") -> int:
        raise RuntimeError("pywin32 missing on purpose")

    fake.cancel_file_dialogs = boom
    for name in ("src", "src.executor", "src.executor.uia"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "src.executor.uia.driver", fake)
    monkeypatch.setattr(sys, "platform", "win32")
    events: list = []
    app_real_mod.set_step_sink(events.append)
    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", None)

    assert app_real_mod.cancel_active() is False        # 绝不外传
    assert [e["name"] for e in events] == ["input-cancel", "cancel-residual", "cancel-dialogs"]
    dlg = events[2]
    assert dlg["ok"] is False
    assert "清理失败" in dlg["detail"]
    assert "pywin32 missing on purpose" in dlg["detail"], "原因码必须带原文"
    app_real_mod.set_step_sink(None)


def test_foreign_src_purge_keeps_this_repo_and_drops_others(app_real_mod, monkeypatch):
    """清场只动仓外那份：本仓 src 保留，别的检出的子树清掉。"""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", None)

    # 本仓这份：文件在仓内 → 必须保留
    keep = types.ModuleType("src")
    keep.__file__ = str(app_real_mod.Path(app_real_mod.core.REPO) / "src" / "__init__.py")
    # 别的检出那份：文件在仓外 → 必须清掉
    foreign = types.ModuleType("src.elsewhere")
    foreign.__file__ = "/some/other/checkout/src/elsewhere.py"
    monkeypatch.setitem(sys.modules, "src", keep)
    monkeypatch.setitem(sys.modules, "src.elsewhere", foreign)

    app_real_mod._purge_foreign_src(str(app_real_mod.core.REPO))

    assert sys.modules.get("src") is keep, "本仓的 src 不许被清"
    assert "src.elsewhere" not in sys.modules, "仓外的 src 子树必须清掉"


def test_shadowed_src_triggers_purge_and_retry(app_real_mod, monkeypatch):
    """首 import 因挡路的假 `src`（非包）失败 → 清场后重试，挡路那份被换掉。

    这条对应 2026-10-20 真机零信号的候选根因：import 抛 ModuleNotFoundError、
    被尽力而为吞掉、日志只剩 logger.warning。真机是否正是这条，Mac 上证不了，
    归 Windows 下一轮；本条只钉「挡路必被清、重试必发生」。
    """
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(app_real_mod._ACTIVE, "proc", None)
    snapshot = {k: v for k, v in sys.modules.items()
                if k == "src" or k.startswith("src.")}
    try:
        # 冷启动：前面测试灌进缓存的 src.* 会让 import 命中子模块、跳过清场重试，单跑/整跑必须同态
        for k in [k for k in sys.modules if k == "src" or k.startswith("src.")]:
            sys.modules.pop(k, None)
        shadow = types.ModuleType("src")          # 非包：首 import 必抛 ModuleNotFoundError
        sys.modules["src"] = shadow               # 手动设：finally 的 snapshot 恢复是唯一还原权威
        n, note = app_real_mod._cancel_leftover_dialogs()
        assert n == 0 and note, "不抛、带原因码回来"
        assert sys.modules.get("src") is not shadow, "挡路的 src 必须在重试前被清掉"
    finally:
        for k in [k for k in sys.modules if k == "src" or k.startswith("src.")]:
            sys.modules.pop(k, None)
        sys.modules.update(snapshot)
