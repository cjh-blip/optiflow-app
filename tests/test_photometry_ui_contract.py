# -*- coding: utf-8 -*-
"""v0.12.0 契约：核对图三视图切换 + 第 3 步离线热力图 / DALI 调光面板。

不启后端，只钉住前端接线（DOM 结构与 app.js 源码行为分支）：
1. 三视图 tab（核对图 / 等照度热力图 / C0 朝向图）与预估横幅；
2. 第 3 步面板：参数默认值、两个动作按钮不带 .primary、结果区默认收起；
3. JS：PHOTO_VIZ 缓存、LEGEND_TEXT 三视图文案、setPlanView 的空态兜底与
   防递归、runPhotometryEval/runDimming 的接口字段与 SVG 拉取；
4. #btn-photo-open 只切到第 3 步、不自动发请求。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "standalone" / "ui_src"
sys.path.insert(0, str(ROOT / "standalone" / "tools"))
from build_ui import build_ui  # noqa: E402


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> str:
    out = tmp_path_factory.mktemp("ui") / "ui.html"
    build_ui(SRC, out)
    return out.read_text("utf-8-sig")


@pytest.fixture(scope="module")
def js() -> str:
    return (SRC / "app.js").read_text("utf-8")


# ────────────────────────────────────────────── DOM：三视图 tab + 横幅

def test_three_view_tabs_present(built: str) -> None:
    assert re.search(r'<div class="view-tabs" role="tablist"', built), "缺少 view-tabs tablist"
    for view in ("overlay", "isolux", "c0"):
        m = re.search(r'<button[^>]*id="view-%s"[^>]*data-view="%s"' % (view, view), built)
        assert m, f"缺少视图 tab #view-{view} 或 data-view 不对"
        assert 'role="tab"' in m.group(0), f"#view-{view} 缺 role=tab"


def test_res_badge_and_photo_open_present(built: str) -> None:
    assert 'id="res-badge"' in built, "既有 #res-badge 被删了"
    assert re.search(r'<button[^>]*id="btn-photo-open"', built), "缺少 #btn-photo-open"


def test_photo_banner_hidden_by_default(built: str) -> None:
    m = re.search(r'<div[^>]*id="photo-banner"[^>]*>', built)
    assert m, "缺少 #photo-banner"
    assert re.search(r"\bhidden\b", m.group(0)), "#photo-banner 默认必须 hidden"


# ────────────────────────────────────────────── DOM：第 3 步面板

def test_photo_panel_hidden_and_ordered(built: str) -> None:
    m = re.search(r'<div[^>]*id="panel-photo"[^>]*>', built)
    assert m, "缺少 #panel-photo"
    assert re.search(r"\bhidden\b", m.group(0)), "#panel-photo 默认必须 hidden"
    # 面板在 #panel-entry 之前；菜单项在 #toggle-crit 之前
    assert built.index('id="panel-photo"') < built.index('id="panel-entry"')
    assert built.index('id="toggle-photo"') < built.index('id="toggle-crit"')


def test_photo_param_defaults(built: str) -> None:
    assert re.search(r'<input[^>]*id="dim-target-lx"[^>]*value="300"', built), "目标照度默认应 300"
    assert re.search(r'<input[^>]*id="dim-target-u0"[^>]*value="0\.50"', built), "目标均匀度默认应 0.50"
    m = re.search(r'<input[^>]*id="dim-group-model"[^>]*>', built)
    assert m and not re.search(r"\bchecked\b", m.group(0)), "按型号分组默认应不勾选（单灯可调）"


def test_photo_action_buttons_have_no_primary(built: str) -> None:
    for bid in ("btn-eval-ies", "btn-dim-opt"):
        m = re.search(r'<button[^>]*id="%s"[^>]*>' % bid, built)
        assert m, f"缺少 #{bid}"
        assert "primary" not in m.group(0), f"#{bid} 不应带 .primary（每步只许一个可见主按钮）"


def test_photo_result_hidden_by_default(built: str) -> None:
    m = re.search(r'<div[^>]*id="photo-result"[^>]*>', built)
    assert m, "缺少 #photo-result"
    assert re.search(r"\bhidden\b", m.group(0)), "#photo-result 默认必须 hidden"


def test_existing_step_primaries_untouched(built: str) -> None:
    """v0.11.1 每步一个主按钮的约定不能被新面板破坏。"""
    for bid in ("all", "lamp-batch", "btn-readout"):
        m = re.search(r'<button[^>]*id="%s"[^>]*>' % bid, built)
        assert m and "primary" in m.group(0), f"#{bid} 主按钮样式被动了"


# ────────────────────────────────────────────── JS：缓存与文案

def test_photo_viz_cache_and_legend(js: str) -> None:
    for key in ("overlaySvg", "isoluxBeforeSvg", "isoluxDimmedSvg", "c0Svg",
                "isoluxMode", "dimming", "eval"):
        assert key in js, f"PHOTO_VIZ 缺字段 {key}"
    assert "颜色越暖照度越高" in js, "等照度视图图例文案缺失"
    assert "箭头表示灯具 C0 朝向与安装位置" in js, "C0 视图图例文案缺失"
    # overlay 视图注入 SVG 时缓存并切回 overlay（#all 与 #overlay 两条路径都要有）
    assert js.count("PHOTO_VIZ.overlaySvg =") >= 2
    assert js.count("setPlanView('overlay')") >= 2


# ────────────────────────────────────────────── JS：setPlanView 行为

def _slice(js: str, start_marker: str, end_marker: str) -> str:
    start = js.index(start_marker)
    end = js.index(end_marker, start)
    return js[start:end]


def test_set_plan_view_empty_guard_and_no_recursion(js: str) -> None:
    body = _slice(js, "function setPlanView(", "function _weightRows(")
    # 无 SVG 且未解析：提示并保持当前视图（不空切）
    assert "!LAST_RUN && !LAST_IR" in body
    assert "runPhotometryEval(mode)" in body
    assert "return;" in body
    # 切视图后同步 banner 与缩放工具
    assert ("photo-banner" in body or "renderPhotoBanner(" in body) and "ovSync()" in body


def test_plan_view_only_overlay_shows_tools(js: str) -> None:
    body = _slice(js, "function ovSync()", "new MutationObserver(")
    assert "planView === 'overlay'" in body, "图层胶囊只在核对图视图显示"


# ────────────────────────────────────────────── JS：两个接口接线

def test_run_photometry_eval_contract(js: str) -> None:
    body = _slice(js, "async function runPhotometryEval(", "async function runDimming(")
    assert "post('/photometry/evaluate'" in body
    assert "isolux_predicted_svg" in body and "c0_orientation_svg" in body
    # SVG 没拉到就不硬切，避免递归空转
    assert "if (svgForView(targetMode)) setPlanView(targetMode)" in body


def test_run_dimming_contract(js: str) -> None:
    body = _slice(js, "async function runDimming(", "document.querySelectorAll('.view-tab')")
    assert "post('/photometry/dimming'" in body
    for key in ("target_lx", "target_u0", "group_by_model"):
        assert key in body, f"调光请求体缺 {key}"
    assert "isolux_dimmed_svg" in body
    # 调光完成后热力图默认切到 after
    assert "isoluxMode = 'after'" in body


def test_group_weights_handles_dict_and_array(js: str) -> None:
    body = _slice(js, "function _weightRows(", "function renderWeights(")
    assert "Array.isArray(gw)" in body, "group_weights 需兼容数组"
    assert "typeof gw === 'object'" in body, "group_weights 需兼容字典"


def test_photo_open_only_switches_step(js: str) -> None:
    start = js.index("$('btn-photo-open').onclick")
    end = js.index("};", start)
    handler = js[start:end]
    assert "setActiveStep(3)" in handler, "应切到第 3 步"
    assert "runPhotometryEval" not in handler, "#btn-photo-open 不应自动估算"
    assert "runDimming" not in handler, "#btn-photo-open 不应自动调光"
    assert "post(" not in handler, "#btn-photo-open 不应直接发请求"
