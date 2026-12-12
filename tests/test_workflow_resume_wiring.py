# -*- coding: utf-8 -*-
"""Task 3.1：壳仓 GET/POST /api/workflows/<run_id>/resume 断点续跑接线测试。"""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402


def _http_json(url: str, payload: dict | None = None) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if payload is None:
        req = urllib.request.Request(url, method="GET")
    else:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _write_step_evo(
    path: Path,
    stf_bytes: bytes,
    *,
    surfaces: list[str] | None = None,
    points: list[str] | None = None,
    has_results: bool = False,
) -> None:
    lines = [
        "ISO-10303-21;",
        "HEADER;",
        "ENDSEC;",
        "DATA;",
        "#1 = LuminairePrototype (1, 'LEDPanelRc', (#2, #4), #90, #91);",
        "#2 = AdministrationDataPropertySet (2, 'a1', #1, #3);",
        "#3 = AdministrationData ('00-01', -1, .StandardFile., .RealProduct.);",
        "#4 = ProductDataPropertySet (4, 'p1', #1, #5);",
        "#5 = ProductData ('OPPLE', '', #6, $);",
        "#6 = LanguageDependentTextContainer (((0, ((.ArticleNo., '1'), (.ArticleName., 'LEDPanelRc'), (.FileName., 'a.ies')))));",
    ]
    for i in range(1, 29):
        lines.append(f"#{10 + i} = LuminaireElement ({i}, 'e-{i}', (0,0,0), #1, #92, #93);")
    lines.append("#200 = Space (1, '208', ());")
    cid = 300
    for i, name in enumerate(surfaces or [], start=1):
        lines.append(f"#{cid} = CalculationGridSurface ({i}, '{name}', ());")
        cid += 1
    for i, name in enumerate(points or [], start=1):
        lines.append(f"#{cid} = CalculationPoint ({i}, '{name}', ());")
        cid += 1
    lines.extend(["ENDSEC;", "END-ISO-10303-21;"])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Project/ProjectData/ProjectData.dat", "\n".join(lines).encode("utf-8"))
        zf.writestr("Project/STF/room.tmp", stf_bytes)
        if has_results:
            zf.writestr("Project/Results/g0/Data.rsl", b"RSL-OK")


def test_http_workflow_resume_get_dry_run_execute_and_cancel_409(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "TOKEN", "")

    wf = app._workflow()
    run_id = app._ensure_run({}, kind="resume_test")
    art_dir = wf.store.artifact_dir(run_id)
    art_dir.mkdir(parents=True, exist_ok=True)
    (art_dir / "ir.json").write_text('{"schema_version": "0.1"}', encoding="utf-8")
    stf_bytes = b"[VERSION]\nSTFF=1.0\n"
    (art_dir / "room.stf").write_bytes(stf_bytes)
    (art_dir / "stf_luminaires.json").write_text('{"names": ["A"]}', encoding="utf-8")
    (art_dir / "lamp_plan.json").write_text(
        json.dumps({"total_count": 28, "groups": [{"model": "LEDPanelRc", "count": 28}]}),
        encoding="utf-8",
    )
    (art_dir / "eval_plan.json").write_text(
        json.dumps({"surfaces": [{"name": "桌面1"}], "points": [{"name": "计算点1"}]}),
        encoding="utf-8",
    )
    _write_step_evo(art_dir / "room.evo", stf_bytes)
    wf._mutate(run_id, lambda rm: rm.interrupt("模拟中途中止"))

    called: list[str] = []

    def fake_exec(step_id: str, ctx: dict) -> dict:
        called.append(step_id)
        d = Path(ctx["artifact_dir"])
        if step_id == "calc_objects":
            _write_step_evo(d / "room.evo", stf_bytes, surfaces=["桌面1"], points=["计算点1"])
        elif step_id == "calculate_report":
            _write_step_evo(
                d / "room.evo", stf_bytes, surfaces=["桌面1"], points=["计算点1"], has_results=True
            )
            import fitz

            doc = fitz.open()
            for idx in range(1, 3):
                page = doc.new_page()
                body = "\n".join(f"DIALux Page {idx} Line {line} Summary 850 lx U0 0.72" for line in range(8))
                page.insert_text((72, 72), body)
            doc.save(str(d / "report.pdf"))
            doc.close()
        return {"detail": f"{step_id} done"}

    monkeypatch.setattr(app, "_RESUME_EXECUTOR", fake_exec)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        st404, b404 = _http_json(f"http://127.0.0.1:{port}/api/workflows/run-nonexistent/resume")
        assert st404 == 404 and b404["code"] == "not_found"

        st_get, b_get = _http_json(f"http://127.0.0.1:{port}/api/workflows/{run_id}/resume")
        assert st_get == 200 and b_get["ok"] is True
        assert b_get["can_resume"] is True
        assert b_get["skipped_steps"] == ["parse_inputs", "import_stf", "replace_from_plan"]
        assert b_get["pending_steps"] == ["calc_objects", "calculate_report"]

        st_dry, b_dry = _http_json(
            f"http://127.0.0.1:{port}/api/workflows/{run_id}/resume",
            {"dry_run": True},
        )
        assert st_dry == 200 and b_dry["dry_run"] is True
        assert called == []
        assert wf.get(run_id).status.value == "interrupted"

        st_exec, b_exec = _http_json(
            f"http://127.0.0.1:{port}/api/workflows/{run_id}/resume",
            {},
        )
        assert st_exec == 200 and b_exec["ok"] is True
        assert called == ["calc_objects", "calculate_report"]
        assert b_exec["post_check"]["pending_steps"] == []

        # 已取消运行拒绝续跑 → 409
        c_id = app._ensure_run({}, kind="cancelled")
        wf.cancel(c_id, "主动取消")
        st_409, b_409 = _http_json(
            f"http://127.0.0.1:{port}/api/workflows/{c_id}/resume",
            {},
        )
        assert st_409 == 409 and b_409["code"] == "resume_rejected"
    finally:
        srv.shutdown()
        srv.server_close()
