"""交接领域：交接包导出/接收、文件解析与内部合并。"""
from __future__ import annotations

from pathlib import Path
import json
import shutil
import time
from app_ctx import _ap

def _read_json_opt(path: Path | None) -> dict | None:
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None

def _resolve_handoff_file(b: dict, key: str, run_id: str, default_name: str) -> Path | None:
    raw = str(b.get(key) or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if p.is_file():
            return p
    if run_id:
        p = _ap._run_artifact_file(run_id, default_name)
        if p.is_file():
            return p
    return None

def _handoff_export(b: dict) -> tuple[int, dict]:
    """Task 3.3：一键导出标准交接包 ZIP（含 room.stf、ir/interior/eval_plan/IES 与 task.md）。"""
    import delivery

    run_id = _ap._ensure_run(b, kind="handoff_export")
    art_dir = _ap._run_artifact_dir(run_id)
    note = str(b.get("note") or "")

    files: list[tuple[str, Path]] = []
    missing: list[str] = []

    stf_p = _ap._resolve_handoff_file(b, "stf", run_id, "room.stf")
    ir_p = _ap._resolve_handoff_file(b, "ir", run_id, "ir.json")
    interior_p = _ap._resolve_handoff_file(b, "interior", run_id, "interior.json")
    lamp_plan_p = _ap._resolve_handoff_file(b, "lamp_plan", run_id, "lamp_plan.json")
    eval_plan_p = _ap._resolve_handoff_file(b, "eval_plan", run_id, "eval_plan.json")
    trace_p = _ap._resolve_handoff_file(b, "stf_luminaires", run_id, "stf_luminaires.json")
    cand_p = _ap._resolve_handoff_file(b, "lamp_candidates", run_id, "lamp_candidates.json")

    for arc, p, req_name in (
        ("room.stf", stf_p, "room.stf"),
        ("ir.json", ir_p, "ir.json"),
        ("interior.json", interior_p, None),
        ("lamp_plan.json", lamp_plan_p, None),
        ("eval_plan.json", eval_plan_p, None),
        ("stf_luminaires.json", trace_p, None),
    ):
        if p is not None and p.is_file():
            files.append((arc, p))
        elif req_name:
            missing.append(req_name)

    lamp_plan = _ap._read_json_opt(lamp_plan_p)
    eval_plan = _ap._read_json_opt(eval_plan_p)
    interior = _ap._read_json_opt(interior_p)
    ir_data = _ap._read_json_opt(ir_p)

    # 收集原厂 IES/LDT 文件（按路径和文件名去重）
    seen_ies: set[str] = set()
    ies_meta: list[dict] = []
    ies_candidates: list[tuple[str, str | None]] = []
    for g in (lamp_plan or {}).get("groups") or []:
        if isinstance(g, dict) and g.get("ies_path"):
            ies_candidates.append((str(g["ies_path"]), g.get("ies_sha256")))
    cand_data = _ap._read_json_opt(cand_p)
    for item in (cand_data or {}).get("items") or []:
        if isinstance(item, dict) and item.get("ies_path"):
            ies_candidates.append((str(item["ies_path"]), item.get("ies_sha256")))
    for raw_ies in b.get("ies_files") or []:
        if raw_ies:
            ies_candidates.append((str(raw_ies), None))

    for raw_path, hinted_sha in ies_candidates:
        p = Path(raw_path).expanduser()
        if not p.is_file():
            missing.append(f"ies/{p.name}")
            continue
        arc_name = f"ies/{p.name}"
        if arc_name in seen_ies:
            continue
        seen_ies.add(arc_name)
        files.append((arc_name, p))
        ies_meta.append({
            "filename": p.name,
            "sha256": hinted_sha or _ap._sha256_file(p),
            "bytes": p.stat().st_size,
        })

    ir_summary = None
    if ir_data:
        spaces = [
            sp for st in (ir_data.get("storeys") or [])
            for sp in (st.get("spaces") or [])
            if not str(sp.get("name") or "").startswith("家具_")
        ]
        sp0 = spaces[0] if spaces else {}
        ir_summary = {
            "ceil_h": sp0.get("ceil_h"),
            "ceiling_zones": sp0.get("ceiling_zones") or [],
            "surface_reflectances": sp0.get("surface_reflectances") or {},
            "openings": sp0.get("openings") or [],
        }

    task_md = delivery.render_handoff_task_md(
        run_id,
        ir_summary=ir_summary,
        lamp_plan=lamp_plan,
        eval_plan=eval_plan,
        interior=interior,
        stf_name=stf_p.name if stf_p else "room.stf",
        ies_files=ies_meta,
        note=note,
    )
    (art_dir / "task.md").write_text(task_md, encoding="utf-8")

    out_zip = art_dir / f"handoff_{run_id}.zip"
    built = delivery.build_handoff_zip(out_zip, run_id=run_id, files=files, task_md=task_md)
    (art_dir / "handoff_manifest_sha256.json").write_text(
        json.dumps(built["manifest_sha256"], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    try:
        _ap._note_action(
            run_id,
            artifacts=[
                {"key": "handoff_zip", "path": str(out_zip),
                 "source": "delivery", "step": "handoff_export"},
                {"key": "handoff_task_md", "path": str(art_dir / "task.md"),
                 "source": "other", "step": "handoff_export"},
            ],
            details={"handoff_export": {
                "zip": str(out_zip),
                "entries": built["entries"],
                "missing": missing,
            }},
            receipt={"action": "handoff_export", "ok": True,
                     "detail": f"{len(built['entries'])} 个文件 / 缺 {len(missing)} 项"},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[handoff/export] manifest update failed: {exc}", flush=True)

    return 200, {
        "ok": True,
        "run_id": run_id,
        "zip_path": str(out_zip),
        "task_md_path": str(art_dir / "task.md"),
        "entries": built["entries"],
        "missing": missing,
        "manifest_sha256": built["manifest_sha256"],
        "task_md": task_md,
    }

def _handoff_ingest(b: dict) -> tuple[int, dict]:
    """Task 3.3：外部复算成果（.evo / .pdf）拖回验收入库。"""
    evo_raw = str(b.get("evo") or "").strip()
    pdf_raw = str(b.get("pdf") or "").strip()
    if not evo_raw and not pdf_raw:
        return 400, _ap._fail("missing_ingest_files", "至少提供有效的 .evo 或 .pdf 文件路径")

    evo_src = Path(evo_raw).expanduser() if evo_raw else None
    pdf_src = Path(pdf_raw).expanduser() if pdf_raw else None
    if evo_src is not None and not evo_src.is_file():
        return 400, _ap._fail("missing_evo", f"找不到工程文件：{evo_raw}")
    if pdf_src is not None and not pdf_src.is_file():
        return 400, _ap._fail("missing_pdf", f"找不到报告 PDF：{pdf_raw}")

    rid_in = str(b.get("run_id") or "").strip()
    if rid_in:
        try:
            manifest = _ap._workflow().status(rid_in)
            run_id = rid_in
        except (KeyError, ValueError):
            run_id = _ap._ensure_run(b, kind="handoff_ingest")
            manifest = _ap._workflow().status(run_id)
    else:
        run_id = _ap._ensure_run(b, kind="handoff_ingest")
        manifest = _ap._workflow().status(run_id)

    art_dir = _ap._run_artifact_dir(run_id)
    warnings: list[str] = []
    assets: dict[str, dict] = {}
    artifacts_reg: list[dict] = []

    # 期望灯数推导：显式参数 > selection > lamp_plan.json > stf_luminaires.json
    exp_count = b.get("expected_count")
    if exp_count is None:
        sel = (manifest or {}).get("selection") or {}
        exp_count = sel.get("total_count")
        if exp_count is None and sel.get("items"):
            exp_count = sum(int(i.get("count") or 0) for i in sel["items"])
    if exp_count is None:
        lp = _ap._read_json_opt(_ap._run_artifact_file(run_id, "lamp_plan.json"))
        if lp:
            exp_count = lp.get("total_count")
            if exp_count is None and lp.get("groups"):
                exp_count = sum(int(g.get("count") or 0) for g in lp["groups"] if isinstance(g, dict))
    if exp_count is None:
        tr = _ap._read_json_opt(_ap._run_artifact_file(run_id, "stf_luminaires.json"))
        if tr and isinstance(tr.get("lamps"), list):
            exp_count = len(tr["lamps"])

    evo_check = None
    quantity_mismatch = False
    if evo_src is not None:
        if evo_src.resolve().parent == art_dir.resolve():
            evo_dest = evo_src
        else:
            evo_dest = art_dir / "room_ingested.evo"
            shutil.copy2(evo_src, evo_dest)
        assets["evo"] = {
            "path": str(evo_dest),
            "bytes": evo_dest.stat().st_size,
            "sha256": _ap._sha256_file(evo_dest),
            "source_name": evo_src.name,
        }
        artifacts_reg.append({
            "key": "ingested_evo", "path": str(evo_dest),
            "source": "dialux_project", "step": "handoff_ingest",
        })
        stf_cand = _ap._run_artifact_file(run_id, "room.stf")
        evo_check = _ap.core.inspect_evo_fast(
            evo_dest,
            expected_count=int(exp_count) if exp_count is not None else None,
            expected_stf_path=stf_cand if stf_cand.is_file() else None,
            require_real_products=bool(b.get("require_real_products", False)),
        )
        ver_code = (evo_check.get("verify") or {}).get("code")
        if ver_code == "QuantityMismatch":
            quantity_mismatch = True
            warnings.append(str(evo_check["verify"].get("summary") or "工程灯数不一致（QuantityMismatch）"))

    report_out = None
    estimate = None
    actual = None
    if pdf_src is not None:
        if pdf_src.resolve().parent == art_dir.resolve():
            pdf_dest = pdf_src
        else:
            pdf_dest = art_dir / "report_ingested.pdf"
            shutil.copy2(pdf_src, pdf_dest)
        assets["pdf"] = {
            "path": str(pdf_dest),
            "bytes": pdf_dest.stat().st_size,
            "sha256": _ap._sha256_file(pdf_dest),
            "source_name": pdf_src.name,
        }
        artifacts_reg.append({
            "key": "ingested_pdf", "path": str(pdf_dest),
            "source": "dialux_report", "step": "handoff_ingest",
        })
        out_html = art_dir / "report.html"
        out_json = art_dir / "report.json"
        rep = _ap.core.extract_report(str(pdf_dest), out_html, out_json)
        if rep.get("ok"):
            values = rep.get("values") or {}
            estimate, actual = _ap._report_split(values, manifest)
            report_out = {
                "ok": True,
                "values": values,
                "estimate": estimate,
                "actual": actual,
                "html": str(out_html),
                "json": str(out_json),
            }
            if out_json.is_file():
                assets["report_json"] = {
                    "path": str(out_json),
                    "bytes": out_json.stat().st_size,
                    "sha256": _ap._sha256_file(out_json),
                }
                artifacts_reg.append({
                    "key": "report_json", "path": str(out_json),
                    "source": "report", "step": "handoff_ingest",
                })
            if out_html.is_file():
                assets["report_html"] = {
                    "path": str(out_html),
                    "bytes": out_html.stat().st_size,
                    "sha256": _ap._sha256_file(out_html),
                }
        else:
            warnings.append(str(rep.get("message") or rep.get("error") or "PDF 抽数失败"))
            report_out = {"ok": False, "code": rep.get("code"), "error": rep.get("message") or rep.get("error")}

    manifest_sha_path = art_dir / "manifest_sha256.json"
    manifest_sha_payload = {
        "kind": "ingest_manifest_sha256",
        "run_id": run_id,
        "ingested_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": str(b.get("note") or ""),
        "quantity_mismatch": quantity_mismatch,
        "warnings": warnings,
        "assets": assets,
    }
    manifest_sha_path.write_text(
        json.dumps(manifest_sha_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    artifacts_reg.append({
        "key": "manifest_sha256", "path": str(manifest_sha_path),
        "source": "other", "step": "handoff_ingest",
    })

    real_details: dict = {
        "source": "handoff_ingest",
        **({"metrics": actual.get("metrics") or {}, "values": (report_out or {}).get("values") or {}} if actual else {}),
        **({"evo_check": evo_check} if evo_check is not None else {}),
        "quantity_mismatch": quantity_mismatch,
    }
    stage_target = "real_results" if (not quantity_mismatch and (actual is not None or evo_check is not None)) else None
    rev, revisions = _ap._record_revision(
        manifest,
        source="handoff_ingest",
        summary=("外部成果入库 QuantityMismatch" if quantity_mismatch else "外部成果验收入库"),
        assets={k: v.get("sha256") for k, v in assets.items() if isinstance(v, dict) and v.get("sha256")},
    )
    try:
        _ap._note_action(
            run_id,
            stage=stage_target,
            artifacts=artifacts_reg,
            details={
                "handoff_ingest": {
                    "assets": assets,
                    "quantity_mismatch": quantity_mismatch,
                    "warnings": warnings,
                    "manifest_sha256": str(manifest_sha_path),
                    "revision": rev,
                },
                "real_results": real_details,
                "revision": rev,
                "revisions": revisions,
            },
            receipt={
                "action": "handoff_ingest",
                "ok": not quantity_mismatch,
                "detail": (f"{rev} · QuantityMismatch" if quantity_mismatch else f"{rev} · 外部成果验收入库完成"),
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[handoff/ingest] manifest update failed: {exc}", flush=True)

    return 200, {
        "ok": True,
        "run_id": run_id,
        "revision": rev,
        "assets": assets,
        "evo_check": evo_check,
        "quantity_mismatch": quantity_mismatch,
        "report": report_out,
        "manifest_sha256_path": str(manifest_sha_path),
        "manifest_sha256": manifest_sha_payload,
        "warnings": warnings,
    }
