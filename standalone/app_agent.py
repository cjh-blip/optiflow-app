# -*- coding: utf-8 -*-
"""光枢 v2.0.0 智能体编排与文件上传薄控制层（Zero-Config Hybrid Brain）。

路由：
- POST /api/upload             ：接收拖拽/选择的文件（base64，扩展名白名单，<= 30 MB）
- GET  /api/agent/runs         ：任务历史列表（聚合 Workflow runs 与 ProposalStore 状态）
- GET  /api/agent/run/{run_id} ：单个任务的完整三栏工作台实时快照
- POST /api/agent/turn         ：执行智能体回合（CAD .dxf / 3D 无图纸 / .evo 换灯 / 追问微调与问答）
- POST /api/agent/approve      ：人类审批锁保护（Cookie+CSRF）的接受 / 送进 DIALux / 打包交付
"""
from __future__ import annotations

import base64
import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import app_collab
import app_room3d
from app_ctx import _ap

_ALLOWED_UPLOAD_EXTS = frozenset({".dxf", ".evo", ".pdf", ".ies", ".png", ".jpg", ".jpeg", ".webp"})
_MAX_UPLOAD_BYTES = 30 * 1024 * 1024
_DEFAULT_PROJECT_ID = "default"
_DEFAULT_PROJECT_NAME = "默认工程"

_ROOM_TYPES = {
    "会议室": ("meeting", "会议室", 500.0),
    "讨论": ("meeting", "讨论间", 450.0),
    "办公": ("office", "办公室", 300.0),
    "研发": ("office", "研发办公区", 400.0),
    "教室": ("classroom", "教室", 300.0),
    "展厅": ("exhibition", "展厅", 300.0),
    "走廊": ("corridor", "走廊", 100.0),
    "大厅": ("lobby", "大厅", 200.0),
}

_VIEW_KEYWORDS = (
    (("3d", "三维", "立体"), "room3d"),
    (("热力图", "等照度", "isolux"), "heatmap"),
    (("核对图", "2d", "平面图", "cad"), "plan2d"),
    (("ugr", "眩光"), "ugr"),
    (("对比", "比较", "方案"), "compare"),
    (("报告", "交付", "国标对账"), "report"),
)


def _safe_filename(name: str) -> str:
    base = Path(str(name or "").replace("\\", "/")).name.replace("..", "").replace("\x00", "").strip()
    return re.sub(r'[<>:"/\\|?*]', "_", base)[:120] or "upload.bin"


def _safe_read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _projects_file() -> Path:
    return Path(_ap.BASE) / "agent_projects.json"


def _load_projects_state() -> dict[str, Any]:
    raw = _safe_read_json(_projects_file())
    projects, seen = [], set()
    for item in (raw.get("projects") if isinstance(raw, dict) and isinstance(raw.get("projects"), list) else []):
        if isinstance(item, dict):
            pid = str(item.get("id") or "").strip()
            if pid and pid not in seen:
                seen.add(pid)
                projects.append({"id": pid, "name": str(item.get("name") or (_DEFAULT_PROJECT_NAME if pid == _DEFAULT_PROJECT_ID else pid)).strip()[:60], "created_at": str(item.get("created_at") or _utc_now())})
    if _DEFAULT_PROJECT_ID not in seen:
        projects.insert(0, {"id": _DEFAULT_PROJECT_ID, "name": _DEFAULT_PROJECT_NAME, "created_at": _utc_now()})
        seen.add(_DEFAULT_PROJECT_ID)
    active = str((raw or {}).get("active_project_id") or _DEFAULT_PROJECT_ID).strip()
    return {"active_project_id": active if active in seen else _DEFAULT_PROJECT_ID, "projects": projects}


def _run_project_id(art_dir: Path) -> str:
    meta = _safe_read_json(art_dir / "agent_meta.json")
    return (str(meta.get("project_id") or "").strip() or _DEFAULT_PROJECT_ID) if isinstance(meta, dict) else _DEFAULT_PROJECT_ID


def _record_run_project(run_id: str, project_id: str) -> str:
    pid = project_id if (project_id and project_id != "all") else _load_projects_state()["active_project_id"]
    art_dir = _ap._run_artifact_dir(run_id)
    meta = _safe_read_json(art_dir / "agent_meta.json")
    meta = dict(meta) if isinstance(meta, dict) else {}
    meta.update({"project_id": pid, "updated_at": _utc_now()})
    _write_json(art_dir / "agent_meta.json", meta)
    return pid


def _online_llm_plan_hint(msg: str, *, run_id: str | None = None) -> dict[str, Any] | None:
    """Online LLM planning & glossary hook (only active when configured==True; never bypasses PROPOSE_ONLY)."""
    if not msg:
        return None
    try:
        _, cfg = _ap._ai_config_get()
        if not isinstance(cfg, dict) or not cfg.get("configured"):
            return None
        _ap.core._ensure_optiflow_summary()
        try:
            from optiflow.llm_client import get_lighting_glossary_prompt  # type: ignore[attr-defined]
            glossary = str(get_lighting_glossary_prompt() or "").strip()
        except Exception:  # noqa: BLE001
            glossary = "照明术语：Eav(平均照度lx)、U0(均匀度)、LPD(功率密度W/m²)、UGR(眩光值)、DALI(分区调光)。"
        hint: dict[str, Any] = {"glossary_used": bool(glossary), "model": cfg.get("model"), "provider": cfg.get("provider")}
        _, intent_res = _ap._ai_intent({"text": msg})
        for act in ((intent_res or {}).get("actions") or [] if isinstance(intent_res, dict) else []):
            p = act.get("params") if isinstance(act, dict) and isinstance(act.get("params"), dict) else {}
            if act.get("action") == "set_target_lux" and p.get("value") is not None:
                hint["target_lux"] = float(p["value"])
            elif act.get("action") == "set_ceil_h" and p.get("value") is not None:
                hint["ceil_h"] = float(p["value"])
        if run_id:
            c_code, c_res = _ap._ai_chat({"run_id": run_id, "message": f"{msg}\n[{glossary[:240]}]", "attach_view": "none"})
            if c_code == 200 and isinstance(c_res, dict) and c_res.get("reply"):
                hint["note"] = str(c_res["reply"])[:260]
        return hint
    except Exception:  # noqa: BLE001
        return None


def _emit_step(run_id: str | None, steps: list[dict[str, Any]], *, tool: str, title: str,
               status: str = "done", dur_ms: float = 0.0, inp: str = "", out: str = "",
               asset: str = "") -> dict[str, Any]:
    dur = f"{int(round(dur_ms))} ms" if dur_ms >= 1 else f"{dur_ms:.1f} ms"
    step = {"tool": tool, "title": title, "status": status, "dur": dur,
            "input": str(inp)[:260], "output": str(out)[:320], "asset": str(asset)}
    steps.append(step)
    try:
        event_bus, _, _ = app_collab._stores()
        event_bus.emit("agent_step", step, run_id=run_id)
    except Exception:  # noqa: BLE001
        pass
    return step


def _register_asset(run_id: str, key: str, path: Path, *, kind: str = "artifact") -> None:
    if not path.is_file():
        return
    try:
        _, asset_store, _ = app_collab._stores()
        asset_store.write_asset(run_id, key, path.read_bytes(), suffix=path.suffix.lower() or ".bin", kind=kind)
    except Exception:  # noqa: BLE001
        pass


def _parse_lux_from_text(text: str, default: float | None = None) -> float | None:
    m = re.search(r"(\d{2,4})\s*(?:lx|lux|勒克斯)", text, re.IGNORECASE)
    if not m:
        m = re.search(r"(?:照度|提到|降到|设为|改为|目标)\D{0,4}(\d{3,4})", text)
    if m and 50.0 <= float(m.group(1)) <= 2000.0:
        return float(m.group(1))
    return default


def _parse_ceil_from_text(text: str) -> float | None:
    m = re.search(r"(?:层高|净高|高)\D{0,3}(\d(?:\.\d{1,2})?)\s*m?", text, re.IGNORECASE)
    if m and 2.0 <= float(m.group(1)) <= 12.0:
        return float(m.group(1))
    return None


def _parse_room_spec(text: str, params: dict[str, Any]) -> tuple[float, float, float, str, str, float]:
    w, d, h = float(params.get("room_w") or 8.0), float(params.get("room_d") or 6.0), float(params.get("ceil_h") or 3.0)
    m3 = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)(?:\s*[x×*]\s*(\d+(?:\.\d+)?))?", text, re.IGNORECASE)
    if m3:
        w, d = max(2.5, min(30.0, float(m3.group(1)))), max(2.5, min(30.0, float(m3.group(2))))
        if m3.group(3):
            h = max(2.2, min(10.0, float(m3.group(3))))
    ch = _parse_ceil_from_text(text)
    if ch is not None and not params.get("ceil_h"):
        h = ch
    rtype, rname, default_lux = str(params.get("room_type") or "meeting"), "会议室", 500.0
    for kw, (code, label, lux) in _ROOM_TYPES.items():
        if kw in text:
            rtype, rname, default_lux = code, label, lux
            break
    target_lux = float(params.get("target_lux") or _parse_lux_from_text(text, default_lux) or default_lux)
    return w, d, h, rtype, f"{rname}_{w:g}x{d:g}", target_lux


def _build_parametric_ir(w: float, d: float, h: float, name: str) -> dict[str, Any]:
    cols, rows = max(2, min(6, round(w / 2.6))), max(2, min(5, round(d / 2.6)))
    tw, td, cx, cy = min(w * 0.45, 3.6), min(d * 0.28, 1.4), w * 0.5, d * 0.5
    lums = [{
        "id": f"L{r * cols + c + 1}", "symbol": "PANEL600",
        "x": round((c + 0.5) / cols * w, 3), "y": round((r + 0.5) / rows * d, 3), "z": round(h, 3),
        "catalog_match": False, "kind": "area", "dims": {"w_mm": 600.0, "h_mm": 600.0},
        "mount": "recessed", "rotation": [0, 0, 0],
        "params": {"flux_lm": 3400.0, "power_w": 36.0, "tilt_deg": 0.0, "c0_deg": 0.0, "dimming": 1.0},
    } for r in range(rows) for c in range(cols)]
    t_poly = [[round(cx - tw / 2, 3), round(cy - td / 2, 3)], [round(cx + tw / 2, 3), round(cy - td / 2, 3)],
              [round(cx + tw / 2, 3), round(cy + td / 2, 3)], [round(cx - tw / 2, 3), round(cy + td / 2, 3)]]
    return {
        "schema_version": "0.1",
        "project": {"name": name, "source": {"editor": "guangshu-v2-autopilot"}, "units": "m"},
        "storeys": [{"level": 0, "elevation": 0, "name": "1F", "spaces": [{
            "id": "R1", "name": name,
            "polygon": [[0.0, 0.0], [round(w, 3), 0.0], [round(w, 3), round(d, 3)], [0.0, round(d, 3)]],
            "area_m2": round(w * d, 2), "ceil_h": round(h, 3), "elevation": 0, "workplane_m": 0.75,
            "ceil_reflect": 0.7, "wall_reflect": 0.5, "floor_reflect": 0.2,
            "surface_reflectances": {"ceiling": 0.7, "wall": 0.5, "floor": 0.2},
            "openings": [
                {"name": "门-1", "kind": "door", "center": [round(w - 0.9, 3), 0.0], "width_m": 0.95, "height": 2.1, "sill_h": 0, "rotation": 0},
                {"name": "窗-1", "kind": "window", "center": [round(w * 0.35, 3), round(d, 3)], "width_m": min(1.8, round(w * 0.28, 2)), "height": 1.4, "sill_h": 0.9, "rotation": 0},
                {"name": "窗-2", "kind": "window", "center": [round(w * 0.68, 3), round(d, 3)], "width_m": min(1.8, round(w * 0.28, 2)), "height": 1.4, "sill_h": 0.9, "rotation": 0},
            ],
            "furniture": [{
                "id": "F1", "room_id": "R1", "name": "200x100_Konferenz", "polygon": t_poly,
                "bbox": [t_poly[0][0], t_poly[0][1], t_poly[2][0], t_poly[2][1]],
                "area_m2": round(tw * td, 2), "kind": "table", "height_m": 0.75, "rotation": 0, "confidence": 1.0,
                "dims_m": [round(tw, 3), round(td, 3), 0.75], "center_m": [round(cx, 3), round(cy, 3), 0.375],
                "min_z_m": 0.0, "pivot_frac_xy": [0.0, 0.0], "placement_pos_m": [round(cx, 3), round(cy, 3), 0.0],
                "m3d_category": "Moebel", "m3d_subcategory": "Tische", "m3d_file": "200x100_Konferenz.m3d",
            }],
            "luminaires": lums,
        }]}],
    }


def _save_lamp_plan_from_candidate(art_dir: Path, ir_path: Path, cand: dict[str, Any]) -> Path:
    lp_path = art_dir / "lamp_plan.json"
    _write_json(lp_path, {
        "schema_version": "1.0", "source": "v2_agent_recommend", "ir": str(ir_path),
        "label": cand.get("label") or "", "skus": list(cand.get("skus") or []),
        "total_count": int(cand.get("total_count") or 0), "groups": list(cand.get("groups") or []),
    })
    return lp_path


def _extract_summary_from_ir(ir_obj: dict[str, Any] | None, manifest: dict[str, Any] | None) -> dict[str, Any]:
    area, lums, furn, room_name, ceil_h = 0.0, 0, 0, "", None
    if isinstance(ir_obj, dict):
        for st in ir_obj.get("storeys") or []:
            for sp in st.get("spaces") or []:
                nm = str(sp.get("name") or "")
                if nm.startswith("家具_"):
                    continue
                room_name = room_name or nm
                area += float(sp.get("area_m2") or 0.0)
                if ceil_h is None and sp.get("ceil_h"):
                    ceil_h = float(sp["ceil_h"])
                lums += len(sp.get("luminaires") or [])
                furn += len(sp.get("furniture") or [])
    if not room_name and isinstance(manifest, dict):
        room_name = str(((manifest.get("details") or {}).get("room3d") or {}).get("room") or "")
    return {"room_name": room_name or "设计空间", "area_m2": round(area, 2),
            "luminaire_count": lums, "furniture_count": furn, "ceil_h": round(ceil_h, 2) if ceil_h else None}


def _build_run_snapshot(run_id: str) -> dict[str, Any]:
    manifest = _ap._workflow().status(run_id)
    art_dir = _ap._run_artifact_dir(run_id)
    summary = _extract_summary_from_ir(_safe_read_json(art_dir / "ir.json"), manifest)
    pho, dim, rep = _safe_read_json(art_dir / "photometry_preview.json"), _safe_read_json(art_dir / "dimming_plan.json"), _safe_read_json(art_dir / "report.json")
    cands_data = _safe_read_json(art_dir / "agent_candidates.json") or {}
    steps = _safe_read_json(art_dir / "agent_steps.json")
    if not isinstance(steps, list):
        steps = [{"tool": str(rc.get("action") or "step"), "title": str(rc.get("detail") or rc.get("action") or ""),
                  "status": "done" if rc.get("ok", True) else "warn", "dur": "", "input": "",
                  "output": str(rc.get("detail") or ""), "asset": ""} for rc in (manifest.get("receipts") or [])]

    estimated: dict[str, Any] = {}
    if isinstance(dim, dict) and isinstance(dim.get("after"), dict):
        aft, dlt = dim["after"], dim.get("delta") or {}
        estimated = {
            "source": "dimming", "avg_lx": aft.get("predicted_avg_lx"), "min_lx": aft.get("predicted_min_lx"),
            "max_lx": aft.get("predicted_max_lx"), "u0": aft.get("predicted_u0"),
            "lpd_w_m2": aft.get("dimmed_lpd_w_m2"), "installed_lpd_w_m2": (dim.get("before") or {}).get("installed_lpd_w_m2"),
            "power_saving_pct": dlt.get("power_saving_pct"), "luminaire_count": dim.get("luminaire_count"),
            "calibration_status": dim.get("calibration_status"), "dali_enabled": True,
        }
    elif isinstance(pho, dict):
        estimated = {
            "source": "photometry", "avg_lx": pho.get("predicted_avg_lx"), "min_lx": pho.get("predicted_min_lx"),
            "max_lx": pho.get("predicted_max_lx"), "u0": pho.get("predicted_u0"),
            "lpd_w_m2": pho.get("predicted_lpd_w_m2"), "installed_lpd_w_m2": pho.get("predicted_lpd_w_m2"),
            "power_saving_pct": 0.0, "luminaire_count": pho.get("luminaire_count"),
            "calibration_status": pho.get("calibration_status"), "dali_enabled": False,
        }

    measured = None
    if isinstance(rep, dict) and rep.get("avg_lx") is not None:
        measured = {
            "avg_lx": rep.get("avg_lx"), "u0": rep.get("u0"), "lpd_w_m2": rep.get("lpd_w_m2"),
            "ugr_max": rep.get("ugr_max") if rep.get("ugr_max") is not None else rep.get("ugr"),
            "power_total_w": rep.get("power_total_w"), "lamp_count": rep.get("lamp_count"),
        }

    assets = {
        k: f"/file/runs/{run_id}/artifacts/{fn}"
        for k, fn in (("overlay_svg", "overlay.svg"), ("isolux_predicted_svg", "isolux_predicted.svg"),
                      ("isolux_dimmed_svg", "isolux_dimmed.svg"), ("c0_orientation_svg", "c0_orientation.svg"),
                      ("ugr_lollipop_svg", "ugr_lollipop.svg"), ("compare_html", "compare.html"))
        if (art_dir / fn).is_file()
    }
    if (art_dir / "ir.json").is_file():
        assets["room3d_url"] = f"/room3d/?run_id={run_id}"

    _, _, proposals = app_collab._stores()
    run_props = sorted([p for p in proposals.list_proposals() if p.get("run_id") == run_id],
                       key=lambda p: str(p.get("created_at") or ""), reverse=True)
    return {
        "ok": True, "run_id": run_id, "project_id": _run_project_id(art_dir), "stage": manifest.get("stage"), "created_at": manifest.get("created_at"),
        "summary": summary, "metrics": {"track": "measured" if measured else "estimated", "estimated": estimated or None, "measured": measured},
        "assets": assets, "candidates": list(cands_data.get("plans") or []),
        "selected_plan_idx": int(cands_data.get("selected_plan_idx") or 0),
        "target_lux": float(cands_data.get("target_lux") or 500.0), "dali_enabled": bool(cands_data.get("dali_enabled", True)),
        "evo_info": _safe_read_json(art_dir / "agent_evo.json"), "proposals": run_props, "steps": steps,
        "dialux_running": bool(_ap._dialux_pids()), "has_stf": (art_dir / "room.stf").is_file(),
        "has_lamp_plan": (art_dir / "lamp_plan.json").is_file(),
    }


def _run_lamp_and_photo_chain(
    run_id: str, ir_path: Path, *, target_lux: float, dali_enabled: bool,
    selected_plan_idx: int, steps: list[dict[str, Any]], ceil_h: float | None = None,
    room_name: str = "设计空间", reuse_candidates: bool = False,
) -> dict[str, Any]:
    art_dir = _ap._run_artifact_dir(run_id)
    cands_path = art_dir / "agent_candidates.json"
    plans = list((_safe_read_json(cands_path) or {}).get("plans") or []) if reuse_candidates else []
    if not plans:
        t0 = time.perf_counter()
        rec_body: dict[str, Any] = {"run_id": run_id, "ir_path": str(ir_path), "target_lx": target_lux, "top_k": 3}
        if ceil_h is not None:
            rec_body["ceil_h"] = ceil_h
        code, rec = _ap._lamp_recommend(rec_body)
        dt = (time.perf_counter() - t0) * 1000.0
        if code == 200 and rec.get("plans"):
            plans = list(rec["plans"])
            p0 = plans[min(selected_plan_idx, len(plans) - 1)]
            _emit_step(run_id, steps, tool="lamps.recommend", title="检索国标与灯库推荐 Top-3 方案", dur_ms=dt,
                       inp=f"target_lx={target_lux:g}, top_k=3", out=f"产出 {len(plans)} 套方案，优选：{p0.get('label')}（{p0.get('total_count')} 盏）", asset="agent_candidates.json")
        else:
            cat = _ap._lamp_catalog({"ies_only": True, "limit": 3})
            _emit_step(run_id, steps, tool="lamps.catalog", title="快速选灯降级为灯库浏览", status="warn", dur_ms=dt,
                       inp=f"target_lx={target_lux:g}", out=str(rec.get("message") or rec.get("error") or f"返回 {len(cat.get('items') or [])} 款参考灯具"))

    chosen_idx = max(0, min(int(selected_plan_idx), len(plans) - 1)) if plans else 0
    if plans:
        _save_lamp_plan_from_candidate(art_dir, ir_path, plans[chosen_idx])
    _write_json(cands_path, {"plans": plans, "selected_plan_idx": chosen_idx, "target_lux": float(target_lux), "dali_enabled": bool(dali_enabled)})

    t0 = time.perf_counter()
    try:
        p_code, p_res = _ap._photometry_evaluate({"run_id": run_id, "target_lx": target_lux})
        if p_code == 200:
            _register_asset(run_id, "isolux_predicted", art_dir / "isolux_predicted.svg", kind="isolux")
            _register_asset(run_id, "c0_orientation", art_dir / "c0_orientation.svg", kind="c0")
            _emit_step(run_id, steps, tool="photometry.eval", title="离线 IES 等照度热力图预估",
                       dur_ms=(time.perf_counter() - t0) * 1000.0, inp=f"target_lx={target_lux:g}, grid=0.5m",
                       out=f"预估 Eav={p_res.get('predicted_avg_lx')} lx · U₀={p_res.get('predicted_u0')} · LPD={p_res.get('predicted_lpd_w_m2')} W/m²", asset="isolux_predicted.svg")
    except Exception as exc:  # noqa: BLE001
        _emit_step(run_id, steps, tool="photometry.eval", title="光度预估失败", status="warn", out=str(exc))

    if dali_enabled:
        t0 = time.perf_counter()
        try:
            d_code, d_res = _ap._photometry_dimming({"run_id": run_id, "target_lx": target_lux})
            if d_code == 200:
                aft, dlt = d_res.get("after") or {}, d_res.get("delta") or {}
                _register_asset(run_id, "isolux_dimmed", art_dir / "isolux_dimmed.svg", kind="isolux")
                _emit_step(run_id, steps, tool="dimming.opt", title="DALI 分区调光优化",
                           dur_ms=(time.perf_counter() - t0) * 1000.0, inp=f"target_lx={target_lux:g}, objective=balanced",
                           out=f"调光后 {aft.get('predicted_avg_lx')} lx · 节能 {dlt.get('power_saving_pct')}%", asset="isolux_dimmed.svg")
        except Exception as exc:  # noqa: BLE001
            _emit_step(run_id, steps, tool="dimming.opt", title="DALI 调光未应用", status="warn", out=str(exc))

    t0 = time.perf_counter()
    try:
        u_code, u_res = _ap._photometry_ugr_svg({"run_id": run_id, "limit": 19.0})
        if u_code == 200:
            _register_asset(run_id, "ugr_lollipop", art_dir / "ugr_lollipop.svg", kind="ugr")
            mc = int(u_res.get("measured_count") or 0)
            _emit_step(run_id, steps, tool="ugr.svg", title="生成 UGR 眩光校核图（诚实分轨）",
                       dur_ms=(time.perf_counter() - t0) * 1000.0, inp="limit=19.0",
                       out=f"实测观察点 {mc} 个" if mc else "尚无 DIALux 观察点实测，已生成诚实空态说明图", asset="ugr_lollipop.svg")
    except Exception as exc:  # noqa: BLE001
        _emit_step(run_id, steps, tool="ugr.svg", title="UGR 图跳过", status="warn", out=str(exc))

    _, _, proposals = app_collab._stores()
    prop = proposals.create_proposal(
        slot_key=f"{run_id}:lighting", room_id=room_name, run_id=run_id,
        title=f"{room_name} · {target_lux:g} lx 照明方案",
        summary=f"目标 {target_lux:g} lx，DALI={'开启' if dali_enabled else '关闭'}，候选方案 #{chosen_idx + 1}",
        source="ai", patch={"target_lux": float(target_lux), "dali_enabled": bool(dali_enabled), "selected_plan_idx": chosen_idx},
    )
    _emit_step(run_id, steps, tool="proposal.create", title=f"创建待审批提案 {prop['base_rev_label']}",
               inp=f"slot={run_id}:lighting, mode=PROPOSE_ONLY", out=f"proposal_id={prop['proposal_id']}（等待人类确认或微调）", asset=prop["proposal_id"])
    _write_json(art_dir / "agent_steps.json", steps)
    return prop


def _handle_upload(b: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    raw_name, b64 = str(b.get("filename") or "").strip(), str(b.get("content_base64") or "").strip()
    if not raw_name or not b64:
        return 400, _ap._fail("missing_upload", "缺少 filename 或 content_base64")
    if "," in b64 and b64.startswith("data:"):
        b64 = b64.split(",", 1)[1]
    safe = _safe_filename(raw_name)
    ext = Path(safe).suffix.lower()
    if ext not in _ALLOWED_UPLOAD_EXTS:
        return 400, _ap._fail("unsupported_file", f"不支持的文件类型：{ext or '无扩展名'}")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (ValueError, TypeError) as exc:
        return 400, _ap._fail("invalid_base64", f"文件解码失败：{exc}")
    if len(raw) > _MAX_UPLOAD_BYTES:
        return 400, _ap._fail("file_too_large", "单个文件不能超过 30 MB")
    up_dir = Path(_ap.WORK) / "uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    dest = up_dir / f"{uuid.uuid4().hex[:8]}_{safe}"
    dest.write_bytes(raw)
    return 200, {"ok": True, "path": str(dest), "filename": safe, "ext": ext, "size": len(raw)}


def _handle_agent_runs(project_id: str | None = None) -> tuple[int, dict[str, Any]]:
    # RunManifestStore.list() 已按 updated_at 倒序排列，最新在前
    all_runs = _ap._workflow().list_runs() or []
    filter_pid = str(project_id or "").strip()
    use_filter = bool(filter_pid and filter_pid != "all")
    _, _, proposals = app_collab._stores()
    props_by_run: dict[str, list[dict[str, Any]]] = {}
    for p in proposals.list_proposals():
        if p.get("run_id"):
            props_by_run.setdefault(str(p["run_id"]), []).append(p)
    items = []
    for r in all_runs:
        rid = str(r.get("run_id") or "")
        if not rid:
            continue
        art_dir = _ap._run_artifact_dir(rid)
        r_pid = _run_project_id(art_dir)
        if use_filter and r_pid != filter_pid:
            continue
        rep = _safe_read_json(art_dir / "report.json")
        has_measured = isinstance(rep, dict) and rep.get("avg_lx") is not None
        rprops = props_by_run.get(rid) or []
        p_status = "accepted" if any(p.get("status") == "accepted" for p in rprops) else ("pending" if any(p.get("status") == "pending" for p in rprops) else "none")
        sm = _extract_summary_from_ir(_safe_read_json(art_dir / "ir.json"), r)
        title = str(((r.get("input") or {}).get("filename")) or "") or (sm["room_name"] if sm["room_name"] != "设计空间" else rid)
        items.append({"run_id": rid, "project_id": r_pid, "title": title, "stage": r.get("stage"), "created_at": r.get("created_at"),
                      "summary": sm, "proposal_status": p_status, "has_measured": has_measured,
                      "track": "measured" if has_measured else "estimated"})
        if len(items) >= 40:
            break
    return 200, {"ok": True, "project_id": filter_pid or "all", "runs": items}


def _handle_agent_turn(b: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    msg = str(b.get("message") or "").strip()
    files = b.get("files") if isinstance(b.get("files"), list) else []
    run_id = str(b.get("run_id") or "").strip() or None
    scenario = str(b.get("scenario") or "").strip().lower()
    params = b.get("params") if isinstance(b.get("params"), dict) else {}
    req_pid = str(b.get("project_id") or "").strip()
    active_pid = req_pid if (req_pid and req_pid != "all") else _load_projects_state()["active_project_id"]

    dxf_file = next((f for f in files if isinstance(f, dict) and str(f.get("path") or "").lower().endswith(".dxf")), None)
    evo_file = next((f for f in files if isinstance(f, dict) and str(f.get("path") or "").lower().endswith(".evo")), None)

    if evo_file or scenario == "evo":
        if not evo_file:
            return 200, {"ok": True, "need_file": "evo", "steps": [],
                         "reply": "请拖入或选择本机已有的 `.evo` 工程文件，我将先做毫秒级容器快检、保留现网家具并列出可替换灯具方案。"}
        evo_path, t0 = str(evo_file["path"]), time.perf_counter()
        res = _ap.core.inspect_evo_fast(evo_path, require_real_products=False)
        if not res.get("ok"):
            return 400, _ap._fail("evo_inspect_failed", str(res.get("error") or "无法读取 .evo 文件"))
        new_rid = _ap._ensure_run({"dxf": evo_path}, kind="evo")
        _record_run_project(new_rid, active_pid)
        art_dir = _ap._run_artifact_dir(new_rid)
        _write_json(art_dir / "agent_evo.json", {"evo_path": evo_path, "inspect": res})
        steps: list[dict[str, Any]] = []
        _emit_step(new_rid, steps, tool="evo.inspect", title=f"快检 {Path(evo_path).name} 容器与家具",
                   dur_ms=(time.perf_counter() - t0) * 1000.0, inp=f"evo={Path(evo_path).name}",
                   out="房间/对象快检完成，准备列出可替换灯型", asset="agent_evo.json")
        cat = _ap._lamp_catalog({"ies_only": True, "limit": 6})
        _, _, proposals = app_collab._stores()
        prop = proposals.create_proposal(
            slot_key=f"{new_rid}:evo_replace", room_id=Path(evo_path).stem, run_id=new_rid,
            title=f"{Path(evo_path).name} · 原地换灯提案",
            summary=f"保留原家具与空间，检索到 {len(cat.get('items') or [])} 款可用 IES 替换灯型",
            source="ai", patch={"evo_path": evo_path},
        )
        _write_json(art_dir / "agent_steps.json", steps)
        _write_json(art_dir / "agent_candidates.json", {"plans": [], "catalog": cat.get("items") or []})
        return 200, {"ok": True, "run_id": new_rid, "project_id": active_pid, "auto_view": "compare", "proposal": prop, "steps": steps,
                     "reply": "已完成 `.evo` 容器快检（保留现网家具）。请确认后在右侧查看可替换灯型或连接本机 DIALux 执行原地换型。",
                     "snapshot": _build_run_snapshot(new_rid)}

    if dxf_file or scenario == "cad":
        dxf_path, dxf_lum = (str(dxf_file["path"]) if dxf_file else ""), None
        ceil_h = params.get("ceil_h") or _parse_ceil_from_text(msg)
        if not dxf_path:
            samples = _ap.core.sample_paths().get("samples") or []
            if not samples or not samples[0].get("dxf"):
                return 400, _ap._fail("no_sample_dxf", "未找到随包示例图纸，请拖入你的 .dxf 文件")
            dxf_path, dxf_lum = str(samples[0]["dxf"]), samples[0].get("dxf_lum")
            if ceil_h is None and samples[0].get("ceiling_height") is not None:
                ceil_h = float(samples[0]["ceiling_height"])
        ceil_val = float(ceil_h) if ceil_h is not None else 3.0
        target_lux = float(params.get("target_lux") or _parse_lux_from_text(msg, 500.0) or 500.0)
        steps, t0 = [], time.perf_counter()
        parsed = _ap._parse_cached(dxf_path, dxf_lum, ceil_val)
        new_rid = _ap._ensure_run({"dxf": dxf_path, "ceil_h": ceil_val}, kind="dxf")
        _record_run_project(new_rid, active_pid)
        art_dir, ir_path = _ap._run_artifact_dir(new_rid), Path(parsed["ir_path"])
        _ap._note_action(new_rid, stage="parsed",
                         artifacts=[{"key": "ir", "path": str(ir_path), "source": "input", "step": "parse"}],
                         details={"parse": _ap._parse_details(parsed["summary"])},
                         receipt={"action": "parse", "ok": True, "detail": Path(dxf_path).name})
        _emit_step(new_rid, steps, tool="parse.dxf", title=f"解析 {Path(dxf_path).name}",
                   dur_ms=(time.perf_counter() - t0) * 1000.0, inp=f"ceil_h={ceil_val:g}m",
                   out=f"房间 {parsed['summary'].get('room', {}).get('area_m2', 0)} m² · 灯位 {parsed['summary'].get('luminaires', {}).get('total', 0)} 盏", asset="ir.json")
        t0 = time.perf_counter()
        if _ap.core.make_overlay(dxf_path, str(ir_path), art_dir / "overlay.svg", dxf_lum).get("ok"):
            _register_asset(new_rid, "overlay", art_dir / "overlay.svg", kind="overlay")
            _emit_step(new_rid, steps, tool="overlay.svg", title="生成 2D 矢量核对图", dur_ms=(time.perf_counter() - t0) * 1000.0,
                       inp=f"dxf={Path(dxf_path).name}", out="已提取墙体、家具与灯位核对图层", asset="overlay.svg")
        try:
            t0 = time.perf_counter()
            fm_code, fm_res = _ap._furniture_match({"run_id": new_rid, "ir_path": str(ir_path)})
            if fm_code == 200:
                _emit_step(new_rid, steps, tool="furniture.match", title="匹配 3D 家具包围盒", dur_ms=(time.perf_counter() - t0) * 1000.0,
                           inp="catalog=494", out=f"匹配家具 {fm_res.get('matched', fm_res.get('count', 0))} 件", asset="furniture_plan.json")
        except Exception:  # noqa: BLE001
            pass
        prop = _run_lamp_and_photo_chain(new_rid, ir_path, target_lux=target_lux, dali_enabled=bool(params.get("dali_enabled", True)),
                                         selected_plan_idx=int(params.get("lamp_plan_idx") or 0), steps=steps, ceil_h=ceil_val, room_name=Path(dxf_path).stem)
        try:
            _ap._registry_call("dialux.inputs", {"ir": str(ir_path), "out_dir": str(art_dir)})
        except Exception:  # noqa: BLE001
            pass
        snap = _build_run_snapshot(new_rid)
        return 200, {"ok": True, "run_id": new_rid, "project_id": active_pid, "auto_view": "heatmap" if snap["assets"].get("isolux_dimmed_svg") or snap["assets"].get("isolux_predicted_svg") else "plan2d",
                     "reply": f"已完成 **{Path(dxf_path).name}** 的自动解析、选灯、等照度预估与调光（目标 {target_lux:g} lx）。请看右侧热力图并在下方审批卡确认或微调。",
                     "proposal": prop, "steps": steps, "snapshot": snap}

    if run_id and not scenario:
        art_dir, ir_path = _ap._run_artifact_dir(run_id), _ap._run_artifact_dir(run_id) / "ir.json"
        saved_cands = _safe_read_json(art_dir / "agent_candidates.json") or {}
        want_tune = any(k in params for k in ("target_lux", "dali_enabled", "lamp_plan_idx"))
        new_lux = float(params["target_lux"]) if params.get("target_lux") is not None else _parse_lux_from_text(msg)
        new_dali = bool(params["dali_enabled"]) if "dali_enabled" in params else bool(saved_cands.get("dali_enabled", True))
        if "调光" in msg and ("关" in msg or "开" in msg):
            new_dali, want_tune = ("开" in msg), True
        plan_idx = int(params["lamp_plan_idx"]) if params.get("lamp_plan_idx") is not None else int(saved_cands.get("selected_plan_idx") or 0)
        m_plan = re.search(r"方案\s*([1-3])", msg)
        if m_plan:
            plan_idx, want_tune = int(m_plan.group(1)) - 1, True
        if new_lux is not None and any(w in msg for w in ("照度", "提到", "降到", "设为", "改为", "lx", "lux")):
            want_tune = True
        if not want_tune and msg:
            llm_hint = _online_llm_plan_hint(msg)
            if llm_hint and llm_hint.get("target_lux") is not None:
                new_lux, want_tune = float(llm_hint["target_lux"]), True
        if want_tune and ir_path.is_file():
            lux_val = float(new_lux if new_lux is not None else saved_cands.get("target_lux") or 500.0)
            steps = _safe_read_json(art_dir / "agent_steps.json")
            steps = steps if isinstance(steps, list) else []
            prop = _run_lamp_and_photo_chain(run_id, ir_path, target_lux=lux_val, dali_enabled=new_dali,
                                             selected_plan_idx=plan_idx, steps=steps, reuse_candidates=bool(saved_cands.get("plans")))
            return 200, {"ok": True, "run_id": run_id, "auto_view": "heatmap", "proposal": prop, "steps": steps[-4:],
                         "reply": f"已按新参数（目标 {lux_val:g} lx · 方案 #{plan_idx + 1} · DALI {'开启' if new_dali else '关闭'}）重新计算真实光度结果并更新审批卡。",
                         "snapshot": _build_run_snapshot(run_id)}
        for kws, view in _VIEW_KEYWORDS:
            if any(k in msg.lower() for k in kws) and len(msg) <= 16:
                return 200, {"ok": True, "run_id": run_id, "auto_view": view, "steps": [],
                             "reply": f"已为你切换到右侧「{view}」视图。", "snapshot": _build_run_snapshot(run_id)}
        c_code, c_res = _ap._ai_chat({"run_id": run_id, "message": msg})
        if c_code == 200:
            return 200, {"ok": True, "run_id": run_id, "reply": str(c_res.get("reply") or "已完成分析。"),
                         "follow_ups": list(c_res.get("follow_ups") or []), "steps": [], "snapshot": _build_run_snapshot(run_id)}
        return c_code, c_res

    llm_hint = _online_llm_plan_hint(msg)
    merged_params = dict(params)
    if llm_hint:
        if "target_lux" not in merged_params and llm_hint.get("target_lux") is not None:
            merged_params["target_lux"] = llm_hint["target_lux"]
        if "ceil_h" not in merged_params and llm_hint.get("ceil_h") is not None:
            merged_params["ceil_h"] = llm_hint["ceil_h"]
    w, d, h, _rtype, room_name, target_lux = _parse_room_spec(msg, merged_params)
    steps, t0 = [], time.perf_counter()
    s_code, s_res = app_room3d.room3d_save_post({"ir": _build_parametric_ir(w, d, h, room_name), "name": room_name})
    if s_code != 200:
        return s_code, s_res
    new_rid, ir_path = str(s_res["run_id"]), Path(s_res["ir_path"])
    _record_run_project(new_rid, active_pid)
    if llm_hint:
        _emit_step(new_rid, steps, tool="llm.plan", title="在线模型术语语义规划（受控 PROPOSE_ONLY）",
                   inp=msg[:120], out=f"model={llm_hint.get('model')} · target_lux={target_lux:g}, ceil_h={h:g}m")
    _register_asset(new_rid, "overlay", _ap._run_artifact_dir(new_rid) / "overlay.svg", kind="overlay")
    _emit_step(new_rid, steps, tool="room3d.build", title=f"生成 {w:g}×{d:g}×{h:g}m 参数化 3D 房间",
               dur_ms=(time.perf_counter() - t0) * 1000.0, inp=f"w={w:g}, d={d:g}, h={h:g}",
               out=f"已生成 IR / overlay.svg / room.stf（{round(w*d, 1)} m²）", asset="overlay.svg")
    prop = _run_lamp_and_photo_chain(new_rid, ir_path, target_lux=target_lux, dali_enabled=bool(params.get("dali_enabled", True)),
                                     selected_plan_idx=0, steps=steps, ceil_h=h, room_name=room_name)
    return 200, {"ok": True, "run_id": new_rid, "project_id": active_pid, "auto_view": "room3d", "proposal": prop, "steps": steps,
                 "reply": f"已为你搭建 **{room_name}**（{round(w*d, 1)} m²），同步生成了 3D 空间、2D 核对图、等照度热力图与 DALI 调光提案（目标 {target_lux:g} lx）。",
                 "snapshot": _build_run_snapshot(new_rid)}


def _handle_approve(handler, b: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
    if not app_collab._require_human_auth(handler):
        return None
    from optiflow.proposals import StaleConflictError

    proposal_id = str(b.get("proposal_id") or "").strip()
    run_id = str(b.get("run_id") or "").strip()
    action = str(b.get("action") or "accept").strip().lower()
    exp_raw = b.get("expected_revision") if b.get("expected_revision") is not None else b.get("expected_base_rev")
    force_override = bool(b.get("force_override", False))
    if not proposal_id:
        return 400, _ap._fail("missing_proposal_id", "缺少 proposal_id")
    event_bus, _, proposals = app_collab._stores()
    try:
        res = app_collab.accept_proposal_compat(
            proposals,
            proposal_id,
            expected_base_rev=int(exp_raw) if exp_raw is not None else None,
            note=str(b.get("note") or f"v2:{action}"),
            force_override=force_override,
        )
    except StaleConflictError as exc:
        return 409, app_collab.build_stale_conflict_payload(proposals, proposal_id, exc)
    except KeyError:
        return 404, _ap._fail("proposal_not_found", f"找不到提案：{proposal_id}")
    except ValueError as exc:
        return 400, _ap._fail("proposal_invalid", str(exc))

    rid = run_id or str((res.get("proposal") or {}).get("run_id") or "")
    event_bus.emit("proposal_accepted", {"proposal_id": proposal_id, "run_id": rid, "action": action,
                                         "new_rev_label": res.get("new_rev_label"), "forced_override": bool(res.get("forced_override", force_override))}, run_id=rid or None)
    out: dict[str, Any] = {"ok": True, "accepted": True, "action": action, "proposal": res.get("proposal"),
                           "slot": res.get("slot"), "new_rev": res.get("new_rev"), "new_rev_label": res.get("new_rev_label"),
                           "forced_override": bool(res.get("forced_override", force_override)),
                           "dialux_running": bool(_ap._dialux_pids()), "dialux_started": False}
    if action == "dialux_run":
        if not out["dialux_running"]:
            out["message"] = "方案已锁定审批！检测到本机 DIALux 未运行，请先打开 DIALux evo 后重试真机实算，或直接打包交付。"
        else:
            art_dir = _ap._run_artifact_dir(rid) if rid else None
            evo_meta = _safe_read_json(art_dir / "agent_evo.json") if art_dir else None
            try:
                if isinstance(evo_meta, dict) and evo_meta.get("evo_path"):
                    out.update(dialux_started=True, job_id=_ap._start_evo_replace_job({"run_id": rid, "evo": evo_meta["evo_path"]}), message="方案已锁定并启动 DIALux 原地换型任务。")
                elif art_dir and (art_dir / "room.stf").is_file() and (art_dir / "lamp_plan.json").is_file():
                    out.update(dialux_started=True, job_id=_ap._start_plan_job({"run_id": rid, "lamp_plan": str(art_dir / "lamp_plan.json")}), message="方案已锁定并启动 DIALux 实算任务。")
                else:
                    out["message"] = "方案已锁定；当前运行尚缺 STF/lamp_plan，请先导出交付包或在 DIALux 中导入工程。"
            except Exception as exc:  # noqa: BLE001
                out["message"] = f"方案已锁定，但拉起 DIALux 任务失败：{exc}"
    elif action == "deliver":
        if not rid:
            return 400, _ap._fail("missing_run_id", "打包交付需要 run_id")
        art_dir = _ap._run_artifact_dir(rid)
        evo_meta = _safe_read_json(art_dir / "agent_evo.json")
        evo_path = str(evo_meta["evo_path"]) if isinstance(evo_meta, dict) and evo_meta.get("evo_path") else (str(art_dir / "room.evo") if (art_dir / "room.evo").is_file() else None)
        pdf_path = str(art_dir / "report.pdf") if (art_dir / "report.pdf").is_file() else None
        out.update(delivery=_ap._build_delivery(rid, evo_path, pdf_path, "光枢 v2.0.0 智能体交付"), message="交付包已打包完成。")
    else:
        out["message"] = f"方案已通过人类审批并锁定为 {res.get('new_rev_label')}。"
    if rid:
        try:
            out["snapshot"] = _build_run_snapshot(rid)
        except Exception:  # noqa: BLE001
            pass
    return 200, out


def dispatch_get(handler) -> bool:
    parsed = urlparse(handler.path)
    path = parsed.path.rstrip("/") or "/"
    query = parse_qs(parsed.query)
    if path == "/api/agent/runs":
        try:
            pid = (query.get("project_id") or [None])[0]
            code, payload = _handle_agent_runs(project_id=pid)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("agent_runs_failed", f"读取任务列表失败：{exc}"[-300:]), 500)
        return True
    if path.startswith("/api/agent/run/"):
        parts = [p for p in path.split("/") if p]
        if len(parts) != 4 or app_collab._has_traversal_segment([parts[3]]):
            handler._json(_ap._fail("bad_request", "无效的 run_id"), 404)
            return True
        try:
            handler._json(_build_run_snapshot(unquote(parts[3])), 200)
        except KeyError:
            handler._json(_ap._fail("not_found", f"找不到任务：{unquote(parts[3])}"), 404)
        except ValueError as exc:
            handler._json(_ap._fail("bad_request", str(exc)), 400)
        return True
    return False


def dispatch_post(handler, b: dict) -> bool:
    path = urlparse(handler.path).path.rstrip("/") or "/"
    if path == "/api/upload":
        try:
            code, payload = _handle_upload(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("upload_failed", f"上传失败：{exc}"[-300:]), 500)
        return True
    if path == "/api/agent/turn":
        try:
            code, payload = _handle_agent_turn(b)
            handler._json(payload, code)
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("agent_turn_failed", f"智能体执行失败：{exc}"[-300:]), 500)
        return True
    if path == "/api/agent/approve":
        try:
            res = _handle_approve(handler, b)
            if res is not None:
                handler._json(res[1], res[0])
        except Exception as exc:  # noqa: BLE001
            handler._json(_ap._fail("agent_approve_failed", f"审批执行失败：{exc}"[-300:]), 500)
        return True
    return False
