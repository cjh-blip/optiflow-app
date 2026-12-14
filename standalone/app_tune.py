# -*- coding: utf-8 -*-
"""单灯微调后端（v0.15.0）：读取 / 校验 / 持久化 lamp_plan.json 的 luminaire_overrides。"""
from __future__ import annotations

import json
import math
from pathlib import Path

from app_ctx import _ap


def _num_val(raw, name: str, *, lo: float | None = None, hi: float | None = None) -> float:
    try:
        v = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数字：{raw!r}") from exc
    if not math.isfinite(v):
        raise ValueError(f"{name} 不能为 NaN/Inf")
    if lo is not None and v < lo:
        raise ValueError(f"{name} 不能小于 {lo}：{v}")
    if hi is not None and v > hi:
        raise ValueError(f"{name} 不能大于 {hi}：{v}")
    return v


def _normalize_override_item(item: dict) -> dict:
    out: dict = {}
    if item.get("index") is not None:
        out["index"] = int(item["index"])
    if item.get("id"):
        out["id"] = str(item["id"])
    if item.get("x") is not None:
        out["x"] = round(_num_val(item["x"], "x"), 4)
    if item.get("y") is not None:
        out["y"] = round(_num_val(item["y"], "y"), 4)
    if item.get("z") is not None:
        out["z"] = round(_num_val(item["z"], "z", lo=0.5, hi=30.0), 4)
    if item.get("c0_deg") is not None:
        out["c0_deg"] = round(_num_val(item["c0_deg"], "c0_deg") % 360.0, 2)
    if item.get("tilt_deg") is not None:
        out["tilt_deg"] = round(_num_val(item["tilt_deg"], "tilt_deg", lo=-90.0, hi=90.0), 2)
    if item.get("dimming") is not None:
        out["dimming"] = round(_num_val(item["dimming"], "dimming", lo=0.0, hi=1.0), 4)
    for k in ("sku", "model", "ies_path", "ies_sha256", "group_id"):
        if item.get(k) not in (None, ""):
            out[k] = str(item[k])
    if item.get("role") not in (None, ""):
        role_v = str(item["role"]).strip().lower()
        if role_v not in ("general", "main", "task_fill", "wall_wash"):
            raise ValueError(f"role 仅支持 general/main/task_fill/wall_wash：{role_v!r}")
        out["role"] = role_v
    if item.get("power_w") is not None:
        out["power_w"] = round(_num_val(item["power_w"], "power_w", lo=0.0, hi=5000.0), 2)
    return out


def _lamp_tune(b: dict) -> tuple[int, dict]:
    """POST /api/lamps/tune：action=list|save|reset 读写单灯微调覆盖表。"""
    action = str(b.get("action") or "list").strip().lower()
    if action not in ("list", "save", "reset"):
        return 400, _ap._fail("bad_action", f"不支持的单灯微调动作：{action}")

    run_id, ir_path, lp_val, err = _ap._resolve_ir_and_plan(b, kind="lamp_tune")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _ap._fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）"))

    art_dir = _ap._run_artifact_dir(run_id)
    plan_path = (
        Path(str(lp_val)).expanduser()
        if isinstance(lp_val, (str, Path)) and Path(str(lp_val)).is_file()
        else art_dir / "lamp_plan.json"
    )
    plan_dict: dict = {}
    if isinstance(lp_val, dict):
        plan_dict = dict(lp_val)
    elif plan_path.is_file():
        loaded = _ap._read_json_opt(plan_path)
        if isinstance(loaded, dict):
            plan_dict = dict(loaded)
    if not plan_dict:
        plan_dict = {
            "kind": "lamp_plan",
            "note": "落灯方案与单灯微调记录。",
            "ir": str(ir_path),
            "groups": [],
        }

    if action == "reset":
        plan_dict.pop("luminaire_overrides", None)
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(json.dumps(plan_dict, ensure_ascii=False, indent=2), encoding="utf-8")
        _ap._note_action(
            run_id,
            artifacts=[{"key": "lamp_plan", "path": str(plan_path), "source": "input", "step": "lamp_tune"}],
            details={"lamp_tune": {"overrides_count": 0, "reset": True}},
            receipt={"action": "lamp_tune", "ok": True, "detail": "已重置全部单灯微调"},
        )
        return 200, {
            "ok": True,
            "run_id": run_id,
            "plan_path": str(plan_path),
            "overrides_count": 0,
            "luminaire_overrides": {},
        }

    if action == "save":
        raw_ovs = b.get("overrides")
        if raw_ovs is None:
            return 400, _ap._fail("missing_overrides", "缺少 overrides 字段（列表或按索引键值字典）")
        merged: dict[str, dict] = {}
        existing = plan_dict.get("luminaire_overrides")
        if isinstance(existing, dict):
            for k, v in existing.items():
                if isinstance(v, dict):
                    merged[str(k)] = dict(v)
        elif isinstance(existing, list):
            for v in existing:
                if isinstance(v, dict) and (v.get("index") is not None or v.get("id")):
                    merged[str(v.get("index") if v.get("index") is not None else v["id"])] = dict(v)

        items_iter: list[tuple[str, dict]] = []
        if isinstance(raw_ovs, dict):
            for k, v in raw_ovs.items():
                if isinstance(v, dict):
                    items_iter.append((str(k), v))
        elif isinstance(raw_ovs, list):
            for v in raw_ovs:
                if not isinstance(v, dict):
                    continue
                key = v.get("index") if v.get("index") is not None else v.get("id")
                if key is None or key == "":
                    return 400, _ap._fail("invalid_override", "每条单灯微调必须包含 index 或 id")
                items_iter.append((str(key), v))
        else:
            return 400, _ap._fail("invalid_override", "overrides 必须是数组或对象")

        try:
            for key, raw_item in items_iter:
                norm = _normalize_override_item({**raw_item, "index": raw_item.get("index", int(key) if key.isdigit() else None)})
                prev = dict(merged.get(key) or {})
                prev.update(norm)
                merged[key] = prev
        except ValueError as exc:
            return 400, _ap._fail("invalid_override", str(exc), run_id=run_id)

        plan_dict["luminaire_overrides"] = merged
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(json.dumps(plan_dict, ensure_ascii=False, indent=2), encoding="utf-8")
        _ap._note_action(
            run_id,
            artifacts=[{"key": "lamp_plan", "path": str(plan_path), "source": "input", "step": "lamp_tune"}],
            details={"lamp_tune": {"overrides_count": len(merged)}},
            receipt={"action": "lamp_tune", "ok": True, "detail": f"保存 {len(merged)} 盏单灯微调"},
        )
        return 200, {
            "ok": True,
            "run_id": run_id,
            "plan_path": str(plan_path),
            "overrides_count": len(merged),
            "luminaire_overrides": merged,
        }

    # action == "list"
    scene = _ap.core._load_ir_photometry_scene(
        ir_path,
        plan_dict,
        workplane_m=float(b.get("workplane_m") or 0.75),
    )
    lum_meta = scene.get("lum_meta") or []
    return 200, {
        "ok": True,
        "run_id": run_id,
        "room_id": scene.get("room_id"),
        "plan_path": str(plan_path),
        "overrides_count": sum(1 for m in lum_meta if m.get("overridden")),
        "luminaires": lum_meta,
    }
