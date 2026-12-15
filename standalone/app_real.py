# -*- coding: utf-8 -*-
"""真机动作登记：`dialux.real.*` 动作进平台同一张表（薄壳 + 注册表）。

运行时与清理链见 `real_runtime.py`，13 个 handler 实现见 `real_actions.py`；
本文件保留所有历史导出符号与 `_ACTIVE` / `_STEP_SINK` 状态，向后兼容全量单测与壳侧调用。
"""
from __future__ import annotations

import logging
import sys
from dataclasses import replace
from functools import wraps
from pathlib import Path  # noqa: F401 - 供测试通过 app_real.Path 引用
from typing import Any, Callable, Dict, List, Optional

import core  # noqa: F401 - 供测试通过 app_real.core monkeypatch
from optiflow.commands import COMMANDS, Command, Param, register

import real_actions as _ra
import real_runtime as _rr
from real_actions import (  # noqa: F401
    _cmd_calc_points,
    _cmd_calc_surfaces,
    _cmd_calculate,
    _cmd_export_report,
    _cmd_import_luminaire,
    _cmd_import_stf,
    _cmd_launch_dialux,
    _cmd_place_furniture,
    _cmd_place_luminaire_at,
    _cmd_place_luminaires,
    _cmd_replace_luminaires,
    _cmd_send_luminaire,
    _cmd_ugr,
)
from real_runtime import (  # noqa: F401
    _POSTED_CLEAR_BUTTONS,
    _RESIDUAL_BY_ACTION,
    _RESIDUAL_UNKNOWN,
    _cancel_leftover_dialogs,
    _cleanup_safely,
    _dedupe,
    _emit_cancel_residual_step,
    _emit_cancel_step,
    _emit_input_step,
    _emit_residual_step,
    _guard_real,
    _input_cleanup,
    _purge_foreign_src,
    _residual_for,
    _residual_from_cleanup,
    _run,
    cancel_active,
)

_APP_REAL_MARKER = True
if __name__ in sys.modules:
    sys.modules.setdefault("app_real", sys.modules[__name__])

logger = logging.getLogger(__name__)
_STEP_SINK: Optional[Callable[[Dict[str, Any]], None]] = None
_ACTIVE: Dict[str, Any] = {"proc": None, "action": "", "evo": None, "residual": [],
                           "dialux_pid": 0}


def set_step_sink(fn: Optional[Callable[[Dict[str, Any]], None]]) -> None:
    """壳侧安装 STEP 流回调（进度条/日志）；传 None 卸载。线程内回调，壳负责回主线程。"""
    global _STEP_SINK
    _STEP_SINK = fn


class RealActionError(RuntimeError):
    """真机动作失败：除了人话消息，还带 `action` 与 `residual`。"""

    def __init__(self, message: str, action: str = "",
                 residual: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.action = action
        self.residual: List[str] = list(residual or [])


def _reg(cmd: Command) -> None:
    """登记动作，并给**每个**回执补上 `residual`。"""
    if cmd.id in COMMANDS:          # 幂等：壳被重复 import 不炸
        return
    handler = cmd.handler

    @wraps(handler)
    def _with_residual(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        out = handler(*args, **kwargs)
        if isinstance(out, dict):
            out.setdefault("residual", list(_ACTIVE.get("residual") or []))
        return out

    register(replace(cmd, handler=_with_residual))


_reg(Command(
    id="dialux.real.launch_dialux", handler=_ra._cmd_launch_dialux, group="dialux.real",
    description="真机：WMI 拉起 DIALux（可留空启动空白页，或打开指定 .evo），等主窗口就绪（仅 Windows）",
    returns="{pid, frame, evo, mode, steps, state, evidence}",
    params=(Param("evo", "path", required=False, help=".evo 工程绝对路径（可留空：启动空白 DIALux，由 STF 导入自动新建工程）"),),
))
_reg(Command(
    id="dialux.real.calculate", handler=_ra._cmd_calculate, group="dialux.real",
    description="真机：点「开始计算」并等结果就绪；结果已是最新时按 skip 返回，不算失败",
    returns="{via, steps, state, evidence}",
    params=(
        Param("timeout_s", "int", required=False, help="等待上限（秒），默认 900"),
        Param("process_name", "str", required=False, help="进程名，默认 DIALux_x64"),
    ),
))
_reg(Command(
    id="dialux.real.import_stf", handler=_ra._cmd_import_stf, group="dialux.real",
    description="真机：STF 导入正在运行的 DIALux 建壳并保存 .evo（UIA，仅 Windows；进度走 STEP 流）",
    returns="{steps, stf, state, evidence}",
    params=(Param("stf", "path", help="STF 文件绝对路径（由 dialux.inputs 产出）"),),
))
_reg(Command(
    id="dialux.real.place_luminaires", handler=_ra._cmd_place_luminaires, group="dialux.real",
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
    id="dialux.real.replace_luminaires", handler=_ra._cmd_replace_luminaires, group="dialux.real",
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
    id="dialux.real.import_luminaire", handler=_ra._cmd_import_luminaire, group="dialux.real",
    description=("真机：只把灯具型号导入工程灯具目录（不排布、不保存），"
                 "供「按图纸坐标落灯」前置；回执 verified 恒为 false，"
                 "能不能用要看下一步落灯能否选中它"),
    returns="{steps, ies, prototype, verified, state, evidence}",
    params=(
        Param("ies", "path", help="灯具文件绝对路径（会员厂商 IES/LDT/GLDF）"),
    ),
))
_reg(Command(
    id="dialux.real.place_luminaire_at", handler=_ra._cmd_place_luminaire_at, group="dialux.real",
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
    id="dialux.real.calc_surfaces", handler=_ra._cmd_calc_surfaces, group="dialux.real",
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
    id="dialux.real.calc_points", handler=_ra._cmd_calc_points, group="dialux.real",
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
    id="dialux.real.place_furniture", handler=_ra._cmd_place_furniture, group="dialux.real",
    description="真机：按 IR/3tier-v1 家具方案在当前 DIALux 工程放一件家具（B 内置库→A .3ds→Cuboid；批量延迟末件保存）",
    returns="{steps, save, requested_tier, hit_tier, tier_trace, state, evidence}",
    params=(
        Param("furniture", "json", help="IR/3tier-v1 家具记录（含 id/room_id/bbox/height_m，可选 tier/catalog_entry/model_3ds_path/rotation_z_deg/target_dims_m）"),
        Param("save", "bool", required=False, default=True, help="摆完是否保存（批量仅末件保存）"),
    ),
))
_reg(Command(
    id="dialux.real.ugr", handler=_ra._cmd_ugr, group="dialux.real",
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
    id="dialux.real.send_luminaire", handler=_ra._cmd_send_luminaire, group="dialux.real",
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
    id="dialux.real.export_report", handler=_ra._cmd_export_report, group="dialux.real",
    description="真机：DIALux 报表导出 PDF（默认原生「另存为 → PDF」含完整渲染，失败退打印）＋离线段提文本层",
    returns="{pdf, text_chars, pages, steps, mode, state, evidence}",
    params=(
        Param("pdf", "path", help="输出 PDF 绝对路径"),
        Param("ids", "json", required=False, help="控件 id 逃生舱（report.ps1 / saveas 控件 id）"),
        Param("mode", "str", required=False, help="导出模式：auto（默认，原生另存为优先）/ saveas / print"),
        Param("render_full", "bool", required=False, help="原生另存为前是否渲染完整多页报表（默认 True）"),
    ),
))
