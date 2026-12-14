# -*- coding: utf-8 -*-
"""P0 契约：同一张图只解析一次，每个动作都有 run_id 与 manifest_stage。

不启动 HTTP 服务，直接钉住三个纯逻辑：
1. `_parse_cached` 同键只调一次解析；层高或图纸 mtime 变了要重解析；
2. `_ensure_run` 复用未终态的运行；终态运行必须新开；
3. `/api/parse`、`/api/overlay`、`/api/inputs`、`/api/report` 的源码确实带
   `manifest_stage`，且 overlay/inputs 不再各自 `core.run_parser`。
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402

app.core._ensure_optiflow_summary()   # app_real 依赖 optiflow.commands；与真实启动同一条前置
import app_real  # noqa: E402


# ---------------------------------------------------------------- IR 缓存

def test_parse_cached_only_parses_once(tmp_path, monkeypatch) -> None:
    ir = tmp_path / "ir.json"
    ir.write_text("{}", encoding="utf-8")
    dxf = tmp_path / "a.dxf"
    dxf.write_text("x", encoding="utf-8")
    calls: list[dict] = []

    def fake_registry(command_id: str, params: dict):
        calls.append(params)
        return {"ir_path": str(ir), "summary": {"room": {}, "checks": []},
                "state": {}, "evidence": {}}

    monkeypatch.setattr(app, "_registry_call", fake_registry)
    app._IR_CACHE.clear()

    first = app._parse_cached(str(dxf), None, 4.0)
    second = app._parse_cached(str(dxf), None, 4.0)

    assert first is second
    assert len(calls) == 1, "同一张图被解析了两次"


def test_parse_cached_invalidates_on_ceiling_and_mtime(tmp_path, monkeypatch) -> None:
    ir = tmp_path / "ir.json"
    ir.write_text("{}", encoding="utf-8")
    dxf = tmp_path / "a.dxf"
    dxf.write_text("x", encoding="utf-8")
    calls: list[dict] = []

    def fake_registry(command_id: str, params: dict):
        calls.append(params)
        return {"ir_path": str(ir), "summary": {"room": {}, "checks": []},
                "state": {}, "evidence": {}}

    monkeypatch.setattr(app, "_registry_call", fake_registry)
    app._IR_CACHE.clear()

    app._parse_cached(str(dxf), None, 4.0)
    app._parse_cached(str(dxf), None, 4.1)
    assert len(calls) == 2, "层高变了没有重解析"

    # 强制改 mtime（内容不变，模拟图纸被重新导出）
    stat = dxf.stat()
    os.utime(dxf, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    app._parse_cached(str(dxf), None, 4.1)
    assert len(calls) == 3, "图纸 mtime 变了没有重解析"


# ---------------------------------------------------------------- run_id

class _Manifest:
    def __init__(self, terminal: bool = False) -> None:
        self.terminal = terminal


class _Workflow:
    def __init__(self) -> None:
        self.manifests: dict[str, _Manifest] = {}
        self.created = 0
        self.records: list[tuple[str, dict]] = []

    def get(self, run_id: str):
        if run_id not in self.manifests:
            raise KeyError(run_id)
        return self.manifests[run_id]

    def create_run(self, project_id: str, payload: dict):
        self.created += 1
        run_id = f"run-{self.created}"
        self.manifests[run_id] = _Manifest()
        return SimpleNamespace(run_id=run_id)

    def record_action(self, run_id: str, **kwargs):
        self.records.append((run_id, kwargs))
        return {"stage": kwargs.get("stage") or "queued"}


def test_ensure_run_reuses_live_run(monkeypatch) -> None:
    wf = _Workflow()
    wf.manifests["run-live"] = _Manifest(terminal=False)
    monkeypatch.setattr(app, "_workflow", lambda: wf)

    assert app._ensure_run({"run_id": "run-live", "dxf": "x.dxf"}) == "run-live"
    assert wf.created == 0


def test_ensure_run_replaces_terminal_run(monkeypatch) -> None:
    wf = _Workflow()
    wf.manifests["run-dead"] = _Manifest(terminal=True)
    monkeypatch.setattr(app, "_workflow", lambda: wf)

    run_id = app._ensure_run({"run_id": "run-dead", "dxf": "x.dxf"})
    assert run_id != "run-dead"
    assert wf.created == 1


def test_ensure_run_creates_when_missing(monkeypatch) -> None:
    wf = _Workflow()
    monkeypatch.setattr(app, "_workflow", lambda: wf)

    run_id = app._ensure_run({"dxf": "x.dxf"})
    assert run_id == "run-1"
    assert wf.created == 1


# ---------------------------------------------------------------- 真机状态

def test_dialux_pids_parses_tasklist(monkeypatch) -> None:
    class _Result:
        stdout = b'"DIALux_x64.exe","1234","Console","1","100,000 K"\r\n'

    monkeypatch.setattr(app.subprocess, "run", lambda *a, **k: _Result())
    assert app._dialux_pids() == [1234]


def test_last_real_result_reads_latest_manifest(monkeypatch) -> None:
    class _WF(_Workflow):
        def list_runs(self, project_id=None):
            return [
                {"run_id": "run-new", "updated_at": "2026-11-30T14:00:00",
                 "details": {"real_results": {"metrics": {"E_avg": 825}, "note": "x"}}},
                {"run_id": "run-old", "updated_at": "2026-11-29T10:00:00",
                 "details": {"real_results": {"metrics": {"E_avg": 700}}}},
            ]

    monkeypatch.setattr(app, "_workflow", lambda: _WF())
    last = app._last_real_result()
    assert last["run_id"] == "run-new"
    assert last["lux"] == 825


def test_run_snapshot_percent_follows_manifest_stage(monkeypatch) -> None:
    class _WF:
        def status(self, run_id):
            return {"run_id": run_id, "status": "running", "stage": "inputs_ready",
                    "message": "输入已生成", "confirmation_mode": None,
                    "error": None, "artifacts": [], "details": {}}

    class _Platform:
        def status(self, run_id):
            raise KeyError(run_id)

    monkeypatch.setattr(app, "_workflow", lambda: _WF())
    monkeypatch.setattr(app, "_platform", lambda: _Platform())

    snap = app._run_snapshot("run-x")
    assert snap["manifest_stage"] == "inputs_ready"
    assert snap["percent"] == 65.0


# ---------------------------------------------------------------- 源码契约

def test_action_endpoints_expose_manifest_stage() -> None:
    src = "\n".join((STANDALONE / _n).read_text(encoding="utf-8") for _n in ["app.py", "app_http.py", "app_pipeline.py", "app_real_plan.py", "app_lamps.py", "app_real_jobs.py", "app_deliver.py", "app_handoff.py", "app_photometry.py"])
    for marker in ('"/api/parse"', '"/api/overlay"', '"/api/inputs"', '"/api/report"'):
        start = src.index(marker)
        # 每个分支到下一个 if 之前
        end = src.find('\n            if self.path ==', start + 1)
        block = src[start:end if end > 0 else None]
        assert "manifest_stage" in block, f"{marker} 没有返回 manifest_stage"


def test_overlay_and_inputs_use_parse_cache() -> None:
    src = "\n".join((STANDALONE / _n).read_text(encoding="utf-8") for _n in ["app.py", "app_http.py", "app_pipeline.py", "app_real_plan.py", "app_lamps.py", "app_real_jobs.py", "app_deliver.py", "app_handoff.py", "app_photometry.py"])
    assert "_parse_cached(" in src
    assert src.count("core.run_parser(") <= 1, \
        "overlay/inputs 仍在各自调用 run_parser；只允许 run_all 里的那一处"


# ---------------------------------------------------------------- 真机 HTTP

def _wait_real(run_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        snap = app._real_job_snapshot(run_id)
        if snap and snap.get("status") != "running":
            return snap
        time.sleep(0.02)
    raise AssertionError(f"真机任务 {run_id} 没有在 {timeout}s 内结束")


class _WF:
    def status(self, run_id):
        return {"stage": "inputs_ready"}


def test_real_job_unknown_action_and_missing_param() -> None:
    with pytest.raises(KeyError):
        app._start_real_job("nope", {})
    with pytest.raises(ValueError):
        app._start_real_job("import_luminaire", {"ies": ""})


def test_real_job_collects_steps_and_marks_done(monkeypatch) -> None:
    app._REAL_JOBS.clear()
    app._REAL_ACTIVE = None
    notes: list[tuple[str, dict]] = []

    monkeypatch.setattr(app, "_ensure_run", lambda body, kind="dxf": "run-real")
    monkeypatch.setattr(app, "_workflow", lambda: _WF())
    monkeypatch.setattr(app, "_note_action",
                        lambda run_id, **kw: notes.append((run_id, kw)) or {"stage": "inputs_ready"})

    def fake_registry(command_id: str, params: dict):
        sink = app_real._STEP_SINK
        assert sink is not None, "真机动作没有安装 step sink"
        sink({"type": "step", "name": "lum-start", "title": "启动",
              "ok": True, "detail": "mode=import", "progress": 10})
        sink({"type": "step", "name": "lum-pick", "title": "选中行",
              "ok": True, "detail": "row=x.ies", "progress": 80})
        return {"ok": True, "data": {"steps": 2}}

    monkeypatch.setattr(app, "_registry_call", fake_registry)

    run_id = app._start_real_job("import_luminaire", {"ies": "x.ies"})
    snap = _wait_real(run_id)

    assert snap["status"] == "done"
    assert [s["name"] for s in snap["steps"]] == ["lum-start", "lum-pick"]
    assert snap["percent"] == 100.0
    assert snap["receipt"] == {"ok": True, "data": {"steps": 2}}
    assert snap["manifest_stage"] == "inputs_ready"
    assert app._REAL_ACTIVE is None
    assert notes and notes[0][0] == run_id


def test_real_job_failure_is_reported_not_raised(monkeypatch) -> None:
    app._REAL_JOBS.clear()
    app._REAL_ACTIVE = None
    monkeypatch.setattr(app, "_ensure_run", lambda body, kind="dxf": "run-bad")
    monkeypatch.setattr(app, "_workflow", lambda: _WF())
    monkeypatch.setattr(app, "_note_action", lambda run_id, **kw: {"stage": "inputs_ready"})

    def boom(command_id: str, params: dict):
        raise RuntimeError("DIALux 没开")

    monkeypatch.setattr(app, "_registry_call", boom)

    run_id = app._start_real_job("import_luminaire", {"ies": "x.ies"})
    snap = _wait_real(run_id)

    assert snap["status"] == "failed"
    assert "DIALux 没开" in snap["error"]
    assert app._REAL_ACTIVE is None


def test_real_job_is_single_flight(monkeypatch) -> None:
    app._REAL_JOBS.clear()
    app._REAL_ACTIVE = "run-busy"
    try:
        with pytest.raises(RuntimeError):
            app._start_real_job("import_luminaire", {"ies": "x.ies"})
    finally:
        app._REAL_ACTIVE = None


# ---------------------------------------------------------------- 结构化错误
def test_fail_carries_code_and_human_hint() -> None:
    r = app._fail("missing_ceiling_height", "缺少净高")
    assert r["ok"] is False
    assert r["error"] == "缺少净高", "旧界面拿 error 拼提示，必须仍是字符串"
    assert r["error_code"] == "missing_ceiling_height"
    assert "净高" in r["hint"], "hint 要说下一步点哪里"


def test_fail_from_exception_keeps_error_string() -> None:
    r = app._fail_from_exception(RuntimeError("真机忙：同一时刻只允许一个真机动作"))
    assert isinstance(r["error"], str)
    assert r["error_code"] == "busy"

    missing = app._fail_from_exception(KeyError("unknown_action"))
    assert missing["error_code"] == "unknown_action"
    assert missing["error"] == "unknown_action", "KeyError 的引号要剥掉"


# ---------------------------------------------------------------- 报告分轨
def test_report_split_marks_ugr_missing() -> None:
    values = {"avg_lx": 825, "u0": 0.62, "cri": 82, "cct_k": 4000, "lpd_w_m2": 6.1}
    est, act = app._report_split(values, None)

    assert act["metrics"]["e_avg"]["value"] == 825
    assert act["metrics"]["e_avg"]["source"] == "dialux_report"
    assert act["metrics"]["e_avg"]["clause"], "每个数要带判据"
    assert "ugr" in {m["key"] for m in act["missing"]}, "UGR 取不到就必须进 missing"
    assert est["available"] is False and "plan" in est["reason"]


def test_report_split_never_overwrites_actual_with_estimate() -> None:
    manifest = {"details": {"estimate": {"e_avg_lx": 900, "source": "lumen_method"}}}
    est, act = app._report_split({"avg_lx": 825}, manifest)

    assert est["available"] is True and est["e_avg_lx"] == 900
    assert act["metrics"]["e_avg"]["value"] == 825, "实测不许被预估覆盖"


# ---------------------------------------------------------------- 交付包
def test_delivery_zip_contains_note_and_missing_list(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(app, "WORK", tmp_path)
    (tmp_path / "report.json").write_text("{}", encoding="utf-8")
    evo = tmp_path / "a.evo"
    evo.write_bytes(b"x" * 32)

    out = app._build_delivery("", str(evo), None, "验收用")

    assert out["ok"] is True and Path(out["zip"]).is_file()
    import zipfile
    names = zipfile.ZipFile(out["zip"]).namelist()
    assert "方案说明.md" in names and "缺失清单.md" in names
    assert any(n.startswith("工程/") for n in names)
    assert "数据/report.json" in names
    assert {m["what"] for m in out["missing"]} >= {"仿真报告（PDF）", "实算记录"}
    assert out["complete"] is False
    assert out["hint"], "不完整时要给一句下一步"


def test_delivery_unknown_run_says_so(monkeypatch) -> None:
    class _WF:
        def status(self, run_id):
            raise KeyError(run_id)

    monkeypatch.setattr(app, "_workflow", lambda: _WF())
    r = app._build_delivery("run-nope", None, None)
    assert r["ok"] is False
    assert r["error_code"] == "no_run"


# ---------------------------------------------------------------- 一条链
def test_all_joins_the_same_chain() -> None:
    src = "\n".join((STANDALONE / _n).read_text(encoding="utf-8") for _n in ["app.py", "app_http.py", "app_pipeline.py", "app_real_plan.py", "app_lamps.py", "app_real_jobs.py", "app_deliver.py", "app_handoff.py", "app_photometry.py"])
    assert 'steps["parse"] = _parse_for_all' in src, "/api/all 必须复用解析缓存"
    assert 'res["manifest_stage"] = snap["stage"]' in src, "一条龙也要带阶段"
    assert "/api/deliver" in src


def test_launch_dialux_is_exposed_over_http() -> None:
    """界面要能点「启动 DIALux」：白名单里必须有它，参数是 evo。

    为什么这条重要：真机三个按钮（导入/落灯/计算）都以「DIALux 已开着工程」为前提。
    没有这个动作，用户得先手工双击 DIALux 再打开 .evo，动线就断了。
    """
    assert "launch_dialux" in app._REAL_ACTIONS
    command, required = app._REAL_ACTIONS["launch_dialux"]
    assert command == "dialux.real.launch_dialux"
    assert required == ("evo",)


# ---------------------------------------------------------------- 算完读数
def test_readout_runs_three_phases_in_order(tmp_path, monkeypatch) -> None:
    """计算 → 导出 PDF → 抽数，顺序不能换：先导出的报告会是上一轮的数。"""
    seen: list[str] = []

    def fake_registry(command_id: str, params: dict) -> dict:
        seen.append(command_id)
        if command_id == "dialux.real.export_report":
            assert params["pdf"].endswith(".pdf")
        return {"ok": True}

    monkeypatch.setattr(app, "_registry_call", fake_registry)
    monkeypatch.setattr(app.core, "extract_report",
                        lambda pdf, html, js: {"ok": True, "values": {"avg_lx": 720, "u0": 0.6}})
    monkeypatch.setattr(app, "WORK", tmp_path)

    values = app._readout_once(str(tmp_path / "report.pdf"))

    assert seen == ["dialux.real.calculate", "dialux.real.export_report"]
    assert values["avg_lx"] == 720


def test_readout_surfaces_extract_failure(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(app, "_registry_call", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(app.core, "extract_report",
                        lambda *a, **kw: {"ok": False, "error": "PDF 没有文本层"})
    monkeypatch.setattr(app, "WORK", tmp_path)

    with pytest.raises(RuntimeError, match="文本层"):
        app._readout_once(str(tmp_path / "report.pdf"))


def test_readout_rejects_non_pdf_path() -> None:
    with pytest.raises(ValueError, match="pdf"):
        app._start_readout_job({"pdf": r"D:\tmp\一个目录"})




def test_every_http_real_action_is_registered() -> None:
    """白名单里的每个动作都必须真的登记过平台命令。

    2026-12-01 真机点出来的坑：只加了 runner 通道和 HTTP 白名单，漏了
    `app_real` 的 `_reg(Command(...))`，于是按钮点下去报「未知动作」，
    并列出一整屏平台命令名。这条测试钉住「三处必须同时存在」。
    """
    import app_real  # noqa: F401 - import 即登记
    from optiflow.commands import COMMANDS

    missing = [cmd for cmd, _ in app._REAL_ACTIONS.values() if cmd not in COMMANDS]
    assert not missing, f"这些命令没登记：{missing}"
