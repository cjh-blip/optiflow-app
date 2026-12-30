# -*- coding: utf-8 -*-
"""Tests for guangshu_cli.py shell tool exposure, call subcommand, and run-pipeline orchestration."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "standalone"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import guangshu_cli  # noqa: E402


def test_describe_exposes_dialux_real_and_new_commands() -> None:
    payload = guangshu_cli._cmd_describe()
    assert payload["ok"] is True
    assert "call" in payload["cli_commands"]
    assert "run-pipeline" in payload["cli_commands"]
    names = {t["name"] for t in payload["catalog"]["tools"]}
    assert "dialux.real.launch_dialux" in names
    assert "dialux.real.place_furniture" in names
    assert "dialux.real.export_report" in names


def test_cli_call_service_capabilities() -> None:
    rc, res = guangshu_cli._cmd_call("service.capabilities", "{}", "")
    assert rc == 0
    assert isinstance(res, dict)
    assert "commands" in res or res.get("ok") is True


def test_cli_call_blocks_write_command_without_allow_write() -> None:
    rc, res = guangshu_cli._cmd_call("dialux.real.calculate", "{}", "")
    assert rc == 2
    assert res["ok"] is False
    assert res["code"] == "APPROVAL_REQUIRED"


def test_guangshu_cmd_propagates_nonzero_exit_code() -> None:
    import subprocess

    cmd_path = HERE / "guangshu.cmd"
    res = subprocess.run(
        ["cmd.exe", "/c", str(cmd_path), "badsubcmd"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    assert res.returncode != 0

    res2 = subprocess.run(
        ["cmd.exe", "/c", str(cmd_path), "call", "dialux.real.calculate"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert res2.returncode == 2
    assert "APPROVAL_REQUIRED" in (res2.stderr or "")


def test_run_pipeline_preflight_sanitization_and_furniture_failure(tmp_path: Path) -> None:
    ir = {
        "schema_version": "0.1",
        "project": {"name": "..\\..\\escape_test", "source": {}, "units": "m"},
        "storeys": [
            {
                "level": 0,
                "elevation": 0.0,
                "name": "1F",
                "spaces": [
                    {
                        "id": "R1",
                        "name": "测试间",
                        "polygon": [[0, 0], [6, 0], [6, 4], [0, 4], [0, 0]],
                        "ceil_h": 3.0,
                        "luminaires": [{"symbol": "A", "x": 1.5, "y": 2.0, "z": 2.99, "catalog_match": False}],
                        "furniture": [
                            {
                                "id": "F1",
                                "room_id": "R1",
                                "name": "桌",
                                "kind": "table",
                                "polygon": [[1, 1], [2, 1], [2, 2], [1, 2], [1, 1]],
                                "bbox": [1, 1, 2, 2],
                                "area_m2": 1.0,
                                "height_m": 0.75,
                                "rotation": 0.0,
                                "confidence": 1.0,
                            }
                        ],
                    }
                ],
            }
        ],
    }
    ir_path = tmp_path / "ir.json"
    out_dir = tmp_path / "out"
    ir_path.write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")

    # Missing IES must fail BEFORE launching DIALux
    launched = False

    def _no_launch(action: str, params: dict, pf: Path) -> dict:
        nonlocal launched
        launched = True
        return {"action": action, "returncode": 0, "elapsed_s": 0.1, "steps_count": 1, "receipt": {"ok": True, "data": {"pid": 1}}}

    try:
        guangshu_cli._run_pipeline(
            ir_path=ir_path,
            ies_path=tmp_path / "missing.ies",
            out_dir=out_dir,
            action_runner=_no_launch,
        )
        raise AssertionError("expected FileNotFoundError")
    except FileNotFoundError:
        assert launched is False

    # Existing IES: traversal project name sanitized inside out_dir, furniture failure preserved
    ies_path = tmp_path / "panel.ies"
    ies_path.write_text("IESNA91\n", encoding="utf-8")

    def _runner_furn_fail(action: str, params: dict, pf: Path) -> dict:
        if action == "launch_dialux":
            return {"action": action, "returncode": 0, "elapsed_s": 0.1, "steps_count": 1, "receipt": {"ok": True, "data": {"pid": 99}}}
        if action == "place_furniture":
            return {
                "action": action,
                "returncode": 1,
                "elapsed_s": 0.2,
                "steps_count": 1,
                "receipt": {"ok": False, "data": {"placed": 0, "failed": 1}, "err": "boom"},
            }
        return {"action": action, "returncode": 0, "elapsed_s": 0.1, "steps_count": 1, "receipt": {"ok": True, "data": {}}}

    guangshu_cli.core._ensure_optiflow_summary()
    import optiflow.commands as of_cmd
    from dataclasses import replace

    orig_entry = of_cmd.COMMANDS["report.assemble_from_pdf"]
    of_cmd.COMMANDS["report.assemble_from_pdf"] = replace(
        orig_entry,
        handler=lambda **kwargs: {"ok": True, "markdown": "# ok\n"},
    )
    try:
        res = guangshu_cli._run_pipeline(
            ir_path=ir_path,
            ies_path=ies_path,
            out_dir=out_dir,
            action_runner=_runner_furn_fail,
        )
    finally:
        of_cmd.COMMANDS["report.assemble_from_pdf"] = orig_entry

    assert Path(res["stf_path"]).resolve().is_relative_to(out_dir.resolve())
    assert res["furniture"]["ok"] is False
    assert res["furniture"]["failed"] == 1
    assert res["furniture"]["err"] == "boom"


def test_ui_v2_load_mcp_info_and_force_override_strict_bool() -> None:
    ui_txt = (HERE / "ui_v2.html").read_text(encoding="utf-8")
    assert "r.data.catalog.count" in ui_txt
    assert "r.data.endpoints_hint" in ui_txt
    assert 'model: "group/deepseek"' in ui_txt
    assert 'model: "gemini-helium"' in ui_txt

    agent_txt = (HERE / "app_agent.py").read_text(encoding="utf-8")
    collab_txt = (HERE / "app_collab.py").read_text(encoding="utf-8")
    assert 'b.get("force_override") is True' in agent_txt
    assert 'b.get("force_override") is True' in collab_txt


def test_run_pipeline_executes_ordered_steps_and_writes_receipt(tmp_path: Path) -> None:
    ir = {
        "schema_version": "0.1",
        "project": {"name": "测试间", "source": {}, "units": "m"},
        "storeys": [
            {
                "level": 0,
                "elevation": 0.0,
                "name": "1F",
                "spaces": [
                    {
                        "id": "R1",
                        "name": "测试间",
                        "polygon": [[0, 0], [6, 0], [6, 4], [0, 4], [0, 0]],
                        "ceil_h": 3.0,
                        "luminaires": [
                            {"symbol": "A", "x": 1.5, "y": 2.0, "z": 2.99, "catalog_match": False},
                            {"symbol": "B", "x": 4.5, "y": 2.0, "z": 2.99, "catalog_match": False},
                        ],
                        "furniture": [],
                    }
                ],
            }
        ],
    }
    ir_path = tmp_path / "room_ir.json"
    ies_path = tmp_path / "panel.ies"
    out_dir = tmp_path / "out"
    ir_path.write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")
    ies_path.write_text("IESNA91\n", encoding="utf-8")

    order: list[str] = []

    def _fake_runner(action: str, params: dict, pf: Path) -> dict:
        order.append(action)
        data = {"pid": 4242} if action == "launch_dialux" else {}
        return {"action": action, "returncode": 0, "elapsed_s": 0.1, "steps_count": 1, "receipt": {"ok": True, "data": data}}

    # Monkeypatch report.assemble_from_pdf via optiflow.commands
    orig_call = guangshu_cli.core._ensure_optiflow_summary
    orig_call()
    import optiflow.commands as of_cmd

    orig_entry = of_cmd.COMMANDS["report.assemble_from_pdf"]
    from dataclasses import replace

    of_cmd.COMMANDS["report.assemble_from_pdf"] = replace(
        orig_entry,
        handler=lambda **kwargs: {"ok": True, "markdown": "# 测试间报告\n"},
    )
    try:
        res = guangshu_cli._run_pipeline(
            ir_path=ir_path,
            ies_path=ies_path,
            out_dir=out_dir,
            project_name="测试间",
            action_runner=_fake_runner,
        )
    finally:
        of_cmd.COMMANDS["report.assemble_from_pdf"] = orig_entry

    assert res["ok"] is True
    assert order == ["launch_dialux", "import_stf", "replace_luminaires", "calculate", "export_report"]
    assert res["shared_stf_symbol"] == guangshu_cli._SHARED_STF_SYMBOL
    assert Path(res["receipt_path"]).is_file()
    assert Path(res["report_md_path"]).is_file()
    assert Path(res["stf_path"]).is_file()
