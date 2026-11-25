# -*- coding: utf-8 -*-
"""壳侧动作登记：真机链四步进平台注册表（`optiflow.commands`）。

依赖方向：app → 平台 ✓（平台不 import 本文件；壳启动时 import 它即完成登记）。

登记的动作：

    dialux.parse    ← core.run_parser ＋ core.summarize（返回 ir_path ＋ summary ＋ state/evidence）
    dialux.overlay  ← core.make_overlay_png（核对画布用 PNG）
    dialux.inputs   ← core.make_inputs（STF ＋ 家具模型 ＋ 落位计划）
    dialux.one_shot ← 上面三步串起来（＝原「一条龙」按钮）

「抽数出报告」不在此登记：平台已有 `report.assemble_from_pdf`，直接复用。

纪律：失败一律抛异常（注册表契约，壳负责呈现）；回执带 `state` / `evidence`。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import core
from command_router import route  # noqa: F401  一句话入口：注册表命令名映射（壳侧派发用）

HERE = Path(__file__).resolve().parent


def _ensure_optiflow() -> None:
    """让 optiflow 平台可 import（Windows 第二刀补入；候选与 app_tk.ensure_optiflow 同一套）。

    为什么本模块要自足：app.py 的 --cli 与 HTTP 端点直接 import 本文件完成登记，
    不经过 app_tk。app_tk 先 ensure 过时 find_spec 已命中，这里直接返回（幂等）。"""
    import importlib.util

    try:
        if importlib.util.find_spec("optiflow") is not None:
            return
    except (ModuleNotFoundError, ValueError):
        pass
    for c in (os.environ.get("GUANGSHU_OPTIFLOW"),
              str(HERE / "optiflow_repo"),              # 打包快照（M5，与 app_tk 同名约定）
              str(HERE.parent / "optiflow")):
        if c and (Path(c) / "src" / "optiflow").is_dir():
            sys.path.append(str(Path(c) / "src"))       # append：不抢壳自己的同名模块（core）
            return
    raise RuntimeError(
        "找不到 optiflow 平台仓（缺它就没有动作注册表）。"
        "设 GUANGSHU_OPTIFLOW 或传 --optiflow 指向仓根（含 src/optiflow 的目录）")


_ensure_optiflow()
from optiflow.commands import COMMANDS, Command, Param, register  # noqa: E402


def _ceil(ceil_h: Optional[float]) -> float:
    try:
        return float(ceil_h) if str(ceil_h).strip() else core.DEFAULT_CEIL_H
    except (TypeError, ValueError):
        return core.DEFAULT_CEIL_H


def _must(result: Dict[str, Any], what: str) -> Dict[str, Any]:
    if not result.get("ok"):
        detail = str(result.get("error") or result.get("step") or "未知失败")
        raise RuntimeError(f"{what}：{detail[-400:]}")
    return result


# ---------------------------------------------------------------- handlers
def _cmd_parse(*, dxf: str, out: str, dxf_lum: Optional[str] = None,
               ceil_h: Optional[float] = None) -> Dict[str, Any]:
    h = _ceil(ceil_h)
    r = _must(core.run_parser(dxf, dxf_lum, Path(out), h), "解析失败")
    ir = json.loads(Path(r["ir_path"]).read_text(encoding="utf-8"))
    s = core.summarize(ir)
    return {
        "ir_path": r["ir_path"],
        "summary": s,
        "state": {
            "room_points": s["room"]["points"],
            "area_m2": s["room"]["area_m2"],
            "furniture": s["furniture"]["count"],
            "luminaires": s["luminaires"]["total"],
            "checks_passed": sum(1 for c in s["checks"] if c["pass"]),
            "checks_total": len(s["checks"]),
        },
        "evidence": {"inputs": {"dxf": dxf, "dxf_lum": dxf_lum, "out": str(out), "ceil_h": h}},
    }


def _cmd_overlay(*, dxf: str, ir: str, out: str,
                 dxf_lum: Optional[str] = None) -> Dict[str, Any]:
    r = _must(core.make_overlay_png(dxf, ir, Path(out), dxf_lum), "核对图生成失败")
    return {
        "path": r["path"],
        "state": {"png": Path(r["path"]).exists()},
        "evidence": {"inputs": {"dxf": dxf, "ir": ir, "out": str(out), "dxf_lum": dxf_lum}},
    }


def _cmd_inputs(*, ir: str, out_dir: str) -> Dict[str, Any]:
    r = _must(core.make_inputs(ir, Path(out_dir)), "生成 DIALux 输入失败")
    return {
        "stf": r["stf"],
        "models": r["models"],
        "furniture_dir": r["furniture_dir"],
        "placement": r.get("placement"),
        "state": {"stf": bool(r["stf"]), "models": r["models"]},
        "evidence": {"inputs": {"ir": ir, "out_dir": str(out_dir)}},
    }


def _cmd_one_shot(*, dxf: str, work: str, dxf_lum: Optional[str] = None,
                  ceil_h: Optional[float] = None) -> Dict[str, Any]:
    """一条龙＝解析 → 核对图 → DIALux 输入（原 app_tk「一条龙」按钮的语义）。"""
    w = Path(work)
    parsed = _cmd_parse(dxf=dxf, out=str(w / "ir.json"), dxf_lum=dxf_lum, ceil_h=ceil_h)
    ov = _cmd_overlay(dxf=dxf, ir=parsed["ir_path"], out=str(w / "overlay.png"), dxf_lum=dxf_lum)
    ins = _cmd_inputs(ir=parsed["ir_path"], out_dir=str(w))
    return {
        "summary": parsed["summary"],
        "ir_path": parsed["ir_path"],
        "overlay": ov["path"],
        "inputs": ins,
        "state": parsed["state"],
        "evidence": parsed["evidence"],
    }


def _cmd_lamp_pick(*, ir: str, criteria: Any = None) -> Dict[str, Any]:
    """选灯粗估：面积 × 目标照度 ÷ 单灯光通；灯库条目必须带可用 IES。"""
    import lamp_pick

    return lamp_pick.pick(ir_path=ir, criteria=criteria or {})


def _cmd_lamp_send(*, lum_pick: str) -> Dict[str, Any]:
    """送灯：只调既有 dialux.real.place_luminaires，不新写驱动。"""
    import lamp_pick

    return lamp_pick.send(lum_pick)


# ------------------------------------------------------------------ 登记
def _reg(cmd: Command) -> None:
    if cmd.id not in COMMANDS:          # 幂等：壳被重复 import 不炸（覆盖要显式 replace=True）
        register(cmd)


_reg(Command(
    id="dialux.parse", handler=_cmd_parse, group="dialux",
    description="真机链解析：房间 DXF（＋灯具图）→ IR ＋ 摘要/七项检查（并集；口径＝optiflow.plan_summary，解析＝dialux-compiler src/parser）",
    returns="{ir_path, summary{room,furniture,luminaires,checks[]}, state, evidence}",
    params=(
        Param("dxf", "path", help="房间布局图 DXF 绝对路径"),
        Param("out", "path", help="IR 输出 JSON 绝对路径"),
        Param("dxf_lum", "path", required=False, help="灯具布置图 DXF（可空）"),
        Param("ceil_h", "float", required=False, help="净高（米，缺省 core.DEFAULT_CEIL_H）"),
    ),
))
_reg(Command(
    id="dialux.overlay", handler=_cmd_overlay, group="dialux",
    description="叠加核对图 PNG（蓝=房间/橙=家具压在图纸线条上）",
    returns="{path, state, evidence}",
    params=(
        Param("dxf", "path", help="房间布局图 DXF 绝对路径"),
        Param("ir", "path", help="解析产出的 IR JSON 绝对路径"),
        Param("out", "path", help="PNG 输出绝对路径"),
        Param("dxf_lum", "path", required=False, help="灯具布置图 DXF（可空）"),
    ),
))
_reg(Command(
    id="dialux.inputs", handler=_cmd_inputs, group="dialux",
    description="IR → DIALux 输入（STF ＋ 家具模型 ＋ 落位计划 manifest）",
    returns="{stf, models, furniture_dir, placement, state, evidence}",
    params=(
        Param("ir", "path", help="IR JSON 绝对路径"),
        Param("out_dir", "path", help="输出目录绝对路径"),
    ),
))
_reg(Command(
    id="dialux.one_shot", handler=_cmd_one_shot, group="dialux",
    description="一条龙：解析 → 核对图 → DIALux 输入（三步串行，任一步失败即抛）",
    returns="{summary, ir_path, overlay, inputs, state, evidence}",
    params=(
        Param("dxf", "path", help="房间布局图 DXF 绝对路径"),
        Param("work", "path", help="工作目录绝对路径（产物落这里）"),
        Param("dxf_lum", "path", required=False, help="灯具布置图 DXF（可空）"),
        Param("ceil_h", "float", required=False, help="净高（米）"),
    ),
))
_reg(Command(
    id="lamp.pick", handler=_cmd_lamp_pick, group="lamp",
    description="选灯：图纸有灯位时按图纸定盏数（external）；无图纸才按面积 fallback（algorithm）；灯库必带 IES",
    returns="{ok, luminaires[{room_id, sku, flux, ugr, ies_path, count, layout_source, count_source, placements?}], library}",
    params=(
        Param("ir", "path", help="IR JSON 绝对路径"),
        Param("criteria", "json", required=False,
              help="判据（E_avg 目标照度、UGR 上限、lamp_lib 灯库路径）"),
    ),
))
_reg(Command(
    id="lamp.send", handler=_cmd_lamp_send, group="lamp",
    description="把算法建议灯位送进本机 DIALux；图纸灯位（external）拒绝自动排布，改走 STF + 替换配光",
    returns="{ok, results[{ies, ok, receipt}]}",
    params=(
        Param("lum_pick", "path", help="lamp.pick 输出 JSON 绝对路径"),
    ),
))
