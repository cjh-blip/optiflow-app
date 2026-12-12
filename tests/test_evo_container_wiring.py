# -*- coding: utf-8 -*-
"""Task 2.2：壳仓 .evo 容器快检接线、交付数量不一致告警与 /api/evo/inspect 测试。"""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402

_REAL_EVO = Path(r"D:\homework\optiflow-app\standalone\runs\run-cd64e714ee\artifacts\room.evo")


def _make_evo(path: Path, *, elem_count: int = 28) -> Path:
    lines = [
        "ISO-10303-21;",
        "HEADER;",
        "ENDSEC;",
        "DATA;",
        "#1 = LuminairePrototype (1, 'g1', (#2, #4), #99, #98);",
        "#2 = AdministrationDataPropertySet (1, 'a1', #1, #3);",
        "#3 = AdministrationData ('00-01', -1, .StandardFile., .RealProduct.);",
        "#4 = ProductDataPropertySet (1, 'p1', #1, #5);",
        "#5 = ProductData ('OPPLE', '', #6, $);",
        "#6 = LanguageDependentTextContainer (((0, ((.ArticleNo., '140043972'), (.ArticleName., 'LEDPanelRc'), (.FileName., 'opple%2Eies')))));",
    ]
    for i in range(1, elem_count + 1):
        lines.append(f"#{10 + i} = LuminaireElement ({i}, 'e-{i}', (0,0,0), #1, #2, #3);")
    lines.extend(["#200 = Space (1, '208', (#1));", "ENDSEC;", "END-ISO-10303-21;"])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Project/ProjectData/ProjectData.dat", "\n".join(lines).encode("utf-8"))
        zf.writestr("Project/STF/room.tmp", b"STF-DATA")
    return path


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_real_evo_inspect_fast() -> None:
    if not _REAL_EVO.is_file():
        pytest.skip("本机缺少真实 run-cd64e714ee/artifacts/room.evo")
    res = core.inspect_evo_fast(_REAL_EVO, expected_count=28, require_real_products=True)
    assert res["ok"] is True
    assert res["luminaire_count"] == 28
    assert res["prototype_count"] == 2
    assert res["replacement_mode"] == "batch_replaced"
    assert res["verify"]["ok"] is True


def test_delivery_flags_quantity_mismatch_28_vs_26(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")

    evo = _make_evo(tmp_path / "room.evo", elem_count=28)
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")

    class _FakeWF:
        def status(self, rid: str) -> dict:
            return {
                "run_id": rid,
                "stage": "real_results",
                "selection": {"total_count": 26, "items": [{"count": 26}]},
                "details": {"real_results": {"metrics": {"e_avg": 850}}},
                "artifacts": [{"source": "dialux_report", "path": str(pdf)}],
            }

    monkeypatch.setattr(app, "_workflow", lambda: _FakeWF())
    monkeypatch.setattr(app, "_note_action", lambda rid, **kw: {"stage": "delivered"})

    res = app._build_delivery("run-mismatch", str(evo), str(pdf), "")
    assert res["ok"] is True
    assert res["evo_check"]["verify"]["code"] == "QuantityMismatch"
    assert any("QuantityMismatch" in m["what"] for m in res["missing"])
    assert res["complete"] is False

    with zipfile.ZipFile(res["zip"], "r") as zf:
        note_text = zf.read("方案说明.md").decode("utf-8")
    assert "工程容器快检" in note_text
    assert "26" in note_text and "28" in note_text


def test_http_evo_inspect_endpoint(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "TOKEN", "")
    evo = _make_evo(tmp_path / "probe.evo", elem_count=28)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st_bad, body_bad = _post_json(f"http://127.0.0.1:{port}/api/evo/inspect", {})
        assert st_bad == 400 and body_bad["code"] == "missing_evo"

        st_ok, body_ok = _post_json(
            f"http://127.0.0.1:{port}/api/evo/inspect",
            {"evo": str(evo), "expected_count": 28, "require_real_products": True},
        )
        assert st_ok == 200
        assert body_ok["ok"] is True
        assert body_ok["luminaire_count"] == 28
        assert body_ok["verify"]["ok"] is True
    finally:
        srv.shutdown()
        srv.server_close()
