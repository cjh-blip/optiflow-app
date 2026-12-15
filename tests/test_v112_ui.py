# -*- coding: utf-8 -*-
"""v1.12.0 UI 门禁：JS 模块拆分、左栏 4 页布局、双主题 >= 4.5:1 对比度、家具三级徽章与日志折叠。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "standalone"
UI_SRC = STANDALONE / "ui_src"
UI_HTML = STANDALONE / "ui.html"
BUILD_SCRIPT = STANDALONE / "tools" / "build_ui.py"
BASELINE_IDS = ROOT / "tests" / "fixtures" / "ui_baseline_ids.json"

sys.path.insert(0, str(STANDALONE / "tools"))
from build_ui import build_ui  # noqa: E402

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def _find_edge() -> Path | None:
    for p in EDGE_CANDIDATES:
        if p.exists():
            return p
    return None


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    h = hx.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _css_rgb_to_tuple(val: str) -> tuple[int, int, int]:
    m = re.search(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", val)
    assert m, f"cannot parse rgb color: {val!r}"
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def _rel_lum(rgb: tuple[int, int, int]) -> float:
    def _c(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _c(r) + 0.7152 * _c(g) + 0.0722 * _c(b)


def _contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    l1, l2 = _rel_lum(fg), _rel_lum(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _extract_tokens(css: str, selector_prefix: str) -> dict[str, str]:
    idx = css.index(selector_prefix)
    open_b = css.index("{", idx)
    close_b = css.index("}", open_b)
    block = css[open_b + 1 : close_b]
    return {k.strip(): v.strip() for k, v in re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", block)}


def test_js_modular_split_and_deterministic_rebuild(tmp_path: Path) -> None:
    js_dir = UI_SRC / "js"
    assert js_dir.is_dir(), "缺少 standalone/ui_src/js/ 模块目录"
    modules = sorted(p.name for p in js_dir.glob("*.js"))
    assert len(modules) >= 6, f"JS 模块拆分数量不足: {modules}"
    for expected in (
        "01_run_panel.js",
        "02_criteria_io.js",
        "03_lamps.js",
        "04_compare_handoff.js",
        "05_workspace_ai_meta.js",
        "06_iso3d.js",
        "07_sidebar_shell.js",
    ):
        assert expected in modules, f"缺少模块 {expected}"

    app_js_lines = len((UI_SRC / "app.js").read_text("utf-8").splitlines())
    assert app_js_lines < 2000, f"app.js 未充分拆分（当前 {app_js_lines} 行）"

    out1 = tmp_path / "ui_1.html"
    out2 = tmp_path / "ui_2.html"
    build_ui(UI_SRC, out1)
    build_ui(UI_SRC, out2)
    assert out1.read_bytes() == out2.read_bytes(), "build_ui 两次构建字节不一致"
    assert out1.read_bytes() == UI_HTML.read_bytes(), "已提交 ui.html 与 ui_src 漂移"

    # 红 -> 绿反向验证（隔离临时副本，不污染仓库）
    src_copy = tmp_path / "ui_src_copy"
    shutil.copytree(UI_SRC, src_copy)
    built_copy = tmp_path / "ui_copy.html"
    build_ui(src_copy, built_copy)

    ok_run = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--check", "--src", str(src_copy), "--out", str(built_copy)],
        capture_output=True,
        text=True,
    )
    assert ok_run.returncode == 0, ok_run.stderr

    mod = src_copy / "js" / "07_sidebar_shell.js"
    orig = mod.read_bytes()
    mod.write_bytes(orig + b" ")
    red_run = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--check", "--src", str(src_copy), "--out", str(built_copy)],
        capture_output=True,
        text=True,
    )
    assert red_run.returncode != 0, "修改 js/*.js 1 字符后 --check 必须报漂移"

    mod.write_bytes(orig)
    green_run = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--check", "--src", str(src_copy), "--out", str(built_copy)],
        capture_output=True,
        text=True,
    )
    assert green_run.returncode == 0, green_run.stderr


def test_sidebar_four_pages_samples_and_baseline_ids() -> None:
    html = UI_HTML.read_text("utf-8-sig")

    # 82 基线 ID 完整且全局唯一
    found = re.findall(r'\bid="([^"]+)"', html)
    baseline = set(json.loads(BASELINE_IDS.read_text("utf-8")))
    assert not (baseline - set(found))
    dupes = sorted({i for i in found if found.count(i) > 1})
    assert not dupes, f"存在重复 ID: {dupes}"

    # 默认即开箱进入左栏 4 页布局
    assert 'data-layout="sidebar"' in html, "默认 HTML 应启用 data-layout=sidebar"
    assert 'data-page="start"' in html, "默认 HTML 应停在 start 页"

    # 左栏 4 主页 + 底部 DIALux 状态 + 设置
    for marker in (
        'id="gs-sidebar"',
        'id="nav-start"',
        'id="nav-drawing"',
        'id="nav-lighting"',
        'id="nav-delivery"',
        'id="nav-dialux-status"',
        'id="nav-settings"',
        ">开始<",
        ">图纸与家具<",
        ">选灯与预估<",
        ">真机执行与交付<",
        ">设置<",
    ):
        assert marker in html, f"左栏结构缺少 {marker}"

    # Start 页双路径 + 自动启动开关 + 含家具示例
    for marker in (
        'id="gs-start-page"',
        'id="start-go-evo"',
        'id="start-go-cad"',
        'id="chk-auto-launch"',
        'id="start-demo-case-c"',
        'id="start-demo-208"',
        "用例C_圆形含家具.dxf",
        "208_真实工程回归",
        "图纸检查",
        'id="furn-tier-card"',
        "B 内置库",
        "A .3ds 导入",
        "Cuboid 兜底",
        'id="run-tech-details"',
    ):
        assert marker in html, f"v1.12 UI 缺少 {marker}"


def test_dual_theme_contrast_tokens_wcag_aa() -> None:
    css = (UI_SRC / "app.css").read_text("utf-8")
    light = _extract_tokens(css, ":root")
    dark = {**light, **_extract_tokens(css, 'html[data-theme="dark"]')}

    pairs = (
        ("--on-accent", "--accent"),
        ("--ink", "--accent"),
        ("--nav-active-fg", "--nav-active-bg"),
        ("--badge-b-fg", "--badge-b-bg"),
        ("--badge-a-fg", "--badge-a-bg"),
        ("--badge-cuboid-fg", "--badge-cuboid-bg"),
        ("--sidebar-fg", "--sidebar-bg"),
        ("--sidebar-muted", "--sidebar-bg"),
        ("--fg", "--surface"),
        ("--fg", "--bg"),
    )
    for theme_name, tok in (("light", light), ("dark", dark)):
        for fg_k, bg_k in pairs:
            assert fg_k in tok and bg_k in tok, f"{theme_name} 缺少 token {fg_k}/{bg_k}"
            ratio = _contrast_ratio(_hex_to_rgb(tok[fg_k]), _hex_to_rgb(tok[bg_k]))
            assert ratio >= 4.5, (
                f"{theme_name} 主题 {fg_k}({tok[fg_k]}) on {bg_k}({tok[bg_k]}) "
                f"对比度 {ratio:.2f}:1 < 4.5:1"
            )


def test_sidebar_three_viewports_dual_themes_headless() -> None:
    edge = _find_edge()
    if edge is None:
        pytest.skip("Edge unavailable")

    ui_src = UI_HTML.read_text("utf-8-sig")
    probe_js = """
<script>
window.__gsErrors = [];
window.addEventListener('error', (e) => window.__gsErrors.push(String(e.message || e)));
window.addEventListener('DOMContentLoaded', () => {
  setTimeout(() => {
    const pages = {};
    const checkOverflow = () => ({
      vw: document.documentElement.clientWidth,
      docSW: document.documentElement.scrollWidth,
    });

    // 0. 验证默认开箱即进入 sidebar 模式，且 #layout-toggle 可切换 classic <-> sidebar
    const defaultLayout = document.documentElement.dataset.layout || '';
    const defaultPage = document.documentElement.dataset.page || '';
    const toggleBtn = document.getElementById('layout-toggle');
    let toggledClassic = false;
    let toggledBackSidebar = false;
    if (toggleBtn) {
      toggleBtn.click();
      toggledClassic = !document.documentElement.dataset.layout;
      toggleBtn.click();
      toggledBackSidebar = document.documentElement.dataset.layout === 'sidebar';
    }

    // 1. Start 页测量
    window.__gsSetPage('start');
    const sb = document.getElementById('gs-sidebar');
    const sbRect = sb.getBoundingClientRect();
    const sbStyle = getComputedStyle(sb);
    const railRect = document.getElementById('rail').getBoundingClientRect();
    const navStart = document.getElementById('nav-start');
    const startBtn = document.getElementById('start-go-evo');
    const _ns = getComputedStyle(navStart);
    const _sb = getComputedStyle(startBtn);
    const navActiveColors = { fg: _ns.color, bg: _ns.backgroundColor };
    const primaryBtnColors = { fg: _sb.color, bg: _sb.backgroundColor };
    pages.start = {
      ...checkOverflow(),
      startVisible: document.getElementById('gs-start-page').getBoundingClientRect().height > 100,
    };

    // 2. 图纸与家具页：注入 B/A/Cuboid 三级命中结果并验徽章与对比度
    window.__gsSetPage('drawing');
    window.__gsRenderFurnitureTiers({
      by_tier: { B: 2, A: 1, Cuboid: 1 },
      items: [
        { id: 'f1', category: 'table', tier: 'B', catalog_entry: { ui_name: '140x80 标准桌' }, tier_reason: '匹配内置库' },
        { id: 'f2', category: 'chair', tier: 'B', catalog_entry: { ui_name: '办公椅' }, tier_reason: '匹配内置库' },
        { id: 'f3', category: 'sofa', tier: 'A', model_3ds_path: 'D:\\\\models\\\\sofa.3ds', tier_reason: '.3ds 导入' },
        { id: 'f4', category: 'cabinet', tier: 'Cuboid', height_m: 1.8, tier_reason: 'Cuboid 兜底' },
      ],
    });
    const _bs = getComputedStyle(document.getElementById('tier-count-b'));
    const _as = getComputedStyle(document.getElementById('tier-count-a'));
    const _cs = getComputedStyle(document.getElementById('tier-count-cuboid'));
    pages.drawing = {
      ...checkOverflow(),
      tierBText: document.getElementById('tier-count-b').textContent,
      tierAText: document.getElementById('tier-count-a').textContent,
      tierCText: document.getElementById('tier-count-cuboid').textContent,
      tierRows: document.querySelectorAll('#furn-tier-list .furn-tier-row').length,
      badges: {
        b: { fg: _bs.color, bg: _bs.backgroundColor },
        a: { fg: _as.color, bg: _as.backgroundColor },
        c: { fg: _cs.color, bg: _cs.backgroundColor },
      },
    };

    // 3. 选灯与预估页：验证热力图/2.5D/对比面板聚合
    window.__gsSetPage('lighting');
    pages.lighting = {
      ...checkOverflow(),
      photoVisible: document.getElementById('panel-photo').getBoundingClientRect().height > 20,
      compareVisible: document.getElementById('panel-compare').getBoundingClientRect().height > 10,
      planVisible: document.querySelector('.plan').getBoundingClientRect().height > 150,
    };

    // 4. 真机执行与交付页：验证通俗中文状态 + 路径/FRAME 折叠
    window.__gsSetPage('delivery');
    window.__gsRunMsg('换型进度 FRAME=42 D:\\\\work\\\\runs\\\\r1\\\\room.evo 正在替换');
    const techDet = document.getElementById('run-tech-details');
    pages.delivery = {
      ...checkOverflow(),
      runMsgText: document.getElementById('run-msg').textContent,
      techHidden: techDet.hidden,
      techOpen: techDet.open,
      techLogText: document.getElementById('run-tech-log').textContent,
    };

    const out = {
      errors: window.__gsErrors,
      defaultLayout,
      defaultPage,
      toggledClassic,
      toggledBackSidebar,
      sidebar: {
        position: sbStyle.position,
        x: Math.round(sbRect.x),
        w: Math.round(sbRect.width),
        h: Math.round(sbRect.height),
      },
      railHidden: Math.round(railRect.width) === 0 && Math.round(railRect.height) === 0,
      colors: {
        navActive: navActiveColors,
        primaryBtn: primaryBtnColors,
      },
      pages,
    };
    const pre = document.createElement('pre');
    pre.id = '__gs_v112_probe';
    pre.textContent = 'GSV112' + JSON.stringify(out) + 'ENDGSV112';
    document.body.appendChild(pre);
  }, 150);
});
</script></body>
"""

    with tempfile.TemporaryDirectory() as d:
        probed = Path(d) / "ui_v112_probe.html"
        probed.write_text(ui_src.replace("</body>", probe_js), encoding="utf-8")
        for w, h in ((1280, 800), (1440, 900), (1024, 700)):
            for theme in ("light", "dark"):
                url = f"{probed.as_uri()}?theme={theme}"
                r = subprocess.run(
                    [
                        str(edge),
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        f"--window-size={w},{h}",
                        "--virtual-time-budget=2500",
                        "--dump-dom",
                        url,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                assert r.returncode == 0, r.stderr
                m = re.search(r"GSV112(\{.*?\})ENDGSV112", r.stdout)
                assert m, f"missing GSV112 probe for {w}x{h} {theme}"
                data = json.loads(m.group(1))
                assert data["errors"] == [], f"JS 运行报错 {w}x{h} {theme}: {data['errors']}"
                assert data["defaultLayout"] == "sidebar", f"默认应为 sidebar 布局: {data}"
                assert data["defaultPage"] == "start", f"默认应为 start 页: {data}"
                assert data["toggledClassic"] is True and data["toggledBackSidebar"] is True, f"布局切换失败: {data}"
                assert data["sidebar"]["position"] == "fixed"
                assert data["sidebar"]["x"] == 0 and data["sidebar"]["w"] >= 190
                assert data["railHidden"] is True, "左栏模式下顶部 5 步条应隐藏"

                for pname in ("start", "drawing", "lighting", "delivery"):
                    p = data["pages"][pname]
                    assert p["docSW"] <= p["vw"], f"{w}x{h} {theme} {pname} 横向溢出: {p}"

                assert data["pages"]["start"]["startVisible"] is True
                assert data["pages"]["drawing"]["tierBText"] == "B 内置库 2"
                assert data["pages"]["drawing"]["tierAText"] == "A .3ds 导入 1"
                assert data["pages"]["drawing"]["tierCText"] == "Cuboid 兜底 1"
                assert data["pages"]["drawing"]["tierRows"] == 4
                assert data["pages"]["lighting"]["photoVisible"] is True
                assert data["pages"]["lighting"]["compareVisible"] is True
                assert data["pages"]["lighting"]["planVisible"] is True

                deliv = data["pages"]["delivery"]
                assert "FRAME=" not in deliv["runMsgText"]
                assert "D:\\work" not in deliv["runMsgText"]
                assert deliv["techHidden"] is False and deliv["techOpen"] is False
                assert "FRAME=42" in deliv["techLogText"]

                # 实测计算样式对比度 >= 4.5:1
                for label, pair in (
                    ("navActive", data["colors"]["navActive"]),
                    ("primaryBtn", data["colors"]["primaryBtn"]),
                    ("tierB", data["pages"]["drawing"]["badges"]["b"]),
                    ("tierA", data["pages"]["drawing"]["badges"]["a"]),
                    ("tierC", data["pages"]["drawing"]["badges"]["c"]),
                ):
                    ratio = _contrast_ratio(_css_rgb_to_tuple(pair["fg"]), _css_rgb_to_tuple(pair["bg"]))
                    assert ratio >= 4.5, f"{w}x{h} {theme} {label} 实测对比度 {ratio:.2f}:1 < 4.5:1 ({pair})"


def test_v1122_furniture_trigger_and_append_button() -> None:
    """v1.12.2 回归：SUM.furniture.count 落位、#btn-evo-append-furn 可见、#lamp-batch 遵循开关、#btn-furn-tier-place 存在。"""
    html = UI_HTML.read_text("utf-8-sig")
    app_js = (UI_SRC / "app.js").read_text("utf-8")
    sidebar_js = (UI_SRC / "js" / "07_sidebar_shell.js").read_text("utf-8")

    # 1. 静态契约：#btn-furn-tier-place 存在且接 runSetupScene，3-tier 文案与联动齐备
    assert 'id="btn-furn-tier-place"' in html
    assert "装填 3D 家具到 DIALux" in html
    assert "$('btn-furn-tier-place').onclick = () => runSetupScene()" in sidebar_js
    assert "furniture: { count: furnCount" in app_js
    assert "LAST_FURN_COUNT" in app_js
    assert "3D 家具（内置库优先）" in app_js
    assert "内置库 B 优先 / .3ds 兜底 / Cuboid 保底" in app_js

    # 2. Edge 无头实测：SUM.furniture.count -> #btn-evo-append-furn 可见 -> #lamp-batch 遵循 #chk-start-furn
    edge = _find_edge()
    if edge is None:
        pytest.skip("Edge unavailable")

    probe_js = """
<script>
window.__gsV1122Errors = [];
window.addEventListener('error', (e) => window.__gsV1122Errors.push(String(e.message || e)));
window.addEventListener('DOMContentLoaded', () => {
  setTimeout(async () => {
    const captured = [];
    const origFetch = window.fetch.bind(window);
    window.fetch = async (u, o) => {
      const url = String(u || '');
      if (url.includes('/api/evo/inspect')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            space_count: 1,
            luminaire_count: 12,
            furniture_count: 0,
            has_furniture: false,
            prototypes: [{ id: 1, display_name: 'LED 面板灯', element_count: 12, source_key: 'LED' }],
            scene_routing: { has_room: true, skip_furniture: false },
          }),
        };
      }
      if (url.includes('/api/lamps')) {
        return { ok: true, status: 200, json: async () => ({ ok: true, items: [] }) };
      }
      if (url.includes('/api/real/replace_from_plan')) {
        captured.push(JSON.parse((o && o.body) || '{}'));
        return { ok: true, status: 200, json: async () => ({ ok: false, error: 'dry_probe_stop' }) };
      }
      return origFetch(u, o);
    };

    // (a) renderSummary 写入 SUM.furniture.count 与 LAST_FURN_COUNT
    window.__gsSetPage('drawing');
    window.__gsRenderSummary({
      ok: true,
      room: { points: 4, area_m2: 48.0, bbox_m: [8.0, 6.0], ceiling_h_m: 3.0 },
      luminaires: { total: 12, linear: 0, point: 12 },
      furniture: { count: 25, adopted: 23, excluded: 2 },
      checks: [{ name: '轮廓闭合', pass: true, detail: 'ok' }],
    });
    const furnState = window.__gsGetFurnState();

    // (b) 切到 lighting 页：模拟已有 0 家具 .evo + 有效 run，验 #btn-evo-append-furn 可见
    window.__gsSetPage('lighting');
    document.getElementById('evo').value = 'D:\\\\work\\\\room.evo';
    // 通过 renderEvoProbe / probeEvoScene 触发原地换型 + 仅补摆家具
    if (typeof LAST_RUN !== 'undefined') LAST_RUN = 'run-v1122-test';
    await window.__gsProbeEvoScene();
    const appendBtn = document.getElementById('btn-evo-append-furn');
    const appendVisible = Boolean(appendBtn && appendBtn.getBoundingClientRect().width > 0);

    // (c) 清空 .evo -> 验 #chk-include-furniture 出现且与 #chk-start-furn 双向联动
    document.getElementById('evo').value = '';
    const startChk = document.getElementById('chk-start-furn');
    startChk.checked = true;
    await window.__gsProbeEvoScene();
    const incChk = document.getElementById('chk-include-furniture');
    const incChkRendered = Boolean(incChk);
    const incChkCheckedInit = Boolean(incChk && incChk.checked);
    const incLabelText = incChk ? incChk.parentElement.textContent : '';

    // 取消勾选 #chk-include-furniture -> 同步回 #chk-start-furn
    if (incChk) {
      incChk.checked = false;
      incChk.dispatchEvent(new Event('change'));
    }
    const startSyncedFalse = startChk.checked === false;

    // 恢复 #chk-start-furn = true 并点 #lamp-batch -> payload.include_furniture 必须为 true
    startChk.checked = true;
    startChk.dispatchEvent(new Event('change'));
    document.getElementById('lamp-batch').click();
    setTimeout(() => {
      document.getElementById('confirm-yes').click();
      setTimeout(() => {
        const placeBtn = document.getElementById('btn-furn-tier-place');
        window.__gsSetPage('drawing');
        const placeBtnVisible = Boolean(placeBtn && placeBtn.getBoundingClientRect().width > 0);
        const out = {
          errors: window.__gsV1122Errors,
          sumFurnCount: furnState.sum && furnState.sum.furniture && furnState.sum.furniture.count,
          sumFurnStr: furnState.sum && furnState.sum.furn,
          lastFurnCount: furnState.lastFurnCount,
          appendVisible,
          incChkRendered,
          incChkCheckedInit,
          incLabelText,
          startSyncedFalse,
          batchPayloads: captured,
          placeBtnVisible,
        };
        const pre = document.createElement('pre');
        pre.id = '__gs_v1122_probe';
        pre.textContent = 'GSV1122' + JSON.stringify(out) + 'ENDGSV1122';
        document.body.appendChild(pre);
      }, 100);
    }, 80);
  }, 150);
});
</script></body>
"""

    with tempfile.TemporaryDirectory() as d:
        probed = Path(d) / "ui_v1122_probe.html"
        probed.write_text(html.replace("</body>", probe_js), encoding="utf-8")
        r = subprocess.run(
            [
                str(edge),
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--window-size=1280,800",
                "--virtual-time-budget=3000",
                "--dump-dom",
                probed.as_uri(),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert r.returncode == 0, r.stderr
        m = re.search(r"GSV1122(\{.*?\})ENDGSV1122", r.stdout)
        assert m, "missing GSV1122 probe output"
        data = json.loads(m.group(1))
        assert data["errors"] == [], f"JS 报错: {data['errors']}"
        assert data["sumFurnCount"] == 25 and data["sumFurnStr"] == "23/25"
        assert data["lastFurnCount"] == 25
        assert data["appendVisible"] is True, "#btn-evo-append-furn 在 0 家具 .evo 时应可见"
        assert data["incChkRendered"] is True and data["incChkCheckedInit"] is True
        assert "3D 家具（内置库优先）" in data["incLabelText"]
        assert data["startSyncedFalse"] is True, "#chk-include-furniture 变更应同步回 #chk-start-furn"
        assert len(data["batchPayloads"]) == 1 and data["batchPayloads"][0].get("include_furniture") is True
        assert data["placeBtnVisible"] is True, "#btn-furn-tier-place 在图纸与家具页应可见"

