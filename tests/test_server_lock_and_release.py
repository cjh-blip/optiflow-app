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
    monkeypatch.setattr(app, "_job_failed", lambda rid, job, exc, short: None)

    app._run_real_job(run_id, "dialux.real.calculate", {})
    assert called == [True]
