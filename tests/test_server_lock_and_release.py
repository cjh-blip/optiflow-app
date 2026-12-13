# -*- coding: utf-8 -*-
"""Task 3.2：壳仓单实例 .server.lock 护栏与洁净室 ReleaseAll()（思路参考 BetterGI P0）测试。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402


def test_server_lock_acquire_conflict_stale_and_release_no_delete(tmp_path: Path, monkeypatch) -> None:
    runs_dir = tmp_path / "runs"

    # 1) 首次获取锁
    ok, info = app.acquire_server_lock(runs_dir, port=8790)
    assert ok is True
    assert info["pid"] == os.getpid()
    assert info["active"] is True
    lock_file = runs_dir / app.SERVER_LOCK_NAME
    assert lock_file.is_file()

    holder = app.inspect_server_lock(runs_dir)
    assert holder is not None and holder["pid"] == os.getpid() and holder["port"] == 8790

    # 2) 模拟另一存活进程持锁 → 拒接
    lock_file.write_text(
        json.dumps({"pid": os.getpid() + 1000, "port": 8791, "active": True}),
        encoding="utf-8",
    )
    monkeypatch.setattr(app, "_pid_is_alive", lambda pid: pid == os.getpid() + 1000)
    ok2, holder2 = app.acquire_server_lock(runs_dir, port=8790)
    assert ok2 is False
    assert holder2["pid"] == os.getpid() + 1000

    # 3) 恢复真实 _pid_is_alive + 写入死 PID → 自动接管
    monkeypatch.undo()
    lock_file.write_text(
        json.dumps({"pid": 999_999_991, "port": 8791, "active": True}),
        encoding="utf-8",
    )
    assert app.inspect_server_lock(runs_dir) is None
    ok3, info3 = app.acquire_server_lock(runs_dir, port=8792)
    assert ok3 is True and info3["port"] == 8792

    # 4) 释放锁不删除文件，而是写 active=False
    app.release_server_lock(runs_dir)
    assert lock_file.is_file()
    released = json.loads(lock_file.read_text(encoding="utf-8"))
    assert released["active"] is False
    assert released.get("released_at") is not None
    assert app.inspect_server_lock(runs_dir) is None


def test_release_all_input_keys_non_throwing_and_runs_in_real_job_finally(
    tmp_path: Path, monkeypatch
) -> None:
    # 直接调用真实函数确认无异常
    app._release_all_input_keys()

    called = []
    core._ensure_optiflow_summary()
    monkeypatch.setattr(app, "_release_all_input_keys", lambda: called.append(True))
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "_REAL_ACTIVE", None)

    run_id = "run-release-test"
    app._REAL_JOBS[run_id] = {
        "run_id": run_id,
        "action": "calculate",
        "params": {},
        "status": "running",
        "steps": [],
    }
    monkeypatch.setattr(app, "_begin_activity", lambda rid, act: None)
    monkeypatch.setattr(app, "_end_activity", lambda rid, note: None)
    monkeypatch.setattr(app, "_registry_call", lambda cmd, params: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(app, "_job_failed", lambda rid, job, exc, short, cleanup=None: None)

    app._run_real_job(run_id, "dialux.real.calculate", {})
    assert called == [True]


def test_real_job_terminal_status_releases_active_atomically(monkeypatch, tmp_path: Path) -> None:
    """20 轮高频并发竞态压测：无论成功或失败，外部轮询看到终态瞬间 _REAL_ACTIVE 必须已为 None 且已释放键鼠。"""
    import time

    core._ensure_optiflow_summary()
    monkeypatch.setenv("GUANGSHU_HOME", str(tmp_path))
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "_note_action", lambda run_id, **kw: {"stage": "inputs_ready"})
    monkeypatch.setattr(app, "_begin_activity", lambda rid, act: None)
    monkeypatch.setattr(app, "_end_activity", lambda rid, note="": time.sleep(0.002))

    release_count = {"n": 0}

    def _slow_release() -> None:
        time.sleep(0.002)
        release_count["n"] += 1

    monkeypatch.setattr(app, "_release_all_input_keys", _slow_release)

    for i in range(20):
        app._REAL_JOBS.clear()
        app._REAL_ACTIVE = None
        should_fail = (i % 2 == 1)
        rid = f"run-race-{i}"
        monkeypatch.setattr(app, "_ensure_run", lambda body, kind="dxf", _rid=rid: _rid)

        def _fake_call(command_id: str, params: dict, _fail=should_fail):
            if _fail:
                raise RuntimeError("boom")
            return {"ok": True, "data": {"steps": 1}}

        monkeypatch.setattr(app, "_registry_call", _fake_call)
        started_id = app._start_real_job("calculate", {})
        deadline = time.time() + 5.0
        snap = None
        while time.time() < deadline:
            s = app._real_job_snapshot(started_id)
            if s and s["status"] in ("done", "failed", "cancelled"):
                snap = s
                break
            time.sleep(0.0005)
        assert snap is not None, f"round {i} timed out"
        assert snap["status"] == ("failed" if should_fail else "done")
        assert app._REAL_ACTIVE is None, f"round {i} saw terminal {snap['status']} while _REAL_ACTIVE={app._REAL_ACTIVE!r}"
        assert release_count["n"] == i + 1


def test_real_actions_includes_calc_points_and_export_report_forwards_mode(monkeypatch) -> None:
    assert "calc_points" in app._REAL_ACTIONS
    assert app._REAL_ACTIONS["calc_points"] == ("dialux.real.calc_points", ())

    core._ensure_optiflow_summary()
    import app_real  # noqa: E402

    seen: dict = {}

    def _fake_run(action: str, params: dict):
        seen["action"] = action
        seen["params"] = dict(params)
        return {"ok": True, "data": {"pages": 52, "text_chars": 12000, "steps": 7, "mode": params.get("mode")}}

    monkeypatch.setattr(app_real, "_run", _fake_run)
    monkeypatch.setitem(app_real._ACTIVE, "dialux_pid", 12624)

    out = app_real._cmd_export_report(pdf="C:/tmp/out.pdf", mode="saveas", render_full=False)
    assert seen["action"] == "export_report"
    assert seen["params"]["target_pid"] == 12624
    assert seen["params"]["mode"] == "saveas"
    assert seen["params"]["render_full"] is False
    assert out["mode"] == "saveas"
