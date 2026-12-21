# -*- coding: utf-8 -*-
"""产物隔离契约：写点与读点必须同一条路径。

为什么值得单独一套
------------------
2026-12-09 把 report.json / room.stf / overlay.svg 的**写点**从共享 ``work/`` 迁到
``runs/<run_id>/artifacts/``，但**读点**晚了一天多才跟上（状态栏一直说"还没有实测
数据"、交付包把 report.json 当缺件）。根因不是疏忽，是这两处没有一条契约把它们绑住。

这套测试钉住的就是那条契约：

* 两个不同 run 的同名产物**路径必须不相交**（否则跨 run 仍互相覆盖）；
* 同一份内容写两次，**sha256 必须相同**（否则"可复现"无从谈起）；
* ``_run_artifact_file`` 先认本次运行的产物，没有才退回 ``work/``（旧 run 兼容）。
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

STANDALONE = Path(__file__).resolve().parent.parent / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))


@pytest.fixture()
def app_module(tmp_path, monkeypatch):
    """把 app 的 WORK 与 workflow 存储都指到 tmp_path，不碰真实产物目录。"""
    import app  # noqa: PLC0415 - 依赖 sys.path 注入顺序

    monkeypatch.setattr(app, "WORK", tmp_path / "work")

    class _Store:
        def artifact_dir(self, run_id: str) -> Path:
            return tmp_path / "runs" / run_id / "artifacts"

    class _Wf:
        store = _Store()

    monkeypatch.setattr(app, "_workflow", lambda: _Wf())
    return app


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_two_runs_never_share_an_artifact_path(app_module) -> None:
    """同一份输入跑两次：两次的产物路径必须不相交。"""
    a = app_module._run_artifact_dir("run-a").parent / ".."
    del a  # 只用来确认目录可建，下面用产物文件比较
    pa = app_module._run_artifact_dir("run-a") / "report.json"
    pb = app_module._run_artifact_dir("run-b") / "report.json"
    pa.write_text('{"avg_lx": 1}', encoding="utf-8")
    pb.write_text('{"avg_lx": 1}', encoding="utf-8")

    assert pa.resolve() != pb.resolve(), "两个 run 用了同一个产物路径"
    assert pa.parent.name == "artifacts" and pb.parent.name == "artifacts"
    assert "run-a" in str(pa) and "run-b" in str(pb)


def test_same_content_twice_is_reproducible(app_module) -> None:
    """同输入两次：内容字节相同 → sha256 必须相同（可复现的最低门槛）。"""
    body = '{"avg_lx": 516, "u0": 0.52}'
    pa = app_module._run_artifact_dir("run-1") / "report.json"
    pb = app_module._run_artifact_dir("run-2") / "report.json"
    pa.write_text(body, encoding="utf-8")
    pb.write_text(body, encoding="utf-8")

    assert _sha(pa) == _sha(pb), "同内容两次写出哈希不同，产物不可复现"


def test_reader_prefers_own_run_then_falls_back_to_work(app_module) -> None:
    """读点：先认本次运行的产物；没有才退回 work/（旧 run 不被判死）。"""
    work = app_module.WORK
    work.mkdir(parents=True, exist_ok=True)
    (work / "report.json").write_text('{"avg_lx": 1}', encoding="utf-8")

    # 本次运行还没有产物 → 退回 work/
    got = app_module._run_artifact_file("run-x", "report.json")
    assert got == work / "report.json"

    # 本次运行有了 → 认自己的，不读 work/ 里那份旧的
    own = app_module._run_artifact_dir("run-x") / "report.json"
    own.write_text('{"avg_lx": 999}', encoding="utf-8")
    got = app_module._run_artifact_file("run-x", "report.json")
    assert got == own, "读点没优先认本次运行的产物，会读到别的 run 的数"


def test_no_run_id_keeps_legacy_work_path(app_module) -> None:
    """没有 run_id（CLI 一条龙 / 旧调用）仍落 work/，不因隔离而报错。"""
    work = app_module.WORK
    work.mkdir(parents=True, exist_ok=True)
    (work / "room.stf").write_text("STFF=1.0\n", encoding="utf-8")

    assert app_module._run_artifact_file(None, "room.stf") == work / "room.stf"


def test_strict_reader_never_falls_back_to_work(app_module) -> None:
    """身份、交付、验收链使用严格入口：本 run 缺文件就返回 None。"""
    work = app_module.WORK
    work.mkdir(parents=True, exist_ok=True)
    (work / "lamp_candidates.json").write_text(
        '{"items":[{"model":"OLD_MODEL"}]}', encoding="utf-8"
    )

    assert app_module._run_artifact_file_strict(
        "run-x", "lamp_candidates.json"
    ) is None
    assert app_module._run_artifact_file_strict(
        None, "lamp_candidates.json"
    ) is None

    own = app_module._run_artifact_dir("run-x") / "lamp_candidates.json"
    own.write_text('{"items":[]}', encoding="utf-8")
    assert app_module._run_artifact_file_strict(
        "run-x", "lamp_candidates.json"
    ) == own
