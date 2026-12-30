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
    res = guangshu_cli._cmd_call("service.capabilities", "{}", "")
    assert isinstance(res, dict)
    assert "commands" in res or res.get("ok") is True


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
