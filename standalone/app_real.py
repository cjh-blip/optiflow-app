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


def _cmd_launch_dialux(*, evo: str) -> Dict[str, Any]:
    """启动 DIALux 并打开工程，等到 `Project: Loaded` 才算成。

    真机三个动作（导入型号 / 落灯 / 计算）都以「DIALux 开着工程」为前提；
    没有这一步，用户得先手工双击 DIALux 再打开 .evo，动线就断了。
    启动必须走 WMI（见 dc `clean_launch`）：子进程直启会被宿主沙箱注入 DLL。
    """
    rec = _run("launch_dialux", {"evo": evo})
    d = rec.get("data") or {}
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
    params: Dict[str, Any] = {}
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
    rec = _run("import_luminaire", {"ies": ies})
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
    params: Dict[str, Any] = {"placements": placements, "save": bool(save)}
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

    params: Dict[str, Any] = {"save": bool(save)}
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

    params: Dict[str, Any] = {"save": bool(save)}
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
    description="真机：DIALux 报表打印到 PDF（report.ps1 骨架，首跑用 ids 钉控件 id）＋离线段提文本层",
    returns="{pdf, text_chars, pages, steps, state, evidence}",
    params=(
        Param("pdf", "path", help="输出 PDF 绝对路径"),
        Param("ids", "json", required=False, help="控件 id 逃生舱（report-mode/打印/保存对话框 id）"),
    ),
))
