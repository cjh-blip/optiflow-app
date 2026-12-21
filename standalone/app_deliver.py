"""交付领域：报告分轨、交付说明、版本修订、交付打包。"""
from __future__ import annotations

import criteria as criteria_mod
import hashlib
import json
import time
from pathlib import Path
from app_ctx import _ap

def _criteria_payload() -> dict:
    """当前生效判据（JSON 安全）：界面判据卡与达标标记都吃这份。"""
    rules, source = criteria_mod.effective(_ap.WORK)
    crit: dict[str, dict] = {}
    for metric, rule in rules.items():
        crit[metric] = {k: rule.get(k) for k in
                        ("label", "op", "value", "unit", "standard", "table", "clause")}
        crit[metric]["overridden"] = bool(rule.get("overridden"))
        crit[metric]["clause_text"] = criteria_mod.clause_of(rule)
    return {"ok": True, "criteria": crit, "source": source,
            "metric_keys": dict(criteria_mod.METRIC_TO_RULE)}

def _report_split(values: dict, manifest: dict | None) -> tuple[dict, dict]:
    """把一次抽数分成「预估」与「实测」两轨，每个数带 source。

    实测来自 DIALux 报告 PDF 的文本层（source=dialux_report）。
    预估只认清单里登记过的 ``details.estimate``（由设计步写入）；没有就明说没有，
    不用报告里的数反推一个「预估值」——那等于自己给自己出题自己答。
    """
    rules, _src = criteria_mod.effective(_ap.WORK)
    metrics: dict[str, dict] = {}
    missing: list[dict] = []
    for key, label, unit, field, clause in _ap.METRIC_MAP:
        if field is None:
            missing.append({"key": key, "label": label,
                            "why": "报告里没有带标签的值（DIALux 算了，但没写成可读文本）"})
            continue
        # 判据不再写死：复核表有条目的用判据串，没有的（CCT）维持静态文案
        if key in criteria_mod.METRIC_TO_RULE:
            clause = criteria_mod.clause_of(rules.get(criteria_mod.METRIC_TO_RULE[key]))
        v = values.get(field)
        if v is None:
            missing.append({"key": key, "label": label, "why": f"报告文本里没读到 `{field}`"})
            continue
        metrics[key] = {"label": label, "value": v, "unit": unit,
                        "source": "dialux_report", "clause": clause}

    est = ((manifest or {}).get("details") or {}).get("estimate") or {}
    if est:
        estimate = {"available": True, "source": est.get("source") or "lumen_method", **est}
    else:
        estimate = {"available": False, "source": "missing",
                    "reason": "这次运行没有算法预估：预估来自运行区 plan 步的 metrics，"
                              "单独抽数不产生预估"}
    actual_payload = {
        "available": bool(metrics),
        "source": "dialux_report",
        "metrics": metrics,
        "missing": missing,
    }
    if values.get("surfaces") is not None:
        actual_payload["surfaces"] = values.get("surfaces") or []
    if values.get("points") is not None:
        actual_payload["points"] = values.get("points") or []
    if values.get("room_workplane") is not None:
        actual_payload["room_workplane"] = values.get("room_workplane")
    if values.get("desktop_summary") is not None:
        actual_payload["desktop_summary"] = values.get("desktop_summary")
    return estimate, actual_payload

def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _delivery_artifact(run_id: str, name: str) -> Path | None:
    if run_id:
        return _ap._run_artifact_file_strict(run_id, name)
    return _ap._run_artifact_file(None, name)


def _same_run_evidence(
    manifest: dict | None,
    run_id: str,
    path: Path,
    *,
    source: str,
) -> bool:
    if not run_id:
        return True
    try:
        resolved = path.expanduser().resolve()
    except (OSError, ValueError):
        resolved = None
    try:
        artifact_dir = _ap._run_artifact_dir(run_id).resolve()
        if resolved == artifact_dir or artifact_dir in resolved.parents:
            return True
    except Exception:  # noqa: BLE001 - 伪 workflow 无 store 时只靠 manifest 登记判定
        artifact_dir = None
    for item in (manifest or {}).get("artifacts") or []:
        if not isinstance(item, dict) or item.get("source") != source:
            continue
        raw = str(item.get("path") or "").strip()
        if not raw:
            continue
        try:
            registered = Path(raw).expanduser().resolve()
            if resolved is not None and registered == resolved:
                return True
            if artifact_dir is not None and (
                registered == artifact_dir or artifact_dir in registered.parents
            ):
                return True
        except (OSError, ValueError):
            continue
    return False


def _run_evidence_path(
    manifest: dict | None,
    run_id: str,
    *,
    source: str,
    suffix: str,
) -> Path | None:
    if not run_id:
        return None
    for item in reversed((manifest or {}).get("artifacts") or []):
        if not isinstance(item, dict) or item.get("source") != source:
            continue
        raw = str(item.get("path") or "").strip()
        if not raw:
            continue
        path = Path(raw).expanduser()
        if path.suffix.casefold() == suffix.casefold() and path.is_file():
            return path
    return None


def _add_missing(missing: list[dict], what: str, why: str, how: str) -> None:
    if not any(str(item.get("what") or "") == what for item in missing):
        missing.append({"what": what, "why": why, "how": how})


def _delivery_note(manifest: dict | None, entries: list, missing: list, note: str,
                   lamps: dict | None = None, evo_check: dict | None = None) -> str:
    """方案说明.md：一页纸说清「这是什么、数从哪来、还缺什么」。"""
    d = (manifest or {}).get("details") or {}
    real = d.get("real_results") or {}
    metrics = real.get("metrics") or {}
    run_id = (manifest or {}).get("run_id") or "（未绑定运行）"
    lines = [
        "# 光枢交付包",
        "",
        f"- 生成时间：{time.strftime('%Y-%m-%d %H:%M')}",
        f"- 运行编号：`{run_id}`",
        f"- 运行阶段：{(manifest or {}).get('stage') or '—'}",
    ]
    # 这份包「有没有人核对过」必须写在第一屏：数是真的，但没对过的也得说没对过。
    if real.get("count_check"):
        lines.append(f"- 落灯数核对：{real['count_check']}")
    if evo_check:
        ver = evo_check.get("verify") or {}
        if ver.get("summary"):
            lines.append(f"- 工程容器快检：{ver['summary']}")
    if not (manifest or {}).get("confirmations"):
        lines.append("- 确认快照：没有（这次没有人工或自动确认记录）")
    if not (manifest or {}).get("selection"):
        lines.append("- 选灯快照：没有（数量校验没有依据，只能按报告读取）")
    if note.strip():
        lines += ["", "## 说明", "", note.strip()]
    lines += ["", "## 六项指标（只列真有的）", ""]
    if metrics:
        lines += ["| 指标 | 值 | 来源 |", "|---|---|---|"]
        src = real.get("source") or "dialux"
        for k, v in metrics.items():
            lines.append(f"| {k} | {v} | {src} |")
    else:
        lines.append("本次没有实算记录：报告里的数字来自 DIALux 导出的 PDF，见 `报告/`。")
    lamp_items = [i for i in ((lamps or {}).get("items") or []) if isinstance(i, dict)]
    if lamps is not None:
        lines += ["", "## 灯具身份（同 run lamp_plan.json）", ""]
        lines.append(
            "- 权威来源：`lamp_plan.json`；候选清单只按精确 `sku + model + ies_sha256` "
            "补充厂商、功率、光通量、CCT、CRI 元数据。"
        )
        if lamps.get("totals"):
            totals = lamps["totals"]
            lines.append(
                f"- 身份汇总：{totals.get('model_count', 0)} 型号 / "
                f"{totals.get('count', 0)} 盏 / {totals.get('group_count', 0)} 组"
            )
        for warning in lamps.get("warnings") or []:
            lines.append(f"- 元数据提示：{warning}")
        for item_missing in lamps.get("missing") or []:
            lines.append(f"- 身份缺失：{item_missing}")
        if lamp_items:
            lines += [
                "",
                "| 型号 | SKU | 数量 | IES 文件 | IES SHA 前 8 位 | 厂商 | 功率 W | 光通量 lm | CCT K | CRI | 元数据 |",
                "|---|---|---:|---|---|---|---:|---:|---:|---:|---|",
            ]
        else:
            lines.append("本 run 没有可用的 `lamp_plan.json` 灯具身份表，身份未验证。")
        for i in lamp_items:
            fp = str(i.get("ies_sha256") or "")[:8] or "缺失/未验证"
            status = str(i.get("metadata_status") or "unverified")
            meta_label = {
                "matched": "已匹配候选元数据",
                "missing_candidate_file": "候选文件缺失，元数据未验证",
                "missing_candidate_match": "候选精确匹配缺失，元数据未验证",
                "ambiguous_candidate_match": "候选匹配不唯一，元数据未验证",
            }.get(status, "元数据未验证")
            lines.append(
                f"| `{i.get('model') or '缺失/未验证'}` | "
                f"`{i.get('sku') or '缺失/未验证'}` | "
                f"{i.get('count') if i.get('count') is not None else '缺失/未验证'} | "
                f"`{i.get('ies_file') or '缺失/未验证'}` | `{fp}` | "
                f"{i.get('manufacturer') or '缺失/未验证'} | "
                f"{i.get('power_w') if i.get('power_w') is not None else '缺失/未验证'} | "
                f"{i.get('flux_lm') if i.get('flux_lm') is not None else '缺失/未验证'} | "
                f"{i.get('cct_k') if i.get('cct_k') is not None else '缺失/未验证'} | "
                f"{i.get('cri') if i.get('cri') is not None else '缺失/未验证'} | "
                f"{meta_label} |"
            )
        report_check = (lamps or {}).get("report_check")
        if isinstance(report_check, dict):
            lines.append(f"- 报告回读核对：{report_check.get('summary') or report_check.get('code')}")
        ies_check = (lamps or {}).get("ies_check")
        if isinstance(ies_check, dict):
            lines.append(f"- 外部 IES 核对：{ies_check.get('summary') or ies_check.get('code')}")
    lines += ["", "## 包内容", ""]
    if entries:
        lines += ["| 路径 | 字节 | sha256 |", "|---|---|---|"]
        for e in entries:
            lines.append(f"| `{e['path']}` | {e['bytes']} | `{e['sha256'][:16]}…` |")
    else:
        lines.append("（空包）")
    lines += ["", "## 缺件", ""]
    if missing:
        lines += ["| 缺什么 | 为什么 | 怎么补 |", "|---|---|---|"]
        for m in missing:
            lines.append(f"| {m['what']} | {m['why']} | {m['how']} |")
    else:
        lines.append("齐了。")
    lines += [
        "",
        "---",
        "",
        "数字纪律：标 `measured` / `dialux` 的是软件算出来或报告里读出来的；",
        "标 `estimated` 的是算法预估；没跑的写「缺」，不拿预估去补实测的空位。",
        "",
    ]
    return "\n".join(lines)

def _record_revision(
    manifest: dict | None,
    *,
    source: str,
    summary: str,
    assets: dict | None = None,
) -> tuple[str, list[dict]]:
    """追加可审计的工程迭代版本记录（V1 / V2 / ...），兼容无此字段的历史 run。"""
    details = (manifest or {}).get("details") or {}
    existing = details.get("revisions")
    revs: list[dict] = [dict(r) for r in existing] if isinstance(existing, list) else []
    rev = f"V{len(revs) + 1}"
    revs.append({
        "revision": rev,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": source,
        "summary": summary,
        "assets": assets or {},
    })
    return rev, revs

def _build_delivery(run_id: str, evo: str | None, pdf: str | None, note: str = "") -> dict:
    """把一次运行的产物打成一个 zip，并列出缺件。

    为什么不只用 ``workflow.deliver``：那一步只推进阶段、登记产物，交到用户手上
    仍是一堆散落的文件夹。用户要的是「一个包，能直接发给别人」。
    缺件不补假：缺就写缺，写清怎么补。
    """
    import zipfile

    manifest = None
    if run_id:
        try:
            manifest = _ap._workflow().status(run_id)
        except KeyError:
            return _ap._fail("no_run", f"找不到任务 {run_id}")

    stamp = time.strftime("%Y%m%d-%H%M")
    root = _ap.WORK / "deliver" / (run_id or f"manual-{stamp}")
    root.mkdir(parents=True, exist_ok=True)
    files: list[tuple[str, Path]] = []
    missing: list[dict] = []

    plan_path = _delivery_artifact(run_id, "lamp_plan.json")
    plan = _ap._read_json_opt(plan_path) if plan_path else None
    if not isinstance(plan, dict):
        plan = None
    cand_path = _delivery_artifact(run_id, "lamp_candidates.json")
    candidates = _ap._read_json_opt(cand_path) if cand_path else None
    if not isinstance(candidates, dict):
        candidates = None

    if run_id:
        lamp_identity = _ap._lamp_identity_from_plan(plan, candidates, run_id=run_id)
    elif plan is not None:
        lamp_identity = _ap._lamp_identity_from_plan(plan, candidates)
    else:
        lamp_identity = candidates

    if plan_path is not None and plan_path.is_file():
        files.append(("数据/lamp_plan.json", plan_path))
    if cand_path is not None and cand_path.is_file():
        files.append(("数据/灯具清单.json", cand_path))

    if run_id and isinstance(lamp_identity, dict) and not lamp_identity.get("ok"):
        reasons = lamp_identity.get("missing") or ["本 run 缺少可核对的 lamp_plan.json"]
        _add_missing(
            missing,
            "灯具身份（lamp_plan.json）",
            "；".join(str(item) for item in reasons),
            "在本次运行重新生成 lamp_plan.json，再重跑交付",
        )

    if not evo and run_id:
        evo_evidence = _run_evidence_path(
            manifest, run_id, source="dialux_project", suffix=".evo"
        )
        evo = str(evo_evidence) if evo_evidence else ""
    if not pdf and run_id:
        pdf_evidence = _run_evidence_path(
            manifest, run_id, source="dialux_report", suffix=".pdf"
        )
        pdf = str(pdf_evidence) if pdf_evidence else ""

    evo_check = None
    if evo:
        p = Path(evo).expanduser()
        if p.is_file():
            files.append((f"工程/{p.name}", p))
            if run_id and not _same_run_evidence(
                manifest, run_id, p, source="dialux_project"
            ):
                _add_missing(
                    missing,
                    "DIALux 工程来源（同 run）",
                    "传入的 .evo 不在本 run artifacts 中，也未登记为本 run 的 dialux_project",
                    "使用本 run 的 room.evo，或先在本次运行登记该工程",
                )
            try:
                sel = (manifest or {}).get("selection") or {}
                sel_count = sel.get("total_count")
                if sel_count is None and sel.get("items"):
                    sel_count = sum(int(i.get("count") or 0) for i in sel["items"])
                stf_cand = _delivery_artifact(run_id, "room.stf")
                evo_check = _ap.core.inspect_evo_fast(
                    p,
                    expected_count=int(sel_count) if sel_count is not None else None,
                    expected_stf_path=stf_cand if (stf_cand and stf_cand.is_file()) else None,
                    expected_lamp_plan=plan if plan and plan.get("groups") else None,
                )
                verify = evo_check.get("verify") or {}
                if not verify.get("ok"):
                    code = str(verify.get("code") or "evo_identity_mismatch")
                    _add_missing(
                        missing,
                        f"工程身份不一致（{code}）",
                        verify.get("summary") or "容器逐原型核对未通过",
                        "按同 run lamp_plan 在 DIALux 中重做批量换型，并重导 STF/工程",
                    )
            except Exception as exc:  # noqa: BLE001
                evo_check = {"ok": False, "error": str(exc)[-200:]}
                _add_missing(
                    missing,
                    "工程容器核对",
                    f"容器快检异常：{str(exc)[-200:]}",
                    "重新导出 .evo 后再核对",
                )
        else:
            _add_missing(missing, "DIALux 工程（.evo）", f"给的路径不存在：{evo}",
                         "在 DIALux 里另存一份，再把路径填进来")
    else:
        _add_missing(missing, "DIALux 工程（.evo）", "没有传工程文件",
                     "DIALux → 另存为 → 选到界面的「工程文件」")

    if pdf:
        p = Path(pdf).expanduser()
        if p.is_file():
            files.append((f"报告/{p.name}", p))
            if run_id and not _same_run_evidence(
                manifest, run_id, p, source="dialux_report"
            ):
                _add_missing(
                    missing,
                    "报告来源（同 run）",
                    "传入的 PDF 不在本 run artifacts 中，也未登记为本 run 的 dialux_report",
                    "使用本 run 导出的报告 PDF，或先在本次运行登记该报告",
                )
        else:
            _add_missing(missing, "仿真报告（PDF）", f"给的路径不存在：{pdf}",
                         "DIALux 报告页导出 PDF 后重新打包")
    else:
        _add_missing(missing, "仿真报告（PDF）", "没有传报告文件",
                     "DIALux 报告页 → 导出 PDF → 选到「报告 PDF」")

    for arc, rel in (("数据/report.json", "report.json"), ("数据/ir.json", "ir.json"),
                     ("数据/overlay.svg", "overlay.svg")):
        p = _delivery_artifact(run_id, rel)
        if p is not None and p.is_file():
            files.append((arc, p))

    if not ((manifest or {}).get("details") or {}).get("real_results"):
        _add_missing(missing, "实算记录", "这次运行没有落过真机结果",
                     "先送进 DIALux 算一遍，再打包（包里的数字才有出处）")
    rep_json_p = _delivery_artifact(run_id, "report.json")
    if rep_json_p is None or not rep_json_p.is_file():
        _add_missing(missing, "抽数结果（report.json）", "本 run 没跑过报告抽数",
                     "点「抽数报告」跑一次")

    import delivery

    entries: list[dict] = []
    for arc, src in files:
        entries.append({"path": arc, "bytes": src.stat().st_size, "sha256": _ap._sha256_file(src)})

    report_values = _ap._read_json_opt(rep_json_p)
    if report_values and isinstance(report_values.get("values"), dict):
        report_values = report_values["values"]

    report_check = None
    ies_check = None
    if run_id and plan is not None:
        report_check = _ap._lamp_report_verify(plan, report_values)
        if not report_check.get("ok"):
            _add_missing(
                missing,
                "报告灯具身份",
                report_check.get("summary") or str(report_check.get("code") or "未验证"),
                "用同 run 的真实 PDF 重新抽数，确认型号与数量均与 lamp_plan 一致",
            )
        ies_check = _ap._verify_lamp_plan_ies(plan, plan_path=plan_path)
        if not ies_check.get("ok"):
            _add_missing(
                missing,
                "外部 IES 指纹",
                ies_check.get("summary") or str(ies_check.get("code") or "未验证"),
                "恢复 lamp_plan 指向的同版 IES 文件，或重新选型生成方案",
            )

    lamps = dict(lamp_identity) if isinstance(lamp_identity, dict) else lamp_identity
    if isinstance(lamps, dict):
        if report_check is not None:
            lamps["report_check"] = report_check
        if ies_check is not None:
            lamps["ies_check"] = ies_check

    ov_svg_p = _delivery_artifact(run_id, "overlay.svg")
    overlay_svg = None
    if ov_svg_p is not None and ov_svg_p.is_file():
        try:
            overlay_svg = ov_svg_p.read_text(encoding="utf-8")
        except OSError:
            overlay_svg = None

    extra_svgs: dict[str, str] = {}
    c0_name = (
        "c0_orientation_dimmed.svg"
        if (
            _delivery_artifact(run_id, "c0_orientation_dimmed.svg") is not None
            and _delivery_artifact(run_id, "c0_orientation_dimmed.svg").is_file()
        )
        else "c0_orientation.svg"
    )
    c0_title = (
        "DALI 调光占比与 C0 朝向分布"
        if c0_name == "c0_orientation_dimmed.svg"
        else "布灯型号与 C0 朝向核对图"
    )
    for title_s, fname_s in (
        ("预估工作面等照度分布（仅直接照度）", "isolux_predicted.svg"),
        ("DALI 调光后等照度分布（仅直接照度）", "isolux_dimmed.svg"),
        (c0_title, c0_name),
        ("逐席位 UGR 眩光分布", "ugr_lollipop.svg"),
    ):
        sp_svg = _delivery_artifact(run_id, fname_s)
        if sp_svg is not None and sp_svg.is_file():
            try:
                extra_svgs[title_s] = sp_svg.read_text(encoding="utf-8")
            except OSError:
                pass
    dimming_plan = (
        _ap._read_json_opt(_delivery_artifact(run_id, "dimming_plan.json"))
        if run_id
        else None
    )

    rev, revisions = _ap._record_revision(
        manifest,
        source="delivery",
        summary=f"交付打包（{len(entries)} 项资产 / 缺 {len(missing)} 项）",
        assets={e["path"]: e["sha256"] for e in entries},
    )

    note_md = _ap._delivery_note(manifest, entries, missing, note, lamps, evo_check=evo_check)
    report_html = delivery.render_standalone_report_html(
        run_id=run_id or f"manual-{stamp}",
        manifest=manifest,
        report_values=report_values,
        overlay_svg=overlay_svg,
        lamps=lamps,
        assets=entries,
        revision=rev,
        note=note,
        extra_svgs=extra_svgs or None,
        dimming_plan=dimming_plan,
    )
    standalone_html_path = root / "方案报告.html"
    standalone_html_path.write_text(report_html, encoding="utf-8")
    if run_id:
        try:
            art_html = _ap._run_artifact_dir(run_id) / "方案报告.html"
            art_html.write_text(report_html, encoding="utf-8")
            standalone_html_path = art_html
        except Exception:  # noqa: BLE001 - 单测伪 _workflow 没有 store 时退回 root
            pass

    missing_md = "\n".join(
        ["# 缺件清单", ""] + ([f"- **{m['what']}**：{m['why']}。补法：{m['how']}" for m in missing]
                              or ["齐了。"])
    ) + "\n"
    artifacts_json_str = json.dumps(entries, ensure_ascii=False, indent=2)
    manifest_json_str = json.dumps(manifest, ensure_ascii=False, indent=2) if manifest else None

    generated_members: list[tuple[str, bytes]] = [
        ("方案说明.md", note_md.encode("utf-8")),
        ("方案报告.html", report_html.encode("utf-8")),
        ("证据/artifacts.json", artifacts_json_str.encode("utf-8")),
        ("缺失清单.md", missing_md.encode("utf-8")),
    ]
    if isinstance(lamps, dict):
        generated_members.append((
            "数据/灯具身份表.json",
            json.dumps(lamps, ensure_ascii=False, indent=2).encode("utf-8"),
        ))
    if manifest_json_str is not None:
        generated_members.append(("证据/manifest.json", manifest_json_str.encode("utf-8")))

    all_sha_entries: list[dict] = list(entries)
    for arc, raw_bytes in generated_members:
        all_sha_entries.append({
            "path": arc,
            "bytes": len(raw_bytes),
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
        })
    manifest_sha256 = {
        "kind": "delivery_manifest_sha256",
        "run_id": run_id or None,
        "revision": rev,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "complete": not missing,
        "missing_count": len(missing),
        "files": all_sha_entries,
        "digests": {e["path"]: e["sha256"] for e in all_sha_entries},
    }

    zip_path = root / f"光枢交付_{stamp}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for arc, src in files:
            zf.write(src, arc)
        for arc, raw_bytes in generated_members:
            zf.writestr(arc, raw_bytes)
        zf.writestr(
            "manifest_sha256.json",
            json.dumps(manifest_sha256, ensure_ascii=False, indent=2).encode("utf-8"),
        )

    if run_id:
        try:
            # 先把最终工程登记成产物（source=dialux_project），再推进阶段：
            # 平台 `deliver()` 里的「工程与报表必须同源」是按 source 找的，
            # 不先登记就等于那道闸永远看不到工程，静默放过。
            if evo and Path(evo).expanduser().is_file():
                try:
                    _ap._note_action(run_id, artifacts=[{
                        "key": "dialux_evo", "path": str(Path(evo).expanduser()),
                        "source": "dialux_project", "step": "deliver"}])
                except Exception as exc:  # noqa: BLE001 - 登记失败不能挡住已经打好的包
                    print(f"[deliver] evo artifact skipped: {exc}", flush=True)
            # delivered 只认「有非 stale 的 DIALux 实算产物」这一条。
            # 交付包本身是 delivery 产物，不能拿它把阶段推上去——否则等于自己给自己发证。
            has_real = any((a or {}).get("source") == "dialux_report"
                           for a in ((manifest or {}).get("artifacts") or []))
            params = {
                "artifacts": [
                    {"key": "delivery_zip", "path": str(zip_path),
                     "source": "delivery", "step": "deliver"},
                    {"key": "delivery_report_html", "path": str(standalone_html_path),
                     "source": "report", "step": "deliver"},
                ],
                "details": {
                    "delivery": {
                        "zip": str(zip_path),
                        "missing": len(missing),
                        "complete": not missing,
                        "revision": rev,
                    },
                    "revision": rev,
                    "revisions": revisions,
                },
                "receipt": {"action": "deliver", "ok": True,
                            "detail": f"{rev} · {len(entries)} 个文件 / 缺 {len(missing)} 件"},
            }
            if has_real:
                params["stage"] = "delivered"
            _ap._note_action(run_id, **params)
        except Exception as exc:  # noqa: BLE001 - 包已经打出来了，清单失败不能反手判死
            print(f"[deliver] manifest update failed: {exc}", flush=True)

    return {
        "ok": True,
        "run_id": run_id or None,
        "zip": str(zip_path),
        "bytes": zip_path.stat().st_size,
        "entries": entries,
        "missing": missing,
        "complete": not missing,
        "revision": rev,
        "manifest_sha256": manifest_sha256,
        "standalone_report_html": str(standalone_html_path),
        "hint": "" if not missing else _ap.ERROR_HINTS["deliver_incomplete"],
        **({"lamp_identity": lamps} if isinstance(lamps, dict) else {}),
        **({"evo_check": evo_check} if evo_check is not None else {}),
    }
