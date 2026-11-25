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

纪律：失败抛异常带人话（注册表契约，壳负责呈现）；回执带 `state` / `evidence`。
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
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
        repo = str(core.REPO)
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


def _cmd_replace_luminaires(*, ies: str, source_prototype: str,
                            prototype_name: Optional[str] = None,
                            scope: str = "all") -> Dict[str, Any]:
    rec = _run("replace_luminaires", {
        "ies": ies, "source_prototype": source_prototype,
        "prototype_name": prototype_name, "scope": scope})
    d = rec.get("data") or {}
    return {"steps": d.get("steps"), "ies": d.get("ies"),
            "scope": d.get("scope"),
            "state": {"steps": d.get("steps"), "scope": d.get("scope")},
            "evidence": {"inputs": {"ies": ies,
                                    "source_prototype": source_prototype,
                                    "prototype_name": prototype_name,
                                    "scope": scope}}}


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
    id="dialux.real.replace_luminaires", handler=_cmd_replace_luminaires, group="dialux.real",
    description="真机：保留已有灯位的坐标/朝向/数量，只替换成新 IES/LDT；按类型或当前选择",
    returns="{steps, ies, scope, state, evidence}",
    params=(
        Param("ies", "path", help="新灯具 IES/LDT/GLDF 文件绝对路径"),
        Param("source_prototype", "str", help="要替换的旧型号名（scope=all 必填）"),
        Param("prototype_name", "str", required=False, help="CatalogListBox 新型号名（空＝从文件名推导）"),
        Param("scope", "str", required=False, help="all（该类型全部）或 selected（当前选中，缺省 all）"),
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
    description="真机：DIALux 报表打印到 PDF（report.ps1 骨架，首跑用 ids 钉控件 id）＋离线段提文本层",
    returns="{pdf, text_chars, pages, steps, state, evidence}",
    params=(
        Param("pdf", "path", help="输出 PDF 绝对路径"),
        Param("ids", "json", required=False, help="控件 id 逃生舱（report-mode/打印/保存对话框 id）"),
    ),
))
