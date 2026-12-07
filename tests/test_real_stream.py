# -*- coding: utf-8 -*-
"""队列 E 阶段1：core.run_real 流式契约 ＋ app_real 两道守卫（Mac 可全跑，不碰 DIALux）。

跑法（optiflow-app 仓根）：
    GUANGSHU_OPTIFLOW=<optiflow 仓根> pytest -q tests/test_real_stream.py
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent          # optiflow-app
STANDALONE = HERE / "standalone"

FAKE_RUNNER = '''
import json, sys
mode = sys.argv[1]
if mode == "ok":
    print(json.dumps({"type": "step", "name": "attach", "title": "挂到进程",
                      "ok": True, "detail": "", "progress": 40.0}), flush=True)
    print(json.dumps({"type": "step", "name": "done", "title": "完成",
                      "ok": True, "detail": "", "progress": 100.0}), flush=True)
    print(json.dumps({"type": "receipt", "ok": True, "action": "x",
                      "data": {"steps": 2}, "err": ""}), flush=True)
    sys.exit(0)
if mode == "noreceipt":
    print("不是 JSON 的旁路行", flush=True)
    sys.stderr.write("boom on stderr\\n")
    sys.exit(1)
if mode == "failreceipt":
    print(json.dumps({"type": "receipt", "ok": False, "action": "x",
                      "data": {}, "err": "UGR 计算：控件没找到"}), flush=True)
    sys.exit(1)
if mode == "hang":
    # 模拟真机卡死：进度停在 pos-write，中止原因只写到 stderr，然后睡死等看门狗杀
    print(json.dumps({"type": "step", "name": "p22.pos-write", "title": "写坐标",
                      "ok": True, "detail": "", "progress": 78.0}), flush=True)
    sys.stderr.write("落灯超预算 426s，已终止（tree）\\n")
    sys.stderr.flush()
    import time
    time.sleep(30)
    sys.exit(0)
'''


def _load_core(tmp_path, monkeypatch, mode_ok_runner: bool = True):
    """造一个假 dc 仓（scripts/real_action.py 按 mode 发 JSONL），fresh-load core。"""
    repo = tmp_path / "dc"
    (repo / "scripts").mkdir(parents=True)
    # runner 的 argv 形态与真 runner一致；mode 由 GUANGSHU_FAKE_MODE 环境变量注入
    (repo / "scripts" / "real_action.py").write_text(
        FAKE_RUNNER.replace('mode = sys.argv[1]',
                            'mode = __import__("os").environ.get("GUANGSHU_FAKE_MODE", "ok")')
        if mode_ok_runner else "raise SystemExit(0)\n",
        encoding="utf-8")
    monkeypatch.setenv("GUANGSHU_REPO", str(repo))
    spec = importlib.util.spec_from_file_location("core_stream_test", STANDALONE / "core.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_run_real_streams_steps_and_receipt(tmp_path, monkeypatch) -> None:
    """正常路：on_step 收到逐步 JSON（带 progress），返回 receipt；旁路行不致误判。"""
    core = _load_core(tmp_path, monkeypatch)
    monkeypatch.setenv("GUANGSHU_FAKE_MODE", "ok")
    got = []
    r = core.run_real("import_stf", {"stf": "/tmp/x.stf"}, on_step=got.append, timeout=30)
    assert r["ok"] is True, r
    assert r["receipt"]["data"] == {"steps": 2}
    assert [s["name"] for s in got] == ["attach", "done"]
    assert got[0]["progress"] == 40.0 and got[1]["progress"] == 100.0


def test_run_real_no_receipt_is_human_error(tmp_path, monkeypatch) -> None:
    """runner 咳血没给回执 → ok=False 且 err 带退出码与 stderr 尾行，不甩栈。"""
    core = _load_core(tmp_path, monkeypatch)
    monkeypatch.setenv("GUANGSHU_FAKE_MODE", "noreceipt")
    r = core.run_real("ugr", {}, timeout=30)
    assert r["ok"] is False
    assert "没给回执" in r["err"] and "boom on stderr" in r["err"]
    assert "Traceback" not in r["err"]


def test_run_real_timeout_keeps_stderr_tail(tmp_path, monkeypatch) -> None:
    """超时回执必须带 stderr 尾。

    runner 的真实中止原因（含「落灯超预算 N s」）只写在 stderr 里；此前的超时分支
    直接 return，把已经读到的 stderr 丢了，事后查不到「预算有没有触发、杀了什么」。
    本条锁住：超时回执里能看见 stderr 原文。
    """
    core = _load_core(tmp_path, monkeypatch)
    monkeypatch.setenv("GUANGSHU_FAKE_MODE", "hang")
    r = core.run_real("place_luminaires", {}, timeout=1)
    assert r["ok"] is False
    assert "真机动作超时" in r["err"], r["err"]
    assert "落灯超预算" in r["err"], r["err"]


def test_run_real_false_receipt_propagates_err(tmp_path, monkeypatch) -> None:
    core = _load_core(tmp_path, monkeypatch)
    monkeypatch.setenv("GUANGSHU_FAKE_MODE", "failreceipt")
    r = core.run_real("ugr", {}, timeout=30)
    assert r["ok"] is False
    assert r["err"] == "UGR 计算：控件没找到"


def test_run_real_missing_runner_points_to_repo(tmp_path, monkeypatch) -> None:
    """缺 runner（仓指错/老版 dc）→ err 指路 --repo/GUANGSHU_REPO。"""
    repo = tmp_path / "empty_dc"
    repo.mkdir()
    monkeypatch.setenv("GUANGSHU_REPO", str(repo))
    spec = importlib.util.spec_from_file_location("core_stream_test2", STANDALONE / "core.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    r = mod.run_real("import_stf", {"stf": "x"}, timeout=10)
    assert r["ok"] is False
    assert "找不到真机 runner" in r["err"] and "GUANGSHU_REPO" in r["err"]


# ---------------------------------------------------------------- app_real
def _platform_root() -> Path:
    """平台仓根：显式 GUANGSHU_OPTIFLOW → 同级相对检出 → 没有就人话 skip。

    不写死本机绝对路径（core.py 同款纪律：写死路径在别人机器上只会误导，
    Windows 侧跑同一份测试会因 Mac 路径不存在而误报失败）。
    """
    env = os.environ.get("GUANGSHU_OPTIFLOW")
    for cand in ([Path(env)] if env else []) + [
        HERE.parent / "dialux-compiler-received" / "optiflow",
        HERE.parent / "optiflow",
    ]:
        if (cand / "src" / "optiflow").is_dir():
            return cand
    pytest.skip("缺 optiflow 平台仓：设 GUANGSHU_OPTIFLOW 指向仓根（含 src/optiflow）")
    raise AssertionError("unreachable")                      # skip 后补位，满足返回类型


@pytest.fixture(scope="module")
def app_real_mod():
    opt_root = _platform_root()
    os.environ.setdefault("GUANGSHU_OPTIFLOW", str(opt_root))
    dc = HERE.parent / "dialux-compiler-received" / "dialux-compiler"
    if dc.is_dir():
        os.environ.setdefault("GUANGSHU_REPO", str(dc))      # 相对检出才兜底，否则交给守卫
    if str(opt_root / "src") not in sys.path:
        sys.path.append(str(opt_root / "src"))       # 等价 app_tk.ensure_optiflow（平台可 import）
    if str(STANDALONE) not in sys.path:
        sys.path.insert(0, str(STANDALONE))
    spec = importlib.util.spec_from_file_location("app_real_test", STANDALONE / "app_real.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_six_real_actions_registered(app_real_mod) -> None:
    from optiflow.commands import list_commands
    ids = {c["id"] for c in list_commands()}
    for hid in ("dialux.real.import_stf", "dialux.real.place_luminaires",
                "dialux.real.replace_luminaires", "dialux.real.place_furniture",
                "dialux.real.ugr", "dialux.real.export_report"):
        assert hid in ids, hid


def test_non_windows_guard_is_human(app_real_mod) -> None:
    """Mac 上调五个真机动作 → 全部 RuntimeError 人话（平台守卫先于任何子进程）。"""
    if sys.platform == "win32":
        pytest.skip("本条只在非 Windows 验证守卫文案")
    cases = [
        ("dialux.real.import_stf", {"stf": "/tmp/x.stf"}),
        ("dialux.real.place_luminaires", {"ies": "/tmp/x.ies"}),
        ("dialux.real.replace_luminaires", {"ies": "/tmp/x.ies",
                                             "source_prototype": "OLD"}),
        ("dialux.real.place_furniture", {"furniture": {"id": "t", "bbox": [0, 0, 1, 1],
                                                        "height_m": 0.5}}),
        ("dialux.real.ugr", {}),
        ("dialux.real.export_report", {"pdf": "/tmp/x.pdf"}),
    ]
    from optiflow.commands import call
    for hid, params in cases:
        with pytest.raises(RuntimeError, match="真机链只在 Windows 跑"):
            call(hid, params)


def test_unknown_param_still_rejected_by_registry(app_real_mod) -> None:
    """守卫不绕过注册表参数校验：多给参数照旧报错（契约不因真机而松）。"""
    from optiflow.commands import CommandError, call
    with pytest.raises(CommandError, match="不认识参数"):
        call("dialux.real.import_stf", {"stf": "/tmp/x.stf", "nope": 1})
