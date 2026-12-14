# -*- coding: utf-8 -*-
"""第三刀 · 刀B：`core.summarize` 薄壳（IR → 摘要只转调 optiflow.plan_summary.summarize_ir）。

钉三件事：① 字段形状与壳侧既有读取方（app_commands 的 state 五键、summary_line）完全兼容；
② 检查项＝平台七项（并集），键名仍是这边的 `pass`；③ 平台不可用时给**人话**、不甩裸栈。
需要 GUANGSHU_OPTIFLOW 指向平台仓根（没有就整组 skip，不当绿灯）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"

pytestmark = pytest.mark.skipif(
    not os.environ.get("GUANGSHU_OPTIFLOW")
    and not (HERE.parent / "dialux-compiler-received" / "optiflow").is_dir(),
    reason="缺平台仓（设 GUANGSHU_OPTIFLOW 指向含 src/optiflow 的仓根）",
)


@pytest.fixture(scope="module")
def core():
    if str(STANDALONE) not in sys.path:
        sys.path.insert(0, str(STANDALONE))
    if str(HERE.parent / "dialux-compiler-received" / "optiflow" / "src") not in sys.path \
            and os.environ.get("GUANGSHU_OPTIFLOW") is None:
        os.environ["GUANGSHU_OPTIFLOW"] = str(
            HERE.parent / "dialux-compiler-received" / "optiflow")
    import core as core_mod
    return core_mod


def _sample_ir():
    """用平台解析器出一份带灯位的真 IR（fixture：1 房 17 点 / 28 灯）。"""
    os.environ.setdefault(
        "GUANGSHU_OPTIFLOW",
        str(HERE.parent / "dialux-compiler-received" / "optiflow"))
    opt_src = Path(os.environ["GUANGSHU_OPTIFLOW"]) / "src"
    if str(opt_src) not in sys.path:
        sys.path.append(str(opt_src))
    from optiflow.plan_summary import _ensure_importable
    _ensure_importable()                        # 仓库根＋src 都上 sys.path（planner.core 模块级 from src.* 要它）
    from optiflow.adapters.dialux.dxf import ParseConfig, parse_dxf, extract_luminaires
    from planner.join import join_luminaires

    fix = opt_src.parent / "tests" / "fixtures"
    cfg = ParseConfig.from_json(str(fix / "sample_parse_config.json"))
    ir = parse_dxf(str(fix / "sample_room.dxf"), cfg)
    import ezdxf
    join_luminaires(ir, extract_luminaires(ezdxf.readfile(str(fix / "sample_lighting.dxf")), cfg))
    return ir


def test_shell_shape_compatible_with_existing_readers(core):
    """① 形状：ok/room/furniture/luminaires/checks 四块＋键名与既有读取方逐键对上。"""
    r = core.summarize(_sample_ir())
    # 2026-10-29 D1：新增 room_count/rooms/area_total_m2（摘要首行「房间数 N 间（合计 X m²）」！
    # 与「读到房间 / 面积为正」两条检查同源＝plan_summary 的 rooms；既有五块一个键都没动。
    assert set(r) == {"ok", "room", "furniture", "luminaires", "checks",
                      "room_count", "rooms", "area_total_m2"}
    assert r["room_count"] == len(r["rooms"]) >= 1
    assert all(set(x) == {"name", "vertices", "area_m2"} for x in r["rooms"])
    # 合计在平台侧 round(...,2)，主房面积 round(...,3)：允许四舍五入差（不是口径差）
    assert r["area_total_m2"] >= r["room"]["area_m2"] - 0.01
    assert set(r["room"]) == {"name", "points", "area_m2", "bbox_m", "ceiling_h_m"}
    assert set(r["furniture"]) == {"count", "adopted", "excluded", "excluded_ids", "names"}
    assert set(r["luminaires"]) == {"total", "linear", "point"}
    # app_commands._cmd_parse 的 state 五键来源，逐项可用
    assert isinstance(r["room"]["points"], int) and r["room"]["points"] == 17
    assert r["room"]["area_m2"] == 116.035
    # 26→25 / 19→18：2026-12-08 退化环 LINEARC_035_E8_4009 不再冒充家具；
    # 又按 _scoped_excludes（9.57×12.971 非 208 11.9×8.78 指纹），不套 208 排除名单 → adopted=25, excluded=0
    assert r["furniture"]["count"] == 25 and r["furniture"]["adopted"] == 25 and r["furniture"]["excluded"] == 0
    assert r["luminaires"]["total"] == 28
    assert isinstance(r["ok"], bool)


def test_checks_are_union_seven_with_pass_key(core):
    """② 七项并集、键名仍叫 pass（既有读取方 `c['pass']` 不改）。"""
    r = core.summarize(_sample_ir())
    names = [c["name"] for c in r["checks"]]
    assert len(r["checks"]) == 7
    assert "房间轮廓点 ≥ 3" in names and "单位识别" in names
    assert all(set(c) == {"name", "pass", "detail"} for c in r["checks"])
    assert r["ok"] is True
    # summary_line 仍能拼出候选与采用（他们 mjs 的断言习惯）
    line = core.summary_line(r)
    assert "候选 25" in line and "采用 25" in line and "7/7" in line   # 非 208 图不套 208 排除名单


def test_missing_platform_gives_human_error():
    """③ 平台不可用 → 人话 RuntimeError（干净子进程：不给平台仓、不给 PYTHONPATH）。"""
    code = (
        "import sys, json\n"
        "sys.path.insert(0, r\"%s\")\n"
        "import core, pathlib\n"
        "core.HERE = pathlib.Path(r'/nonexistent/standalone')  # 屏蔽快照/同级仓两候选（与本机有无快照无关）\n"
        "try:\n"
        "    core.summarize({\"storeys\": []})\n"
        "    print(json.dumps({\"raised\": False}))\n"
        "except RuntimeError as e:\n"
        "    print(json.dumps({\"raised\": True, \"msg\": str(e)}))\n"
        "except Exception as e:\n"
        "    print(json.dumps({\"raised\": True, \"wrong\": type(e).__name__ + ': ' + str(e)}))\n"
    ) % str(STANDALONE)
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONPATH", "GUANGSHU_OPTIFLOW", "GUANGSHU_REPO")}
    env["GUANGSHU_OPTIFLOW"] = "/nonexistent/optiflow"
    proc = subprocess.run([sys.executable, "-c", code],
                          capture_output=True, text=True, timeout=120, env=env,
                          cwd=str(HERE))
    assert proc.returncode == 0, proc.stderr[-1500:]
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out.get("raised") is True, out
    assert "wrong" not in out, f"擑到裸栈/错类型而不是人话：{out}"
    assert "找不到 optiflow 平台仓" in out["msg"] and "GUANGSHU_OPTIFLOW" in out["msg"]
