# -*- coding: utf-8 -*-
"""真机运行时与取消清理链（从 app_real.py 拆出）。

通过 `_ar` 动态代理访问 `app_real` 的模块级状态（`_ACTIVE` / `_STEP_SINK` /
`core` / `RealActionError` / `_cancel_leftover_dialogs`），保证既有
`monkeypatch.setattr(app_real, ...)` 测试接缝 100% 向后兼容。
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("app_real")


def _app_real():
    for name in ("app_real", "standalone.app_real"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "_APP_REAL_MARKER"):
            return mod
    return sys.modules.get("app_real") or sys.modules.get("standalone.app_real") or sys.modules[__name__]


class _RealProxy:
    __slots__ = ()

    def __getattr__(self, name: str) -> Any:
        return getattr(_app_real(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(_app_real(), name, value)


_ar = _RealProxy()

# posted 半点击只清左键：`click()` 的默认按钮，也是本仓唯一在用的。
# 同时清 right/middle 会给「这一轮没点过」的窗口发孤立 WM_RBUTTONUP，
# DefWindowProc 据此生成 WM_CONTEXTMENU（见 cancel_posted_click docstring），
# 代价大于收益。真要用右键，往这个元组里加一个字符串即可。
_POSTED_CLEAR_BUTTONS = ("left",)


#: 失败/取消时这个动作**可能在 DIALux 里留下什么**——逐动作写，不写一句通用话。
#: 依据是该动作实际做的事：导入向导、自动排布、计算模态、打印对话框留下的东西不同。
#: 本工具**不回滚**，这份清单就是「如实代价」的正文；写不出来的动作宁可说「无法判断」。
_RESIDUAL_BY_ACTION: Dict[str, tuple] = {
    "launch_dialux": ("DIALux 可能停在启动/加载中途：窗口在，工程未必就绪",),
    "import_stf": ("可能有只导入一半的空间/房间结构（STF 部分生效）",
                   "可能有未走完的导入向导窗口",
                   ".evo 可能已保存到中途版本的修改"),
    "import_luminaire": ("型号可能已进工程灯具目录，但导入向导没走完",
                         "可能有未关闭的导入文件对话框"),
    "place_luminaires": ("工程灯具目录可能多出本轮导入、但没排布出去的型号",
                         "可能有排布到一半的灯具（数量/坐标不完整）",
                         ".evo 可能未保存：屏幕上的灯在、文件里没有"),
    "replace_luminaires": ("可能有只换了一部分灯具的配光（新旧型号混在工程里）",
                           ".evo 可能未保存"),
    "place_luminaire_at": ("可能只落了部分灯位（少于清单数量）",
                           "已落的灯留在工程里，尚未与图纸核对",
                           ".evo 可能未保存"),
    "calc_surfaces": ("可能只建了部分计算面（面清单不完整）", ".evo 可能未保存"),
    "calc_points": ("可能只放了部分计算点（点清单不完整）", ".evo 可能未保存"),
    "place_furniture": ("可能有已放置、但未与 IR 记录核对的家具", ".evo 可能未保存"),
    "calculate": ("计算可能停在中途：读数仍是上一次的，不能当本轮结果",
                  "DIALux 可能停在计算模态窗口，主界面暂时不可操作"),
    "ugr": ("UGR 可能只测了部分测点/视角（读数不完整）",
            "DIALux 可能停在计算模态窗口"),
    "export_report": ("可能生成了不完整的报告文件（页数/文本层不足）",
                      "可能有未关闭的打印/保存对话框"),
}
#: 表里没有的动作：宁可说不知道，也不给一句假的「无残留」。
_RESIDUAL_UNKNOWN = ("未知动作：无法判断 DIALux 内可能留下什么，请人工检查工程",)


def _dedupe(items: List[str]) -> List[str]:
    return list(dict.fromkeys(items))


def _residual_for(action: str, ok: bool = False) -> List[str]:
    """这个动作失败/取消后可能留下什么；`ok=True`（干净成功）回空表。"""
    if ok:
        return []
    return list(_RESIDUAL_BY_ACTION.get(action, _RESIDUAL_UNKNOWN))


def _residual_from_cleanup(rec: Dict[str, Any], strict_unknown: bool = False) -> List[str]:
    """输入层留下的。三种情况必须分开，不许混成一句「可能有」：

    * 收掉了（`posted_cleared`）→ 空；
    * 有窗口、PostMessage 返回 0 → **真残留**；
    * hwnd=0（no-process/no-window/ambiguous…）→ 既不能断言有、也不能断言没有：
      干净成功时不提（否则每轮一条假红），失败/取消时（`strict_unknown=True`）明说「无法确认」。
    """
    if not rec or rec.get("reason") == "non-win32" or rec.get("posted_cleared"):
        return []
    why = rec.get("reason") or "unknown"
    if rec.get("hwnd"):
        return [f"可能有半截点击的按下态（posted 未清除：hwnd={rec['hwnd']} {why}）"]
    if strict_unknown:
        return [f"无法确认 posted 半点击是否清除（{why}，hwnd=0）"]
    return []


def _emit_residual_step(name: str, title: str, residual: List[str],
                        prefix: str = "") -> None:
    """残留清单进 STEP 流；空表也发一条，让「没有」和「没人说」长得不一样。"""
    sink = _ar._STEP_SINK
    if sink is None:
        return
    body = "；".join(residual) if residual else "无已知残留"
    try:
        sink({"type": "step", "name": name, "title": title,
              "ok": not residual, "detail": (prefix + body)[:400], "progress": None})
    except Exception:                       # noqa: BLE001 - 回调是壳侧的，别让它撵死本轮
        pass


def _emit_cancel_residual_step(rec: Dict[str, Any]) -> None:
    """取消链的如实代价：**不回滚**，逐条说清可能留下什么，绝不说成「取消成功」。"""
    active = _ar._ACTIVE
    action = str(active.get("action") or "")
    proc = active.get("proc")
    alive = callable(getattr(proc, "poll", None)) and proc.poll() is None
    if not action and not alive:
        _ar._emit_residual_step("cancel-residual", "取消后的残留（不回滚）", [],
                                prefix="不回滚：当前没有真机动作在跑，")
        return
    residual = _dedupe(_residual_for(action) + _residual_from_cleanup(rec, strict_unknown=True))
    _ar._emit_residual_step("cancel-residual", "取消后的残留（不回滚）", residual,
                            prefix=f"不回滚：DIALux 内为半成品（{action or '动作未知'}），可能留下：")


def _input_cleanup(phase: str, hwnd: Optional[int] = None,
                   evo: Optional[str] = None) -> Dict[str, Any]:
    """收两处输入残留，返回可进 STEP 的 dict（不抛，不改业务结果）。"""
    try:
        hwnd_i = int(hwnd or 0)             # 传进来的不是数字也不许让清扫炸掉整轮 job
    except (TypeError, ValueError):
        hwnd_i = 0
    rec: Dict[str, Any] = {"phase": phase, "hwnd": hwnd_i,
                           "posted_cleared": False, "keys_released": False,
                           "reason": ""}
    if sys.platform != "win32":
        rec["reason"] = "non-win32"
        return rec
    try:
        from optiflow.uia.input import Win32Input
    except Exception as exc:                # noqa: BLE001 - 清扫不该拉垮真机链
        rec["reason"] = f"no-uia: {type(exc).__name__}"
        return rec
    try:
        if not rec["hwnd"]:
            from optiflow.uia.window import find_dialux_hwnd
            h, why = find_dialux_hwnd(evo)
            rec["hwnd"], rec["reason"] = int(h or 0), why
        else:
            rec["reason"] = "found"     # 调用方已经解析好了，不再猜第二次
        inp = Win32Input(rec["hwnd"])
        if rec["hwnd"]:
            cleared = [inp.cancel_posted_click(b) for b in _POSTED_CLEAR_BUTTONS]
            rec["posted_cleared"] = all(cleared)
        inp.release_all()
        rec["keys_released"] = True
    except Exception as exc:                # noqa: BLE001 - 同上
        rec["reason"] = f"error={type(exc).__name__}: {exc}"[:200]
    return rec


def _emit_input_step(rec: Dict[str, Any]) -> None:
    """把 `_input_cleanup` 的结果送进 STEP 流。"""
    sink = _ar._STEP_SINK
    if sink is None:
        return
    keys = "已跑" if rec["keys_released"] else "失败"
    if rec["reason"] == "non-win32":
        ok, detail = False, "非 Windows，跳过输入清扫"
    elif rec["posted_cleared"] and rec["keys_released"]:
        ok, detail = True, "posted 半点击已清除，系统层按下的键已抬"
    elif rec["hwnd"]:
        why = "PostMessage 返回 0" if rec["reason"] == "found" else rec["reason"]
        ok, detail = False, f"posted 半点击未清除（{why}）；release_all {keys}"
    else:
        ok, detail = False, (f"hwnd=0（{rec['reason']}），posted 半点击未清除；"
                             f"release_all {keys}")
    try:
        sink({"type": "step", "name": f"input-{rec['phase']}",
              "title": f"清理输入状态（{rec['phase']}）", "ok": ok,
              "detail": detail, "progress": None})
    except Exception:                       # noqa: BLE001 - 回调是壳侧的，别让它撵死清扫
        pass


def cancel_active() -> bool:
    """取消正在跑的真机动作：**先杀 runner 进程树，再清 DIALux 遗留文件对话框**。"""
    active = _ar._ACTIVE
    proc = active.get("proc")
    cancelled = False
    if proc is not None and proc.poll() is None:
        _ar.core.kill_tree(proc)
        cancelled = True
    rec = _ar._input_cleanup("cancel", evo=active.get("evo"))
    _ar._emit_input_step(rec)
    _ar._emit_cancel_residual_step(rec)
    n, note = _ar._cancel_leftover_dialogs()
    _ar._emit_cancel_step(n, note)
    return cancelled


def _purge_foreign_src(repo: str) -> None:
    """清掉 `sys.modules` 里不属于本仓的 `src` 子树（重试前净场）。"""
    try:
        root = str(Path(repo).resolve()) + os.sep
    except (OSError, ValueError):
        root = None
    for key in [k for k in list(sys.modules) if k == "src" or k.startswith("src.")]:
        mod = sys.modules.get(key)
        if mod is None:
            continue
        f = getattr(mod, "__file__", None)
        if root and f:
            try:
                if str(Path(f).resolve()).startswith(root):
                    continue                      # 本仓这一份，留着
            except (OSError, ValueError):
                pass
        sys.modules.pop(key, None)


def _cancel_leftover_dialogs() -> tuple[int, str]:
    """调 dc 的 `cancel_file_dialogs`，回 `(清了几个, 原因码)`。"""
    if sys.platform != "win32":
        return 0, "non-win32"
    try:
        repo = str(_ar.core.BUNDLE / "parser") if _ar.core.FROZEN else str(_ar.core.REPO)
        if repo and repo not in sys.path:
            sys.path.insert(0, repo)
        try:
            from src.executor.uia.driver import cancel_file_dialogs
        except ModuleNotFoundError:
            _ar._purge_foreign_src(repo)
            from src.executor.uia.driver import cancel_file_dialogs
        n = int(cancel_file_dialogs())
        if n:
            return n, "found"
        try:
            import win32gui  # noqa: F401 - 与 dc 同一判据：有它才枚举得到模态框
        except Exception:  # noqa: BLE001 - 探针，不参与清理
            return 0, "none-found-no-pywin32"
        return 0, "none-found"
    except Exception as exc:  # noqa: BLE001 - 取消链的清理是尽力而为，不向上传
        logger.warning("清理遗留对话框失败（取消链继续）：%s", exc)
        return 0, f"error={type(exc).__name__}: {exc}"


def _emit_cancel_step(n: int, note: str) -> None:
    """把清理结果**一律**送进 STEP 流（Tk 真机页日志窗）；不改注册表契约与参数。"""
    sink = _ar._STEP_SINK
    if sink is None:
        return
    if n > 0:
        ok, detail = True, f"取消 {n} 个文件对话框"
    elif note == "none-found-no-pywin32":
        ok, detail = False, "0 个：本解释器缺 pywin32（win32gui 导不进），模态框没被扫到"
    elif note == "non-win32":
        ok, detail = False, "非 Windows，跳过清理"
    elif note.startswith("error="):
        ok, detail = False, ("清理失败：" + note[6:])[:240]
    else:
        ok, detail = False, "0 个：未发现可取消的文件对话框（已关 / 枚举扑空），待真机分辨"
    try:
        sink({"type": "step", "name": "cancel-dialogs",
              "title": "清理遗留对话框", "ok": ok,
              "detail": detail, "progress": None})
    except Exception:  # noqa: BLE001 - 回调是壳侧的，别让它攆死取消
        pass


def _guard_real() -> None:
    if sys.platform != "win32":
        raise RuntimeError(
            f"真机链只在 Windows 跑（DIALux UIA）；本机是 {sys.platform}。"
            "离线链（解析/指标/报告）不受影响。")


def _cleanup_safely(phase: str, evo: Optional[str]) -> Dict[str, Any]:
    """清扫是尽力而为：它自己炸了只记日志，绝不影响本轮结果；返回清扫记录。"""
    try:
        rec = _ar._input_cleanup(phase, evo=evo)
        _ar._emit_input_step(rec)
        return rec
    except Exception as exc:        # noqa: BLE001
        logger.warning("%s 输入清扫失败（本轮结果不受影响）：%s", phase, exc)
        return {}


def _run(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """守卫 → 清扫 → 子进程执行 → 清扫 → 成功回 receipt、失败抛人话（注册表纪律）。"""
    _ar._guard_real()
    skip_cleanup = action == "launch_dialux"
    evo = params.get("evo")
    active = _ar._ACTIVE
    active.update(action=action, evo=evo, residual=[])
    if not skip_cleanup:
        _ar._cleanup_safely("job-start", evo)
    receipt: Dict[str, Any] = {}
    err: Optional[BaseException] = None
    residual: List[str] = []
    try:
        r = _ar.core.run_real(
            action, params,
            on_step=(lambda ev: _ar._STEP_SINK(ev)) if _ar._STEP_SINK else None,
            proc_cb=lambda p: active.update(proc=p),
        )
        if not r.get("ok"):
            raise _ar.RealActionError(
                str(r.get("err") or "真机动作失败（runner 未给原因）"),
                action=action, residual=_residual_for(action),
            )
        receipt = r.get("receipt") or {}
        if not isinstance(receipt, dict):        # runner 回了个非 dict：包一层，不丢内容
            receipt = {"data": receipt}
    except BaseException as exc:      # noqa: BLE001 - 只为在 finally 里补残留，随后原样抛出
        err = exc
        raise
    finally:
        end = _ar._cleanup_safely("job-end", evo) if not skip_cleanup else {}
        residual = _dedupe(_residual_for(action, ok=err is None)
                           + _residual_from_cleanup(end, strict_unknown=err is not None))
        active["residual"] = list(residual)
        active.update(action="", evo=None)
        if err is not None:
            try:                                  # 异常类若不可写属性，就只靠 STEP 说
                setattr(err, "residual", list(residual))
            except Exception:                     # noqa: BLE001
                pass
            _ar._emit_residual_step("residual", f"失败残留（{action}）", residual,
                                    prefix="不回滚：DIALux 内可能留下：")
    receipt["residual"] = list(residual)
    return receipt
