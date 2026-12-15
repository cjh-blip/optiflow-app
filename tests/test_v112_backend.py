# -*- coding: utf-8 -*-
"""v1.12.0 后端回归与契约测试（Task 1: 真实用户目录保留、scene3d/evaluate 照度统一、含家具示例暴露）。"""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STANDALONE = ROOT / "standalone"
if str(STANDALONE) not in sys.path:
    sys.path.insert(0, str(STANDALONE))

import app  # noqa: E402
import core  # noqa: E402


def _http_get(port: int, path: str) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}{path}", timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _http_post(port: int, path: str, body: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"content-type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _start_server(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(app, "TOKEN", "")
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    srv = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


# ------------------------------------------------------------------ 1. 打包态真实 UserProfile 保留

def test_frozen_child_env_preserves_real_profile_and_homedrive(monkeypatch, tmp_path: Path) -> None:
    """FROZEN=True 重写 USERPROFILE/HOME 到 BASE 时，必须保留真实用户目录给 DIALux 日志发现。"""
    base_dir = tmp_path / "GuangshuLocal"
    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "BASE", base_dir)
    monkeypatch.setenv("USERPROFILE", r"C:\Users\real_tester")
    monkeypatch.setenv("HOMEDRIVE", "C:")
    monkeypatch.setenv("HOMEPATH", r"\Users\real_tester")
    monkeypatch.delenv("GUANGSHU_REAL_USERPROFILE", raising=False)

    env = core.child_env()
    assert env["USERPROFILE"] == str(base_dir)
    assert env["HOME"] == str(base_dir)
    assert env["GUANGSHU_REAL_USERPROFILE"] == r"C:\Users\real_tester"
    assert env["HOMEDRIVE"] == "C:"
    assert env["HOMEPATH"] == r"\Users\real_tester"


def test_frozen_child_env_backfills_homedrive_homepath_when_missing(monkeypatch, tmp_path: Path) -> None:
    """若宿主环境缺 HOMEDRIVE/HOMEPATH，FROZEN=True 需从原 USERPROFILE 拆分回填。"""
    base_dir = tmp_path / "GuangshuLocal"
    monkeypatch.setattr(core, "FROZEN", True)
    monkeypatch.setattr(core, "BASE", base_dir)
    monkeypatch.setenv("USERPROFILE", r"D:\Users\demo_user")
    monkeypatch.delenv("HOMEDRIVE", raising=False)
    monkeypatch.delenv("HOMEPATH", raising=False)
    monkeypatch.delenv("GUANGSHU_REAL_USERPROFILE", raising=False)

    env = core.child_env()
    assert env["USERPROFILE"] == str(base_dir)
    assert env["GUANGSHU_REAL_USERPROFILE"] == r"D:\Users\demo_user"
    assert env["HOMEDRIVE"] == "D:"
    assert env["HOMEPATH"] == r"\Users\demo_user"


# ------------------------------------------------------------------ 2. 首页含家具示例暴露

def test_samples_expose_furniture_cases_circle_c_and_208(monkeypatch, tmp_path: Path) -> None:
    """/api/samples 必须暴露含家具样本：用例C_圆形含家具.dxf 与 208_真实工程回归，并保持默认样本兼容。"""
    srv, port = _start_server(monkeypatch, tmp_path)
    try:
        code, data = _http_get(port, "/api/samples")
    finally:
        srv.shutdown()
        srv.server_close()
        app._PLATFORM = None

    assert code == 200
    assert data["ok"] is True
    samples = data.get("samples") or []
    assert samples[0]["id"] == "demo_small_meeting"
    by_id = {s["id"]: s for s in samples}

    assert "case_c_circle_furniture" in by_id
    c_item = by_id["case_c_circle_furniture"]
    assert Path(c_item["dxf"]).is_file()
    assert Path(c_item["dxf"]).name == "用例C_圆形含家具.dxf"
    assert c_item["dxf_lum"] is None
    assert c_item["has_furniture"] is True

    assert "meeting_208_real_regression" in by_id
    r208 = by_id["meeting_208_real_regression"]
    assert Path(r208["dxf"]).is_file()
    assert r208["has_furniture"] is True
    assert r208["ceiling_height"] == pytest.approx(3.98)

    assert by_id["meeting_regular_300"]["has_furniture"] is False


# ------------------------------------------------------------------ 3. scene3d 与 photometry/evaluate 离线照度统一

def test_scene3d_and_photometry_evaluate_return_identical_offline_illuminance(
    monkeypatch, tmp_path: Path
) -> None:
    """同一 run_id 下，GET /api/meta/scene3d 与 POST /api/photometry/evaluate 返回的预估平均照度与 U0 必须一致。"""
    srv, port = _start_server(monkeypatch, tmp_path)
    rid = app._ensure_run({}, kind="v112_sync_check")
    art = app._run_artifact_dir(rid)
    ir = {
        "storeys": [
            {
                "id": "S1",
                "spaces": [
                    {
                        "id": "R1",
                        "name": "测试会议室",
                        "area_m2": 48.0,
                        "ceil_h": 3.4,
                        "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                        "furniture": [
                            {"id": "DESK_01", "name": "会议桌", "bbox": [2.5, 2.0, 5.5, 4.0], "height_m": 0.75}
                        ],
                        "luminaires": [
                            {"id": "L1", "x": 2.0, "y": 1.5, "z": 3.4, "flux": 3600.0, "power_w": 30.0},
                            {"id": "L2", "x": 6.0, "y": 1.5, "z": 3.4, "flux": 3600.0, "power_w": 30.0},
                            {"id": "L3", "x": 2.0, "y": 4.5, "z": 3.4, "flux": 3600.0, "power_w": 30.0},
                            {"id": "L4", "x": 6.0, "y": 4.5, "z": 3.4, "flux": 3600.0, "power_w": 30.0},
                        ],
                    }
                ],
            }
        ]
    }
    (art / "ir.json").write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")

    try:
        c_eval, d_eval = _http_post(port, "/api/photometry/evaluate", {"run_id": rid})
        c_3d, d_3d = _http_get(port, f"/api/meta/scene3d?run_id={rid}")
    finally:
        srv.shutdown()
        srv.server_close()
        app._PLATFORM = None

    assert c_eval == 200 and d_eval["ok"] is True
    assert c_3d == 200 and d_3d["ok"] is True
    hm = d_3d["heatmap"]
    assert hm is not None
    assert hm["spacing"] == pytest.approx(0.5)
    assert hm["margin"] == pytest.approx(0.5)
    assert hm["predicted_avg_lx"] == pytest.approx(d_eval["predicted_avg_lx"], abs=1e-6)
    assert hm["predicted_u0"] == pytest.approx(d_eval["predicted_u0"], abs=1e-6)


# ------------------------------------------------------------------ 4. Task 2: 3D 家具 3-Tier 透传与档位回传

def test_furniture_match_and_scene3d_expose_3tier_schema(monkeypatch, tmp_path: Path) -> None:
    """POST /api/furniture/match 与 GET /api/meta/scene3d 返回 3tier-v1 档位汇总与逐件字段。"""
    srv, port = _start_server(monkeypatch, tmp_path)
    rid = app._ensure_run({}, kind="v112_furniture_3tier")
    art = app._run_artifact_dir(rid)
    ir = {
        "storeys": [
            {
                "id": "S1",
                "spaces": [
                    {
                        "id": "R1",
                        "name": "圆形含家具测试间",
                        "area_m2": 20.0,
                        "ceil_h": 3.0,
                        "polygon": [[0.0, 0.0], [5.0, 0.0], [5.0, 5.0], [0.0, 5.0]],
                        "furniture": [
                            {"id": "DESK_01", "name": "会议桌", "bbox": [1.5, 1.5, 3.1, 2.3], "height_m": 0.75},
                            {"id": "CUSTOM_3DS", "name": "定制饰品", "bbox": [0.5, 0.5, 1.2, 1.2], "height_m": 0.90},
                            {"id": "WB_01", "name": "白板", "bbox": [1.0, 4.85, 3.0, 4.95], "height_m": 1.20},
                        ],
                        "luminaires": [
                            {"id": "L1", "x": 2.5, "y": 2.5, "z": 3.0, "flux": 3000.0, "power_w": 25.0},
                        ],
                    }
                ],
            }
        ]
    }
    (art / "ir.json").write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")

    # 模拟 OF 返回 3tier-v1（含 B / A / Cuboid 三档）
    fake_plan = {
        "ok": True,
        "schema_version": "3tier-v1",
        "room_id": "R1",
        "count": 3,
        "by_category": {"table": 1, "cabinet": 1, "whiteboard": 1},
        "by_tier": {"B": 1, "A": 1, "Cuboid": 1},
        "catalog_found": True,
        "catalog_source": "builtin",
        "catalog_sha256": "deadbeef",
        "items": [
            {
                "id": "DESK_01",
                "room_id": "R1",
                "bbox": [1.5, 1.5, 3.1, 2.3],
                "width_m": 1.6,
                "length_m": 0.8,
                "height_m": 0.75,
                "category": "table",
                "subcategory": "Tische",
                "matched_file": "160x80.m3d",
                "matched_name": "160x80 标准桌",
                "catalog_dims_m": [1.6, 0.8, 0.75],
                "match_score": 0.05,
                "match_source": "builtin",
                "skip_calc_surface": False,
                "tier": "B",
                "placement_mode": "catalog",
                "fallback_chain": ["B", "Cuboid"],
                "catalog_entry": {
                    "ui_category": "办公家具",
                    "ui_name": "160x80 标准桌",
                    "search_query": "160x80 标准桌",
                    "file": "160x80.m3d",
                    "dims_m": [1.6, 0.8, 0.75],
                },
                "model_3ds_path": None,
                "center_m": [2.3, 1.9, 0.0],
                "rotation_z_deg": 0.0,
                "target_dims_m": [1.6, 0.8, 0.75],
                "tier_reason": "内置库命中",
            },
            {
                "id": "CUSTOM_3DS",
                "room_id": "R1",
                "bbox": [0.5, 0.5, 1.2, 1.2],
                "width_m": 0.7,
                "length_m": 0.7,
                "height_m": 0.9,
                "category": "cabinet",
                "subcategory": None,
                "matched_file": None,
                "matched_name": None,
                "catalog_dims_m": None,
                "match_score": None,
                "match_source": "3ds",
                "skip_calc_surface": True,
                "tier": "A",
                "placement_mode": "import_3ds",
                "fallback_chain": ["A", "Cuboid"],
                "catalog_entry": None,
                "model_3ds_path": r"D:\models\custom_cabinet.3ds",
                "center_m": [0.85, 0.85, 0.0],
                "rotation_z_deg": 90.0,
                "target_dims_m": [0.7, 0.7, 0.9],
                "tier_reason": ".3ds 模型导入",
            },
            {
                "id": "WB_01",
                "room_id": "R1",
                "bbox": [1.0, 4.85, 3.0, 4.95],
                "width_m": 2.0,
                "length_m": 0.1,
                "height_m": 1.2,
                "category": "whiteboard",
                "subcategory": None,
                "matched_file": None,
                "matched_name": None,
                "catalog_dims_m": None,
                "match_score": None,
                "match_source": "heuristic",
                "skip_calc_surface": True,
                "tier": "Cuboid",
                "placement_mode": "cuboid",
                "fallback_chain": ["Cuboid"],
                "catalog_entry": None,
                "model_3ds_path": None,
                "center_m": [2.0, 4.9, 0.0],
                "rotation_z_deg": 0.0,
                "target_dims_m": [2.0, 0.1, 1.2],
                "tier_reason": "Cuboid 几何兜底",
            },
        ],
    }

    def _fake_plan(ir_p, *, out_json=None, catalog_path=None):
        if out_json is not None:
            Path(out_json).parent.mkdir(parents=True, exist_ok=True)
            Path(out_json).write_text(json.dumps(fake_plan, ensure_ascii=False), encoding="utf-8")
        return dict(fake_plan)

    monkeypatch.setattr(core, "plan_furniture_from_ir", _fake_plan)
    try:
        c_m, d_m = _http_post(port, "/api/furniture/match", {"run_id": rid})
        c_3d, d_3d = _http_get(port, f"/api/meta/scene3d?run_id={rid}")
    finally:
        srv.shutdown()
        srv.server_close()
        app._PLATFORM = None

    assert c_m == 200 and d_m["ok"] is True
    assert d_m["schema_version"] == "3tier-v1"
    assert d_m["by_tier"] == {"B": 1, "A": 1, "Cuboid": 1}
    by_id = {it["id"]: it for it in d_m["items"]}
    assert by_id["DESK_01"]["tier"] == "B"
    assert by_id["DESK_01"]["catalog_entry"]["ui_name"] == "160x80 标准桌"
    assert by_id["CUSTOM_3DS"]["tier"] == "A"
    assert by_id["CUSTOM_3DS"]["model_3ds_path"] == r"D:\models\custom_cabinet.3ds"
    assert by_id["WB_01"]["tier"] == "Cuboid"

    assert c_3d == 200 and d_3d["ok"] is True
    assert d_3d["furniture_by_tier"] == {"B": 1, "A": 1, "Cuboid": 1}
    f3d = {it["id"]: it for it in d_3d["furniture"]}
    assert f3d["DESK_01"]["tier"] == "B"
    assert f3d["CUSTOM_3DS"]["tier"] == "A"
    assert f3d["WB_01"]["tier"] == "Cuboid"


def test_real_actions_place_furniture_passthrough_and_tier_receipt(monkeypatch) -> None:
    """real_actions._cmd_place_furniture 必须透传 3-tier 字段并回传 DC 实际命中的 hit_tier/tier_trace。"""
    import app_real
    import real_actions

    captured: list[tuple[str, dict]] = []

    def _fake_run(action: str, params: dict) -> dict:
        captured.append((action, params))
        return {
            "ok": True,
            "data": {
                "steps": 6,
                "save": params["save"],
                "requested_tier": "B",
                "hit_tier": "A",
                "tier_trace": ["B:miss", "A:ok"],
            },
        }

    monkeypatch.setattr(app_real, "_run", _fake_run)
    furn = {
        "id": "DESK_01",
        "room_id": "R1",
        "bbox": [1.0, 1.0, 2.4, 1.8],
        "height_m": 0.75,
        "tier": "B",
        "placement_mode": "catalog",
        "fallback_chain": ["B", "A", "Cuboid"],
        "catalog_entry": {"ui_category": "办公家具", "ui_name": "140x80 标准桌"},
        "model_3ds_path": r"D:\models\desk.3ds",
        "rotation_z_deg": 90.0,
        "target_dims_m": [1.4, 0.8, 0.75],
    }
    out = real_actions._cmd_place_furniture(furniture=furn, save=False)
    assert len(captured) == 1
    assert captured[0][0] == "place_furniture"
    assert captured[0][1]["furniture"]["catalog_entry"]["ui_name"] == "140x80 标准桌"
    assert captured[0][1]["furniture"]["model_3ds_path"] == r"D:\models\desk.3ds"
    assert captured[0][1]["furniture"]["rotation_z_deg"] == 90.0
    assert out["requested_tier"] == "B"
    assert out["hit_tier"] == "A"
    assert out["tier_trace"] == ["B:miss", "A:ok"]
    assert out["state"]["hit_tier"] == "A"


def test_place_furniture_batch_passthrough_and_hit_tier_summary(monkeypatch, tmp_path: Path) -> None:
    """_place_furniture_batch 透传 3-tier 字段到 place_furniture，按末件保存，并汇总规划 by_tier 与实测 hit_tiers。"""
    import app_scene

    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    ir_p = tmp_path / "ir.json"
    ir_p.write_text("{}", encoding="utf-8")

    fake_plan = {
        "ok": True,
        "schema_version": "3tier-v1",
        "room_id": "R1",
        "count": 3,
        "by_tier": {"B": 2, "A": 0, "Cuboid": 1},
        "catalog_source": "builtin",
        "items": [
            {
                "id": "T1", "room_id": "R1", "bbox": [1.0, 1.0, 2.4, 1.8], "height_m": 0.75,
                "category": "table", "tier": "B", "placement_mode": "catalog",
                "fallback_chain": ["B", "A", "Cuboid"],
                "catalog_entry": {"ui_category": "办公家具", "ui_name": "140x80 标准桌"},
                "model_3ds_path": r"D:\models\t1.3ds", "rotation_z_deg": 0.0,
                "target_dims_m": [1.4, 0.8, 0.75], "tier_reason": "内置库命中",
            },
            {
                "id": "T2", "room_id": "R1", "bbox": [3.0, 1.0, 4.4, 1.8], "height_m": 0.75,
                "category": "table", "tier": "B", "placement_mode": "catalog",
                "fallback_chain": ["B", "A", "Cuboid"],
                "catalog_entry": {"ui_category": "办公家具", "ui_name": "140x80 标准桌"},
                "model_3ds_path": r"D:\models\t2.3ds", "rotation_z_deg": 90.0,
                "target_dims_m": [1.4, 0.8, 0.75], "tier_reason": "内置库命中",
            },
            {
                "id": "WB1", "room_id": "R1", "bbox": [1.0, 4.8, 3.0, 4.9], "height_m": 1.2,
                "category": "whiteboard", "tier": "Cuboid", "placement_mode": "cuboid",
                "fallback_chain": ["Cuboid"], "catalog_entry": None, "model_3ds_path": None,
                "rotation_z_deg": 0.0, "target_dims_m": [2.0, 0.1, 1.2], "tier_reason": "Cuboid 几何兜底",
            },
        ],
    }
    monkeypatch.setattr(core, "plan_furniture_from_ir", lambda *a, **kw: dict(fake_plan))

    seen_calls: list[dict] = []

    def _fake_registry(cmd: str, params: dict) -> dict:
        assert cmd == "dialux.real.place_furniture"
        seen_calls.append(params)
        fid = params["furniture"]["id"]
        if fid == "T1":
            return {"ok": True, "requested_tier": "B", "hit_tier": "B", "tier_trace": ["B:ok"]}
        if fid == "T2":
            # 模拟真机运行期 B 降级到 A
            return {"ok": True, "requested_tier": "B", "hit_tier": "A", "tier_trace": ["B:miss", "A:ok"]}
        return {"ok": True, "requested_tier": "Cuboid", "hit_tier": "Cuboid", "tier_trace": ["Cuboid:ok"]}

    monkeypatch.setattr(app, "_registry_call", _fake_registry)

    res = app_scene._place_furniture_batch(None, evo=None, ir_path=str(ir_p))
    assert res["ok"] is True
    assert res["furniture_planned"] == 3
    assert res["furniture_placed"] == 3
    assert [c["save"] for c in seen_calls] == [False, False, True]
    assert seen_calls[0]["furniture"]["catalog_entry"]["ui_name"] == "140x80 标准桌"
    assert seen_calls[1]["furniture"]["rotation_z_deg"] == 90.0
    assert res["by_tier"] == {"B": 2, "A": 0, "Cuboid": 1}
    assert res["hit_tiers"] == {"B": 1, "A": 1, "Cuboid": 1}
    tiers_by_id = {x["id"]: x for x in res["furniture_tiers"]}
    assert tiers_by_id["T1"]["hit_tier"] == "B"
    assert tiers_by_id["T2"]["requested_tier"] == "B"
    assert tiers_by_id["T2"]["hit_tier"] == "A"
    assert tiers_by_id["WB1"]["hit_tier"] == "Cuboid"


def test_normalize_furniture_plan_handles_legacy_optiflow_output() -> None:
    """兼容旧版 optiflow_repo（未输出 tier/by_tier 字段）时的平滑归一化。"""
    legacy = {
        "ok": True,
        "room_id": "R1",
        "count": 2,
        "items": [
            {
                "id": "D1", "room_id": "R1", "bbox": [0.0, 0.0, 1.4, 0.8],
                "width_m": 1.4, "length_m": 0.8, "height_m": 0.75,
                "category": "table", "subcategory": "Tische",
                "matched_name": "140x80 标准桌", "matched_file": "t.m3d",
                "match_source": "csv", "match_score": 0.1,
            },
            {
                "id": "W1", "room_id": "R1", "bbox": [0.0, 3.0, 2.0, 3.1],
                "width_m": 2.0, "length_m": 0.1, "height_m": 1.2,
                "category": "whiteboard", "matched_name": None, "match_source": "heuristic",
            },
        ],
    }
    norm = core.normalize_furniture_plan(legacy)
    assert norm["schema_version"] == "3tier-v1"
    assert norm["by_tier"] == {"B": 1, "A": 0, "Cuboid": 1}
    assert norm["items"][0]["tier"] == "B"
    assert norm["items"][0]["placement_mode"] == "catalog"
    assert norm["items"][0]["center_m"] == [0.7, 0.4, 0.0]
    assert norm["items"][1]["tier"] == "Cuboid"
    assert norm["items"][1]["fallback_chain"] == ["Cuboid"]


# ------------------------------------------------------------------ 5. v1.12.2: 补摆家具保灯具 + artifacts/furniture model_dir

def test_setup_scene_existing_evo_with_room_luminaires_zero_furniture_skips_stf(
    monkeypatch, tmp_path: Path
) -> None:
    """已有房间与灯具但 0 家具的 .evo 执行 _setup_scene 时，绝不重导 STF（保留灯具）并逐件装填家具。"""
    import app_scene

    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "_PLATFORM", None)
    monkeypatch.setattr(app, "_dialux_pids", lambda: [4321])

    evo_p = tmp_path / "room.evo"
    evo_p.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    ir_p = tmp_path / "ir.json"
    ir_p.write_text("{}", encoding="utf-8")

    inspect_calls = 0

    def _fake_inspect(path, **kw):
        nonlocal inspect_calls
        inspect_calls += 1
        return {
            "ok": True,
            "space_count": 1,
            "luminaire_count": 12,
            "furniture_count": 0 if inspect_calls == 1 else 2,
            "has_room": True,
            "has_furniture": inspect_calls > 1,
        }

    fake_plan = {
        "ok": True,
        "schema_version": "3tier-v1",
        "room_id": "R1",
        "count": 2,
        "by_tier": {"B": 1, "A": 1, "Cuboid": 0},
        "catalog_source": "builtin",
        "items": [
            {
                "id": "LINEARC_022_E4", "room_id": "R1", "bbox": [1.0, 1.0, 2.4, 1.8], "height_m": 0.75,
                "category": "table", "tier": "B", "placement_mode": "catalog",
                "fallback_chain": ["B", "A", "Cuboid"],
                "catalog_entry": {"ui_category": "办公家具", "ui_name": "140x80 标准桌"},
                "model_3ds_path": str(tmp_path / "T022.3ds"), "rotation_z_deg": 0.0,
                "target_dims_m": [1.4, 0.8, 0.75], "tier_reason": "内置库命中",
            },
            {
                "id": "LINEARC_039_E4", "room_id": "R1", "bbox": [1.0, 4.8, 3.0, 4.9], "height_m": 1.2,
                "category": "whiteboard", "tier": "A", "placement_mode": "import_3ds",
                "fallback_chain": ["A", "Cuboid"], "catalog_entry": None,
                "model_3ds_path": str(tmp_path / "T039.3ds"), "rotation_z_deg": 0.0,
                "target_dims_m": [2.0, 0.1, 1.2], "tier_reason": ".3ds 模型导入",
            },
        ],
    }
    monkeypatch.setattr(core, "inspect_evo_fast", _fake_inspect)
    monkeypatch.setattr(core, "plan_furniture_from_ir", lambda *a, **kw: dict(fake_plan))

    called_cmds: list[tuple[str, dict]] = []

    def _fake_registry(cmd: str, params: dict) -> dict:
        called_cmds.append((cmd, params))
        return {"ok": True, "requested_tier": params["furniture"]["tier"], "hit_tier": params["furniture"]["tier"]}

    monkeypatch.setattr(app, "_registry_call", _fake_registry)

    res = app_scene._setup_scene(None, evo=str(evo_p), ir_path=str(ir_p))
    assert res["ok"] is True
    assert res["mode"] == "reuse_evo_empty_furniture"
    assert res["imported_stf"] is False
    assert res["skipped_furniture"] is False
    assert res["furniture_planned"] == 2
    assert res["furniture_placed"] == 2
    assert [c[0] for c in called_cmds] == ["dialux.real.place_furniture", "dialux.real.place_furniture"]
    assert [c[1]["save"] for c in called_cmds] == [False, True]


def test_furniture_match_wires_artifacts_furniture_model_dir_t022_3ds(
    monkeypatch, tmp_path: Path
) -> None:
    """run 产物目录下存在 artifacts/furniture/T022.3ds 时，furniture_plan.json 必须写入 model_3ds_path。"""
    srv, port = _start_server(monkeypatch, tmp_path)
    rid = app._ensure_run({}, kind="v1122_model_dir")
    art = app._run_artifact_dir(rid)
    furn_dir = art / "furniture"
    furn_dir.mkdir(parents=True, exist_ok=True)
    t022 = furn_dir / "T022.3ds"
    t022.write_bytes(b"3DS-TEST-PAYLOAD")

    ir = {
        "storeys": [
            {
                "id": "S1",
                "spaces": [
                    {
                        "id": "R1",
                        "name": "测试会议室",
                        "area_m2": 48.0,
                        "ceil_h": 3.2,
                        "polygon": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                        "furniture": [
                            {"id": "LINEARC_022_E4", "name": "会议桌", "bbox": [2.0, 2.0, 3.4, 2.8], "height_m": 0.75},
                        ],
                    }
                ],
            }
        ]
    }
    (art / "ir.json").write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")

    try:
        code, data = _http_post(port, "/api/furniture/match", {"run_id": rid})
    finally:
        srv.shutdown()
        srv.server_close()
        app._PLATFORM = None

    assert code == 200 and data["ok"] is True
    plan_disk = json.loads((art / "furniture_plan.json").read_text(encoding="utf-8"))
    by_id = {it["id"]: it for it in plan_disk["items"]}
    assert "LINEARC_022_E4" in by_id
    item = by_id["LINEARC_022_E4"]
    assert item["model_3ds_path"] is not None
    assert Path(item["model_3ds_path"]).resolve() == t022.resolve()
    assert "A" in item["fallback_chain"]


