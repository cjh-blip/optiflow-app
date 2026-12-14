# -*- coding: utf-8 -*-
"""v1.9.0 验收测试：纯前端零依赖 2.5D/3D 空间轴测预览（无外部 CDN/重库、API 端到端、三档视口亮/暗双主题无遮挡无溢出）。"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "standalone"
UI_SRC = STANDALONE / "ui_src"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def _find_edge() -> Path | None:
    for p in EDGE_CANDIDATES:
        if p.exists():
            return p
    return None


@pytest.fixture()
def srv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    import app
    import core

    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(core, "BASE", tmp_path)
    monkeypatch.setattr(core, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    (tmp_path / "work").mkdir(parents=True, exist_ok=True)

    s = app.Srv(("127.0.0.1", 0), app.Handler)
    t = Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield s, tmp_path, app
    s.shutdown()
    s.server_close()


def _req(port: int, path: str) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    try:
        with opener.open(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_zero_external_library_and_cdn_static_guard() -> None:
    """静态断言：严禁引入 Three.js 等重型 3D 库或任何外部 CDN 资源。"""
    targets = [
        STANDALONE / "ui.html",
        UI_SRC / "index.html",
        UI_SRC / "app.css",
        UI_SRC / "app.js",
    ]
    forbidden = (
        "three.js",
        "three.min.js",
        "three.module",
        "babylon",
        "cesium",
        "echarts",
        "plotly",
        "unpkg.com",
        "jsdelivr",
        "cdnjs",
        "cdn.",
        '<script src="http',
        '<link rel="stylesheet" href="http',
    )
    for p in targets:
        low = p.read_text(encoding="utf-8-sig").lower()
        for pat in forbidden:
            assert pat not in low, f"{p.name} 禁止包含外部依赖或 CDN 标识: {pat}"


def test_meta_scene3d_endpoint_returns_full_spatial_payload(srv) -> None:
    s, _, app = srv
    port = s.server_address[1]
    rid = app._ensure_run({}, kind="v190_scene3d")
    art = app._run_artifact_dir(rid)

    (art / "ir.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "storeys": [
                    {
                        "level": 1,
                        "spaces": [
                            {
                                "id": "R-512",
                                "name": "512 会议室",
                                "ceil_h": 3.2,
                                "polygon": [[0.0, 0.0], [10.0, 0.0], [10.0, 6.0], [0.0, 6.0]],
                                "ceiling_zones": [
                                    {
                                        "id": "z-low",
                                        "name": "外圈吊顶",
                                        "height_m": 2.76,
                                        "polygon": [[0.5, 0.5], [9.5, 0.5], [9.5, 5.5], [0.5, 5.5]],
                                    }
                                ],
                                "openings": [
                                    {"name": "西窗1", "kind": "window", "center": [0.0, 3.0], "width_m": 2.2, "height_m": 1.5},
                                    {"name": "南门1", "kind": "door", "center": [8.5, 0.0], "width_m": 1.1, "height_m": 2.1},
                                ],
                                "furniture": [
                                    {"id": "table-1", "name": "会议桌", "bbox": [3.0, 2.0, 7.0, 4.0], "height_m": 0.75}
                                ],
                                "luminaires": [
                                    {"x": 2.5, "y": 3.0, "z": 3.2, "c0_deg": 0.0, "tilt_deg": 0.0, "role": "main", "flux": 3600.0},
                                    {"x": 7.5, "y": 3.0, "z": 3.2, "c0_deg": 180.0, "tilt_deg": 0.0, "role": "main", "flux": 3600.0},
                                    {"x": 5.0, "y": 0.8, "z": 2.76, "c0_deg": 270.0, "tilt_deg": 25.0, "role": "wall_wash", "flux": 2400.0},
                                ],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (art / "lamp_plan.json").write_text(
        json.dumps({"luminaire_overrides": {"2": {"tilt_deg": 25.0, "dimming": 0.8}}}),
        encoding="utf-8",
    )

    c, data = _req(port, f"/api/meta/scene3d?run_id={rid}")
    assert c == 200 and data["ok"] is True
    assert data["source_track"] == "predicted"
    assert data["ceiling_height_m"] == 3.2
    assert len(data["ceiling_zones"]) == 1
    assert len(data["openings"]) == 2
    assert len(data["furniture"]) == 1
    assert len(data["luminaires"]) == 3
    assert data["luminaires"][2]["tilt_deg"] == 25.0
    assert data["heatmap"] is not None
    assert data["heatmap"]["source_track"] == "predicted"
    assert len(data["heatmap"]["xs"]) > 2 and len(data["heatmap"]["ys"]) > 2


def test_iso3d_edge_headless_three_viewports_light_dark() -> None:
    edge = _find_edge()
    if edge is None:
        pytest.skip("Edge unavailable")

    ui_src = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    sample_scene = {
        "room_polygon": [[0.0, 0.0], [10.0, 0.0], [10.0, 6.0], [0.0, 6.0]],
        "ceiling_height_m": 3.2,
        "workplane_m": 0.75,
        "ceiling_zones": [
            {"id": "z1", "name": "内区挑高", "height_m": 2.76, "polygon": [[1.0, 1.0], [9.0, 1.0], [9.0, 5.0], [1.0, 5.0]]}
        ],
        "openings": [
            {"name": "西窗", "kind": "window", "center": [0.0, 3.0], "width_m": 2.0, "height_m": 1.4},
            {"name": "南门", "kind": "door", "center": [8.5, 0.0], "width_m": 1.0, "height_m": 2.1},
        ],
        "furniture": [
            {"id": "desk", "bbox": [3.0, 2.0, 7.0, 4.0], "height_m": 0.75}
        ],
        "luminaires": [
            {"x": 2.5, "y": 3.0, "z": 3.2, "c0_deg": 0.0, "tilt_deg": 0.0, "dimming": 0.85},
            {"x": 7.5, "y": 3.0, "z": 3.2, "c0_deg": 180.0, "tilt_deg": 15.0, "dimming": 0.90},
            {"x": 5.0, "y": 0.8, "z": 2.76, "c0_deg": 270.0, "tilt_deg": 25.0, "dimming": 1.0},
        ],
        "heatmap": {
            "xs": [1.0, 3.0, 5.0, 7.0, 9.0],
            "ys": [1.0, 3.0, 5.0],
            "values": [
                [240.0, 310.0, 360.0, 310.0, 240.0],
                [280.0, 380.0, 430.0, 380.0, 280.0],
                [240.0, 310.0, 360.0, 310.0, 240.0],
            ],
            "vmin": 240.0,
            "vmax": 430.0,
            "predicted_avg_lx": 325.3,
        },
    }

    probe_js = f"""
<script>
window.addEventListener('DOMContentLoaded', () => {{
  const params = new URLSearchParams(location.search);
  if (params.get('theme') === 'dark' && typeof applyTheme === 'function') applyTheme(true);
  const tab = document.getElementById('view-iso3d');
  if (tab) tab.click();
  setTimeout(() => {{
    if (typeof window.__gsRenderIso3d === 'function') {{
      window.__gsRenderIso3d({json.dumps(sample_scene)});
    }}
    setTimeout(() => {{
      const wrap = document.getElementById('iso3d-wrap');
      const canvas = document.getElementById('iso3d-canvas');
      const tools = document.getElementById('iso3d-tools');
      const sb = document.getElementById('statusbar');
      const plan = document.querySelector('.plan');
      const tabColor = tab ? getComputedStyle(tab).color : '';
      const initRect = {{
        vw: document.documentElement.clientWidth,
        docSW: document.documentElement.scrollWidth,
        wrapW: wrap ? Math.round(wrap.getBoundingClientRect().width) : 0,
        wrapH: wrap ? Math.round(wrap.getBoundingClientRect().height) : 0,
        canvasW: canvas ? canvas.width : 0,
        canvasH: canvas ? canvas.height : 0,
        toolsHidden: tools ? tools.hidden : true,
        stats: canvas?.dataset?.renderedStats ? JSON.parse(canvas.dataset.renderedStats) : null,
        tabColor,
      }};
      window.scrollTo(0, document.documentElement.scrollHeight);
      setTimeout(() => {{
        const sbR = sb ? sb.getBoundingClientRect() : null;
        const planR = plan ? plan.getBoundingClientRect() : null;
        const toolsR = tools ? tools.getBoundingClientRect() : null;
        const out = {{
          ...initRect,
          scrolledDocSW: document.documentElement.scrollWidth,
          planBottomScrolled: planR ? Math.round(planR.bottom) : null,
          sbTopScrolled: sbR ? Math.round(sbR.top) : null,
          toolsBottomScrolled: toolsR ? Math.round(toolsR.bottom) : null,
        }};
        const el = document.createElement('pre');
        el.id = '__gs_v190_probe';
        el.textContent = 'GSV190' + JSON.stringify(out) + 'ENDGSV190';
        document.body.appendChild(el);
      }}, 80);
    }}, 80);
  }}, 100);
}});
</script></body>
"""

    with tempfile.TemporaryDirectory() as d:
        probed = Path(d) / "ui_iso3d_probe.html"
        probed.write_text(ui_src.replace("</body>", probe_js), encoding="utf-8")
        for w, h in ((1280, 720), (1366, 768), (1280, 880)):
            for theme in ("light", "dark"):
                url = f"{probed.as_uri()}?theme={theme}"
                r = subprocess.run(
                    [
                        str(edge),
                        "--headless=new",
                        "--disable-gpu",
                        "--no-sandbox",
                        f"--window-size={w},{h}",
                        "--virtual-time-budget=3000",
                        "--dump-dom",
                        url,
                    ],
                    capture_output=True,
                    text=True,
                )
                assert r.returncode == 0, r.stderr
                m = re.search(r"GSV190(\{.*?\})ENDGSV190", r.stdout)
                assert m, f"missing probe output for {w}x{h} {theme}"
                data = json.loads(m.group(1))
                assert data["docSW"] <= data["vw"], f"初始横向溢出 {w}x{h} {theme}: {data}"
                assert data["scrolledDocSW"] <= data["vw"], f"滚动后横向溢出 {w}x{h} {theme}: {data}"
                assert data["wrapW"] >= 400 and data["wrapH"] >= 200, f"轴测容器尺寸异常 {w}x{h} {theme}: {data}"
                assert data["canvasW"] > 0 and data["canvasH"] > 0, f"Canvas 未绘制 {w}x{h} {theme}: {data}"
                assert data["toolsHidden"] is False
                assert data["planBottomScrolled"] <= data["sbTopScrolled"], f"底栏遮挡 {w}x{h} {theme}: {data}"
                assert data["toolsBottomScrolled"] <= data["sbTopScrolled"], f"工具条遮挡 {w}x{h} {theme}: {data}"
                st = data["stats"]
                assert st and st["walls"] == 4 and st["zones"] == 1 and st["openings"] == 2
                assert st["furniture"] == 1 and st["luminaires"] == 3 and st["cones"] == 3
                assert st["heatCells"] == 15 and st["theme"] == theme
                if theme == "dark":
                    assert data["tabColor"] == "rgb(45, 45, 45)", f"暗色激活 tab --ink 对比度漂移: {data}"
