# -*- coding: utf-8 -*-
"""光枢 Room3D 后端控制器：静态 ES 模块服务、IR 场景读取与保存入库（v1.14.0）。"""
from __future__ import annotations

import json
import math
from html import escape as _esc
from pathlib import Path
from typing import Any

import app_scene
import core_stf
from app_ctx import _ap

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
}


def serve_static(handler) -> bool:
    """服务 `/room3d/` 静态 ES 模块资源（含严格路径穿越防护与 Cookie 下发）。"""
    path = handler.path.split("?", 1)[0]
    if path != "/room3d" and not path.startswith("/room3d/"):
        return False

    raw_rel = "" if path in ("/room3d", "/room3d/") else path[len("/room3d/"):]
    rel = "index.html" if not raw_rel else raw_rel

    # 拒绝显式父目录回溯与绝对路径
    if ".." in Path(rel).parts or rel.startswith(("/", "\\")) or ":" in rel:
        handler.send_error(404)
        return True

    room3d_root = (_ap.HERE / "room3d").resolve()
    target = (room3d_root / rel).resolve()
    if (target != room3d_root and room3d_root not in target.parents) or not target.is_file():
        handler.send_error(404)
        return True

    data = target.read_bytes()
    ctype = _MIME.get(target.suffix.lower(), "application/octet-stream")
    handler.send_response(200)
    handler.send_header("content-type", ctype)
    handler.send_header("cache-control", "no-store")
    if target.name == "index.html" and _ap.TOKEN:
        handler.send_header(
            "set-cookie",
            f"gs_token={_ap.TOKEN}; HttpOnly; SameSite=Strict; Path=/",
        )
    handler.send_header("content-length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)
    return True


def _read_json_dict(path: Path | None) -> dict | None:
    if path is None or not path.is_file():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, ValueError):
        return None


def room3d_scene_get(query: dict[str, str]) -> tuple[int, dict]:
    """GET /api/room3d/scene?run_id=... — 返回指定 run 的 IR JSON 供 3D 设计器载入编辑。"""
    rid = str(query.get("run_id") or "").strip()
    if not rid:
        return 400, _ap._fail("missing_run_id", "缺少 run_id 参数")

    ir_p: Path | None = _ap._run_artifact_file(rid, "ir.json")
    if not ir_p.is_file():
        try:
            ir_p = _ap._workflow().artifact_path(rid, "ir")
        except (KeyError, ValueError, OSError):
            ir_p = None

    ir_obj = _read_json_dict(ir_p)
    if ir_obj is None or ir_p is None:
        return 404, _ap._fail("missing_ir", f"运行 {rid} 缺少有效的 ir.json")

    return 200, {
        "ok": True,
        "run_id": rid,
        "ir": ir_obj,
        "ir_path": str(ir_p),
    }


def _extract_primary_space(ir_obj: dict) -> dict | None:
    storeys = ir_obj.get("storeys")
    if not isinstance(storeys, list) or not storeys:
        return None
    spaces = (storeys[0] or {}).get("spaces")
    if not isinstance(spaces, list) or not spaces:
        return None
    sp = spaces[0]
    if not isinstance(sp, dict):
        return None
    poly = sp.get("polygon")
    if not isinstance(poly, list) or len(poly) < 3:
        return None
    return sp


def _validate_ir_schema(ir_obj: dict) -> str | None:
    """若能找到 ir.schema.json 且装有 jsonschema，则做严格校验；失败返回错误消息。"""
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return None

    schema_path: Path | None = None
    for cand in (*_ap.core._platform_candidates(), _ap.HERE / "optiflow_repo"):
        if not cand:
            continue
        p = Path(cand) / "spec" / "ir.schema.json"
        if p.is_file():
            schema_path = p
            break
    if schema_path is None:
        return None

    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.validate(instance=ir_obj, schema=schema)
        return None
    except jsonschema.ValidationError as exc:
        return str(exc.message)[:300]
    except (OSError, ValueError):
        return None


def _furn_poly_from_item(f: dict) -> list[tuple[float, float]]:
    poly = f.get("polygon")
    if isinstance(poly, list) and len(poly) >= 3:
        return [(float(p[0]), float(p[1])) for p in poly]
    bbox = f.get("bbox")
    if isinstance(bbox, list) and len(bbox) == 4:
        x0, y0, x1, y1 = (float(v) for v in bbox)
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return []


def _render_ir_overlay_svg(ir_obj: dict) -> str:
    """纯标准库生成零 CAD 场景的核对图 SVG（蓝=房间 / 橙=家具 / 黑点=灯位）。"""
    sp = _extract_primary_space(ir_obj)
    if sp is None:
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"></svg>'

    poly = [(float(p[0]), float(p[1])) for p in sp["polygon"]]
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    margin = 0.65
    span_x = max(1.0, (max_x - min_x) + margin * 2)
    span_y = max(1.0, (max_y - min_y) + margin * 2)
    scale = 78.0
    if max(span_x, span_y) * scale > 1100:
        scale = 1100.0 / max(span_x, span_y)

    vb_w = round(span_x * scale, 1)
    vb_h = round(span_y * scale, 1)

    def tx(x: float) -> float:
        return round((x - (min_x - margin)) * scale, 2)

    def ty(y: float) -> float:
        return round(((max_y + margin) - y) * scale, 2)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_w} {vb_h}" '
        f'width="{vb_w}" height="{vb_h}" style="background:#f9f9f9;font-family:sans-serif">',
        '<g stroke="#e6e2da" stroke-width="0.8">',
    ]
    gx_start = math.floor(min_x)
    gx_end = math.ceil(max_x)
    gy_start = math.floor(min_y)
    gy_end = math.ceil(max_y)
    for gx in range(gx_start, gx_end + 1):
        px = tx(float(gx))
        parts.append(f'<line x1="{px}" y1="{ty(max_y + margin)}" x2="{px}" y2="{ty(min_y - margin)}"/>')
    for gy in range(gy_start, gy_end + 1):
        py = ty(float(gy))
        parts.append(f'<line x1="{tx(min_x - margin)}" y1="{py}" x2="{tx(max_x + margin)}" y2="{py}"/>')
    parts.append("</g>")

    room_pts = " ".join(f"{tx(x)},{ty(y)}" for x, y in poly)
    parts.append(
        f'<polygon points="{room_pts}" fill="rgba(59,130,246,0.06)" '
        f'stroke="#2563eb" stroke-width="2.4"/>'
    )

    for op in sp.get("openings") or []:
        if not isinstance(op, dict):
            continue
        c = op.get("center")
        if not isinstance(c, list) or len(c) < 2:
            continue
        ox, oy = float(c[0]), float(c[1])
        w = float(op.get("width_m") or 1.0) * 0.5
        rot = math.radians(float(op.get("rotation") or 0.0))
        dx, dy = math.cos(rot) * w, math.sin(rot) * w
        is_door = str(op.get("kind") or "").lower() == "door"
        col = "#9a6324" if is_door else "#0ea5e9"
        parts.append(
            f'<line x1="{tx(ox - dx)}" y1="{ty(oy - dy)}" '
            f'x2="{tx(ox + dx)}" y2="{ty(oy + dy)}" stroke="{col}" stroke-width="4.2"/>'
        )

    for f in sp.get("furniture") or []:
        if not isinstance(f, dict):
            continue
        fp = _furn_poly_from_item(f)
        if len(fp) < 3:
            continue
        f_pts = " ".join(f"{tx(x)},{ty(y)}" for x, y in fp)
        label = _esc(str(f.get("name") or f.get("id") or ""))
        parts.append(
            f'<polygon points="{f_pts}" fill="rgba(232,146,60,0.28)" '
            f'stroke="#c9741f" stroke-width="1.3"><title>{label}</title></polygon>'
        )

    for l in sp.get("luminaires") or []:
        if not isinstance(l, dict):
            continue
        lx, ly = float(l.get("x") or 0), float(l.get("y") or 0)
        kind = str(l.get("kind") or "point")
        sym = _esc(str(l.get("symbol") or kind))
        if kind == "area":
            w = float((l.get("dims") or {}).get("w_mm") or 600) / 1000.0 * scale * 0.5
            h = float((l.get("dims") or {}).get("h_mm") or 600) / 1000.0 * scale * 0.5
            parts.append(
                f'<rect x="{tx(lx) - w:.2f}" y="{ty(ly) - h:.2f}" '
                f'width="{w * 2:.2f}" height="{h * 2:.2f}" '
                f'fill="rgba(45,45,45,0.16)" stroke="#2d2d2d" stroke-width="1.2">'
                f"<title>{sym}</title></rect>"
            )
        elif kind == "linear":
            w = float((l.get("dims") or {}).get("w_mm") or 1200) / 1000.0 * scale * 0.5
            h = max(3.0, float((l.get("dims") or {}).get("h_mm") or 100) / 1000.0 * scale * 0.5)
            parts.append(
                f'<rect x="{tx(lx) - w:.2f}" y="{ty(ly) - h:.2f}" '
                f'width="{w * 2:.2f}" height="{h * 2:.2f}" '
                f'fill="#2d2d2d"><title>{sym}</title></rect>'
            )
        else:
            parts.append(
                f'<circle cx="{tx(lx)}" cy="{ty(ly)}" r="4.5" '
                f'fill="#2d2d2d"><title>{sym}</title></circle>'
            )

    parts.append("</svg>")
    return "\n".join(parts)


def room3d_save_post(b: dict[str, Any]) -> tuple[int, dict]:
    """POST /api/room3d/save — 将 3D 设计器导出的 IR 落盘为标准光枢 run（含 STF / SVG / 家具匹配）。"""
    ir_obj = b.get("ir")
    if not isinstance(ir_obj, dict):
        return 400, _ap._fail("invalid_ir", "缺少合法的 ir 对象")

    sp = _extract_primary_space(ir_obj)
    if sp is None:
        return 400, _ap._fail("invalid_ir", "IR 缺少有效的主房间轮廓 polygon（顶点数 >= 3）")

    schema_err = _validate_ir_schema(ir_obj)
    if schema_err:
        return 400, _ap._fail("ir_schema_invalid", f"IR 结构校验未通过：{schema_err}")

    run_id = _ap._ensure_run({**b, "dxf": ""}, kind="room3d")
    art_dir = _ap._run_artifact_dir(run_id)
    art_dir.mkdir(parents=True, exist_ok=True)

    ir_path = art_dir / "ir.json"
    ir_path.write_text(json.dumps(ir_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    svg = _render_ir_overlay_svg(ir_obj)
    overlay_path = art_dir / "overlay.svg"
    overlay_path.write_text(svg, encoding="utf-8")

    plan_models = core_stf._lamp_plan_models(art_dir)
    trace: list[dict] = []
    stf_text = core_stf.build_stf_rooms(
        core_stf.stf_rooms_from_ir(ir_obj, plan_models),
        project_name=str((ir_obj.get("project") or {}).get("name") or sp.get("name") or "room3d"),
        trace=trace,
    )
    stf_path = art_dir / "room.stf"
    stf_path.write_text(stf_text, encoding="utf-8")
    lamp_names = sorted({t["name"] for t in trace})
    trace_path = art_dir / "stf_luminaires.json"
    trace_path.write_text(
        json.dumps(
            {
                "kind": "stf_luminaires",
                "stf": stf_path.name,
                "names": lamp_names,
                "models": sorted({t["model"] for t in trace if t["model"]}),
                "model_missing": sum(1 for t in trace if not t["model"]),
                "lamps": trace,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = _ap.core.summarize(ir_obj)
    raw_furn = [f for f in (sp.get("furniture") or []) if isinstance(f, dict)]
    if raw_furn and int((summary.get("furniture") or {}).get("count") or 0) == 0:
        summary["furniture"] = {
            "count": len(raw_furn),
            "adopted": len(raw_furn),
            "excluded": 0,
            "excluded_ids": [],
            "names": [str(f.get("name") or f.get("id") or "") for f in raw_furn],
        }
    furn_tiers: list[dict] = []
    by_tier: dict[str, int] = {"B": 0, "A": 0, "Cuboid": 0}
    furn_plan_path: Path | None = None
    try:
        fp_out = art_dir / "furniture_plan.json"
        res_f = app_scene._plan_furniture_for_run(ir_path, art_dir=art_dir, out_json=fp_out)
        if isinstance(res_f, dict) and res_f.get("ok"):
            norm_f = _ap.core.normalize_furniture_plan(res_f)
            fp_out.write_text(json.dumps(norm_f, ensure_ascii=False, indent=2), encoding="utf-8")
            furn_plan_path = fp_out
            furn_tiers = list(norm_f.get("items") or [])
            src_by_tier = norm_f.get("by_tier") or {}
            by_tier = {
                "B": int(src_by_tier.get("B") or 0),
                "A": int(src_by_tier.get("A") or 0),
                "Cuboid": int(src_by_tier.get("Cuboid") or 0),
            }
    except Exception:  # noqa: BLE001 — 目录缺失时降级跳过，不阻断 3D 场景保存
        pass

    artifacts = [
        {"key": "ir", "path": str(ir_path), "source": "input", "step": "parse"},
        {"key": "stf", "path": str(stf_path), "source": "input", "step": "inputs"},
        {"key": "overlay_svg", "path": str(overlay_path), "source": "other", "step": "overlay"},
    ]
    if furn_plan_path is not None:
        artifacts.append({"key": "furniture_plan", "path": str(furn_plan_path), "source": "other", "step": "furniture"})

    space_name = str(sp.get("name") or b.get("name") or "3D 房间")
    snap = _ap._note_action(
        run_id,
        stage="inputs_ready",
        artifacts=artifacts,
        details={
            "parse": _ap._parse_details(summary),
            "room3d": {"source": "room3d_editor", "room": space_name},
        },
        receipt={
            "action": "room3d_save",
            "ok": True,
            "detail": f"{space_name} · {summary.get('room', {}).get('area_m2', 0)} m² / "
            f"{summary.get('luminaires', {}).get('total', 0)} 灯 / "
            f"{summary.get('furniture', {}).get('count', 0)} 家具",
        },
    )

    return 200, {
        "ok": True,
        "run_id": run_id,
        "manifest_stage": snap["stage"],
        "ir_path": str(ir_path),
        "summary": summary,
        "overlay": {"ok": True, "path": str(overlay_path), "svg": svg},
        "inputs": {
            "ok": True,
            "stf": str(stf_path),
            "prototypes": len(lamp_names),
            "lamp_names": lamp_names,
            "stf_trace": str(trace_path),
        },
        "furniture_tiers": furn_tiers,
        "by_tier": by_tier,
        "evidence": {"artifacts": {"ir": str(ir_path), "stf": str(stf_path), "svg": str(overlay_path)}},
    }
