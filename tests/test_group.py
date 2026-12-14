# -*- coding: utf-8 -*-
"""配置组契约：行动表、切片、体检三态。

钉住三件事（对应 group.py 抬头的三条口径）：
1. 从第 N 步开始是**切片**——跳过的不重放、不标 done；
2. `need` 只依赖事实，不同行动之间不互相依赖（否则从中间接入就没意义）；
3. 验不了的只给 warn，不冒充 ok。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
sys.path.insert(0, str(STANDALONE))

import group as G  # noqa: E402


def test_every_action_covers_the_whole_chain() -> None:
    """七个行动，顺序就是跑的顺序；少一个或重一个都要当场红。"""
    assert [a.id for a in G.ACTIONS] == [
        "parse", "inputs", "launch", "import", "place", "readout", "deliver"]


def test_needs_are_facts_not_steps() -> None:
    """`need` 里不许出现行动 id——那会退回"必须先跑上一步"，从中间接入就假了。"""
    ids = set(G.ACTION_IDS)
    for a in G.ACTIONS:
        leaked = ids & set(a.need)
        assert not leaked, f"{a.id} 的 need 写了行动 id：{leaked}"
        for fact in a.need:
            assert fact in G.FACT_LABELS, f"{a.id} 依赖未登记的事实：{fact}"
        assert a.produces in G.FACT_LABELS, f"{a.id} 的产物未登记：{a.produces}"


def test_plan_from_middle_slices_the_tail() -> None:
    plan = G.planned("place")
    assert [a.id for a in plan] == ["place", "readout", "deliver"]


def test_skipped_reports_what_was_not_done() -> None:
    """跳过的必须能被列出来——回执要写"本次从哪接入"，不能装作整条跑过。"""
    assert [a.id for a in G.skipped("place")] == [
        "parse", "inputs", "launch", "import"]
    assert G.skipped(None) == []


def test_full_run_has_no_skips() -> None:
    assert len(G.planned(None)) == len(G.ACTIONS)
    assert G.skipped(None) == []


def test_unknown_entry_says_what_is_available() -> None:
    with pytest.raises(KeyError) as e:
        G.planned("place_luminaire")
    assert "place" in str(e.value)


def test_preflight_blocks_on_hard_missing() -> None:
    a = G.action("import")
    pf = G.preflight(a, {"dialux_ready": True, "ies": False})
    assert pf["ok"] is False
    assert pf["missing"] == ["ies"]
    sentence = G.describe_missing(a, pf["missing"])
    assert "灯型号" in sentence and a.hint in sentence


def test_preflight_warn_does_not_block() -> None:
    """`dialux_ready=None` = 进程在但工程加载没验；不拦，但结论必须是 warn。"""
    a = G.action("readout")
    pf = G.preflight(a, {"dialux_ready": None})
    assert pf["ok"] is True
    assert pf["checks"][0]["level"] == "warn"


def test_unverifiable_facts_never_claim_ok() -> None:
    """型号进没进目录、灯落没落位，当前机器验不了——只许 warn。"""
    for aid in ("import", "place"):
        pf = G.preflight(G.action(aid), {f: True for f in G.FACT_LABELS})
        for chk in pf["checks"]:
            if chk["fact"] in G.UNVERIFIABLE:
                assert chk["level"] == "warn", f"{aid} 把 {chk['fact']} 报成了 {chk['level']}"


def test_summarize_carries_entry_and_skips() -> None:
    plan, skip = G.planned("launch"), G.skipped("launch")
    s = G.summarize(plan, skip)
    assert s["entry"] == "launch"
    assert [x["id"] for x in s["skipped"]] == ["parse", "inputs"]


# ---------------------------------------------------------------- 接线
def test_group_endpoints_are_wired() -> None:
    src = "\n".join((STANDALONE / _n).read_text(encoding="utf-8") for _n in ["app.py", "app_http.py", "app_pipeline.py", "app_real_plan.py", "app_lamps.py", "app_real_jobs.py", "app_deliver.py", "app_handoff.py", "app_photometry.py"])
    assert '"/api/group"' in src
    assert '"/api/group/preflight"' in src
    assert '"/api/group/run"' in src
    assert "_start_group_job" in src


def test_unknown_entry_rejected_before_job_starts() -> None:
    import app
    with pytest.raises(KeyError):
        app._start_group_job({"from": "nope"})


def test_facts_never_claim_project_loaded(monkeypatch) -> None:
    """进程在只给 warn：2026-11-30 那次 120 秒就是被"进程在=就绪"坑的。"""
    import app
    monkeypatch.setattr(app, "_dialux_pids", lambda: [123])
    facts, details = app._group_facts({})
    assert facts["dialux_ready"] is None
    assert "没验" in details["dialux_ready"]


def test_facts_mark_missing_inputs_false(monkeypatch) -> None:
    import app
    monkeypatch.setattr(app, "_dialux_pids", lambda: [])
    facts, _ = app._group_facts({})
    for key in ("dxf", "evo", "ies"):
        assert facts[key] is False
    assert facts["dialux_ready"] is False

