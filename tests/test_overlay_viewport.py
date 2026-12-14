# -*- coding: utf-8 -*-
"""核对图的画布与裁剪（`tools/overlay.py`）。

钉的是 2026-12-01 亲眼看到的那一幕：核对图里只剩一个蓝框，浅灰线条一条看不见。
根因不是没画线，而是**画布只按房间算、线条照原坐标全画**——一张图里的图框线
从房间左下角拉到 (6327, -4098)，比房间大两个数量级，全落在 viewBox 外面。

所以这里钉三件事，缺一条这个缺陷就会以别的样子回来：
1. `viewport` 只认房间，图纸线条再长也撑不大画布；
2. `clip_line` 把越界线段**裁**到边界上（不是整条丢——整条丢会让贴边的墙断半截）；
3. 真样例跑一遍，SVG 里不许出现超出画布的坐标，且灯位个数要对得上 IR。

第 3 条是用户真正看见的那张图，前两条是它的原因。只测前两条，等于只测了一半。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
TOOLS = STANDALONE / "tools"
SAMPLES = STANDALONE / "samples"

sys.path.insert(0, str(TOOLS))

import overlay as OV  # noqa: E402


def _rect(w: float, h: float):
    return [[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]]


# ── 1. 画布只认房间 ───────────────────────────────────────────────

def test_viewport_ignores_far_away_drawing_lines():
    """8×6 房间：画布必须是房间外扩 MARGIN，不能因为图框线变宽。"""
    box = OV.viewport(_rect(8.0, 6.0))
    assert box == pytest.approx((-0.4, 8.4, -0.4, 6.4))


def test_viewport_falls_back_when_no_room():
    """没有房间轮廓时退到 10×10，不能返回空 box（会让后面除零）。"""
    x0, x1, y0, y1 = OV.viewport([])
    assert x1 > x0 and y1 > y0


# ── 2. 裁剪 ──────────────────────────────────────────────────────

def test_clip_line_drops_segments_fully_outside():
    box = (0.0, 8.0, 0.0, 6.0)
    assert OV.clip_line(100.0, 100.0, 200.0, 200.0, box) is None
    assert OV.clip_line(-5.0, 3.0, -1.0, 3.0, box) is None


def test_clip_line_keeps_segments_fully_inside_untouched():
    box = (0.0, 8.0, 0.0, 6.0)
    assert OV.clip_line(1.0, 2.0, 3.0, 4.0, box) == pytest.approx((1.0, 2.0, 3.0, 4.0))


def test_clip_line_trims_to_boundary_instead_of_dropping():
    """从房间左下角拉出去的图框线，要留在边界上，不能整条消失。"""
    box = (0.0, 8.0, 0.0, 6.0)
    seg = OV.clip_line(0.0, 0.0, 63.0, 0.0, box)
    assert seg is not None
    assert seg[0] == pytest.approx(0.0)
    assert seg[2] == pytest.approx(8.0)          # 被裁到右边界
    assert seg[1] == pytest.approx(seg[3])       # 仍是水平线


def test_clip_line_handles_vertical_and_diagonal():
    box = (0.0, 8.0, 0.0, 6.0)
    assert OV.clip_line(4.0, -10.0, 4.0, 10.0, box) == pytest.approx((4.0, 0.0, 4.0, 6.0))
    diag = OV.clip_line(-1.0, -1.0, 9.0, 7.0, box)
    assert diag is not None
    assert all(0.0 - 1e-9 <= v <= 8.0 + 1e-9 for v in (diag[0], diag[2]))
    assert all(0.0 - 1e-9 <= v <= 6.0 + 1e-9 for v in (diag[1], diag[3]))


# ── 3. 端到端：用户看见的那张图 ──────────────────────────────────

def _dc_root() -> Path:
    env = os.environ.get("GUANGSHU_REPO")
    cands = ([Path(env)] if env else []) + [
        HERE.parent / "dialux-compiler",
        Path(r"D:\dev\dialux-compiler"),
    ]
    for c in cands:
        if (c / "src" / "main.py").is_file():
            return c
    pytest.skip("缺 dialux-compiler 仓：设 GUANGSHU_REPO")


@pytest.fixture(scope="module")
def synthetic_ir(tmp_path_factory) -> Path:
    """隔离解析「会议室_规则8x6_300lx」合成样例（12 盏），不依赖可变 work/ir.json。"""
    dc = _dc_root()
    sample_dir = SAMPLES / "会议室_规则8x6_300lx"
    work = tmp_path_factory.mktemp("synth_ir")
    cfg = json.loads((TOOLS / "parse_config.json").read_text(encoding="utf-8"))
    cfg["default_ceil_h"] = 4.0
    cfg_path = work / "parse_cfg.json"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    ir_path = work / "ir.json"
    r = subprocess.run(
        [
            sys.executable,
            str(dc / "src" / "main.py"),
            "--dwg", str(sample_dir / "布局图.dxf"),
            "--dwg-lighting", str(sample_dir / "灯具图.dxf"),
            "--config", str(cfg_path),
            "--out", str(ir_path),
            "--format", "ir",
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )
    assert r.returncode == 0 and ir_path.is_file(), r.stderr
    return ir_path


def _run_overlay(tmp_path: Path, sample_dir: Path, ir_path: Path) -> tuple[str, dict]:
    out = tmp_path / "ov.svg"
    r = subprocess.run(
        [sys.executable, str(TOOLS / "overlay.py"),
         "--dxf", str(sample_dir / "布局图.dxf"),
         "--ir", str(ir_path),
         "--out", str(out),
         "--lum", str(sample_dir / "灯具图.dxf")],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert r.returncode == 0, r.stderr
    return out.read_text(encoding="utf-8"), json.loads(r.stdout.strip().splitlines()[-1])


def test_synthetic_sample_draws_lamps_and_clips_frame(tmp_path, synthetic_ir):
    """合成样例只有图框线：画布必须还是 8×6，灯位 12 盏必须画出来。

    修之前这张图里只有蓝框——因为图框拉到 63 m 外，viewBox 又是 798×668，
    灰线全在画布外。判据是「SVG 里不存在超出画布的坐标」+「circle 数 = 灯数」。
    """
    svg, stats = _run_overlay(tmp_path, SAMPLES / "会议室_规则8x6_300lx", synthetic_ir)

    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    assert vb, "SVG 没有 viewBox"
    w, h = float(vb.group(1)), float(vb.group(2))

    coords = [(float(a), float(b), float(c), float(d))
              for a, b, c, d in re.findall(
                  r'<line x1="([-\d.]+)" y1="([-\d.]+)" x2="([-\d.]+)" y2="([-\d.]+)"', svg)]
    for x1, y1, x2, y2 in coords:
        assert -1 <= x1 <= w + 1 and -1 <= x2 <= w + 1, f"线条 x 超出画布：{(x1, x2)} vs {w}"
        assert -1 <= y1 <= h + 1 and -1 <= y2 <= h + 1, f"线条 y 超出画布：{(y1, y2)} vs {h}"

    assert stats["lines_clipped"] >= 1, "图框线应当被裁掉至少一条"
    circles = re.findall(r'<circle cx="[-\d.]+" cy="[-\d.]+" r="[\d.]+"', svg)
    assert len(circles) == stats["lamps"] == 12, f"灯位没画全：{len(circles)} vs {stats['lamps']}"


def test_real_project_sample_keeps_every_line(tmp_path):
    """208 真实工程的线条本来就在房间附近：一条都不许被裁掉，灯位 28 盏。"""
    ir = STANDALONE / "work" / "p208.json"
    if not ir.exists():
        pytest.skip("缺 work/p208.json")
    svg, stats = _run_overlay(tmp_path, SAMPLES / "208_真实工程回归", ir)
    assert stats["lines"] == 218
    assert stats["lines_clipped"] == 0
    assert stats["lamps"] == 28
    assert stats["furniture"] == 22
    assert len(re.findall(r"<circle ", svg)) == 28


# ── 4. 分层与灯位元数据（0.9 B）──────────────────────────────────

def test_layers_are_grouped_for_toggles(tmp_path, synthetic_ir):
    """图层胶囊靠 `g.gs-base/room/furn/lum` 四个分组；没有分组就只能在界面上假装开关。

    同时钉住顺序：底图 → 房间 → 家具 → 灯位。灯位必须最后画，
    否则蓝框/橙块会盖住黑点，「灯摆在哪」就看不见了。
    """
    svg, _ = _run_overlay(tmp_path, SAMPLES / "会议室_规则8x6_300lx", synthetic_ir)

    order = re.findall(r'<g class="(gs-[a-z]+)"', svg)
    assert order == ["gs-base", "gs-room", "gs-furn", "gs-lum"], order
    # 每层都要闭合，且只开一次
    for name in order:
        assert svg.count(f'<g class="{name}">') == 1
    assert svg.count("</g>") == 4


def test_lamps_carry_coordinates_for_popover(tmp_path, synthetic_ir):
    """点灯位要浮出「序号 / 坐标 / z」。型号与光通量 IR 里没有就不带，不编空字段。"""
    svg, stats = _run_overlay(tmp_path, SAMPLES / "会议室_规则8x6_300lx", synthetic_ir)

    circles = re.findall(r"<circle [^>]*>", svg)
    assert len(circles) == stats["lamps"] == 12
    for i, c in enumerate(circles):
        assert f'data-i="{i}"' in c
        assert re.search(r'data-x="-?[\d.]+"', c)
        assert re.search(r'data-y="-?[\d.]+"', c)
    # 只有 IR 真给了 z 才写 data-z，且写了就要能解析成数
    for c in circles:
        m = re.search(r'data-z="(-?[\d.]+)"', c)
        if m:
            float(m.group(1))


def test_lamp_records_keeps_missing_z_as_none():
    room = {"luminaires": [{"x": 1, "y": 2, "z": 4.0}, {"x": "3", "y": 4}, {"bad": True}]}
    recs = OV.lamp_records(room)
    assert recs[0] == {"x": 1.0, "y": 2.0, "z": 4.0}
    assert recs[1] == {"x": 3.0, "y": 4.0, "z": None}
    assert len(recs) == 2
