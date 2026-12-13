# -*- coding: utf-8 -*-
"""真机动作登记：`dialux.real.*` 六动作进平台同一张表。

依赖方向：app → 平台 ✓（形态照 `app_commands`：壳启动时 import 本文件即完成登记；
`app_tk` 与 `app.py` 两处都 import，`--self-check` 动作数 14 → 20）。

    dialux.real.import_stf       ← dc uia.driver.run_import（建壳导入＋保存 .evo）
    dialux.real.place_luminaires ← dc uia.luminaire.place_luminaires（IES 导入＋自动排布）
    dialux.real.replace_luminaires ← dc uia.luminaire.replace_luminaires（保留坐标/数量换配光）
    dialux.real.place_furniture  ← dc uia.furniture.place_furniture（IR 家具记录）
    dialux.real.ugr              ← dc uia.ugr.measure_ugr（点坐标空＝复用工程计算点）
    dialux.real.export_report    ← dc uia.report.export_report ＋ 离线段 extract_text_layer

两道守卫（人话，不甩栈）：
1. 平台守卫——非 Windows 直接说「真机链只在 Windows 跑，离线链不受影响」；
2. 仓库守卫——runner/仓缺失由 `core.run_real` 给人话指路（--repo / GUANGSHU_REPO）。

进度侧信道：`set_step_sink()` 让壳（Tk 真机页）收 `core.run_real` 的 STEP 流——
**契约不动**（handler 签名与回执 shape 照旧），进度不走注册表参数。
取消：`cancel_active()` 杀 runner 进程树**＋接 dc `cancel_file_dialogs` 清遗留文件对话框**；
DIALux 内为半成品，界面须如实提示。

纪律：失败抛异常带人话（注册表契约，壳负责呈现）；回执带 `state` / `evidence` / `residual`。
`residual` 是**不回滚的如实代价**：逐动作写清 DIALux 里可能留下什么，取消链也照发。
"""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import replace
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import core

from optiflow.commands import COMMANDS, Command, Param, register

logger = logging.getLogger(__name__)
_STEP_SINK: Optional[Callable[[Dict[str, Any]], None]] = None
#: 真机是独占前台的动作，所以「本轮跑的是谁、可能留下什么」挂在这一处状态上，
#: 不另起全局：`action`/`evo` 供取消链报残留，`residual` 供成功回执补字段。
_ACTIVE: Dict[str, Any] = {"proc": None, "action": "", "evo": None, "residual": [],
                           "dialux_pid": 0}


def set_step_sink(fn: Optional[Callable[[Dict[str, Any]], None]]) -> None:
    """壳侧安装 STEP 流回调（进度条/日志）；传 None 卸载。线程内回调，壳负责回主线程。"""
    global _STEP_SINK
    _STEP_SINK = fn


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


class RealActionError(RuntimeError):
    """真机动作失败：除了人话消息，还带 `action` 与 `residual`。

    成功路径把残留写进回执；失败路径没有回执可挂，就挂在这里——「DIALux 里可能留下
    什么」不该只活在日志里，也不该因为本轮抛了异常就消失。
    """

    def __init__(self, message: str, action: str = "",
                 residual: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.action = action
        self.residual: List[str] = list(residual or [])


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
    if _STEP_SINK is None:
        return
    body = "；".join(residual) if residual else "无已知残留"
    try:
        _STEP_SINK({"type": "step", "name": name, "title": title,
                    "ok": not residual, "detail": (prefix + body)[:400], "progress": None})
    except Exception:                       # noqa: BLE001 - 回调是壳侧的，别让它攆死本轮
        pass


def _emit_cancel_residual_step(rec: Dict[str, Any]) -> None:
    """取消链的如实代价：**不回滚**，逐条说清可能留下什么，绝不说成「取消成功」。

    措辞按「本轮到底有没有真机动作在跑」分岔，**不按清单是否为空**：没有动作时
    `_residual_for("")` 会落进「未知动作」分支，把「什么都没跑」说成「有个未知动作
    留了一地」。而用户点晚了一秒的取消（动作刚结束）正是这条路径——那是常亮的假红。
    """
    action = str(_ACTIVE.get("action") or "")
    proc = _ACTIVE.get("proc")
    alive = callable(getattr(proc, "poll", None)) and proc.poll() is None
    if not action and not alive:
        _emit_residual_step("cancel-residual", "取消后的残留（不回滚）", [],
                            prefix="不回滚：当前没有真机动作在跑，")
        return
    residual = _dedupe(_residual_for(action) + _residual_from_cleanup(rec, strict_unknown=True))
    _emit_residual_step("cancel-residual", "取消后的残留（不回滚）", residual,
                        prefix=f"不回滚：DIALux 内为半成品（{action or '动作未知'}），可能留下：")


def _input_cleanup(phase: str, hwnd: Optional[int] = None,
                   evo: Optional[str] = None) -> Dict[str, Any]:
    """收两处输入残留，返回可进 STEP 的 dict（不抛，不改业务结果）。

    1. posted 半点击：`WM_*BUTTONUP` 进同一个 hwnd。只有它收得掉「取消正好落在
       `WM_LBUTTONDOWN` 与 `WM_LBUTTONUP` 之间」的那半个点击——`release_all()`
       读的是 `GetAsyncKeyState`，对 posted 消息一无所知；
    2. 系统层按下态：`release_all()`，收崩溃/取消留下的 Shift、W。

    hwnd 没给就现场解析（`optiflow.uia.window.find_dialux_hwnd`，plan A）。解析失败
    返回 0 + 原因码，**不猜**：此时 posted 半点击明确「未清除」，`release_all` 照跑。
    原因码：found / no-process / no-window / no-evo-match / ambiguous，外加
    no-uia（平台仓没装好）与 error=<Type>: <msg>；下游不许把后三个读成成功。

    **跨进程限制**：DOWN 的 lParam 记账在 runner 子进程里，壳侧这个实例没有记录，
    `cancel_posted_click` 于是退回 `make_mouse_lparam(0, 0)`——UP 清得掉按下态，
    清不掉原坐标。要连坐标一起还，得让 runner 回报它最后一次 DOWN 的 lParam。
    """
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
    """把 `_input_cleanup` 的结果送进 STEP 流。

    `_STEP_SINK` 为 None 时不发（壳没装进度窗），**但清扫已经跑完**——这里改的只是
    「有没有人看见」，不是「有没有做」。三条分支零静默：hwnd 为 0 必须写明
    posted 半点击未清除，不能与「清干净了」在日志里长得一样。
    """
    if _STEP_SINK is None:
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
        _STEP_SINK({"type": "step", "name": f"input-{rec['phase']}",
                    "title": f"清理输入状态（{rec['phase']}）", "ok": ok,
                    "detail": detail, "progress": None})
    except Exception:                       # noqa: BLE001 - 回调是壳侧的，别让它攆死清扫
        pass


def cancel_active() -> bool:
    """取消正在跑的真机动作：**先杀 runner 进程树，再清 DIALux 遗留文件对话框**。

    返回是否真发起了取消（清理成不成功不影响返回值，成败走日志与 STEP 流）。
    实测 2/2 轮均有残留：只杀进程时，打开着的
    导入/保存对话框会原样留在屏上，得人工 PostMessage id=2 才收得掉——现在
    接上 dc 现成的 `uia.driver.cancel_file_dialogs`（只动 #32770 文件对话框），
    本仓不另写第二份。
    """
    proc = _ACTIVE.get("proc")
    cancelled = False
    if proc is not None and proc.poll() is None:
        core.kill_tree(proc)
        cancelled = True
    # 先杀再清扫：`/F` 把 runner 的 finally 掐掉了，抬键与 posted 半点击只能由壳补。
    # 顺序不能反——活着的进程随时能再按下去；清对话框排最后，它只关 #32770。
    rec = _input_cleanup("cancel", evo=_ACTIVE.get("evo"))
    _emit_input_step(rec)
    # 取消 = 报残留，不是「取消成功」：先说清这个动作可能在 DIALux 里留下什么（不回滚），
    # 再说对话框清了几个。两条都在 STEP 流里，静默零。
    _emit_cancel_residual_step(rec)
    n, note = _cancel_leftover_dialogs()
    # 2026-10-20 真机复核：`cancel-dialogs` 三处全缺。旧码只在 n>0 时发事件，
    # 於是「没清到」「根本没跑」「import 就炸」在日志里长得一模一样；
    # 现在**一律发**，四个分支各有原因码，静默零从此不可能。
    _emit_cancel_step(n, note)
    return cancelled


def _purge_foreign_src(repo: str) -> None:
    """清掉 `sys.modules` 里不属于本仓的 `src` 子树（重试前净场）。

    2026-10-20 真机零信号的候选根因之一：若进程里早被别的检出（或别的仓）
    绑过 `src` 包，`from src.executor.uia.driver import …` 会解析到那一份、抛
    ModuleNotFoundError，再被「尽力而为」吞成 logger.warning → 静默 0。
    判据＝模块文件是否在本仓目录下；本仓这份原样保留（不打断平台
    `plan_summary` 之类已经在用 src 的调用方），不在的才清。
    """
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
    """调 dc 的 `cancel_file_dialogs`，回 `(清了几个, 原因码)`。

    原因码：`found` / `none-found` / `none-found-no-pywin32` /
    `non-win32` / `error=<Type>: <msg>`。

    这是取消链的**尽力而为**清理：进程已经杀了，清理失败绝不能反手变报错，
    所以异常只记日志并转成原因码，不向上传（人话在日志里，不甩栈）。
    """
    if sys.platform != "win32":
        return 0, "non-win32"
    try:
        # 开发态用仓库检出；打包态用包里那份（parser/src 随包带）。
        # 以前只认 core.REPO，冻结时机器上没有 D:\dev\dialux-compiler，
        # 取消链就静默退化成「清理不了遗留文件对话框」。
        repo = str(core.BUNDLE / "parser") if core.FROZEN else str(core.REPO)
        if repo and repo not in sys.path:
            sys.path.insert(0, repo)
        try:
            from src.executor.uia.driver import cancel_file_dialogs
        except ModuleNotFoundError:
            _purge_foreign_src(repo)              # 可能是别的检出的 src 挡路
            from src.executor.uia.driver import cancel_file_dialogs
        n = int(cancel_file_dialogs())
        if n:
            return n, "found"
        # 0 个有两种完全不同的意思，分开记：pywin32 缺时 dc 的 blocking_dialogs
        # 直接 return []，从外面看同样是 0 —— 而 pywin32 **不在 dc 的
        # requirements.txt 里**（环境隐性依赖），app 解释器里没有并不意外。
        try:
            import win32gui  # noqa: F401 - 与 dc 同一判据：有它才枚举得到模态框
        except Exception:  # noqa: BLE001 - 探针，不参与清理
            return 0, "none-found-no-pywin32"
        return 0, "none-found"
    except Exception as exc:  # noqa: BLE001 - 取消链的清理是尽力而为，不向上传
        logger.warning("清理遗留对话框失败（取消链继续）：%s", exc)
        return 0, f"error={type(exc).__name__}: {exc}"


def _emit_cancel_step(n: int, note: str) -> None:
    """把清理结果**一律**送进 STEP 流（Tk 真机页日志窗）；不改注册表契约与参数。

    2026-10-20 真机三处全缺的直接对策：成功、没清到、非 Windows、抛异常
    四条路都要在日志窗里留一行，下一轮回执才有得判。
    """
    if _STEP_SINK is None:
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
        _STEP_SINK({"type": "step", "name": "cancel-dialogs",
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
    """清扫是尽力而为：它自己炸了只记日志，绝不影响本轮结果；返回清扫记录。

    `finally` 里抛出的异常会**替换**已有返回值与正在传播的异常——成功回执变成
    RuntimeError，runner 的真错误被盖成「清扫失败」。job-start 同理更糟：它会把一个
    本来就该跑的动作整个挡住。两条路都在这里吞掉，不设 r、不重抛。

    返回 `_input_cleanup` 的 dict（炸了回空 dict）：残留清单要靠它判断 posted 半点击
    有没有收掉——清扫失败本身也是一条残留。
    """
    try:
        rec = _input_cleanup(phase, evo=evo)
        _emit_input_step(rec)
        return rec
    except Exception as exc:        # noqa: BLE001
        logger.warning("%s 输入清扫失败（本轮结果不受影响）：%s", phase, exc)
        return {}


def _run(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """守卫 → 清扫 → 子进程执行 → 清扫 → 成功回 receipt、失败抛人话（注册表纪律）。

    job 前后各清一次输入状态：前一次收**上一轮**崩溃/取消留下的按下态（否则这一轮
    第一次点击就已经错），后一次收这一轮的；未捕获异常也要走到 `finally`。

    `residual`：回执里的 `list[str]`，说清「DIALux 里可能留下什么」。干净成功是空表；
    失败时挂在 `RealActionError.residual` 上（失败没有回执可挂）并另发一条 STEP。
    本工具不回滚，这份清单就是如实代价——所以它按动作算，不是一句「可能有半成品」。
    """
    _guard_real()
    # launch_dialux 之前没有窗口、也没有按键，清扫必然全假（no-process）——常亮的红
    # STEP 会训练人忽略真红。只跳过这一个动作，其余一律照清（@coordinator 11:50 定的）。
    skip_cleanup = action == "launch_dialux"
    evo = params.get("evo")
    _ACTIVE.update(action=action, evo=evo, residual=[])
    if not skip_cleanup:
        _cleanup_safely("job-start", evo)
    receipt: Dict[str, Any] = {}
    err: Optional[BaseException] = None
    residual: List[str] = []
    try:
        r = core.run_real(
            action, params,
            on_step=(lambda ev: _STEP_SINK(ev)) if _STEP_SINK else None,
            proc_cb=lambda p: _ACTIVE.update(proc=p),
        )
        if not r.get("ok"):
            raise RealActionError(str(r.get("err") or "真机动作失败（runner 未给原因）"),
                                  action=action, residual=_residual_for(action))
        receipt = r.get("receipt") or {}
        if not isinstance(receipt, dict):        # runner 回了个非 dict：包一层，不丢内容
            receipt = {"data": receipt}
    except BaseException as exc:      # noqa: BLE001 - 只为在 finally 里补残留，随后原样抛出
        err = exc
        raise
    finally:
        end = _cleanup_safely("job-end", evo) if not skip_cleanup else {}
        residual = _dedupe(_residual_for(action, ok=err is None)
                           + _residual_from_cleanup(end, strict_unknown=err is not None))
        _ACTIVE["residual"] = list(residual)
        # 本轮收尾：清掉「正在跑」的标记（残留清单已经算完）。否则点晚了一秒的取消会把
        # 上一轮的动作当成正在跑，再报一次「半成品」——正是要避免的那种假红。
        _ACTIVE.update(action="", evo=None)
        if err is not None:
            try:                                  # 异常类若不可写属性，就只靠 STEP 说
                setattr(err, "residual", list(residual))
            except Exception:                     # noqa: BLE001
                pass
            _emit_residual_step("residual", f"失败残留（{action}）", residual,
                                prefix="不回滚：DIALux 内可能留下：")
    receipt["residual"] = list(residual)
    return receipt

# ---------------------------------------------------------------- handlers
def _cmd_import_stf(*, stf: str) -> Dict[str, Any]:
    rec = _run("import_stf", {"stf": stf,
                              "target_pid": int(_ACTIVE.get("dialux_pid") or 0)})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "stf": d.get("stf"),
            "state": {"steps": d.get("steps")},
            "evidence": {"inputs": {"stf": stf}}}


def _cmd_place_luminaires(*, ies: str, prototype_name: Optional[str] = None,
                          count_x: Optional[int] = None,
                          count_y: Optional[int] = None) -> Dict[str, Any]:
    rec = _run("place_luminaires", {"ies": ies, "prototype_name": prototype_name,
                                    "count_x": count_x, "count_y": count_y})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "ies": d.get("ies"),
            "state": {"steps": d.get("steps")},
            "evidence": {"inputs": {"ies": ies, "prototype_name": prototype_name,
                                    "count_x": count_x, "count_y": count_y}}}


def _cmd_replace_luminaires(*, ies: str, source_prototype: str,
                            prototype_name: Optional[str] = None,
                            source_count: Optional[int] = None,
                            source_ordinal: Optional[int] = None,
                            assume_selected: bool = False,
                            scope: str = "all") -> Dict[str, Any]:
    rec = _run("replace_luminaires", {
        "ies": ies, "source_prototype": source_prototype,
        "source_count": source_count,
        "source_ordinal": source_ordinal,
        "assume_selected": bool(assume_selected),
        "prototype_name": prototype_name, "scope": scope})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "ies": d.get("ies"),
            "scope": d.get("scope"),
            "state": {"steps": d.get("steps"), "scope": d.get("scope")},
            "evidence": {"inputs": {"ies": ies,
                                    "source_prototype": source_prototype,
                                    "prototype_name": prototype_name,
                                    "scope": scope}}}


def _cmd_launch_dialux(*, evo: str) -> Dict[str, Any]:
    """启动 DIALux 并打开工程，等到 `Project: Loaded` 才算成。

    真机三个动作（导入型号 / 落灯 / 计算）都以「DIALux 开着工程」为前提；
    没有这一步，用户得先手工双击 DIALux 再打开 .evo，动线就断了。
    启动必须走 WMI（见 dc `clean_launch`）：子进程直启会被宿主沙箱注入 DLL。
    """
    rec = _run("launch_dialux", {"evo": evo})
    d = rec.get("data") or {}
    # 后续动作（导入/落灯/计算/导出）全部按这个 pid 定位窗口：
    # WMI 拉起的 DIALux 没有 MainWindowHandle，驱动按名找会 init 失败。
    if d.get("pid"):
        _ACTIVE["dialux_pid"] = int(d["pid"])
    return {"pid": d.get("pid"), "frame": d.get("frame"), "evo": d.get("evo"),
            "steps": d.get("steps"),
            "state": {"pid": d.get("pid"), "frame": d.get("frame")},
            "evidence": {"inputs": {"evo": evo}}}


def _cmd_calculate(*, timeout_s: Any = None, process_name: Any = None) -> Dict[str, Any]:
    """触发一次计算并等结果就绪。

    三态由 dc 的 `calc.ps1` 判定（可用 / 结果已是最新 / 没有计算对象），
    这里只把 `via` 原样带出去——是「真算完了」还是「本来就不用算」，
    界面必须能分开说，不能都写"算完"。
    """
    params: Dict[str, Any] = {"target_pid": int(_ACTIVE.get("dialux_pid") or 0)}
    if timeout_s:
        params["timeout_s"] = timeout_s
    if process_name:
        params["process_name"] = process_name
    rec = _run("calculate", params)
    d = rec.get("data") or {}
    return {"via": d.get("via"), "steps": d.get("steps"),
            "state": {"via": d.get("via")},
            "evidence": {"inputs": params}}


def _cmd_import_luminaire(*, ies: str) -> Dict[str, Any]:
    """只把型号导入工程灯具目录（不排布、不保存）——坐标落灯的前置步骤。

    为什么需要它：按坐标落灯是从**工程灯具目录**里挑已有原型，型号必须先入目录；
    `place_luminaires` 会连带做 ArrangementFromSpace（覆盖坐标与数量），
    `replace_luminaires` 只换已有灯具的原型，两者都不能当前置用。

    `verified` 恒为 False：2026-11-26 真机确认 evo 不回报是否接受文件，
    本回执只证明"导入流程走完（含点完成向导）"，不代表型号一定可用。
    真正判据是下一步落灯时能否在目录里选中它。
    """
    rec = _run("import_luminaire", {"ies": ies,
                                    "target_pid": int(_ACTIVE.get("dialux_pid") or 0)})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "ies": d.get("ies"),
            "prototype": d.get("prototype"), "verified": False,
            "note": d.get("note"),
            "state": {"steps": d.get("steps")},
            "evidence": {"inputs": {"ies": ies}}}


def _cmd_place_luminaire_at(*, placements: Any, save: bool = True,
                            evo: Optional[str] = None) -> Dict[str, Any]:
    """真机：按显式坐标逐盏落灯（图纸灯位专用，不经过自动排布）。

    入参每条 `{x, y, z[, rot_z, prototype]}`，单位米/度。坐标必须来自图纸，
    不接受调用方"猜"一个默认层高——缺 z 在这里就拒绝，免得整片灯位偏高度。

    ``evo`` 是**幂等的开关**：给了就按坐标去重（工程里已有的先抵掉，只补缺的），
    不给就照落——照落意味着重跑一次多一套灯，所以壳侧每次都会带上它。
    """
    if not isinstance(placements, list) or not placements:
        raise ValueError("placements 必须是非空清单，每条 {x,y,z[,rot_z,prototype]}，单位米/度")
    for i, row in enumerate(placements, 1):
        if not isinstance(row, dict):
            raise ValueError(f"第 {i} 条落灯记录不是对象：{type(row).__name__}")
        if row.get("z") is None:
            raise ValueError(f"第 {i} 条落灯记录缺 z（安装高度）。层高不能猜，先确认层高")
    params: Dict[str, Any] = {"placements": placements, "save": bool(save),
                              "target_pid": int(_ACTIVE.get("dialux_pid") or 0)}
    if evo:
        params["evo"] = str(evo)
    rec = _run("place_luminaire_at", params)
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "requested": d.get("requested"),
            "placed": d.get("placed"), "failed": d.get("failed"),
            "already": d.get("already"), "deduped": d.get("deduped", bool(evo)),
            "save": d.get("save"),
            "state": {"requested": d.get("requested"), "placed": d.get("placed"),
                      "already": d.get("already")},
            "evidence": {"inputs": {"count": len(placements), "save": bool(save),
                                    "evo": str(evo) if evo else ""}}}


def _cmd_calc_surfaces(*, furniture: Any = None, surfaces: Any = None,
                       exclude_ids: Any = None, workplane_m: Optional[float] = None,
                       save: bool = True) -> Dict[str, Any]:
    """真机：每桌一个计算面（IR 家具 bbox → 计算面）。

    为什么要有这一步：「每桌一面、各自达标」的口径定了以后，缺的正是**把这间房
    实际有几张桌、每张多大** 变成计算面。以前是硬编码三张 3.0×1.6 的测试面，
    只能证明通道通，不能证明算的是图纸上的桌子。

    ``exclude_ids`` 是采纳口径（哪些 LINEARC 不算桌面），权威在平台仓
    `plan_summary.calc_surface_excludes()`。**不给就用平台口径**：漏掉一块白板
    会建出一块没意义的水平面、算出一个假数，代价比多问一句大。
    给了就用给的，并在回执里标明来源，别让人以为用的是平台口径。
    """
    if surfaces is None:
        if not isinstance(furniture, list) or not furniture:
            raise ValueError("要么给 furniture（IR 家具记录清单），要么给 surfaces（面清单）")
        for i, rec in enumerate(furniture, 1):
            if not isinstance(rec, dict):
                raise ValueError(f"第 {i} 条家具记录不是对象：{type(rec).__name__}")
            bbox = rec.get("bbox")
            if not (isinstance(bbox, (list, tuple)) and len(bbox) == 4):
                raise ValueError(f"第 {i} 条家具记录缺 bbox（需 [x0,y0,x1,y1]）：{rec.get('id')!r}")
    exclude_source = "caller" if exclude_ids else "platform"
    exclude_map: Dict[str, str] = {}
    if exclude_ids:
        if isinstance(exclude_ids, dict):
            exclude_map = {str(k): str(v) for k, v in exclude_ids.items()}
        else:
            exclude_map = {str(k): "调用方排除" for k in exclude_ids}
    elif surfaces is None:
        try:
            from optiflow.plan_summary import calc_surface_excludes
            exclude_map = dict(calc_surface_excludes())
        except Exception as exc:  # noqa: BLE001 - 口径拿不到时明说，不静默全建
            raise RuntimeError(
                f"取不到平台排除口径（optiflow.plan_summary.calc_surface_excludes）：{exc}；"
                "要么装好平台仓，要么显式传 exclude_ids") from exc

    params: Dict[str, Any] = {"save": bool(save),
                              "target_pid": int(_ACTIVE.get("dialux_pid") or 0)}
    if surfaces is not None:
        params["surfaces"] = surfaces
    else:
        params["furniture"] = furniture
        if exclude_map:
            params["exclude_ids"] = exclude_map
    if workplane_m is not None:
        params["workplane_m"] = float(workplane_m)

    rec = _run("calc_surfaces", params)
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "requested": d.get("requested"),
            "created": d.get("created"), "failed": d.get("failed"),
            "skipped": d.get("skipped"), "save": d.get("save"),
            "thin": d.get("thin"), "surfaces": d.get("surfaces"),
            "state": {"requested": d.get("requested"),
                      "created": d.get("created"),
                      "failed": d.get("failed")},
            "evidence": {"inputs": {"furniture": len(furniture or []),
                                    "surfaces": len(surfaces or []),
                                    "exclude_ids": sorted(exclude_map),
                                    "exclude_source": exclude_source,
                                    "workplane_m": workplane_m}}}


def _cmd_calc_points(*, furniture: Any = None, points: Any = None,
                     exclude_ids: Any = None, workplane_m: Optional[float] = None,
                     save: bool = True) -> Dict[str, Any]:
    """真机：小桌面放计算点（只判该点照度，不判 U₀）。

    为什么有这一步（2026-12-07 用户拍板，2026-12-08 真机验证）：异形桌（4 块 L 模块
    拼成、中间有实体隔板）精确建面不可行——多边形计算面顶点只读，按 bbox 建矩形面
    每块多盖 41%。改成一块一个计算点，看那一点的照度。

    ``exclude_ids`` 与 ``calc_surfaces`` 同一口径（权威在平台仓），不行就报错，
    不静默全建。
    """
    if points is None:
        if not isinstance(furniture, list) or not furniture:
            raise ValueError("要么给 furniture（IR 家具记录清单），要么给 points（点清单）")
        for i, rec in enumerate(furniture, 1):
            if not isinstance(rec, dict):
                raise ValueError(f"第 {i} 条家具记录不是对象：{type(rec).__name__}")
            has_poly = isinstance(rec.get("polygon"), (list, tuple)) and len(rec["polygon"]) >= 3
            bbox = rec.get("bbox")
            has_bbox = isinstance(bbox, (list, tuple)) and len(bbox) == 4
            if not (has_poly or has_bbox):
                raise ValueError(
                    f"第 {i} 条家具记录既无 polygon 也无 bbox，取不出计算点：{rec.get('id')!r}")

    exclude_source = "caller" if exclude_ids else "platform"
    exclude_map: Dict[str, str] = {}
    if exclude_ids:
        if isinstance(exclude_ids, dict):
            exclude_map = {str(k): str(v) for k, v in exclude_ids.items()}
        else:
            exclude_map = {str(k): "调用方排除" for k in exclude_ids}
    elif points is None:
        try:
            from optiflow.plan_summary import calc_surface_excludes
            exclude_map = dict(calc_surface_excludes())
        except Exception as exc:  # noqa: BLE001 - 口径拿不到时明说，不静默全建
            raise RuntimeError(
                f"取不到平台排除口径（optiflow.plan_summary.calc_surface_excludes）：{exc}；"
                "要么装好平台仓，要么显式传 exclude_ids") from exc

    params: Dict[str, Any] = {"save": bool(save),
                              "target_pid": int(_ACTIVE.get("dialux_pid") or 0)}
    if points is not None:
        params["points"] = points
    else:
        params["furniture"] = furniture
        if exclude_map:
            params["exclude_ids"] = exclude_map
    if workplane_m is not None:
        params["workplane_m"] = float(workplane_m)

    rec = _run("calc_points", params)
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "requested": d.get("requested"),
            "created": d.get("created"), "failed": d.get("failed"),
            "skipped": d.get("skipped"), "save": d.get("save"),
            # 口径随回执一起走：下游不该猜这一行是 E 还是 Ē/U₀
            "judged": d.get("judged"), "uniformity": d.get("uniformity"),
            "points": d.get("points"),
            "state": {"requested": d.get("requested"),
                      "created": d.get("created"),
                      "failed": d.get("failed")},
            "evidence": {"inputs": {"furniture": len(furniture or []),
                                    "points": len(points or []),
                                    "exclude_ids": sorted(exclude_map),
                                    "exclude_source": exclude_source,
                                    "workplane_m": workplane_m}}}


def _cmd_place_furniture(*, furniture: Any) -> Dict[str, Any]:
    if not isinstance(furniture, dict):
        raise RuntimeError("furniture 必须是 IR 家具记录对象（含 id/bbox/height_m）")
    rec = _run("place_furniture", {"furniture": furniture})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"),
            "state": {"steps": d.get("steps")},
            "evidence": {"inputs": {"furniture_id": furniture.get("id")}}}


def _cmd_ugr(*, point: Any = None, step_deg: Optional[float] = None,
             target: Optional[float] = None, ids: Any = None) -> Dict[str, Any]:
    rec = _run("ugr", {"point": point, "step_deg": step_deg,
                       "target": target, "ids": ids})
    d = rec.get("data") or {}
    return {"ugr_max": d.get("ugr_max"), "calc_sec": d.get("calc_sec"),
            "steps": d.get("steps"), "panel_text": d.get("panel_text"),
            "state": {"ugr_max": d.get("ugr_max"), "calc_sec": d.get("calc_sec")},
            "evidence": {"inputs": {"point": point or "复用工程计算点",
                                    "target": target, "ids": ids}}}


def _cmd_export_report(*, pdf: str, ids: Any = None,
                       mode: Optional[str] = None,
                       render_full: Optional[bool] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "pdf": pdf,
        "ids": ids,
        "target_pid": int(_ACTIVE.get("dialux_pid") or 0),
    }
    if mode not in (None, ""):
        params["mode"] = str(mode).strip().lower()
    if render_full is not None:
        params["render_full"] = bool(render_full)
    rec = _run("export_report", params)
    d = rec.get("data") or {}
    return {"pdf": d.get("pdf"), "text_chars": d.get("text_chars"),
            "pages": d.get("pages"), "steps": d.get("steps"),
            "mode": d.get("mode"),
            "state": {"pages": d.get("pages"), "text_chars": d.get("text_chars")},
            "evidence": {"inputs": {"pdf": pdf, "ids": ids,
                                    "mode": mode, "render_full": render_full}}}


# ---------------------------------------------------------------- 登记
def _reg(cmd: Command) -> None:
    """登记动作，并给**每个**回执补上 `residual`（一处改，13 个动作都带）。

    `_run` 已经把本轮残留算好放在 `_ACTIVE["residual"]`：成功且清扫干净是空表。
    失败路径没有回执可补，残留挂在 `RealActionError.residual` 上 + 一条 STEP。
    这样「DIALux 里可能留下什么」不取决于哪个 handler 记得写。
    """
    if cmd.id in COMMANDS:          # 幂等：壳被重复 import 不炸
        return
    handler = cmd.handler

    # `wraps` 保留 `__name__`/`__doc__`/**`__wrapped__`**：以后若有人按 handler 签名推导
    # schema，看到的是原签名，不是 (*args, **kwargs)。
    @wraps(handler)
    def _with_residual(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        out = handler(*args, **kwargs)
        if isinstance(out, dict):
            out.setdefault("residual", list(_ACTIVE.get("residual") or []))
        return out

    register(replace(cmd, handler=_with_residual))


_reg(Command(
    id="dialux.real.launch_dialux", handler=_cmd_launch_dialux, group="dialux.real",
    description="真机：WMI 拉起 DIALux 并打开 .evo，等主窗口与工程都就绪（仅 Windows）",
    returns="{pid, frame, evo, steps, state, evidence}",
    params=(Param("evo", "path", help=".evo 工程绝对路径"),),
))
_reg(Command(
    id="dialux.real.calculate", handler=_cmd_calculate, group="dialux.real",
    description="真机：点「开始计算」并等结果就绪；结果已是最新时按 skip 返回，不算失败",
    returns="{via, steps, state, evidence}",
    params=(
        Param("timeout_s", "int", required=False, help="等待上限（秒），默认 900"),
        Param("process_name", "str", required=False, help="进程名，默认 DIALux_x64"),
    ),
))
_reg(Command(
    id="dialux.real.import_stf", handler=_cmd_import_stf, group="dialux.real",
    description="真机：STF 导入正在运行的 DIALux 建壳并保存 .evo（UIA，仅 Windows；进度走 STEP 流）",
    returns="{steps, stf, state, evidence}",
    params=(Param("stf", "path", help="STF 文件绝对路径（由 dialux.inputs 产出）"),),
))
_reg(Command(
    id="dialux.real.place_luminaires", handler=_cmd_place_luminaires, group="dialux.real",
    description="真机：IES 导入 DIALux ＋ ArrangementFromSpace 自动排布 ＋ 保存（需合规会员厂商文件）",
    returns="{steps, ies, state, evidence}",
    params=(
        Param("ies", "path", help="合规会员厂商 IES/LDT/GLDF 文件绝对路径（paywall 挡板会报）"),
        Param("prototype_name", "str", required=False, help="CatalogListBox 原型名（空＝从文件名推导）"),
        Param("count_x", "int", required=False, help="排布列数（空＝DIALux 按空间自动）"),
        Param("count_y", "int", required=False, help="排布行数（空＝DIALux 按空间自动）"),
    ),
))
_reg(Command(
    id="dialux.real.replace_luminaires", handler=_cmd_replace_luminaires, group="dialux.real",
    description="真机：保留已有灯位的坐标/朝向/数量，只替换成新 IES/LDT；按类型或当前选择",
    returns="{steps, ies, scope, state, evidence}",
    params=(
        Param("ies", "path", help="新灯具 IES/LDT/GLDF 文件绝对路径"),
        Param("source_prototype", "str", help="要替换的旧型号名（scope=all 必填）"),
        Param("prototype_name", "str", required=False, help="CatalogListBox 新型号名（空＝从文件名推导）"),
        Param("source_count", "int", required=False, help="要替换的原型盏数（诊断/兜底用）"),
        Param("source_ordinal", "int", required=False, help="要替换的占位符序号：1=第一个 STF 型号，2=第二个；DIALux 占位原型按此序号命名"),
        Param("assume_selected", "bool", required=False, help="true＝调用方已在 DIALux 里手动选中源原型，驱动跳过自动查找"),
        Param("scope", "str", required=False, help="all（该类型全部）或 selected（当前选中，缺省 all）"),
    ),
))
_reg(Command(
    id="dialux.real.import_luminaire", handler=_cmd_import_luminaire, group="dialux.real",
    description=("真机：只把灯具型号导入工程灯具目录（不排布、不保存），"
                 "供「按图纸坐标落灯」前置；回执 verified 恒为 false，"
                 "能不能用要看下一步落灯能否选中它"),
    returns="{steps, ies, prototype, verified, state, evidence}",
    params=(
        Param("ies", "path", help="灯具文件绝对路径（会员厂商 IES/LDT/GLDF）"),
    ),
))
_reg(Command(
    id="dialux.real.place_luminaire_at", handler=_cmd_place_luminaire_at, group="dialux.real",
    description=("真机：按图纸坐标逐盏落灯（数值回写，不经过自动排布）；"
                 "坐标与朝向逐位落盘，数量必须与清单一致"),
    returns="{steps, requested, placed, failed, already, save, state, evidence}",
    params=(
        Param("placements", "json",
              help="落灯清单 [{x,y,z[,rot_z,prototype]}]，米/度；z 必填"),
        Param("save", "bool", required=False, default=True, help="落完是否保存（默认保存）"),
        Param("evo", "path", required=False,
              help="工程文件；给了就按坐标去重（工程里已有跳过），重跑不会多一套灯"),
    ),
))
_reg(Command(
    id="dialux.real.calc_surfaces", handler=_cmd_calc_surfaces, group="dialux.real",
    description=("真机：每桌一个计算面——IR 家具 bbox 换算成 位置/尺寸/0.75 m/水平，"
                 "逐个建面并读回校验；白板/柜架由平台口径排除（白板不测照度）"),
    returns="{steps, requested, created, failed, skipped, thin, surfaces, state, evidence}",
    params=(
        Param("furniture", "json", required=False,
              help="IR 家具记录清单（每条含 id/bbox/height_m）；与 surfaces 二选一"),
        Param("surfaces", "json", required=False,
              help="现成的面清单 [{name,x,y,z,sx,sy}]；给了就不看 furniture"),
        Param("exclude_ids", "json", required=False,
              help="{id: 理由} 或 [id]；不给就用平台口径 plan_summary.calc_surface_excludes()"),
        Param("workplane_m", "float", required=False,
              help="工作面高度（缺省取家具 height_m，再缺省 0.75）"),
        Param("save", "bool", required=False, default=True, help="建完是否保存（默认保存）"),
    ),
))
_reg(Command(
    id="dialux.real.calc_points", handler=_cmd_calc_points, group="dialux.real",
    description=("真机：小桌面放计算点——IR 家具多边形取「离边界最远的内部点」，"
                 "一块一个点；只判该点照度，不判 U₀（异形桌的合规口径）"),
    returns="{steps, requested, created, failed, skipped, judged, uniformity, points, state, evidence}",
    params=(
        Param("furniture", "json", required=False,
              help="IR 家具记录清单（每条含 id/polygon 或 bbox/height_m）；与 points 二选一"),
        Param("points", "json", required=False,
              help="现成的点清单 [{name,x,y,z}]；给了就不看 furniture"),
        Param("exclude_ids", "json", required=False,
              help="{id: 理由} 或 [id]；不给就用平台口径 plan_summary.calc_surface_excludes()"),
        Param("workplane_m", "float", required=False,
              help="参考平面高度（缺省取家具 height_m，再缺省 0.75）"),
        Param("save", "bool", required=False, default=True, help="建完是否保存（默认保存）"),
    ),
))
_reg(Command(
    id="dialux.real.place_furniture", handler=_cmd_place_furniture, group="dialux.real",
    description="真机：按 IR 家具记录在当前 DIALux 工程放一件家具（单件闭环；批量另案）",
    returns="{steps, state, evidence}",
    params=(Param("furniture", "json", help="IR 家具记录对象（含 id/bbox/height_m）"),),
))
_reg(Command(
    id="dialux.real.ugr", handler=_cmd_ugr, group="dialux.real",
    description="真机：UGR 眩光度量（计算点＋步进/视角 → 计算 → 读回面板；约 45 s）",
    returns="{ugr_max, calc_sec, steps, panel_text, state, evidence}",
    params=(
        Param("point", "json", required=False, help="[x, y, z] 或空（空＝复用工程计算点）"),
        Param("step_deg", "float", required=False, help="步进角度（缺省 15）"),
        Param("target", "float", required=False, help="UGR 目标（缺省 19）"),
        Param("ids", "json", required=False, help="控件 id 逃生舱（键名同 ps1 参数）"),
    ),
))
def _cmd_send_luminaire(*, luminaire: Any, count_x: Optional[int] = None,
                        count_y: Optional[int] = None,
                        cache_dir: Optional[str] = None) -> Dict[str, Any]:
    """选好的灯具 → 取 IES → 进 DIALux 布灯（复用既有 place_luminaires，不开新 UIA 通道）。

    只做三件事：校验入参、确保 IES 在本地、转调既有真机步骤。
    下游失败（含「真机忙」）**原样上抛**，不得静默成成功。
    """
    if not isinstance(luminaire, dict):
        raise ValueError(f"灯具记录应为字典（收到 {type(luminaire).__name__}）")
    from optiflow.ies_fetch import ensure_ies

    ies = ensure_ies(luminaire, cache_dir=cache_dir)
    prototype = luminaire.get("luminaire") or luminaire.get("id")
    return _cmd_place_luminaires(ies=str(ies), prototype_name=prototype,
                                 count_x=count_x, count_y=count_y)


_reg(Command(
    id="dialux.real.send_luminaire", handler=_cmd_send_luminaire, group="dialux.real",
    description=("真机：选好的灯具 → 取 IES（本地优先、在线兜底）→ 进 DIALux 布灯；"
                 "独占前台，同一时刻只允许一个真机调用"),
    returns="{steps, ies, state, evidence}",
    params=(
        Param("luminaire", "json", help="灯具记录（含 file / download_url / luminaire 名）"),
        Param("count_x", "int", required=False, help="横向件数（缺省沿用 DIALux 自动排布）"),
        Param("count_y", "int", required=False, help="纵向件数"),
        Param("cache_dir", "path", required=False,
              help="IES 缓存目录（缺省查 GUANGSHU_IES_DIR 或当前目录 ies/）"),
    ),
))
_reg(Command(
    id="dialux.real.export_report", handler=_cmd_export_report, group="dialux.real",
    description="真机：DIALux 报表导出 PDF（默认原生「另存为 → PDF」含完整渲染，失败退打印）＋离线段提文本层",
    returns="{pdf, text_chars, pages, steps, mode, state, evidence}",
    params=(
        Param("pdf", "path", help="输出 PDF 绝对路径"),
        Param("ids", "json", required=False, help="控件 id 逃生舱（report.ps1 / saveas 控件 id）"),
        Param("mode", "str", required=False, help="导出模式：auto（默认，原生另存为优先）/ saveas / print"),
        Param("render_full", "bool", required=False, help="原生另存为前是否渲染完整多页报表（默认 True）"),
    ),
))
