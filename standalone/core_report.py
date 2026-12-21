# -*- coding: utf-8 -*-
"""抽数与报告、`.evo` 容器快检、家具规划与评估计划（从 core.py 拆出）。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from core_ctx import _core

_METRIC_KEYS = ("E_avg", "U0", "UGR", "Ra", "CCT", "LPD")


def _ies_basename(path_value: object) -> str:
    raw = str(path_value or "").strip()
    return Path(raw.replace("\\", "/")).name if raw else ""


def _lamp_identity_from_plan(
    plan: dict | None,
    candidates: dict | None = None,
    *,
    run_id: str | None = None,
) -> dict:
    """以同 run ``lamp_plan.json`` 为身份权威，候选清单只补元数据。"""
    groups = [g for g in ((plan or {}).get("groups") or []) if isinstance(g, dict)]
    cand_items = [
        c for c in ((candidates or {}).get("items") or []) if isinstance(c, dict)
    ]
    if not groups:
        return {
            "kind": "lamp_identity",
            "run_id": run_id,
            "ok": False,
            "identity_complete": False,
            "metadata_complete": False,
            "authoritative_source": "lamp_plan.json",
            "items": [],
            "totals": {"count": 0, "model_count": 0, "group_count": 0},
            "missing": ["本 run 缺少 lamp_plan.json 或 groups 为空，灯具身份未验证"],
            "warnings": [],
        }

    items: list[dict] = []
    required_missing: list[str] = []
    candidate_missing = candidates is None
    metadata_missing: list[str] = []
    for idx, group in enumerate(groups):
        model = str(group.get("model") or "").strip()
        sku = str(group.get("sku") or "").strip()
        ies_path = str(group.get("ies_path") or "").strip()
        ies_file = _ies_basename(ies_path) or str(
            group.get("ies_file") or group.get("file_name") or ""
        ).strip()
        ies_sha256 = str(group.get("ies_sha256") or "").strip()
        try:
            count = int(group.get("count"))
        except (TypeError, ValueError):
            count = None

        missing_fields = [
            name for name, value in (
                ("sku", sku),
                ("model", model),
                ("count", count if count and count > 0 else None),
                ("ies_path", ies_path),
                ("ies_file", ies_file),
                ("ies_sha256", ies_sha256),
            ) if not value
        ]
        group_id = str(group.get("id") or f"group-{idx + 1}")
        required_missing.extend(f"{group_id}.{name}" for name in missing_fields)

        matches = [
            c for c in cand_items
            if sku and model and ies_sha256
            and str(c.get("sku") or "").strip() == sku
            and str(c.get("model") or "").strip() == model
            and str(c.get("ies_sha256") or "").strip() == ies_sha256
        ]
        if candidate_missing:
            metadata_status = "missing_candidate_file"
            meta: dict = {}
        elif len(matches) == 1:
            metadata_status = "matched"
            meta = matches[0]
        elif not matches:
            metadata_status = "missing_candidate_match"
            meta = {}
        else:
            metadata_status = "ambiguous_candidate_match"
            meta = {}
        if metadata_status != "matched":
            metadata_missing.append(f"{group_id}:{metadata_status}")

        items.append({
            "id": group_id,
            "space": group.get("space"),
            "symbol": group.get("symbol"),
            "kind": group.get("kind"),
            "count": count,
            "sku": sku or None,
            "model": model or None,
            "ies_path": ies_path or None,
            "ies_file": ies_file or None,
            "ies_sha256": ies_sha256 or None,
            "manufacturer": meta.get("manufacturer"),
            "power_w": meta.get("power_w"),
            "flux_lm": meta.get("flux_lm"),
            "cct_k": meta.get("cct_k"),
            "cri": meta.get("cri"),
            "source_url": meta.get("source_url"),
            "metadata_status": metadata_status,
            "metadata_missing": [
                name for name in ("manufacturer", "power_w", "flux_lm", "cct_k", "cri")
                if meta.get(name) is None
            ],
        })

    total_count = sum(int(i.get("count") or 0) for i in items)
    model_count = len({i["model"] for i in items if i.get("model")})
    missing = (
        ["lamp_plan 身份字段缺失：" + "、".join(required_missing)]
        if required_missing else []
    )
    warnings: list[str] = []
    if candidate_missing:
        warnings.append(
            "本 run 缺少 lamp_candidates.json；厂商/功率/光通量/CCT/CRI 元数据未验证"
        )
    elif metadata_missing:
        warnings.append(
            "候选元数据未完成精确匹配：" + "、".join(metadata_missing)
        )
    return {
        "kind": "lamp_identity",
        "run_id": run_id,
        "ok": not required_missing,
        "identity_complete": not required_missing,
        "metadata_complete": bool(cand_items) and not metadata_missing,
        "authoritative_source": "lamp_plan.json",
        "items": items,
        "totals": {
            "count": total_count,
            "model_count": model_count,
            "group_count": len(items),
        },
        "missing": missing,
        "warnings": warnings,
    }


def _lamp_report_verify(plan: dict | None, report_values: dict | None) -> dict:
    """核对同 run 报告中的型号/数量与 ``lamp_plan`` 是否一致。"""
    evidence = {
        "ies_bytes_verified": False,
        "sku_checked": False,
        "note": "报告只核对型号与数量；IES 字节由外部文件 SHA 核对，SKU 关系未验证",
    }
    if not isinstance(plan, dict) or not plan.get("groups"):
        return {
            "ok": False,
            "status": "unverified",
            "code": "missing_lamp_plan",
            "summary": "本 run 缺少 lamp_plan.json，报告灯具身份未验证",
            "mismatches": [],
            "evidence": evidence,
        }
    expected: dict[str, int] = {}
    for group in plan.get("groups") or []:
        if not isinstance(group, dict):
            continue
        model = str(group.get("model") or "").strip()
        try:
            count = int(group.get("count"))
        except (TypeError, ValueError):
            count = 0
        if not model or count <= 0:
            return {
                "ok": False,
                "status": "invalid",
                "code": "plan_identity_invalid",
                "summary": "lamp_plan 存在空型号或非正数量，报告身份无法核对",
                "mismatches": [{"code": "plan_identity_invalid", "model": model or None}],
                "evidence": evidence,
            }
        expected[model] = expected.get(model, 0) + count

    rv = report_values if isinstance(report_values, dict) else {}
    if isinstance(rv.get("values"), dict):
        rv = rv["values"]
    rows = rv.get("luminaire_types")
    if not isinstance(rows, list) or not rows:
        rows = rv.get("luminaires")
    if not isinstance(rows, list) or not rows:
        return {
            "ok": False,
            "status": "unverified",
            "code": "report_lamp_table_missing",
            "summary": "报告中未读到灯具型号表，报告灯具身份未验证",
            "expected": expected,
            "actual": {},
            "mismatches": [{"code": "report_lamp_table_missing"}],
            "evidence": evidence,
        }

    actual: dict[str, int] = {}
    mismatches: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        model = str(row.get("model") or "").strip()
        if not model:
            mismatches.append({"code": "report_model_missing_field"})
            continue
        try:
            count = int(row.get("count"))
        except (TypeError, ValueError):
            count = 0
        actual[model] = actual.get(model, 0) + count

    for model in sorted(set(expected) - set(actual)):
        mismatches.append({
            "code": "report_model_missing",
            "model": model,
            "expected_count": expected[model],
        })
    for model in sorted(set(actual) - set(expected)):
        mismatches.append({
            "code": "report_model_extra",
            "model": model,
            "actual_count": actual[model],
        })
    for model in sorted(set(expected) & set(actual)):
        if expected[model] != actual[model]:
            mismatches.append({
                "code": "report_count_mismatch",
                "model": model,
                "expected_count": expected[model],
                "actual_count": actual[model],
            })

    if not mismatches:
        return {
            "ok": True,
            "status": "verified",
            "code": "ok",
            "summary": f"报告型号/数量与 lamp_plan 一致（{len(expected)} 型号 / {sum(expected.values())} 盏）",
            "expected": expected,
            "actual": actual,
            "mismatches": [],
            "evidence": evidence,
        }
    return {
        "ok": False,
        "status": "mismatch",
        "code": str(mismatches[0].get("code") or "report_identity_mismatch"),
        "summary": f"报告与 lamp_plan 有 {len(mismatches)} 项身份不一致",
        "expected": expected,
        "actual": actual,
        "mismatches": mismatches,
        "evidence": evidence,
    }


def _verify_lamp_plan_ies(
    plan: dict | None,
    *,
    plan_path: Path | str | None = None,
) -> dict:
    """核对同 run lamp_plan 指向的外部 IES 文件 SHA。"""
    groups = [g for g in ((plan or {}).get("groups") or []) if isinstance(g, dict)]
    if not groups:
        return {
            "ok": False,
            "status": "unverified",
            "code": "missing_lamp_plan",
            "summary": "本 run 缺少 lamp_plan.json，外部 IES 指纹未验证",
            "items": [],
            "ies_bytes_verified": False,
        }
    items: list[dict] = []
    for idx, group in enumerate(groups):
        raw_path = str(group.get("ies_path") or "").strip()
        expected = str(group.get("ies_sha256") or "").strip()
        actual = None
        reason = ""
        path = Path(raw_path).expanduser() if raw_path else None
        if path is not None and not path.is_absolute() and plan_path is not None:
            path = Path(plan_path).expanduser().resolve().parent / path
        if path is None or not path.is_file():
            reason = "ies_not_found"
        elif not expected:
            reason = "ies_sha_missing"
        else:
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual.casefold() != expected.casefold():
                reason = "ies_sha_mismatch"
        items.append({
            "id": str(group.get("id") or f"group-{idx + 1}"),
            "model": group.get("model"),
            "ies_path": raw_path or None,
            "expected_sha256": expected or None,
            "actual_sha256": actual,
            "ok": not reason,
            "reason": reason or "ok",
        })
    bad = [i for i in items if not i["ok"]]
    return {
        "ok": not bad,
        "status": "verified" if not bad else "mismatch",
        "code": "ok" if not bad else str(bad[0]["reason"]),
        "summary": (
            f"外部 IES 指纹一致（{len(items)} 个）"
            if not bad else f"外部 IES 指纹有 {len(bad)} 项未通过"
        ),
        "items": items,
        "ies_bytes_verified": not bad,
    }


def _ugr_max(ugr) -> float | None:
    """UGR 在结果包里是点记录列表（未勾眩光则为 None）→ 取最不利值。"""
    if isinstance(ugr, dict):
        value = ugr.get("ugr_max")
        return float(value) if value is not None else None
    if isinstance(ugr, list):
        vals = [r.get("ugr_max") for r in ugr
                if isinstance(r, dict) and r.get("ugr_max") is not None]
        return float(max(vals)) if vals else None
    return None


def _metrics_of(pkg: dict) -> dict:
    """结果包 → 六项指标。键名与交付摘要、判据表一致；抽不到的字段留 None。"""
    wp = pkg.get("workplane") or {}
    il = wp.get("illuminance") or {}
    extra = pkg.get("metrics_extra") or {}
    return {
        "E_avg": il.get("avg_lx"),
        "U0": il.get("uniformity_u0"),
        "UGR": _ugr_max(wp.get("ugr")),
        "Ra": extra.get("ra"),
        "CCT": extra.get("cct_k"),
        "LPD": extra.get("lpd_w_m2"),
    }


def _cross_check_lum(lum_drawing: str | None, pkg: dict) -> dict:
    """灯具布局图可选：给了就核灯位数，没给就如实说「单路」，不假装双路。"""
    if not lum_drawing:
        return {"status": "单路", "note": "未提供灯具布局图，指标只来自报表 PDF 文本层"}
    try:
        _core._ensure_optiflow_summary()
        import ezdxf

        from optiflow.adapters.dialux.dxf import ParseConfig, extract_luminaires

        lumis = extract_luminaires(ezdxf.readfile(lum_drawing), ParseConfig())
    except Exception as e:  # noqa: BLE001 - 对照失败不能把主报告带下水
        return {"status": "未对照", "note": f"灯具图读不了：{str(e)[-160:]}"}
    report_count = (pkg.get("luminaires") or {}).get("count")
    if report_count is None:
        return {"status": "未对照",
                "drawing": len(lumis), "report": None,
                "note": f"灯具图 {len(lumis)} 个灯位；报表无灯具表可对"}
    same = len(lumis) == int(report_count)
    return {
        "status": "一致" if same else "不一致",
        "drawing": len(lumis), "report": int(report_count),
        "note": "" if same else "灯位数不一致，先核对图纸与报表是否同一版",
    }


def run_report(pdf: str, lum_drawing: str | None, out_dir: str) -> dict:
    """报表 PDF → 六项指标 ＋ 取证结论；灯具布局图可选。"""
    if not str(pdf or "").strip():
        return {"ok": False, "error": "缺少 pdf 路径（报表 PDF 必填）"}
    src = Path(pdf)
    if not src.exists():
        return {"ok": False, "error": f"报表 PDF 不存在：{src}"}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        _core._ensure_optiflow_summary()
        from optiflow.adapters.dialux.report import extract

        pkg = extract(src)
    except Exception as e:  # noqa: BLE001 - 壳层给人话，不甩裸栈
        return {"ok": False, "error": f"抽数失败：{str(e)[-300:]}"}
    metrics = _metrics_of(pkg)
    verdict = {k: ("取证" if v is not None else "未取证") for k, v in metrics.items()}
    cross = _cross_check_lum(lum_drawing, pkg)
    payload = {
        **metrics,
        "verdict": verdict,
        "source_pdf": str(src),
        "package_missing": pkg.get("_missing") or [],
        "cross_check": cross,
    }
    metrics_json = out / "metrics.json"
    metrics_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "metrics": metrics,
        "verdict": verdict,
        "metrics_json": str(metrics_json),
        "package_missing": payload["package_missing"],
        "cross_check": cross,
    }


def extract_report(pdf: str, out_html: Path, out_json: Path, *, not_before: float | None = None) -> dict:
    out_html.parent.mkdir(parents=True, exist_ok=True)
    src = Path(pdf).expanduser()
    if not src.is_file():
        return {"ok": False, "code": "report.not_found",
                "message": f"文件不存在：{pdf}", "error": f"文件不存在：{pdf}"}
    if src.suffix.lower() != ".pdf":
        msg = f"这不是 PDF：{src.name}（这里要 DIALux 导出的报告 PDF）"
        return {"ok": False, "code": "report.not_pdf", "message": msg, "error": msg}
    for stale in (out_json, out_html):
        try:
            stale.unlink()
        except FileNotFoundError:
            pass
    try:
        args = ["--pdf", pdf, "--out-html", str(out_html), "--out-json", str(out_json),
                "--criteria-dir", str(out_json.parent)]
        if not_before is not None:
            args.extend(["--not-before", str(not_before)])
        r = _core._run(_core._script_cmd("tools/report.py", args))
    except Exception as exc:  # noqa: BLE001 - 起不来也要落成 ok=False，不甩栈
        msg = f"抽数脚本起不来：{exc}"
        return {"ok": False, "code": "report.runner_failed", "message": msg, "error": msg}
    if r.get("code") != 0 or not out_json.exists():
        code, message = "report.failed", ""
        parsed_err = False
        for stream in (r.get("out") or "", r.get("err") or ""):
            for ln in reversed(stream.splitlines()):
                s = ln.strip()
                if not s.startswith("{"):
                    continue
                try:
                    payload = json.loads(s)
                except ValueError:
                    continue
                if isinstance(payload, dict) and payload.get("ok") is False:
                    code = str(payload.get("code") or code)
                    message = str(payload.get("message") or payload.get("error") or s)
                    parsed_err = True
                    break
            if parsed_err:
                break
        if not parsed_err:
            raw = (r.get("err") or r.get("out") or "").strip()
            tail = [ln for ln in raw.splitlines() if ln.strip()]
            message = (tail[-1] if tail else "抽数失败")[-400:]
        return {"ok": False, "code": code, "message": message, "error": message}
    return {"ok": True, "html": str(out_html), "values": json.loads(out_json.read_text(encoding="utf-8"))}


def inspect_evo_fast(
    evo_path: str | Path,
    *,
    expected_count: int | None = None,
    expected_stf_path: str | Path | None = None,
    require_real_products: bool = False,
    expected_lamp_plan: dict | None = None,
) -> dict:
    """D2-A `.evo` 容器 STEP 毫秒级快检，返回结构化容器摘要与比对校验。"""
    import hashlib

    _core._ensure_optiflow_summary()
    from optiflow.adapters.dialux.evo_container import (
        inspect_evo_container,
        verify_evo_against_plan,
    )

    info = inspect_evo_container(evo_path)
    stf_sha256: str | None = None
    if expected_stf_path is not None:
        sp = Path(expected_stf_path)
        if sp.is_file():
            stf_sha256 = hashlib.sha256(sp.read_bytes()).hexdigest()

    verify = verify_evo_against_plan(
        info,
        expected_count=expected_count,
        expected_stf_sha256=stf_sha256,
        require_real_products=require_real_products,
        expected_lamp_plan=expected_lamp_plan,
    )
    return {
        **info,
        "verify": verify,
    }


def plan_furniture_from_ir(
    ir_path: str | Path | dict,
    *,
    out_json: Path | None = None,
    catalog_path: str | Path | None = None,
) -> dict:
    """结合外置 DIALux 家具库清单（494 条实测包围盒）匹配家具类别与高度。"""
    if isinstance(ir_path, dict):
        ir = ir_path
    else:
        src = Path(ir_path).expanduser()
        if not src.is_file():
            return {"ok": False, "code": "missing_ir", "error": f"找不到 IR 文件：{ir_path}"}
        try:
            ir = json.loads(src.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return {"ok": False, "code": "invalid_ir", "error": f"IR 读不了：{exc}"}

    _core._ensure_optiflow_summary()
    from optiflow.furniture_catalog import plan_furniture_from_ir as _plan

    res = _plan(ir, catalog_path=catalog_path)
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        res = {**res, "path": str(out_json)}
    return res


def build_eval_plan(
    ir_path: str | Path,
    out_json: Path | None = None,
    *,
    answers: dict | None = None,
    resolve_unanswered: str | None = None,
    room_type: str | None = None,
) -> dict:
    """Task 2.1：按 `evaluation_mode` + UGR 坐席点 + 全室标准网格生成 `eval_plan.json`。"""
    src = Path(ir_path).expanduser()
    if not src.is_file():
        return {"ok": False, "code": "missing_ir", "error": f"找不到 IR 文件：{ir_path}"}
    try:
        ir = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "code": "invalid_ir", "error": f"IR 读不了：{exc}"}

    _core._ensure_optiflow_summary()
    from optiflow.eval_plan import build_eval_plan as _build

    plan = _build(
        ir,
        answers=answers,
        resolve_unanswered=resolve_unanswered,
        room_type=room_type,
    )
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "path": str(out_json) if out_json is not None else None,
        "plan": plan,
    }
