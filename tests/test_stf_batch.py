# -*- coding: utf-8 -*-
"""D1 契约：STF 灯名按型号复用 + 按方案批量换型（不点画布、不自动布灯）。

钉住四件事：
1. 灯名只表达型号：同类型灯共用一个名字 → DIALux 里原型数 == 型号数；
2. 改名不丢回溯：`stf_luminaires.json` 保「名字 ↔ 原符号 ↔ 坐标」；
3. 批量换型一个型号一次调用（动作数 == 型号数，不是灯数）；
4. 有方案时自动布灯必须被拒——它会把补灯图给的坐标覆盖掉。
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402

POINT_MODEL = "NPTLED351"
LINEAR_MODEL = "LEDPanelRc"


def _ir(n_point: int = 16, n_linear: int = 12, *,
        space_id: str = "sp-208", space_name: str = "208会议室") -> dict:
    """28 盏：16 个 CIRCLE-r7.6 与 12 个 RECT-1555，坐标故意带 4 位小数。"""
    lums = [{"kind": "point", "symbol": f"CIRCLE-r7.6-{i}",
             "x": round(1 + i * 0.5, 6), "y": 7.091234, "z": 3.98}
            for i in range(n_point)]
    lums += [{"kind": "linear", "symbol": f"RECT-1555-{i}" ,
              "x": round(0.9455 + i * 0.6, 6), "y": 8.5, "z": 3.98}
             for i in range(n_linear)]
    return {"storeys": [{"spaces": [{
        "id": space_id, "name": space_name,
        "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]],
        "luminaires": lums,
    }]}]}


def _plan(space_name: str = "208会议室", *, ies_point: str = "p.ies",
          ies_linear: str = "l.ies") -> dict:
    return {"kind": "lamp_plan", "total_count": 28, "groups": [
        {"id": f"sp-208|CIRCLE-r7.6|point", "space": space_name,
         "symbol": "CIRCLE-r7.6", "kind": "point", "count": 16,
         "sku": "sku-point", "model": POINT_MODEL,
         "ies_path": ies_point, "ies_sha256": ""},
        {"id": f"sp-208|RECT-1555|linear", "space": space_name,
         "symbol": "RECT-1555", "kind": "linear", "count": 12,
         "sku": "sku-linear", "model": LINEAR_MODEL,
         "ies_path": ies_linear, "ies_sha256": ""},
    ]}


def _lum_names(stf_text: str) -> list[str]:
    out = []
    for line in stf_text.splitlines():
        if line.startswith("Lum") and ".Pos" not in line and ".Rot" not in line:
            out.append(line.split("=", 1)[1])
    return out


def _write(tmp: Path, name: str, data) -> Path:
    p = tmp / name
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


# ---------------------------------------------------------------- 1) 灯名
def test_same_symbol_type_shares_one_name() -> None:
    """28 盏只有 2 个名字：逐盏唯一的名字会让 DIALux 生成 28 个原型。"""
    trace: list[dict] = []
    stf = core.build_stf_rooms(core.stf_rooms_from_ir(_ir()), trace=trace)
    names = _lum_names(stf)
    assert len(names) == 28, "灯行数不能变：改的只是名字，不是灯"
    assert len(set(names)) == 2, f"期望 2 类名字，实际 {sorted(set(names))}"
    assert set(names) == {"GS_SRC_CIRCLE-r7.6", "GS_SRC_RECT-1555"}
    assert "NrLums=28" in stf
    assert len(trace) == 28
    assert {t["symbol"] for t in trace} >= {"CIRCLE-r7.6-0", "RECT-1555-0"}


def test_luminaire_coordinates_keep_sub_mm_precision() -> None:
    """判据是「与图纸逐位一致」（<1 mm）；3 位有效数字会把它抹掉。"""
    ir = _ir(1, 0)
    ir["storeys"][0]["spaces"][0]["luminaires"][0]["x"] = 1.234567
    stf = core.build_stf_rooms(core.stf_rooms_from_ir(ir))
    assert "Lum1.Pos=1.2346 7.0912 3.98" in stf


def test_plan_models_become_the_luminaire_names() -> None:
    plan = _plan()
    models = core._lamp_plan_models_from(plan)
    trace: list[dict] = []
    stf = core.build_stf_rooms(core.stf_rooms_from_ir(_ir(), models), trace=trace)
    assert set(_lum_names(stf)) == {core.lum_name_for({"model": POINT_MODEL}),
                                     core.lum_name_for({"model": LINEAR_MODEL})}
    assert {t["model"] for t in trace} == {POINT_MODEL, LINEAR_MODEL}
    assert all(t["model"] for t in trace), "有方案时每盏都该配到型号"


def test_plan_from_disk_is_keyed_by_space_id_or_name(tmp_path: Path) -> None:
    """IR 用 id、方案用显示名——两种键都要认，否则方案永远配不上。"""
    _write(tmp_path, "lamp_plan.json", _plan(space_name="208会议室"))
    by_name = core._lamp_plan_models(tmp_path)
    assert by_name[("208会议室", "CIRCLE-r7.6", "point")] == POINT_MODEL
    assert core._lamp_model_of({"symbol": "CIRCLE-r7.6-3", "kind": "point"},
                              {"id": "sp-208", "name": "208会议室"}, by_name) == POINT_MODEL


def test_no_plan_still_never_falls_back_to_per_lamp_names() -> None:
    """没选灯也不能退回逐盏唯一：那样批量能力在源头就不成立。"""
    trace: list[dict] = []
    stf = core.build_stf_rooms(core.stf_rooms_from_ir(_ir(), {}), trace=trace)
    assert len(set(_lum_names(stf))) == 2
    assert all(t["model"] == "" for t in trace)


def test_lum_name_is_safe_for_stf_value() -> None:
    assert core.lum_name_for({"model": "NVC NPN4503 55W"}) == "GS_SRC_NVC_NPN4503_55W"
    assert len(core.lum_name_for({"model": "x" * 200})) == 48
    assert core.lum_name_for({"model": "A"}).startswith("GS_SRC_")
    assert core.lum_symbol_base("CIRCLE-r7.6-27") == "CIRCLE-r7.6"


def test_make_inputs_writes_stf_and_trace_with_model_names(monkeypatch, tmp_path: Path) -> None:
    """接线：方案在 run 的 artifacts 里 → STF 灯名是型号、回溯表落盘、回执给 prototypes。"""
    ir_p = tmp_path / "ir.json"
    ir_p.write_text(json.dumps(_ir(), ensure_ascii=False), encoding="utf-8")
    _write(tmp_path, "lamp_plan.json", _plan())
    # 家具那两步是 subprocess，这里不跑；STF 的语义必须能单测。
    monkeypatch.setattr(core, "_run", lambda args, timeout=900: {"code": 0, "out": "", "err": ""})

    r = core.make_inputs(str(ir_p), tmp_path)
    assert r["prototypes"] == 2
    expect_point = core.lum_name_for({"model": POINT_MODEL})
    expect_linear = core.lum_name_for({"model": LINEAR_MODEL})
    assert set(r["lamp_names"]) == {expect_point, expect_linear}
    trace = json.loads((tmp_path / "stf_luminaires.json").read_text(encoding="utf-8"))
    assert trace["model_missing"] == 0
    assert set(trace["models"]) == {POINT_MODEL, LINEAR_MODEL}
    assert len(trace["lamps"]) == 28
    stf = (tmp_path / "room.stf").read_text(encoding="utf-8")
    assert f"Lum1={expect_point}" in stf
    assert f"Lum17={expect_linear}" in stf


# ---------------------------------------------------------------- 2) 批量换型
def _stub_artifacts(monkeypatch, tmp_path: Path, *, plan: dict | None, trace: dict | None):
    plan_p = _write(tmp_path, "lamp_plan.json", plan) if plan else tmp_path / "lamp_plan.json"
    trace_p = _write(tmp_path, "stf_luminaires.json", trace) if trace else tmp_path / "stf_luminaires.json"
    monkeypatch.setattr(app, "_run_artifact_file",
                        lambda rid, name: {"lamp_plan.json": plan_p,
                                            "stf_luminaires.json": trace_p}.get(name, tmp_path / name))
    monkeypatch.setattr(app, "_project_evo", lambda rid: None)


def _trace_of(ir: dict, models: dict) -> dict:
    trace: list[dict] = []
    core.build_stf_rooms(core.stf_rooms_from_ir(ir, models), trace=trace)
    return {"lamps": trace, "models": sorted({t["model"] for t in trace if t["model"]})}


def test_replace_calls_once_per_model_not_per_lamp(monkeypatch, tmp_path: Path) -> None:
    models = core._lamp_plan_models_from(_plan())
    _stub_artifacts(monkeypatch, tmp_path, plan=_plan(), trace=_trace_of(_ir(), models))
    calls: list[tuple] = []

    def _fake(cmd: str, params: dict):
        calls.append((cmd, params))
        return {"ok": True, "steps": [{"name": "rep-done", "ok": True}]}

    monkeypatch.setattr(app, "_registry_call", _fake)
    res = app._replace_from_plan("rid", evo=None, ensure_import=False)

    assert [c[0] for c in calls] == ["dialux.real.replace_luminaires"] * 2, calls
    assert [c[1]["prototype_name"] for c in calls] == [POINT_MODEL, LINEAR_MODEL]
    # 源原型必须就是 STF 里的灯名（否则 DIALux 里找不到可换的类型）
    assert [c[1]["source_prototype"] for c in calls] == [
        core.lum_name_for({"model": POINT_MODEL}),
        core.lum_name_for({"model": LINEAR_MODEL})]
    assert [c[1]["scope"] for c in calls] == ["all", "all"]
    assert res["models"] == 2 and res["expected"] == {"elements": 28, "prototypes": 2}
    assert res["verdict"] == "未验" and res["ok"] is True


def test_replace_refuses_when_stf_names_are_not_models(monkeypatch, tmp_path: Path) -> None:
    trace = _trace_of(_ir(), {})          # 没方案 → 灯名是图纸符号
    _stub_artifacts(monkeypatch, tmp_path, plan=_plan(), trace=trace)
    monkeypatch.setattr(app, "_registry_call", lambda *a, **k: pytest.fail("不该调用真机"))
    with pytest.raises(ValueError) as e:
        app._replace_from_plan("rid", evo=None, ensure_import=False)
    assert "型号" in str(e.value) and "生成 DIALux 输入" in str(e.value)


def test_replace_refuses_when_counts_drift(monkeypatch, tmp_path: Path) -> None:
    models = core._lamp_plan_models_from(_plan())
    trace = _trace_of(_ir(), models)
    trace["lamps"] = trace["lamps"][:-1]        # 少一盏：图纸改过没重跑输入
    _stub_artifacts(monkeypatch, tmp_path, plan=_plan(), trace=trace)
    monkeypatch.setattr(app, "_registry_call", lambda *a, **k: pytest.fail("不该调用真机"))
    with pytest.raises(ValueError) as e:
        app._replace_from_plan("rid", evo=None, ensure_import=False)
    assert "对不上" in str(e.value)


def test_replace_requires_a_plan(monkeypatch, tmp_path: Path) -> None:
    _stub_artifacts(monkeypatch, tmp_path, plan=None, trace=None)
    with pytest.raises(ValueError) as e:
        app._replace_from_plan("rid", evo=None, ensure_import=False)
    assert "落灯方案" in str(e.value)


def test_replace_refuses_models_that_clean_to_the_same_name(monkeypatch, tmp_path: Path) -> None:
    """`NPT LED351` 与 `NPT_LED351` 清洗后同名 → 同一个原型；第二次换型会找不到源类型。"""
    plan = _plan()
    plan["groups"][0]["model"] = "NPT LED351"
    plan["groups"][1]["model"] = "NPT_LED351"
    models = core._lamp_plan_models_from(plan)
    trace = _trace_of(_ir(), models)
    _stub_artifacts(monkeypatch, tmp_path, plan=plan, trace=trace)
    monkeypatch.setattr(app, "_registry_call", lambda *a, **k: pytest.fail("不该调用真机"))
    with pytest.raises(ValueError) as e:
        app._replace_from_plan("rid", evo=None, ensure_import=False)
    assert "重名" in str(e.value)


# ---------------------------------------------------------------- 3) 终态证据
def test_evo_counts_reads_step_without_dialux(tmp_path: Path) -> None:
    evo = tmp_path / "room.evo"
    step = ("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n"
            "#1=LuminaireElement('a');\n#2=LuminaireElement('b');\n"
            "#3=LuminairePrototype('p');\nENDSEC;\nEND-ISO-10303-21;\n")
    with zipfile.ZipFile(evo, "w") as z:
        z.writestr("Project/ProjectData/ProjectData.dat", step)
    assert app._evo_counts(str(evo)) == {"elements": 2, "prototypes": 1}
    assert app._evo_counts(str(tmp_path / "nope.evo")) is None


# ---------------------------------------------------------------- 4) 堵自动布灯
def test_auto_layout_is_refused_when_a_plan_exists(monkeypatch, tmp_path: Path) -> None:
    plan_p = _write(tmp_path, "lamp_plan.json", _plan())
    monkeypatch.setattr(app, "_run_artifact_file",
                        lambda rid, name: plan_p if name == "lamp_plan.json" else tmp_path / name)
    with pytest.raises(ValueError) as e:
        app._start_real_job("place_luminaires", {"ies": "x.ies"})
    assert "自动布灯" in str(e.value) and "坐标" in str(e.value)


def test_auto_layout_still_allowed_without_plan(monkeypatch, tmp_path: Path) -> None:
    """没有落灯方案（算法灯位）时，按空间排布仍是合法路径。"""
    monkeypatch.setattr(app, "_run_artifact_file", lambda rid, name: tmp_path / name)
    started: list[str] = []
    monkeypatch.setattr(app, "_reserve_real", lambda *a, **k: started.append("reserved") or "rid")
    monkeypatch.setattr(app.threading, "Thread",
                        lambda **kw: type("T", (), {"start": lambda self: None})())
    assert app._start_real_job("place_luminaires", {"ies": "x.ies"}) == "rid"
    assert started == ["reserved"]


def test_group_place_uses_the_plan(monkeypatch, tmp_path: Path) -> None:
    plan_p = _write(tmp_path, "lamp_plan.json", _plan())
    monkeypatch.setattr(app, "_run_artifact_file",
                        lambda rid, name: plan_p if name == "lamp_plan.json" else tmp_path / name)
    sentinel = {"ok": True, "models": 2, "verdict": "批量换型（正确终态）"}
    monkeypatch.setattr(app, "_replace_from_plan", lambda rid, **kw: sentinel)
    monkeypatch.setattr(app, "_registry_call", lambda *a, **k: pytest.fail("不该逐盏落灯"))
    assert app._run_group_action("place", {"run_id": "rid"}) is sentinel


def test_import_stf_defaults_to_this_runs_stf(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(app, "_run_artifact_file",
                        lambda rid, name: tmp_path / name)
    with pytest.raises(ValueError) as e:
        app._start_real_job("import_stf", {})
    assert "STF" in str(e.value)


def test_plan_endpoint_is_wired_before_the_generic_real_route() -> None:
    """复合动作单开入口（与 readout 同形），且必须排在 `/api/real/` 通配之前。"""
    src = "\n".join((STANDALONE / _n).read_text(encoding="utf-8") for _n in ["app.py", "app_http.py", "app_pipeline.py", "app_real_plan.py", "app_lamps.py", "app_real_jobs.py", "app_deliver.py", "app_handoff.py", "app_photometry.py"])
    plan_at = src.index('"/api/real/replace_from_plan"')
    generic_at = src.index('self.path.startswith("/api/real/")')
    assert plan_at < generic_at
    assert "_start_plan_job" in src and "_run_plan_job" in src


def test_plan_job_does_not_claim_a_platform_command() -> None:
    """换型是壳的编排，不是平台新命令——白名单里不该出现它。"""
    assert "replace_from_plan" not in app._REAL_ACTIONS


def test_plan_job_pins_paths_before_reserving(monkeypatch, tmp_path: Path) -> None:
    """方案 / 回溯表 / 工程路径在占真机前定死。

    `_reserve_real` 可能因原 run 已终态而新开一次运行；到那时再按新 run 找方案
    就会「200 之后报找不到方案」。所以路径必须随 body 传下去。
    """
    plan = _write(tmp_path, "lamp_plan.json", _plan())
    _write(tmp_path, "stf_luminaires.json", _trace_of(_ir(), core._lamp_plan_models_from(_plan())))
    monkeypatch.setattr(app, "_run_artifact_file",
                        lambda rid, name: plan if name == "lamp_plan.json" else tmp_path / name)
    monkeypatch.setattr(app, "_project_evo", lambda rid: str(tmp_path / "room.evo"))
    seen: dict = {}

    def _fake_reserve(kind, body, action):
        seen.update(kind=kind, body=dict(body), action=action)
        return "rid-new"

    monkeypatch.setattr(app, "_reserve_real", _fake_reserve)
    monkeypatch.setattr(app.threading, "Thread",
                        lambda **kw: type("T", (), {"start": lambda self: None})())
    assert app._start_plan_job({"run_id": "old"}) == "rid-new"
    assert seen["body"]["plan_path"] == str(plan)
    assert seen["body"]["evo"].endswith("room.evo")


def test_ui_keeps_parse_run_id_for_plan_and_inputs() -> None:
    """解析后的 run_id 必须单独记住：RUN.job 是运行区 job，不是解析那次运行。

    否则 lamp_plan.json 落 A run、STF 落 work/ 或 B run，按型号换型读不到方案。
    """
    src = (STANDALONE / "ui_src" / "app.js").read_text(encoding="utf-8")
    assert "let LAST_RUN" in src
    assert "if (r.run_id) LAST_RUN = r.run_id" in src       # 解析与一条龙两处
    assert src.count("if (r.run_id) LAST_RUN = r.run_id") >= 2
    assert "run_id: LAST_RUN || RUN.job || null" in src     # 生成输入
    assert "const rid = LAST_RUN || RUN.job" in src         # 方案与批量换型


def test_inputs_reuses_latest_plan_when_run_has_none(tmp_path: Path, monkeypatch) -> None:
    """方案落在 work/ 而生成输入另开 run 时，STF 仍要读得到型号名。

    现场：用户先生成方案（落 work/），再点生成输入（新 run 的 artifacts/ 没方案），
    stf_luminaires.json 的模型全空，换型失败。这里钉住「搬到本 run」这条兜底。
    """
    import io
    import contextlib

    # 临时把 core.WORK 指到 tmp，避免碰真实 work/
    plan = _write(tmp_path, "lamp_plan.json", _plan())
    _write(tmp_path, "stf_luminaires.json", {"lamps": [], "models": []})
    monkeypatch.setattr(app, "WORK", tmp_path)
    out = tmp_path / "newrun" / "artifacts"
    out.mkdir(parents=True)

    r = app._ensure_lamp_plan_for_inputs({}, out)
    assert r["ok"] is True
    assert (out / "lamp_plan.json").read_bytes() == plan.read_bytes()
    assert (out / "stf_luminaires.json").is_file()
    assert r["copied"] == ["lamp_plan.json", "stf_luminaires.json"]


def test_inputs_without_any_plan_says_so(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app, "WORK", tmp_path / "empty")
    (tmp_path / "empty").mkdir()
    out = tmp_path / "newrun" / "artifacts"
    out.mkdir(parents=True)
    assert app._ensure_lamp_plan_for_inputs({}, out)["ok"] is False


def test_start_plan_job_recovers_latest_plan_and_trace_after_refresh(monkeypatch, tmp_path: Path) -> None:
    """刷新页面会丢 LAST_RUN；后端要自己找最近一次方案/回溯表，不能误判旧 work/。"""
    # work/ 里是旧表（图纸符号命名），runs/<id>/artifacts 里是新表（型号名）
    old_work = tmp_path / "work"
    old_work.mkdir()
    plan = _write(old_work, "lamp_plan.json", _plan())
    _write(old_work, "stf_luminaires.json", {"lamps": [], "models": [], "model_missing": 28})
    recent = tmp_path / "runs" / "run-new" / "artifacts"
    recent.mkdir(parents=True)
    new_models = [g["model"] for g in _plan()["groups"]]
    (recent / "lamp_plan.json").write_text(
        json.dumps({"kind": "lamp_plan", "total_count": len(new_models),
                    "groups": [{"model": m, "sku": m, "count": 1} for m in new_models]},
                   ensure_ascii=False),
        encoding="utf-8")
    (recent / "stf_luminaires.json").write_text(
        json.dumps({"lamps": [{"model": m} for m in new_models], "models": new_models}, ensure_ascii=False),
        encoding="utf-8")
    monkeypatch.setattr(app, "WORK", old_work)
    monkeypatch.setattr(app, "_run_artifact_file",
                        lambda rid, name: old_work / name)
    monkeypatch.setattr(app.threading, "Thread",
                        lambda **kw: type("T", (), {"start": lambda self: None})())
# 用真实实现按 mtime 选最近的同源配对：work/ 是旧表，runs/* 是带型号的新表。
    captured: dict = {}
    real_reserve = lambda kind, body, action: captured.update(body) or "rid"
    monkeypatch.setattr(app, "_reserve_real", real_reserve)
    app._start_plan_job({})
    assert captured["plan_path"] == str(recent / "lamp_plan.json")
    assert captured["trace_path"] == str(recent / "stf_luminaires.json")


def test_batch_sends_evo_path_from_the_form() -> None:
    """启动 DIALux 是另一次 run；换型必须把界面填的 .evo 直接带过去。"""
    src = (STANDALONE / "ui_src" / "app.js").read_text(encoding="utf-8")
    assert "const evo = ($('evo')?.value || '').trim();" in src
    assert "if (evo) payload.evo = evo;" in src


def test_replace_passes_source_count_and_assume_selected(monkeypatch, tmp_path: Path) -> None:
    """DIALux 自己命名占位原型（点灯位 N + 盏数），所以要把盏数带下去；
    手动兜底要把 assume_selected 透传到驱动。"""
    models = core._lamp_plan_models_from(_plan())
    _stub_artifacts(monkeypatch, tmp_path, plan=_plan(), trace=_trace_of(_ir(), models))
    calls: list[dict] = []
    monkeypatch.setattr(app, "_registry_call",
                        lambda cmd, params: calls.append(params) or {"ok": True, "steps": []})
    app._replace_from_plan("rid", evo=None, ensure_import=False, assume_selected=True)
    assert [c["source_count"] for c in calls] == [16, 12]
    assert all(c["assume_selected"] is True for c in calls)
    # DIALux 占位原型按「占位符 1/2」序号命名，型号名对不上；按序号匹配。
    assert [c["source_ordinal"] for c in calls] == [1, 2]


def test_tour_covers_batch_replacement() -> None:
    """新手指引不能停在旧四步：真机批量换型现在在主航道上，且不阻塞首屏。"""
    src = (STANDALONE / "ui_src" / "index.html").read_text(encoding="utf-8")
    js = (STANDALONE / "ui_src" / "app.js").read_text(encoding="utf-8")
    assert "光枢三步速查" in src
    assert "按型号批量换型" in src
    assert "按坐标落灯" in src
    # v0.11.1：三步工作台 + 分裂按钮收敛，旧坐标落灯收进 Step 2 下拉菜单，首启不自动弹 tour
    assert 'id="pane-step1"' in src and 'id="pane-step2"' in src and 'id="pane-step3"' in src
    assert 'id="split-s1"' in src and 'id="split-s2"' in src and 'id="split-s3"' in src
    assert 'id="welcome-bar"' in src and 'id="welcome-demo"' in src
    assert "if (!localStorage.getItem(TOUR_KEY)) tour.hidden = false" not in js


def test_replace_auto_launches_empty_dialux_and_imports_stf(monkeypatch, tmp_path: Path) -> None:
    """没开 DIALux 且没填 .evo 时，按方案换型要自动空白启动 DIALux → 导入 STF 建 room.evo → 换型。"""
    models = core._lamp_plan_models_from(_plan())
    _stub_artifacts(monkeypatch, tmp_path, plan=_plan(), trace=_trace_of(_ir(), models))
    stf = tmp_path / "room.stf"
    stf.write_text("[VERSION]\n1.0\n", encoding="utf-8")
    evo = tmp_path / "room.evo"
    step = ("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n"
            + "".join(f"#{i}=LuminaireElement('x');\n" for i in range(1, 29))
            + "#99=LuminairePrototype('p1');\n#100=LuminairePrototype('p2');\n"
            + "ENDSEC;\nEND-ISO-10303-21;\n")
    with zipfile.ZipFile(evo, "w") as z:
        z.writestr("Project/ProjectData/ProjectData.dat", step)

    monkeypatch.setattr(app, "_dialux_pids", lambda: [])
    calls: list[tuple[str, dict]] = []

    def _fake(cmd: str, params: dict):
        calls.append((cmd, params))
        return {"ok": True, "steps": [{"name": "ok", "ok": True}]}

    monkeypatch.setattr(app, "_registry_call", _fake)
    res = app._replace_from_plan("rid", evo=None, ensure_import=True)
    assert calls[0] == ("dialux.real.launch_dialux", {"evo": ""})
    assert calls[1] == ("dialux.real.import_stf", {"stf": str(stf)})
    assert [c[0] for c in calls[2:]] == ["dialux.real.replace_luminaires"] * 2
    assert res["auto_launched"] is True
    assert res["evo"] == str(evo)
    assert res["verdict"] == "批量换型（正确终态）"


def test_start_plan_job_refreshes_stf_when_plan_exists_but_trace_is_stale(monkeypatch, tmp_path: Path) -> None:
    """已生成 lamp_plan.json 但用户没回第 1 步重跑输入时，_start_plan_job 自动刷新 STF 与回溯表。"""
    art = tmp_path / "runs" / "rid-1" / "artifacts"
    art.mkdir(parents=True)
    ir_p = art / "ir.json"
    ir_p.write_text("{}", encoding="utf-8")
    plan_data = _plan()
    plan_data["ir"] = str(ir_p)
    _write(art, "lamp_plan.json", plan_data)
    _write(art, "stf_luminaires.json", {"lamps": [], "models": []})
    (art / "room.stf").write_text("old", encoding="utf-8")

    monkeypatch.setattr(app, "_run_artifact_file", lambda rid, name: art / name)
    monkeypatch.setattr(app, "_project_evo", lambda rid: None)
    monkeypatch.setattr(app.threading, "Thread",
                        lambda **kw: type("T", (), {"start": lambda self: None})())
    refreshed: list[tuple[str, dict]] = []

    def _fake_reg(cmd: str, params: dict):
        refreshed.append((cmd, params))
        if cmd == "dialux.inputs":
            models = app._plan_models(_plan())
            _write(art, "stf_luminaires.json", {"lamps": [{"model": m} for m in models], "models": models})
        return {"ok": True}

    monkeypatch.setattr(app, "_registry_call", _fake_reg)
    captured: dict = {}
    monkeypatch.setattr(app, "_reserve_real", lambda kind, body, action: captured.update(body) or "rid-real")
    assert app._start_plan_job({"run_id": "rid-1"}) == "rid-real"
    assert refreshed and refreshed[0][0] == "dialux.inputs"
    assert refreshed[0][1] == {"ir": str(ir_p), "out_dir": str(art)}
    assert captured["stf_path"] == str(art / "room.stf")


