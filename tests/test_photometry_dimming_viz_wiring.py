# -*- coding: utf-8 -*-
"""Task 6.1 / 6.1B / 6.3 / 2.3 离线后端、HTTP 路由、SVGs 与独立 HTML 交付回归测试。"""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
TOOLS = STANDALONE / "tools"
for p in (STANDALONE, TOOLS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import app  # noqa: E402
import report as report_tool  # noqa: E402

_REAL_208_IR = STANDALONE / "work" / "ir_cache" / "ir_e431de86eb08.json"
_REAL_208_LP = STANDALONE / "runs" / "run-975454f244" / "artifacts" / "lamp_plan.json"
_SAMPLE_PDF = HERE / "tests" / "fixtures" / "sample_report.pdf"


def _http_post_json(url: str, payload: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _http_get_bytes(url: str) -> tuple[int, bytes]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_report_task23_taxonomy_fields() -> None:
    sample_text = (
        "办公室 208\n"
        "高度工作面: 0.75 m\n"
        "平均照度 612 lx\n"
        "均匀度 U0 0.74\n"
        "9.15 W/m²\n"
        "1.49 W/m²/100 lx\n"
        "Φ总数 94800 lm  P总数 956 W\n"
    )
    parsed = report_tool.parse_numbers(sample_text)
    assert parsed["lpd_w_m2"] == 9.15
    assert parsed["illuminance_layers"]["room_grid"] is None
    assert "三层照度口径分轨" in parsed["illuminance_layers"]["note"]
    assert parsed["vertical_illuminance"] == {"status": "未布测", "surfaces": []}
    assert parsed["lpd_summary"] == {"installed_w_m2": 9.15, "dimmed_w_m2": None}

    if _SAMPLE_PDF.is_file():
        res = report_tool.parse_numbers(report_tool.extract_text(_SAMPLE_PDF))
        assert isinstance(res.get("illuminance_layers"), dict)
        assert res.get("vertical_illuminance", {}).get("status") == "未布测"
        assert res.get("lpd_summary", {}).get("installed_w_m2") == res.get("lpd_w_m2")


def test_http_photometry_dimming_compare_and_delivery_html(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "TOKEN", "")

    if _REAL_208_IR.is_file() and _REAL_208_LP.is_file():
        ir_path = _REAL_208_IR
        lp_path: Path | None = _REAL_208_LP
        expect_208 = True
    else:
        ir_path = Path(r"D:\dev\OptiFlow\tests\fixtures\mvp3_ir.json")
        lp_path = None
        expect_208 = False

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        # 1) POST /api/photometry/evaluate
        req_eval: dict = {"ir": str(ir_path)}
        if lp_path is not None:
            req_eval["lamp_plan"] = str(lp_path)
        st_ev, b_ev = _http_post_json(f"http://127.0.0.1:{port}/api/photometry/evaluate", req_eval)
        assert st_ev == 200 and b_ev["ok"] is True
        run_id = b_ev["run_id"]
        assert b_ev["predicted_avg_lx"] > 0.0
        assert b_ev["calibration_status"] == "uncalibrated_relative_ranking_only"
        assert "预估" in b_ev["disclaimer"]
        if expect_208:
            assert b_ev["luminaire_count"] == 28
            assert b_ev["used_fallback_lambertian"] is False

        iso_p = Path(b_ev["files"]["isolux_predicted_svg"])
        c0_p = Path(b_ev["files"]["c0_orientation_svg"])
        assert iso_p.is_file() and iso_p.stat().st_size < 150 * 1024
        assert c0_p.is_file() and c0_p.stat().st_size < 150 * 1024
        assert "<svg" in iso_p.read_text(encoding="utf-8")

        st_get, raw_svg = _http_get_bytes(f"http://127.0.0.1:{port}{b_ev['urls']['isolux_predicted_svg']}")
        assert st_get == 200 and b"<svg" in raw_svg

        # 1b) 无 lamp_plan 时走 Lambertian(flux=...) 兜底路径（覆盖陌生路径场景）
        st_fb_ev, b_fb_ev = _http_post_json(
            f"http://127.0.0.1:{port}/api/photometry/evaluate",
            {"ir": str(ir_path)},
        )
        assert st_fb_ev == 200 and b_fb_ev["ok"] is True
        assert b_fb_ev["used_fallback_lambertian"] is True
        assert b_fb_ev["predicted_avg_lx"] > 0.0
        st_fb_dm, b_fb_dm = _http_post_json(
            f"http://127.0.0.1:{port}/api/photometry/dimming",
            {"run_id": b_fb_ev["run_id"], "ir": str(ir_path), "target_lx": 300.0},
        )
        assert st_fb_dm == 200 and b_fb_dm["ok"] is True
        assert b_fb_dm["used_fallback_lambertian"] is True

        # 2) POST /api/photometry/dimming
        req_dim: dict = {"run_id": run_id, "ir": str(ir_path), "target_lx": 500.0, "target_u0": 0.50}
        if lp_path is not None:
            req_dim["lamp_plan"] = str(lp_path)
        st_dm, b_dm = _http_post_json(f"http://127.0.0.1:{port}/api/photometry/dimming", req_dim)
        assert st_dm == 200 and b_dm["ok"] is True
        assert b_dm["run_id"] == run_id
        assert b_dm["solve_ms"] < 500.0
        assert b_dm["calibration_status"] == "uncalibrated_relative_ranking_only"
        if expect_208:
            assert b_dm["delta"]["power_saving_pct"] >= 10.0
        dim_json = Path(b_dm["files"]["dimming_plan_json"])
        dim_iso = Path(b_dm["files"]["isolux_dimmed_svg"])
        assert dim_json.is_file()
        assert dim_iso.is_file() and dim_iso.stat().st_size < 150 * 1024

        # 校验 manifest artifacts 全部使用合法枚举 "estimated"
        manifest = app._workflow().status(run_id)
        est_keys = {a["key"] for a in manifest["artifacts"] if a.get("source") == "estimated"}
        assert {"photometry_preview", "isolux_predicted_svg", "dimming_plan", "isolux_dimmed_svg"} <= est_keys

        # 3) POST /api/compare（跨轨警告 + run_ids 模式 + 不足两项报错）
        st_bad, b_bad = _http_post_json(f"http://127.0.0.1:{port}/api/compare", {"variants": [{"label": "A"}]})
        assert st_bad == 400 and b_bad["code"] == "need_two_variants"

        st_cmp, b_cmp = _http_post_json(
            f"http://127.0.0.1:{port}/api/compare",
            {
                "run_id": run_id,
                "variants": [
                    {
                        "label": "预估-调光",
                        "source_track": "predicted",
                        "avg_lx": b_dm["after"]["predicted_avg_lx"],
                        "u0": b_dm["after"]["predicted_u0"],
                        "dimmed_lpd_w_m2": b_dm["after"]["dimmed_lpd_w_m2"],
                        "dimmed_power_w": b_dm["after"]["dimmed_power_w"],
                    },
                    {
                        "label": "DIALux实测",
                        "source_track": "measured",
                        "avg_lx": 780.0,
                        "u0": 0.72,
                        "ugr_max": 18.1,
                        "installed_lpd_w_m2": 9.15,
                        "installed_power_w": 956.0,
                    },
                ],
            },
        )
        assert st_cmp == 200 and b_cmp["ok"] is True
        assert b_cmp["cross_track"] is True
        assert b_cmp["warning"] and "跨轨对比" in b_cmp["warning"]
        assert "实测轨" in b_cmp["html"] and "预估轨" in b_cmp["html"]

        # 准备第二个实测 run，测试 run_ids 自动提取
        rid2 = app._ensure_run({}, kind="compare_measured")
        art2 = app._run_artifact_dir(rid2)
        (art2 / "report.json").write_text(
            json.dumps({"avg_lx": 790.0, "u0": 0.74, "lpd_w_m2": 9.15, "power_total_w": 956.0}),
            encoding="utf-8",
        )
        st_ids, b_ids = _http_post_json(
            f"http://127.0.0.1:{port}/api/compare",
            {"run_ids": [run_id, rid2]},
        )
        assert st_ids == 200 and b_ids["cross_track"] is True
        assert len(b_ids["variants"]) == 2
    finally:
        srv.shutdown()
        srv.server_close()

    # 4) 交付 HTML 内嵌 SVG + DALI 调光对比表，离线零外链无脚本且 < 512 KB
    d_out = app._build_delivery(run_id, "", "", "离线等照度与 DALI 调光回归")
    assert d_out["ok"] is True
    html_p = Path(d_out["standalone_report_html"])
    assert html_p.is_file() and html_p.stat().st_size < 512 * 1024
    html_text = html_p.read_text(encoding="utf-8")
    assert "<script" not in html_text.lower()
    html_no_xmlns = html_text.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in html_no_xmlns and "https://" not in html_no_xmlns
    assert "预估工作面等照度分布" in html_text
    assert "DALI 调光" in html_text
    assert "W/m²" in html_text
