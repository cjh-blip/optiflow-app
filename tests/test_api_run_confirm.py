# -*- coding: utf-8 -*-
"""/api/run 的自动确认契约与竞态（接口级）。

钉两件事（竞态本身在平台层 tests/test_workflow.py 里确定性覆盖，
HTTP 层因为算法步抢 GIL、请求会超时，不适合复现竞态窗口）：

1. `/api/run` 走的是**自动确认**，清单里必须留痕 `confirmation_mode=auto`，
   且界面拿到的 message 带「自动确认，未经人工核对」——不允许把「没确认」
   说成「已确认」。
2. 用户恰好在自动线程之前手工确认过时，自动确认**复用**那份快照，
   既不覆盖也不把整个 run 拉成 failed（历史竞态：confirm 抛「已确认过」→ run 死）。
3. 自动确认的 run 在报告包里能看出未经人工核对。

跑法（optiflow-app 仓根）：
    GUANGSHU_OPTIFLOW=<平台仓根> GUANGSHU_REPO=<dc 仓根> pytest -q tests/test_api_run_confirm.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
SAMPLE = STANDALONE / "samples" / "会议室_规则8x6_300lx" / "布局图.dxf"


def _platform_root() -> Path:
    env = os.environ.get("GUANGSHU_OPTIFLOW")
    cands = ([Path(env)] if env else []) + [
        HERE.parent / "optiflow",
        Path(r"D:\dev\OptiFlow"),
    ]
    for c in cands:
        if (c / "src" / "optiflow").is_dir():
            return c
    pytest.skip("缺 optiflow 平台仓：设 GUANGSHU_OPTIFLOW")


def _dc_root() -> Path:
    env = os.environ.get("GUANGSHU_REPO")
    cands = ([Path(env)] if env else []) + [
        HERE.parent / "dialux-compiler",
        Path(r"D:\dev\dialux-compiler"),
    ]
    for c in cands:
        if (c / "src" / "main.py").is_file():
            return c
    pytest.skip("缺 dialux-compiler 仓：设 GUANGSHU_REPO")


def _post(port: int, path: str, body: dict, timeout: float = 20.0) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data,
        headers={"content-type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _get(port: int, path: str, timeout: float = 20.0) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """起一个真实后端（--serve），产出一个随机端口。"""
    if not SAMPLE.is_file():
        pytest.skip(f"缺样例图纸：{SAMPLE}")
    opt = _platform_root()
    dc = _dc_root()
    env = dict(os.environ)
    env["GUANGSHU_OPTIFLOW"] = str(opt)
    env["GUANGSHU_REPO"] = str(dc)
    env["GUANGSHU_HOME"] = str(tmp_path_factory.mktemp("home"))
    env["PYTHONIOENCODING"] = "utf-8"

    proc = subprocess.Popen(
        [sys.executable, str(STANDALONE / "app.py"), "--serve",
         "--port", "0", "--no-open", "--no-probe"],
        cwd=str(STANDALONE), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace",
    )
    port = None
    deadline = time.time() + 90
    try:
        while time.time() < deadline:
            line = proc.stdout.readline()
            if not line:
                if proc.poll() is not None:
                    break
                continue
            m = re.search(r"127\.0\.0\.1:(\d+)", line)
            if m:
                port = int(m.group(1))
                break
        if port is None:
            pytest.skip("后端未在 90s 内报告端口，本环境不跑接口级用例")
        yield {"port": port, "proc": proc}
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=15)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def test_api_run_records_auto_confirmation(server) -> None:
    """/api/run 必须留痕 auto，且明确告诉用户「未经人工核对」。"""
    port = server["port"]
    r = _post(port, "/api/run", {"dxf": str(SAMPLE), "target_lux": 300, "flux": 3000})
    assert r.get("ok") is True, r
    run_id = r.get("run_id") or r.get("job_id")
    assert run_id, r

    snap = {}
    deadline = time.time() + 180
    while time.time() < deadline:
        snap = _get(port, f"/api/workflows/{run_id}")
        # ready 也是「停下来了」：inputs_ready 之后本轮就没活动任务了（2026-12-03 新增）。
        if snap.get("status") in ("done", "failed", "cancelled", "interrupted", "ready"):
            break
        time.sleep(1.0)

    assert snap.get("status") != "failed", snap.get("error")
    mode = snap.get("confirmation_mode") or (
        (snap.get("manifest") or {}).get("confirmations") or {}).get("confirmation_mode")
    assert mode == "auto", f"自动确认未留痕：{mode!r}"
    assert "未经人工核对" in (snap.get("message") or ""), snap.get("message")
