# -*- coding: utf-8 -*-
"""v1.13.0 门禁：应用统一更名为「光枢」与中英双语（zh-CN / en）实时切换回归。"""
from __future__ import annotations

import html
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI_HTML = ROOT / "standalone" / "ui.html"
SHELL_RS = ROOT / "shell" / "src" / "main.rs"
BUILD_EXE = ROOT / "build_exe.ps1"
ACCEPT_PY = ROOT / "scripts" / "accept_packaged.py"
APP_PY = ROOT / "standalone" / "app.py"

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def _find_edge() -> Path | None:
    for p in EDGE_CANDIDATES:
        if p.exists():
            return p
    return None


def test_brand_renamed_to_guangshu() -> None:
    rs_text = SHELL_RS.read_text("utf-8")
    assert 'const TITLE: &str = "光枢";' in rs_text
    assert "<title>光枢</title>" in rs_text
    assert '<div class="name">光枢</div>' in rs_text
    assert len(rs_text.splitlines()) <= 800

    build_text = BUILD_EXE.read_text("utf-8-sig")
    assert re.search(r'\$SHOWN\s*=\s*"光枢"', build_text)

    accept_text = ACCEPT_PY.read_text("utf-8")
    assert 'dist / "光枢" / "backend"' in accept_text
    assert 'dist / "光枢图纸导入" / "backend"' in accept_text

    app_text = APP_PY.read_text("utf-8")
    assert "光枢已启动" in app_text
    assert len(app_text.splitlines()) <= 800

    ui_text = UI_HTML.read_text("utf-8")
    assert "<title>光枢</title>" in ui_text
    assert 'id="lang-toggle"' in ui_text
    assert 'id="settings-lang-btn"' in ui_text


def test_bilingual_switch_and_restore_headless(tmp_path: Path) -> None:
    edge = _find_edge()
    if edge is None:
        pytest.skip("Edge headless unavailable")

    probe_js = """
<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var r = {};
    try {
      r.initLang = document.documentElement.lang;
      r.initTitle = document.title;
      r.initBrand = (document.getElementById('brand-name') || {}).textContent;
      r.initNavStart = (document.getElementById('nav-start') || {}).innerText;
      r.initToggle = (document.getElementById('lang-toggle') || {}).textContent;

      document.getElementById('lang-toggle').click();
      r.enLang = document.documentElement.lang;
      r.enTitle = document.title;
      r.enBrand = (document.getElementById('brand-name') || {}).textContent;
      r.enNavStart = (document.getElementById('nav-start') || {}).innerText;
      r.enNavDrawing = (document.getElementById('nav-drawing') || {}).innerText;
      r.enNavLighting = (document.getElementById('nav-lighting') || {}).innerText;
      r.enNavDelivery = (document.getElementById('nav-delivery') || {}).innerText;
      r.enPlaceBtn = (document.getElementById('btn-furn-tier-place') || {}).textContent;
      r.enToggle = (document.getElementById('lang-toggle') || {}).textContent;
      r.enSettingsBtn = (document.getElementById('settings-lang-btn') || {}).textContent;
      r.overflowEn = document.documentElement.scrollWidth > window.innerWidth + 1;

      document.getElementById('lang-toggle').click();
      r.zhLang = document.documentElement.lang;
      r.zhTitle = document.title;
      r.zhBrand = (document.getElementById('brand-name') || {}).textContent;
      r.zhNavStart = (document.getElementById('nav-start') || {}).innerText;
      r.zhPlaceBtn = (document.getElementById('btn-furn-tier-place') || {}).textContent;
      r.zhToggle = (document.getElementById('lang-toggle') || {}).textContent;
      r.errs = window.__errs || [];
    } catch (e) {
      r.error = String(e && e.stack || e);
    }
    var pre = document.createElement('pre');
    pre.id = 'gs-i18n-probe';
    pre.textContent = 'GSI18N' + JSON.stringify(r) + 'ENDI18N';
    document.body.appendChild(pre);
  }, 600);
});
</script>
"""
    probed = tmp_path / "probed_i18n.html"
    probed.write_text(UI_HTML.read_text("utf-8").replace("</body>", probe_js + "</body>"), "utf-8")

    dump = subprocess.run(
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
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert dump.returncode == 0, dump.stderr
    m = re.search(r"GSI18N(\{.*?\})ENDI18N", dump.stdout)
    assert m, "missing GSI18N probe output"
    data = json.loads(html.unescape(m.group(1)))
    assert "error" not in data, data.get("error")
    assert data["errs"] == []

    assert data["initLang"] == "zh-CN"
    assert data["initTitle"] == "光枢"
    assert data["initBrand"] == "光枢"
    assert "开始" in data["initNavStart"]
    assert data["initToggle"] == "EN"

    assert data["enLang"] == "en"
    assert data["enTitle"] == "Guangshu"
    assert data["enBrand"] == "Guangshu"
    assert "Start" in data["enNavStart"]
    assert "Drawing & Furniture" in data["enNavDrawing"]
    assert "Lighting & Estimate" in data["enNavLighting"]
    assert "DIALux Run & Delivery" in data["enNavDelivery"]
    assert data["enPlaceBtn"] == "Place 3D Furniture in DIALux"
    assert data["enToggle"] == "中文"
    assert data["enSettingsBtn"] == "切换为中文"
    assert data["overflowEn"] is False

    assert data["zhLang"] == "zh-CN"
    assert data["zhTitle"] == "光枢"
    assert data["zhBrand"] == "光枢"
    assert "开始" in data["zhNavStart"]
    assert data["zhPlaceBtn"] == "装填 3D 家具到 DIALux"
    assert data["zhToggle"] == "EN"
