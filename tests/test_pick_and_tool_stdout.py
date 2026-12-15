"""Regression tests for `--tool` stdout hygiene, UTF-8 Chinese paths, and pick_file JSON contract."""
from __future__ import annotations

import os
from pathlib import Path
import sys

STANDALONE = Path(__file__).resolve().parents[1] / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import core  # noqa: E402


def test_run_pick_cancel_with_empty_fake_returns_cancelled(monkeypatch) -> None:
    monkeypatch.setenv("GS_PICK_FAKE", "")
    res = core.run_pick("dxf")
    assert res == {"ok": True, "path": "", "cancelled": True}


def test_run_pick_preserves_chinese_path_without_mojibake(monkeypatch) -> None:
    want = r"D:\光枢\测试\布局图.dxf"
    monkeypatch.setenv("GS_PICK_FAKE", want)
    res = core.run_pick("dxf")
    assert res == {"ok": True, "path": want, "cancelled": False}


def test_run_pick_ignores_startup_banner_when_json_present(monkeypatch) -> None:
    monkeypatch.setattr(
        core,
        "_run",
        lambda *_a, **_kw: {
            "code": 0,
            "out": "\n===== 启动 2026-12-15 09:16:38  argv=['--tool', 'tools/pick_file.py']\n{\"ok\": true, \"path\": \"\"}\n",
            "err": "",
        },
    )
    assert core.run_pick("dxf") == {"ok": True, "path": "", "cancelled": True}


def test_run_pick_fallback_ignores_banner_without_json(monkeypatch) -> None:
    monkeypatch.setattr(
        core,
        "_run",
        lambda *_a, **_kw: {
            "code": 0,
            "out": "\n===== 启动 2026-12-15 09:16:38  argv=['--tool', 'tools/pick_file.py']\n",
            "err": "",
        },
    )
    assert core.run_pick("dxf") == {"ok": True, "path": "", "cancelled": True}


def test_app_main_guard_skips_banner_and_sets_utf8_for_tool_mode() -> None:
    src = (STANDALONE / "app.py").read_text(encoding="utf-8")
    tail = src[src.index('if __name__ == "__main__":'):]
    assert '_is_tool = bool(_argv and _argv[0] == "--tool")' in tail
    assert 'reconfigure(encoding="utf-8"' in tail
    assert "if not _is_tool:" in tail
    assert "and not _is_tool:" in tail
