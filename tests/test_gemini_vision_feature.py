# -*- coding: utf-8 -*-
"""Integration tests for Gemini Interactions API config and /api/ai/vision_review."""
from __future__ import annotations

import base64
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from threading import Thread
from typing import Any, Dict

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))


def _tiny_svg() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100">'
        '<rect width="160" height="100" fill="#f7f7f5"/>'
        '<rect x="16" y="16" width="128" height="68" fill="none" stroke="#333" stroke-width="2"/>'
        '<circle cx="50" cy="50" r="6" fill="#d97706"/>'
        '<circle cx="110" cy="50" r="6" fill="#d97706"/>'
        '</svg>'
    )


@pytest.fixture()
def srv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.delenv("GUANGSHU_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("GUANGSHU_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("GUANGSHU_LLM_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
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


def _req(port: int, path: str, body: dict | None = None) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if body is None:
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    else:
        r = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    try:
        with opener.open(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_gemini_config_and_vision_review_end_to_end(srv, monkeypatch: pytest.MonkeyPatch) -> None:
    s, base, app = srv
    port = s.server_address[1]

    # Seed run with IR, overlay.svg and photometry_eval.json
    rid = app._ensure_run({}, kind="gemini_vision_test")
    art = app._run_artifact_dir(rid)
    ir_content = json.dumps(
        {
            "storeys": [
                {
                    "name": "F1",
                    "spaces": [
                        {
                            "id": "room-208",
                            "name": "208 会议室",
                            "ceil_h": 3.5,
                            "area_m2": 48.0,
                            "polygon": [[0, 0], [8, 0], [8, 6], [0, 6]],
                            "luminaires": [{"x": 2, "y": 3}, {"x": 6, "y": 3}],
                        }
                    ],
                }
            ]
        },
        ensure_ascii=False,
    )
    (art / "ir.json").write_text(ir_content, encoding="utf-8")
    (art / "overlay.svg").write_text(_tiny_svg(), encoding="utf-8")
    (art / "photometry_eval.json").write_text(
        json.dumps({"predicted_avg_lx": 220.0, "predicted_u0": 0.52, "predicted_lpd_w_m2": 8.6}),
        encoding="utf-8",
    )

    # 1) Offline fallback for run artifact SVG -> PNG rasterization + numeric audit
    c, off = _req(port, "/api/ai/vision_review", {"run_id": rid, "artifact": "overlay"})
    assert c == 200 and off["ok"] is True and off["mode"] == "offline_deterministic"
    assert off["applied"] is False and off["requires_confirmation"] is True
    assert len(off["findings"]) >= 2

    # 1b) Missing run_id falls back to latest run containing overlay.svg
    c_fb, fb = _req(port, "/api/ai/vision_review", {"artifact": "overlay", "question": "检查"})
    assert c_fb == 200 and fb["ok"] is True and fb["source_label"] == "核对图 (overlay.svg)"

    # 1c) Missing SVG artifact with text question falls back to text Q&A instead of 400
    c_txt, txt_res = _req(port, "/api/ai/vision_review", {"run_id": rid, "artifact": "ugr", "question": "眩光怎么控制？"})
    assert c_txt == 200 and txt_res["ok"] is True and "纯文本问答" in txt_res["source_label"]

    # 2) Validation errors
    c_empty, _ = _req(port, "/api/ai/vision_review", {})
    assert c_empty == 400
    c_mime, _ = _req(
        port,
        "/api/ai/vision_review",
        {"file_base64": base64.b64encode(b"abc").decode("ascii"), "mime_type": "text/plain"},
    )
    assert c_mime == 400

    # 3) Save Gemini provider config (key masked in response)
    c, cfg = _req(
        port,
        "/api/ai/config",
        {
            "action": "save",
            "provider": "gemini",
            "base_url": "https://generativelanguage.googleapis.com",
            "model": "gemini-helium",
            "api_key": "AIza-test-secret",
            "enabled": True,
        },
    )
    assert c == 200 and cfg["provider"] == "gemini" and cfg["model"] == "gemini-helium"
    assert cfg["has_api_key"] is True and "api_key" not in cfg
    assert (base / "ai_config.json").is_file()

    # 4) Mock Gemini Interactions REST for SVG review + PDF upload + follow-up turn
    app.core._ensure_optiflow_summary()
    from optiflow import llm_client

    seen_bodies: list[Dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, payload: Dict[str, Any]) -> None:
            self._b = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        def read(self) -> bytes:
            return self._b

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    class _FakeOpener:
        def open(self, req, timeout=30.0):  # noqa: ARG002
            body = json.loads(req.data.decode("utf-8"))
            seen_bodies.append(body)
            return _FakeResp(
                {
                    "id": f"inter-{len(seen_bodies)}",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps(
                                        {
                                            "summary": "两端灯位间距过大，建议提高目标照度并筛选高光效灯具。",
                                            "findings": [
                                                {
                                                    "severity": "high",
                                                    "category": "均匀度",
                                                    "title": "中部暗带",
                                                    "detail": "两盏灯间距较大导致中央照度跌落。",
                                                }
                                            ],
                                            "recommended_actions": [
                                                {"action": "set_target_lux", "params": {"value": 450}, "reason": "建议照度"},
                                            ],
                                            "gb_references": ["GB/T 50034-2024 会议室 300-750 lx"],
                                            "follow_up_questions": ["如果改为 4 盏对称布置效果如何？"],
                                        },
                                        ensure_ascii=False,
                                    ),
                                }
                            ],
                        }
                    ],
                }
            )

    monkeypatch.setattr(llm_client, "_build_opener", lambda url: _FakeOpener())

    c, g_svg = _req(
        port,
        "/api/ai/vision_review",
        {"run_id": rid, "artifact": "overlay", "question": "检查均匀度", "current_state": {"target_lux": 300}},
    )
    assert c == 200 and g_svg["mode"] == "gemini_multimodal"
    assert g_svg["interaction_id"] == "inter-1"
    assert g_svg["applied"] is False and any(d["after"] == 450.0 for d in g_svg["diff"])
    assert seen_bodies[0]["input"][1]["type"] == "image"
    assert seen_bodies[0]["input"][1]["mime_type"] == "image/png"
    assert (art / "ir.json").read_text(encoding="utf-8") == ir_content
    assert not (art / "lamp_plan.json").exists()

    # Upload PDF document + multi-turn follow-up
    pdf_b64 = base64.b64encode(b"%PDF-1.4\n%test\n").decode("ascii")
    c, g_pdf = _req(
        port,
        "/api/ai/vision_review",
        {
            "file_base64": pdf_b64,
            "mime_type": "application/pdf",
            "filename": "dialux_report.pdf",
            "previous_interaction_id": g_svg["interaction_id"],
            "question": "对照报告确认是否达标",
        },
    )
    assert c == 200 and g_pdf["mode"] == "gemini_multimodal" and g_pdf["interaction_id"] == "inter-2"
    assert seen_bodies[1]["previous_interaction_id"] == "inter-1"
    assert seen_bodies[1]["input"][1]["type"] == "document"
    assert seen_bodies[1]["input"][1]["mime_type"] == "application/pdf"

    # Follow-up turn without re-uploading attachment
    c, g_fu = _req(
        port,
        "/api/ai/vision_review",
        {"previous_interaction_id": g_pdf["interaction_id"], "question": "再精简为 1 条结论"},
    )
    assert c == 200 and g_fu["interaction_id"] == "inter-3"
    assert seen_bodies[2]["previous_interaction_id"] == "inter-2"


def test_ui_bundle_and_server_module_limits() -> None:
    ui = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    for eid in (
        "ai-tab-vision",
        "ai-pane-vision",
        "ai-vision-source",
        "ai-vision-file",
        "ai-vision-prompt",
        "ai-vision-run",
        "ai-vision-reset",
        "ai-vision-out",
        "ai-cfg-provider",
    ):
        assert f'id="{eid}"' in ui

    for py in ("app.py", "app_ai.py", "app_routes_ext.py"):
        lines = len((STANDALONE / py).read_text(encoding="utf-8").splitlines())
        assert lines <= 800, f"{py} exceeds 800 lines ({lines})"
    assert "bindEnterSubmit('ai-vision-prompt'" in ui


def test_ai_chat_unified_endpoint_and_ui(srv, monkeypatch: pytest.MonkeyPatch) -> None:
    s, _, app = srv
    port = s.server_address[1]

    # Empty request -> 400
    c_err, _ = _req(port, "/api/ai/chat", {"message": "   "})
    assert c_err == 400

    # Offline onboarding question without any drawing loaded
    c_off, off = _req(port, "/api/ai/chat", {"message": "我不知道从哪开始"})
    assert c_off == 200 and off["ok"] is True and off["mode"] == "offline_deterministic"
    assert off["reply"] and off["follow_ups"]

    # Seed run with overlay.svg and verify auto-attach + Gemini mock multi-turn
    rid = app._ensure_run({}, kind="chat_test")
    art = app._run_artifact_dir(rid)
    (art / "ir.json").write_text(
        json.dumps({"storeys": [{"name": "F1", "spaces": [{"name": "办公区", "luminaires": [{"x": 1, "y": 1}]}]}]}),
        encoding="utf-8",
    )
    (art / "overlay.svg").write_text(_tiny_svg(), encoding="utf-8")

    _req(
        port,
        "/api/ai/config",
        {"action": "save", "provider": "gemini", "model": "gemini-helium", "api_key": "fake-key", "enabled": True},
    )
    app.core._ensure_optiflow_summary()
    from optiflow import llm_client

    seen: list[Dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, payload: Dict[str, Any]) -> None:
            self._b = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        def read(self) -> bytes:
            return self._b

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    class _FakeOpener:
        def open(self, req, timeout=60.0):  # noqa: ARG002
            seen.append(json.loads(req.data.decode("utf-8")))
            return _FakeResp(
                {
                    "id": f"chat-{len(seen)}",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps(
                                        {
                                            "reply": "我看到当前核对图有 1 盏灯。",
                                            "recommended_actions": [],
                                            "gb_references": [],
                                            "follow_ups": ["查看照度标准"],
                                        },
                                        ensure_ascii=False,
                                    ),
                                }
                            ],
                        }
                    ],
                }
            )

    monkeypatch.setattr(llm_client, "_build_opener", lambda url: _FakeOpener())

    c1, r1 = _req(port, "/api/ai/chat", {"message": "帮我看看", "run_id": rid})
    assert c1 == 200 and r1["ok"] is True and r1["mode"] == "gemini_multimodal"
    assert r1["attached_label"] == "核对图 (overlay.svg)"
    assert seen[0]["input"][1]["type"] == "image"

    c2, r2 = _req(port, "/api/ai/chat", {"message": "那照度够吗", "run_id": rid, "previous_interaction_id": r1["interaction_id"]})
    assert c2 == 200 and r2["interaction_id"] == "chat-2"
    assert seen[1]["previous_interaction_id"] == "chat-1"
    assert isinstance(seen[1]["input"], str)

    ui = (STANDALONE / "ui.html").read_text(encoding="utf-8-sig")
    for eid in (
        "ai-pane-chat",
        "ai-chat-stream",
        "ai-chat-empty",
        "ai-chat-input",
        "ai-chat-send",
        "ai-chat-new",
        "ai-cfg-toggle",
        "ai-advanced-tools",
    ):
        assert f'id="{eid}"' in ui
    for py in ("app.py", "app_ai.py", "app_routes_ext.py"):
        assert len((STANDALONE / py).read_text(encoding="utf-8").splitlines()) <= 800
