# -*- coding: utf-8 -*-
"""真机动作登记（光枢队列 E 阶段1，2026-10-18）：`dialux.real.*` 五动作进平台同一张表。

依赖方向：app → 平台 ✓（形态照 `app_commands`：壳启动时 import 本文件即完成登记；
`app_tk` 与 `app.py` 两处都 import，`--self-check` 动作数 14 → 19）。

    dialux.real.import_stf       ← dc uia.driver.run_import（建壳导入＋保存 .evo）
    dialux.real.place_luminaires ← dc uia.luminaire.place_luminaires（IES 导入＋自动排布）
    dialux.real.place_furniture  ← dc uia.furniture.place_furniture（IR 家具记录）
    dialux.real.ugr              ← dc uia.ugr.measure_ugr（点坐标空＝复用工程计算点）
    dialux.real.export_report    ← dc uia.report.export_report ＋ 离线段 extract_text_layer

两道守卫（人话，不甩栈）：
1. 平台守卫——非 Windows 直接说「真机链只在 Windows 跑，离线链不受影响」；
2. 仓库守卫——runner/仓缺失由 `core.run_real` 给人话指路（--repo / GUANGSHU_REPO）。

进度侧信道：`set_step_sink()` 让壳（Tk 真机页）收 `core.run_real` 的 STEP 流——
**契约不动**（handler 签名与回执 shape 照旧），进度不走注册表参数。
取消：`cancel_active()` 杀 runner 进程树**＋接 dc `cancel_file_dialogs` 清遗留文件对话框**
（项7，2026-10-19）；DIALux 内为半成品，界面须如实提示。

纪律：失败抛异常带人话（注册表契约，壳负责呈现）；回执带 `state` / `evidence`。
"""
from __future__ import annotations

import logging
import sys
from typing import Any, Callable, Dict, Optional

import core

from optiflow.commands import COMMANDS, Command, Param, register

logger = logging.getLogger(__name__)
_STEP_SINK: Optional[Callable[[Dict[str, Any]], None]] = None
_ACTIVE: Dict[str, Any] = {"proc": None}


def set_step_sink(fn: Optional[Callable[[Dict[str, Any]], None]]) -> None:
    """壳侧安装 STEP 流回调（进度条/日志）；传 None 卸载。线程内回调，壳负责回主线程。"""
    global _STEP_SINK
    _STEP_SINK = fn


def cancel_active() -> bool:
    """取消正在跑的真机动作：**先杀 runner 进程树，再清 DIALux 遗留文件对话框**。

    返回是否真发起了取消（清理成不成功不影响返回值，成败走日志与 STEP 流）。
    项7（2026-10-19 E 阶段2 实测 2/2 轮残留模态框）：只杀进程时，打开着的
    导入/保存对话框会原样留在屏上，得人工 PostMessage id=2 才收得掉——现在
    接上 dc 现成的 `uia.driver.cancel_file_dialogs`（只动 #32770 文件对话框），
    本仓不另写第二份。
    """
    proc = _ACTIVE.get("proc")
    cancelled = False
    if proc is not None and proc.poll() is None:
        core.kill_tree(proc)
        cancelled = True
    n = _cancel_leftover_dialogs()
    if n:
        _emit_cancel_step(n)
    return cancelled


def _cancel_leftover_dialogs() -> int:
    """调 dc 的 `cancel_file_dialogs`；拿不到（非 Windows／缺仓／缺 pywin32）回 0。

    这是取消链的**尽力而为**清理：进程已经杀了，清理失败绝不能反手变报错，
    所以全路吞异常只记日志（人话在日志里，不甩栈）。
    """
    if sys.platform != "win32":
        return 0
    try:
        repo = str(core.REPO)
        if repo and repo not in sys.path:
            sys.path.insert(0, repo)
        from src.executor.uia.driver import cancel_file_dialogs
        return int(cancel_file_dialogs())
    except Exception as exc:  # noqa: BLE001 - 取消链的清理是尽力而为，不向上传
        logger.warning("清理遗留对话框失败（取消链继续）：%s", exc)
        return 0


def _emit_cancel_step(n: int) -> None:
    """把清理结果送进 STEP 流（Tk 真机页日志窗）；不改注册表契约与参数。"""
    if _STEP_SINK is None:
        return
    try:
        _STEP_SINK({"type": "step", "name": "cancel-dialogs",
                    "title": "清理遗留对话框", "ok": True,
                    "detail": f"取消 {n} 个文件对话框", "progress": None})
    except Exception:  # noqa: BLE001 - 回调是壳侧的，别让它攆死取消
        pass


def _guard_real() -> None:
    if sys.platform != "win32":
        raise RuntimeError(
            f"真机链只在 Windows 跑（DIALux UIA）；本机是 {sys.platform}。"
            "离线链（解析/指标/报告）不受影响。")


def _run(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """守卫 → 子进程执行 → 成功回 receipt、失败抛人话（注册表纪律）。"""
    _guard_real()
    r = core.run_real(
        action, params,
        on_step=(lambda ev: _STEP_SINK(ev)) if _STEP_SINK else None,
        proc_cb=lambda p: _ACTIVE.update(proc=p),
    )
    if not r.get("ok"):
        raise RuntimeError(str(r.get("err") or "真机动作失败（runner 未给原因）"))
    return r["receipt"]


# ---------------------------------------------------------------- handlers
def _cmd_import_stf(*, stf: str) -> Dict[str, Any]:
    rec = _run("import_stf", {"stf": stf})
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


def _cmd_export_report(*, pdf: str, ids: Any = None) -> Dict[str, Any]:
    rec = _run("export_report", {"pdf": pdf, "ids": ids})
    d = rec.get("data") or {}
    return {"pdf": d.get("pdf"), "text_chars": d.get("text_chars"),
            "pages": d.get("pages"), "steps": d.get("steps"),
            "state": {"pages": d.get("pages"), "text_chars": d.get("text_chars")},
            "evidence": {"inputs": {"pdf": pdf, "ids": ids}}}


# ---------------------------------------------------------------- 登记
def _reg(cmd: Command) -> None:
    if cmd.id not in COMMANDS:          # 幂等：壳被重复 import 不炸
        register(cmd)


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
_reg(Command(
    id="dialux.real.export_report", handler=_cmd_export_report, group="dialux.real",
    description="真机：DIALux 报表打印到 PDF（report.ps1 骨架，首跑用 ids 钉控件 id）＋离线段提文本层",
    returns="{pdf, text_chars, pages, steps, state, evidence}",
    params=(
        Param("pdf", "path", help="输出 PDF 绝对路径"),
        Param("ids", "json", required=False, help="控件 id 逃生舱（report-mode/打印/保存对话框 id）"),
    ),
))
