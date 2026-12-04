# -*- coding: utf-8 -*-
"""/api/run 必须和 /api/parse 同一个分母（接口级）。

钉住 2026-12-03 查出来的那条：界面把灯具图送进 `/api/run`，后端只
`start_parse(b["dxf"])`，`dxf_lum` 被静默丢掉。后果不是「少写两条检查」，
是入口少传一张图：

- run 的解析只剩 4 项（读到房间 / 环闭合 / 短边 / 单位），
  界面的「解析」按钮是 7 项（多「识别到家具 / 识别到灯位 / 轮廓点≥3」）；
- 灯位数为 0，流水线拿算法自己布灯，回执却说「校验全部通过」——
  用户以为在跑自己图纸上的灯位。

三条判据：
1. 带灯具图时，run 的 `details.parse.checks` 是 7 项，且「识别到灯位」通过；
2. 「识别到家具」不过**不能**把整条运行判死（图纸没画家具是正常场景）；
3. 没过的项必须落进确认快照 `unmet_checks`，不许只留在日志里。

跑法（optiflow-app 仓根）：
    GUANGSHU_OPTIFLOW=<平台仓根> GUANGSHU_REPO=<dc 仓根> pytest -q tests/test_api_run_luminaire.py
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

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"
SAMPLE_DIR = STANDALONE / "samples" / "会议室_规则8x6_300lx"
SAMPLE = SAMPLE_DIR / "布局图.dxf"
SAMPLE_LUM = SAMPLE_DIR / "灯具图.dxf"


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
    for f in (SAMPLE, SAMPLE_LUM):
        if not f.is_file():
            pytest.skip(f"缺样例图纸：{f}")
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


@pytest.fixture(scope="module")
def run_with_lum(server):
    """带灯具图跑一次 /api/run，等它走到实算输入就绪（或终态）。"""
    port = server["port"]
    r = _post(port, "/api/run", {
        "dxf": str(SAMPLE), "dxf_lum": str(SAMPLE_LUM),
        "ceil_h": 4.0, "target_lux": 300, "flux": 3000})
    assert r.get("ok") is True, r
    run_id = r.get("run_id") or r.get("job_id")
    assert run_id, r
    snap = {}
    deadline = time.time() + 240
    while time.time() < deadline:
        snap = _get(port, f"/api/workflows/{run_id}")
        stage = snap.get("manifest_stage") or snap.get("stage")
        if snap.get("status") in ("done", "failed", "cancelled", "interrupted") \
                or stage in ("inputs_ready", "real_results", "delivered"):
            break
        time.sleep(1.0)
    return {"port": port, "run_id": run_id, "snap": snap}


def _checks(snap: dict) -> list:
    details = (snap.get("manifest") or snap).get("details") or {}
    return ((details.get("parse") or {}).get("checks")) or []


def test_run_parse_checks_same_denominator_as_parse(run_with_lum) -> None:
    """带灯具图时 run 的解析校验必须是 7 项，且「识别到灯位」通过。"""
    checks = _checks(run_with_lum["snap"])
    names = [c.get("name") for c in checks]
    assert len(checks) == 7, f"分母不对：{names}"
    assert "识别到灯位" in names, names
    lum = next(c for c in checks if c.get("name") == "识别到灯位")
    passed = lum.get("pass", lum.get("passed"))
    assert passed is True, f"灯具图没被用上：{lum}"


def test_soft_check_does_not_kill_the_run(run_with_lum) -> None:
    """「识别到家具」不过只是事实，不该把整条运行判死。"""
    snap = run_with_lum["snap"]
    assert snap.get("status") != "failed", snap.get("error")
    checks = _checks(snap)
    furn = next((c for c in checks if c.get("name") == "识别到家具"), None)
    assert furn is not None, [c.get("name") for c in checks]
    if not furn.get("pass", furn.get("passed")):
        # 它没过，但运行没死 —— 这才是要钉的行为。
        # 注意 stage 是 job 的（终态被覆写成 done），清单阶段看 manifest_stage。
        stage = snap.get("manifest_stage") or (snap.get("manifest") or {}).get("stage")
        assert stage in ("parsed", "confirmed", "inputs_ready",
                         "real_results", "delivered"), stage


def test_unmet_checks_recorded_in_confirmation(run_with_lum) -> None:
    """没过的项必须落进确认快照，不许只活在日志里。"""
    manifest = run_with_lum["snap"].get("manifest") or {}
    conf = manifest.get("confirmations") or {}
    checks = _checks(run_with_lum["snap"])
    unmet_expected = [c.get("name") for c in checks
                      if not c.get("pass", c.get("passed"))]
    if not unmet_expected:
        pytest.skip("这次样例所有解析项都过了，无需留痕")
    assert conf.get("unmet_checks"), f"确认快照里没有 unmet_checks：{conf}"
    assert set(unmet_expected) <= set(conf["unmet_checks"]), (
        f"留痕不全：期望 {unmet_expected}，实际 {conf['unmet_checks']}")


def test_external_layout_uses_drawing_positions(run_with_lum) -> None:
    """图纸给了灯位，实算输入就必须由图纸落，不能再跑算法布排。"""
    snap = run_with_lum["snap"]
    manifest = snap.get("manifest") or {}
    details = manifest.get("details") or {}
    layout = details.get("layout") or {}
    assert layout.get("source") == "external", (
        f"灯位来源不是图纸：{details.get('job_id') and '仍在跑算法流水线' or layout}")
    total = ((details.get("parse") or {}).get("summary") or {}).get("luminaires") or {}
    expect = int((total or {}).get("total") or 0) if isinstance(total, dict) else int(total)
    assert expect > 0, f"样例本该有灯位：{total}"
    assert int(layout.get("fixtures") or 0) == expect, layout
    keys = [a.get("key") for a in manifest.get("artifacts") or []]
    assert "stf" in keys, f"外部灯位没落 STF：{keys}"
    assert "job_id" not in details, "外部灯位不该再起算法流水线"


def test_message_carries_denominator_and_layout_source(run_with_lum) -> None:
    """一条消息里必须看得出分母与灯位来源，不能只说「校验全部通过」。"""
    msg = run_with_lum["snap"].get("message") or ""
    assert "解析" in msg and "/7" in msg, f"消息没有解析分母：{msg}"
    assert "灯位取自图纸" in msg, f"消息没说灯位来源：{msg}"


def test_parse_checks_stored_once(run_with_lum) -> None:
    """同一份校验只能存一份：summary 里再抄一份，两份迟早漂。"""
    details = ((run_with_lum["snap"].get("manifest") or {}).get("details") or {}).get("parse") or {}
    assert details.get("checks"), "清单里没有解析校验"
    assert "checks" not in (details.get("summary") or {}), (
        "summary 里又存了一份 checks，会漂")


# ---- 不给灯具图：仍是算法布灯，但必须自己说出来 ----


@pytest.fixture(scope="module")
def run_without_lum(server):
    port = server["port"]
    r = _post(port, "/api/run", {
        "dxf": str(SAMPLE), "ceil_h": 4.0,
        "target_lux": 300, "flux": 3000})
    assert r.get("ok") is True, r
    run_id = r.get("run_id") or r.get("job_id")
    snap = {}
    deadline = time.time() + 240
    while time.time() < deadline:
        snap = _get(port, f"/api/workflows/{run_id}")
        stage = snap.get("manifest_stage") or snap.get("stage")
        if snap.get("status") in ("done", "failed", "cancelled", "interrupted") \
                or stage in ("inputs_ready", "real_results", "delivered"):
            break
        time.sleep(1.0)
    return {"port": port, "run_id": run_id, "snap": snap}


def test_algorithm_layout_is_announced(run_without_lum) -> None:
    """没有灯具图时走算法布灯，但消息里不许假装用的是图纸灯位。"""
    snap = run_without_lum["snap"]
    assert snap.get("status") != "failed", snap.get("error")
    msg = snap.get("message") or ""
    assert "灯位由算法生成" in msg, f"算法布灯没声明：{msg}"
    assert "灯位取自图纸" not in msg, msg
