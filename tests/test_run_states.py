# -*- coding: utf-8 -*-
"""运行状态三件事（接口级）：静止态、elapsed、结构化错误。

2026-12-03 界面走查的 D-001 / D-002 / D-003，逐条钉住：

1. run 走到 `inputs_ready` 之后不能还叫 `running`——界面会一直显示「运行中 · 65%」；
   现在清单层面有 `ready`（本轮已就绪、无活动任务）。
2. `cancelled` 必须带 `elapsed`——判据是「带 elapsed 才算停」，后端不给，
   界面只能一直显示「取消中」（实测 45 秒不恢复）。
3. 失败回执要有 `code` + `message` 两个平级字段，别把 JSON 塞进一句话里。

跑法（optiflow-app 仓根）：
    GUANGSHU_OPTIFLOW=<平台仓根> GUANGSHU_REPO=<dc 仓根> pytest -q tests/test_run_states.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
SAMPLE_DIR = STANDALONE / "samples" / "会议室_规则8x6_300lx"
SAMPLE = SAMPLE_DIR / "布局图.dxf"
SAMPLE_LUM = SAMPLE_DIR / "灯具图.dxf"


def _platform_root() -> Path:
    env = os.environ.get("GUANGSHU_OPTIFLOW")
    for c in ([Path(env)] if env else []) + [HERE.parent / "optiflow", Path(r"D:\dev\OptiFlow")]:
        if (c / "src" / "optiflow").is_dir():
            return c
    pytest.skip("缺 optiflow 平台仓：设 GUANGSHU_OPTIFLOW")


def _dc_root() -> Path:
    env = os.environ.get("GUANGSHU_REPO")
    for c in ([Path(env)] if env else []) + [HERE.parent / "dialux-compiler", Path(r"D:\dev\dialux-compiler")]:
        if (c / "src" / "main.py").is_file():
            return c
    pytest.skip("缺 dialux-compiler 仓：设 GUANGSHU_REPO")


def _req(port: int, path: str, body: dict | None = None, timeout: float = 30.0) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data,
        headers={"content-type": "application/json"} if data else {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:            # 4xx 也要能读回执
        return json.loads(e.read().decode("utf-8"))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    for f in (SAMPLE, SAMPLE_LUM):
        if not f.is_file():
            pytest.skip(f"缺样例图纸：{f}")
    env = dict(os.environ)
    env["GUANGSHU_OPTIFLOW"] = str(_platform_root())
    env["GUANGSHU_REPO"] = str(_dc_root())
    env["GUANGSHU_HOME"] = str(tmp_path_factory.mktemp("home"))
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        [sys.executable, str(STANDALONE / "app.py"), "--serve",
         "--port", "0", "--no-open", "--no-probe"],
        cwd=str(STANDALONE), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace")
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
            pytest.skip("后端未在 90s 内报告端口")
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


@pytest.fixture(scope="module")
def run_at_inputs(server):
    """跑到 inputs_ready（外部灯位链路，不碰 DIALux）。"""
    port = server["port"]
    r = _req(port, "/api/parse", {"dxf": str(SAMPLE), "dxf_lum": str(SAMPLE_LUM), "ceil_h": 4.0},
             timeout=60)
    # 8x6 样例没有家具 → 7 项里「识别到家具」不过，ok=False 是正常的；
    # 只要解析出了 run_id 就能继续（这也正是「流程能走」与「校验全绿」的区别）。
    rid = r.get("run_id")
    assert rid, r
    c = _req(port, f"/api/workflows/{rid}/confirm",
             {"confirmations": {"source": "test", "flux": 3000, "target_lux": 300}})
    assert c.get("ok") is True, c
    s = _req(port, "/api/select", {"run_id": rid,
                                   "prototypes": {"point": "NPTLED351", "linear": "LEDPanelRc"}})
    assert s.get("ok") is True, s
    i = _req(port, "/api/inputs", {"run_id": rid, "ir_path": r["ir_path"], "ceil_h": 4.0}, timeout=120)
    assert i.get("ok") is True, i
    return {"port": port, "run_id": rid}


def test_inputs_ready_is_not_running(run_at_inputs) -> None:
    """做完这一段就不该再叫 running。"""
    snap = _req(run_at_inputs["port"], f"/api/job/{run_at_inputs['run_id']}")
    assert snap.get("manifest_stage") == "inputs_ready", snap
    assert snap.get("status") == "ready", f"还在 running：{snap.get('status')}"
    assert snap.get("status") != "running"


def test_job_snapshot_has_elapsed(run_at_inputs) -> None:
    """elapsed 是「停了没有」的判据，接口必须给。"""
    snap = _req(run_at_inputs["port"], f"/api/job/{run_at_inputs['run_id']}")
    assert isinstance(snap.get("elapsed"), (int, float)), snap
    assert snap["elapsed"] > 0


def test_cancelled_run_has_elapsed(server) -> None:
    """取消的 run 要带 elapsed，否则界面永远显示「取消中」。"""
    port = server["port"]
    r = _req(port, "/api/parse", {"dxf": str(SAMPLE), "dxf_lum": str(SAMPLE_LUM), "ceil_h": 4.0},
             timeout=60)
    rid = r["run_id"]
    time.sleep(1.2)                       # 让这次运行真的跑了一会儿，elapsed 才有意义
    _req(port, "/api/job/cancel", {"job_id": rid})
    time.sleep(0.6)
    snap = _req(port, f"/api/job/{rid}")
    assert snap.get("status") == "cancelled", snap
    assert isinstance(snap.get("elapsed"), (int, float)), snap
    assert snap["elapsed"] > 0


def test_error_receipt_is_structured(server) -> None:
    """失败回执要 code + message 平级，别把 JSON 拼成一句话。"""
    port = server["port"]
    bad = STANDALONE / "samples" / "会议室_规则8x6_300lx" / "布局图.dxf"   # 故意给 .dxf 当报告
    r = _req(port, "/api/report", {"pdf": str(bad)})
    assert r.get("ok") is False, r
    assert r.get("code"), f"没有 code：{r}"
    assert r.get("message"), f"没有 message：{r}"
    assert "{" not in str(r["message"]) and "}" not in str(r["message"]), (
        f"message 里还是 JSON：{r['message']}")
    assert r["code"].startswith("report."), r["code"]
