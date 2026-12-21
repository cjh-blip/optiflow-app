# -*- coding: utf-8 -*-
"""交付打包：把一次设计的产物收成一份可直接发出去的压缩包。

为什么单开一个模块而不是塞进 `core.py`：交付是「产物 → 清单」的动作，与「参数 → 动作」
的编排逻辑不同源；它要能被界面、HTTP、命令行三处复用，且将来要支持多方案对比（一份 job 一个包）。

产物按四类认：
1. 工程：`.evo`（DIALux 原生工程）
2. 仿真报告：文件名含「仿真」或 `report` 的 PDF
3. 设计说明：文件名含「说明书」或 `design` 的 PDF
4. 交接摘要：本模块生成，永远放包内

缺哪类都不报错，但必须在摘要里写明「缺什么、为什么」，因为交付物缺失是真实常态
（用户经常只留报告、不存工程），静默少给才是事故。
"""
from __future__ import annotations

import hashlib
import html
import json
import zipfile
from dataclasses import dataclass, field
from datetime import date as _date, datetime as _datetime, timezone as _timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SUMMARY_NAME = "交接摘要.md"

_METRIC_LABELS = {
    "E_avg": ("维持平均照度 E_avg", "lx"),
    "U0": ("照度均匀度 U₀", ""),
    "UGR": ("统一眩光值 UGR", ""),
    "Ra": ("显色指数 Ra", ""),
    "CCT": ("色温 CCT", "K"),
    "LPD": ("功率密度 LPD", "W/m²"),
}


@dataclass
class _Picked:
    evo: List[Path] = field(default_factory=list)
    sim_pdf: List[Path] = field(default_factory=list)
    doc_pdf: List[Path] = field(default_factory=list)
    metrics: Optional[Path] = None


def _newest(paths: List[Path]) -> List[Path]:
    """同类文件取最新一份，避免把历史版本一起打进交付包。"""
    if len(paths) <= 1:
        return paths
    return [max(paths, key=lambda p: p.stat().st_mtime)]


def _classify(job: Path) -> _Picked:
    picked = _Picked()
    for p in sorted(job.rglob("*")):
        if not p.is_file():
            continue
        name = p.name.lower()
        if p.suffix.lower() == ".evo":
            picked.evo.append(p)
        elif p.suffix.lower() == ".pdf":
            if "仿真" in p.name or "report" in name:
                picked.sim_pdf.append(p)
            elif "说明书" in p.name or "design" in name:
                picked.doc_pdf.append(p)
        elif p.name == "metrics.json":
            picked.metrics = p
    picked.evo = _newest(picked.evo)
    picked.sim_pdf = _newest(picked.sim_pdf)
    picked.doc_pdf = _newest(picked.doc_pdf)
    return picked


def _read_metrics(path: Optional[Path]) -> Dict[str, Any]:
    if not path or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - 坏 json 不该打断交付
        return {}
    return data if isinstance(data, dict) else {}


def _metrics_section(metrics: Dict[str, Any]) -> List[str]:
    lines = ["## 指标", ""]
    if not metrics:
        lines += ["本次未提供 `metrics.json`，六项指标无据可查。", ""]
        return lines
    lines += ["| 指标 | 值 | 说明 |", "|---|---|---|"]
    for key, (label, unit) in _METRIC_LABELS.items():
        value = metrics.get(key)
        if value is None:
            lines.append(f"| {label} | — | 未取证 |")
        else:
            shown = f"{value}{unit}" if unit else f"{value}"
            lines.append(f"| {label} | {shown} | 取自仿真报告 |")
    lines.append("")
    return lines


def _verdict_section(metrics: Dict[str, Any]) -> List[str]:
    lines = ["## 达标结论", ""]
    verdict = metrics.get("verdict") if metrics else None
    if isinstance(verdict, dict) and verdict:
        for name, passed in verdict.items():
            mark = "达标" if passed else "未达标"
            lines.append(f"- {name}：{mark}")
    elif metrics:
        lines.append("未提供判据表，本包只交数据、不判达标。补一份判据即可自动对标。")
    else:
        lines.append("无数据，无法判定。")
    lines.append("")
    return lines


def _inventory_section(picked: _Picked, prefix: str) -> List[str]:
    lines = ["## 文件清单", ""]
    kinds = [
        ("DIALux 工程", picked.evo, ".evo"),
        ("仿真报告 PDF", picked.sim_pdf, ".pdf"),
        ("设计说明 PDF", picked.doc_pdf, ".pdf"),
    ]
    for label, files, ext in kinds:
        if files:
            lines.append(f"- {label}：{prefix}{files[0].name}")
        else:
            lines.append(f"- 缺 {label}（目录内未找到 {ext} 产物，客户需要时请补）")
    lines.append("")
    return lines


def make_delivery(job_dir: str, out_zip: str,
                  project: Optional[str] = None,
                  date: Optional[str] = None) -> Dict[str, Any]:
    """把 `job_dir` 下的产物收成一份 zip，并返回清单与摘要正文。

    参数：
        job_dir: 一次设计的产物目录（可含子目录）
        out_zip: 目标压缩包路径
        project: 项目名，用于文件名前缀；缺省取目录名
        date:    日期串（YYYYMMDD）；缺省取今天
    返回：
        {"ok": True, "zip_path": str, "entries": [包内路径...], "summary_md": str}
    """
    job = Path(job_dir)
    if not job.is_dir():
        return {"ok": False, "error": f"产物目录不存在：{job}"}
    out = Path(out_zip)
    out.parent.mkdir(parents=True, exist_ok=True)

    proj = (project or job.name or "方案").strip()
    day = (date or _date.today().strftime("%Y%m%d")).strip()
    prefix = f"{proj}_{day}_"

    picked = _classify(job)
    metrics = _read_metrics(picked.metrics)
    meta_arts = _discover_meta_artifacts(job)
    meta_md = _meta_md_sections(meta_arts)

    md: List[str] = [f"# {proj} 交付摘要", ""]
    md += _inventory_section(picked, prefix)
    md += _metrics_section(metrics)
    md += _verdict_section(metrics)
    md += meta_md
    md += ["## 怎么用", "",
           "1) 打开 `.evo` 工程可继续编辑；2) 仿真报告 PDF 是验收依据；"
           "3) 设计说明 PDF 给甲方；4) 本摘要给项目经理对账。", ""]
    summary_md = "\n".join(md)

    members: List[tuple[Path, str]] = []
    for p in picked.evo + picked.sim_pdf + picked.doc_pdf:
        members.append((p, prefix + p.name))
    members.append((None, prefix + SUMMARY_NAME))  # type: ignore[arg-type]

    entries: List[str] = []
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for src, arc in members:
            if src is None:
                z.writestr(arc, summary_md)
            else:
                z.write(src, arc)
            entries.append(arc)

    return {"ok": True, "zip_path": str(out), "entries": entries, "summary_md": summary_md}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def render_handoff_task_md(
    run_id: str,
    *,
    ir_summary: Optional[Dict[str, Any]] = None,
    lamp_plan: Optional[Dict[str, Any]] = None,
    eval_plan: Optional[Dict[str, Any]] = None,
    interior: Optional[Dict[str, Any]] = None,
    stf_name: str = "room.stf",
    ies_files: Optional[Sequence[Dict[str, Any]]] = None,
    note: str = "",
) -> str:
    """生成人机双可读的 `task.md` 标准交接指令书（免费 DIALux evo 复算与回传契约）。"""
    lines: List[str] = [
        f"# 光枢标准交接指令书（`{run_id}`）",
        "",
        f"- 运行编号：`{run_id}`",
        f"- 空间几何输入：`{stf_name}`（免费版 DIALux evo 可直接导入，无需 DIALux Pro 许可）",
        f"- 生成日期：{_date.today().isoformat()}",
        "",
        "## 一、操作流程",
        "",
        f"1. 在 DIALux evo 中导入 `{stf_name}`，检查房间轮廓与净高。",
        "2. 按下方「换型表」使用「更换该类型的所有灯具」将占位符按原型批量替换为 `ies/` 目录下的原厂配光文件。",
        "3. 核对灯具水平朝向、安装高度 `Z`（含局部吊顶分区）与表面反射比。",
        "4. 按下方「评估计划」放置工作面、计算点、UGR 坐席观察点及全室标准网格。",
        "5. 执行计算，导出完整报表 PDF（含工作面/计算点/UGR/灯具表）并保存 `.evo` 工程文件。",
        f"6. 回传入库：将最终 `.evo` 与 `.pdf` 拖回界面或调用 `POST /api/handoff/ingest`（`run_id={run_id}`）。",
        "",
    ]

    if note.strip():
        lines += ["## 补充说明", "", note.strip(), ""]

    # 二、灯具换型表
    lines += ["## 二、灯具换型表（按原型批量替换）", ""]
    groups = [g for g in ((lamp_plan or {}).get("groups") or []) if isinstance(g, dict)]
    ies_by_name = {
        str(x.get("filename") or ""): x for x in (ies_files or []) if isinstance(x, dict)
    }
    if groups:
        lines += [
            "| 空间 | 图纸原型/符号 | 目标型号 | 盏数 | 配光文件 | IES SHA-256 前 8 位 |",
            "|---|---|---|---:|---|---|",
        ]
        for g in groups:
            ies_path = str(g.get("ies_path") or "").strip()
            fname = Path(ies_path).name if ies_path else "—"
            sha = str(g.get("ies_sha256") or "")
            if not sha and fname in ies_by_name:
                sha = str(ies_by_name[fname].get("sha256") or "")
            fp8 = f"`{sha[:8]}`" if sha else "—"
            arc_name = f"ies/{fname}" if fname != "—" else "—"
            lines.append(
                f"| {g.get('space') or '—'} | `{g.get('symbol') or '—'}` | "
                f"`{g.get('model') or g.get('sku') or '—'}` | "
                f"{g.get('count') or 0} | `{arc_name}` | {fp8} |"
            )
        lines.append("")
    elif ies_files:
        lines += ["本次交接附带以下原厂配光文件：", ""]
        for item in ies_files:
            sha = str(item.get("sha256") or "")
            lines.append(
                f"- `ies/{item.get('filename')}`"
                + (f"（SHA-256 前 8 位 `{sha[:8]}`）" if sha else "")
            )
        lines.append("")
    else:
        lines += ["尚未生成 `lamp_plan.json`，请按 `ir.json` 与已选型号完成替换。", ""]

    # 三、挂高与室内语境
    lines += ["## 三、挂高分区与室内语境", ""]
    ctx = interior or {}
    ir_meta = ir_summary or {}
    ceil_h = ir_meta.get("ceil_h")
    if ceil_h is not None:
        lines.append(f"- 房间基准净高：`{ceil_h} m`")
    zones = ctx.get("ceiling_zones") or ir_meta.get("ceiling_zones") or []
    if zones:
        lines.append(f"- 分区吊顶/挂高（{len(zones)} 处）：")
        for z in zones:
            if isinstance(z, dict):
                lines.append(
                    f"  - `{z.get('name') or z.get('id') or 'zone'}`：`Z = {z.get('height_m')} m`"
                )
    refl = ctx.get("surface_reflectances") or ir_meta.get("surface_reflectances") or {}
    if refl:
        parts = [f"{k}={v}" for k, v in refl.items() if v is not None]
        if parts:
            lines.append(f"- 表面反射比：{', '.join(parts)}")
    openings = ctx.get("openings") or ir_meta.get("openings") or []
    if openings:
        lines.append(f"- 门窗开口数：`{len(openings)}` 处")
    if ceil_h is None and not zones and not refl and not openings:
        lines.append("- 未附加 `interior.json`，按 `ir.json` 与 `room.stf` 默认几何建模。")
    lines.append("")

    # 四、评估计划
    lines += ["## 四、计算面、计算点与 UGR 观察点", ""]
    ep = eval_plan or {}
    if ep:
        surfaces = ep.get("surfaces") or []
        points = ep.get("points") or []
        ugr_points = ep.get("ugr_points") or []
        room_grid = ep.get("room_grid") or {}
        v_surfs = ep.get("vertical_surfaces") or []
        asks = ep.get("asks") or []
        lines.append(
            f"- 汇总：主作业面 `{len(surfaces)}` 个 / 计算点 `{len(points)}` 个 / "
            f"UGR 观察点 `{len(ugr_points)}` 个 / 全室标准网格 `{room_grid.get('point_count', 0)}` 点"
            + (f" / 垂直计算面 `{len(v_surfs)}` 个" if v_surfs else "")
        )
        if surfaces:
            lines += ["", "| 计算面 | 高度 (m) |", "|---|---:|"]
            for s in surfaces:
                lines.append(f"| {s.get('name') or s.get('id') or '—'} | {s.get('height_m', 0.75)} |")
        if points:
            lines += ["", "| 计算点 | X | Y | 高度 (m) | 备注 |", "|---|---:|---:|---:|---|"]
            for p in points:
                note_pt = "用途未确认（按计算点）" if p.get("purpose_unconfirmed") else "—"
                lines.append(
                    f"| {p.get('name') or p.get('id') or '—'} | "
                    f"{p.get('x', 0):.3f} | {p.get('y', 0):.3f} | "
                    f"{p.get('height_m', 0.75)} | {note_pt} |"
                )
        if ugr_points:
            eye_h = ugr_points[0].get("z") or ugr_points[0].get("height_m") or 1.2
            lines.append(f"- UGR 观察点：`{len(ugr_points)}` 处（默认眼高 `{eye_h} m`）")
        if v_surfs:
            lines.append(f"- 视频会议垂直/墙面计算面：`{len(v_surfs)}` 处")
        if asks:
            lines.append(f"- ⚠ 尚有 `{len(asks)}` 个待确认 `ask` 家具项（未确认时严禁擅自升为矩形工作面）。")
    else:
        lines.append("- 尚未生成 `eval_plan.json`（建议先调用 `/api/eval_plan`）。")
    lines.append("")

    # 五、回传验收契约
    lines += [
        "## 五、回传验收入库契约",
        "",
        f"- 调用 `POST /api/handoff/ingest`，传入 `run_id=\"{run_id}\"` 及 `.evo` / `.pdf` 文件路径。",
        "- 系统将自动执行：SHA-256 资产登记 → `.evo` STEP 容器灯数/原型快检 → `report.py` 多口径抽数 → 合规检查。",
        "",
    ]
    return "\n".join(lines)


def build_handoff_zip(
    out_zip: Path,
    *,
    run_id: str,
    files: Sequence[Tuple[str, Path]],
    task_md: str,
    extra_json: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """把标准交接包输入文件、`task.md` 与 `manifest_sha256.json` 打入 ZIP。"""
    out = Path(out_zip)
    out.parent.mkdir(parents=True, exist_ok=True)

    digest_items: List[Dict[str, Any]] = []
    entries: List[str] = []

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arc, src_path in files:
            src = Path(src_path)
            raw = src.read_bytes()
            zf.writestr(arc, raw)
            entries.append(arc)
            digest_items.append({
                "path": arc,
                "bytes": len(raw),
                "sha256": _sha256_bytes(raw),
            })

        task_bytes = task_md.encode("utf-8")
        zf.writestr("task.md", task_bytes)
        entries.append("task.md")
        digest_items.append({
            "path": "task.md",
            "bytes": len(task_bytes),
            "sha256": _sha256_bytes(task_bytes),
        })

        for arc, payload in (extra_json or {}).items():
            blob = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            zf.writestr(arc, blob)
            entries.append(arc)
            digest_items.append({
                "path": arc,
                "bytes": len(blob),
                "sha256": _sha256_bytes(blob),
            })

        manifest_sha256 = {
            "kind": "handoff_manifest_sha256",
            "run_id": run_id,
            "generated_at": _datetime.now(_timezone.utc).isoformat(),
            "files": digest_items,
            "digests": {item["path"]: item["sha256"] for item in digest_items},
        }
        zf.writestr(
            "manifest_sha256.json",
            json.dumps(manifest_sha256, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        entries.append("manifest_sha256.json")

    return {
        "ok": True,
        "zip_path": str(out),
        "entries": entries,
        "manifest_sha256": manifest_sha256,
        "task_md": task_md,
    }


def _fmt_num(val: Any, suffix: str = "", digits: int = 2) -> str:
    if val is None or val == "":
        return "—"
    try:
        num = float(val)
    except (TypeError, ValueError):
        return html.escape(str(val))
    txt = f"{num:.{digits}f}".rstrip("0").rstrip(".") if digits else str(int(round(num)))
    return f"{txt}{html.escape(suffix)}"


def _sanitize_inline_svg(svg_text: Optional[str]) -> str:
    """保留内联 SVG 矢量核对图（剔除任何 <script> 标签），为空则返回空态提示。"""
    raw = (svg_text or "").strip()
    if not raw or "<svg" not in raw:
        return '<div class="empty">尚未生成核对图（overlay.svg），仅作数据存档。</div>'
    start = raw.find("<svg")
    end = raw.rfind("</svg>")
    if start < 0 or end < 0:
        return '<div class="empty">核对图格式不完整，已跳过嵌入。</div>'
    frag = raw[start:end + len("</svg>")]
    if "<script" in frag.lower():
        return '<div class="empty">核对图包含脚本标签，已拦截嵌入。</div>'
    return frag


def _discover_meta_artifacts(root: Optional[Path]) -> Dict[str, Optional[Dict[str, Any]]]:
    out: Dict[str, Optional[Dict[str, Any]]] = {"assumptions": None, "sensitivity_report": None, "decision_gates": None}
    if root is None or not root.is_dir():
        return out
    mapping = {
        "assumptions": "assumptions.json",
        "sensitivity_report": "sensitivity_report.json",
        "decision_gates": "decision_gates.json",
    }
    for k, fname in mapping.items():
        cands = list(root.glob(fname)) + list(root.rglob(fname))
        if cands:
            out[k] = _read_metrics(cands[0]) or None
    return out


def _meta_md_sections(meta_arts: Dict[str, Optional[Dict[str, Any]]]) -> List[str]:
    try:
        import core_pipeline
        core_pipeline._ensure_optiflow_summary()
        from optiflow.sensitivity import render_meta_markdown_sections
        return render_meta_markdown_sections(**meta_arts)
    except Exception:  # noqa: BLE001
        return []


def _meta_html_sections(meta_arts: Dict[str, Optional[Dict[str, Any]]]) -> str:
    try:
        import core_pipeline
        core_pipeline._ensure_optiflow_summary()
        from optiflow.sensitivity import render_meta_html_sections
        return render_meta_html_sections(**meta_arts)
    except Exception:  # noqa: BLE001
        return ""


def render_standalone_report_html(
    *,
    run_id: str,
    manifest: Optional[Dict[str, Any]],
    report_values: Optional[Dict[str, Any]],
    overlay_svg: Optional[str],
    lamps: Optional[Dict[str, Any]],
    assets: Sequence[Dict[str, Any]],
    revision: str = "V1",
    note: str = "",
    extra_svgs: Optional[Dict[str, str]] = None,
    dimming_plan: Optional[Dict[str, Any]] = None,
    assumptions: Optional[Dict[str, Any]] = None,
    sensitivity_report: Optional[Dict[str, Any]] = None,
    decision_gates: Optional[Dict[str, Any]] = None,
) -> str:
    """生成纯自包含轻量方案报告 HTML（零外链 CDN/脚本，<512 KB，分轨展示实测与资产指纹）。"""
    man = manifest or {}
    details = man.get("details") or {}
    real_res = details.get("real_results") or {}
    rv = dict(report_values or real_res.get("values") or {})
    metrics = real_res.get("metrics") or {}

    surfaces = [s for s in (rv.get("surfaces") or []) if isinstance(s, dict)]
    points = [p for p in (rv.get("points") or []) if isinstance(p, dict)]
    room_wp = rv.get("room_workplane") if isinstance(rv.get("room_workplane"), dict) else None
    desktop_sum = rv.get("desktop_summary") if isinstance(rv.get("desktop_summary"), dict) else None

    lamp_items = [i for i in ((lamps or {}).get("items") or []) if isinstance(i, dict)]
    rev_str = html.escape(str(revision or "V1"))
    rid_str = html.escape(str(run_id or "manual"))
    ts_str = _datetime.now(_timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    stage_str = html.escape(str(man.get("stage") or "—"))

    # 汇总徽章
    if desktop_sum:
        passed = bool(desktop_sum.get("all_compliant"))
        badge_cls = "ok" if passed else "warn"
        badge_txt = (
            f"桌面全达标（{desktop_sum.get('count', len(surfaces))} 面）"
            if passed
            else f"存在未达标桌面（最差：{desktop_sum.get('worst_name') or '—'}）"
        )
    elif rv.get("avg_lx") is not None or metrics.get("e_avg") is not None:
        badge_cls = "info"
        badge_txt = f"DIALux 实测已回读 · 均照 {_fmt_num(rv.get('avg_lx') or metrics.get('e_avg'), ' lx', 1)}"
    else:
        badge_cls = "muted"
        badge_txt = "尚无 DIALux 实测读数"

    # 概览指标卡（只列实测）
    summary_cards = []
    for label, val, unit, dig in (
        ("平均照度 Ē", rv.get("avg_lx") if rv.get("avg_lx") is not None else metrics.get("e_avg"), " lx", 1),
        ("均匀度 U₀", rv.get("u0") if rv.get("u0") is not None else metrics.get("u0"), "", 2),
        ("眩光 UGR", rv.get("ugr") if rv.get("ugr") is not None else metrics.get("ugr"), "", 1),
        ("显指 Ra / 色温", rv.get("cri") if rv.get("cri") is not None else metrics.get("ra"), "", 0),
        ("功率密度 LPD", rv.get("lpd_w_m2") if rv.get("lpd_w_m2") is not None else metrics.get("lpd"), " W/m²", 2),
    ):
        shown = _fmt_num(val, unit, dig)
        if label.startswith("显指") and (rv.get("cct_k") or metrics.get("cct")):
            cct = rv.get("cct_k") or metrics.get("cct")
            shown = f"{shown} / {_fmt_num(cct, ' K', 0)}"
        summary_cards.append(
            f'<div class="kpi"><div class="k">{html.escape(label)}</div><div class="v">{shown}</div></div>'
        )

    # 1. 多工作面表
    if surfaces:
        surf_rows = []
        for s in surfaces:
            comp = s.get("compliant")
            ctag = "达标" if comp is True else ("未达标" if comp is False else "—")
            ccls = "ok" if comp is True else ("warn" if comp is False else "muted")
            surf_rows.append(
                "<tr>"
                f"<td>{html.escape(str(s.get('name') or '工作面'))}</td>"
                f"<td class='num'>{_fmt_num(s.get('height_m'), ' m', 2)}</td>"
                f"<td class='num'>{_fmt_num(s.get('avg_lx'), ' lx', 1)}</td>"
                f"<td class='num'>{_fmt_num(s.get('min_lx'), ' lx', 1)}</td>"
                f"<td class='num'>{_fmt_num(s.get('max_lx'), ' lx', 1)}</td>"
                f"<td class='num'>{_fmt_num(s.get('u0'), '', 2)}</td>"
                f"<td><span class='pill {ccls}'>{ctag}</span></td>"
                "</tr>"
            )
        surfaces_html = (
            "<table><thead><tr>"
            "<th>工作面</th><th class='num'>高度</th><th class='num'>Ē</th>"
            "<th class='num'>E_min</th><th class='num'>E_max</th><th class='num'>U₀</th><th>结论</th>"
            "</tr></thead><tbody>" + "".join(surf_rows) + "</tbody></table>"
        )
    else:
        surfaces_html = '<div class="empty">本次报告未拆分逐桌工作面行（可参考总览指标或补跑多工作面计算）。</div>'

    if room_wp:
        surfaces_html += (
            f"<p class='note'>整房参考工作面（{html.escape(str(room_wp.get('name') or 'WP1'))}）："
            f"Ē={_fmt_num(room_wp.get('avg_lx'), ' lx', 1)}，"
            f"U₀={_fmt_num(room_wp.get('u0'), '', 2)}（仅供审计总览，不参与桌面达标否决）。</p>"
        )

    # 2. 计算点表（严禁出现 U₀ 列）
    if points:
        pt_rows = []
        for p in points:
            comp = p.get("compliant")
            ctag = "达标" if comp is True else ("未达标" if comp is False else "仅测照度")
            ccls = "ok" if comp is True else ("warn" if comp is False else "muted")
            pt_rows.append(
                "<tr>"
                f"<td>{html.escape(str(p.get('name') or '计算点'))}</td>"
                f"<td class='num'>{_fmt_num(p.get('height_m'), ' m', 2)}</td>"
                f"<td class='num'>{_fmt_num(p.get('lx'), ' lx', 1)}</td>"
                f"<td><span class='pill {ccls}'>{ctag}</span></td>"
                "</tr>"
            )
        points_html = (
            "<table><thead><tr>"
            "<th>计算点</th><th class='num'>高度</th><th class='num'>水平照度 E</th><th>判定</th>"
            "</tr></thead><tbody>" + "".join(pt_rows) + "</tbody></table>"
        )
    else:
        points_html = '<div class="empty">本次报告未含独立计算点行。</div>'

    # 3. 灯具身份表
    if lamp_items:
        l_rows = []
        for item in lamp_items:
            fp = str(item.get("ies_sha256") or "")[:8] or "缺失/未验证"
            status = str(item.get("metadata_status") or "unverified")
            meta_label = {
                "matched": "已匹配候选元数据",
                "missing_candidate_file": "候选文件缺失，元数据未验证",
                "missing_candidate_match": "候选精确匹配缺失，元数据未验证",
                "ambiguous_candidate_match": "候选匹配不唯一，元数据未验证",
            }.get(status, "元数据未验证")
            count = item.get("count")
            cct = item.get("cct_k")
            cri = item.get("cri")
            l_rows.append(
                "<tr>"
                f"<td><code>{html.escape(str(item.get('model') or '缺失/未验证'))}</code></td>"
                f"<td><code>{html.escape(str(item.get('sku') or '缺失/未验证'))}</code></td>"
                f"<td class='num'>{html.escape(str(count if count is not None else '缺失/未验证'))}</td>"
                f"<td><code>{html.escape(str(item.get('ies_file') or '缺失/未验证'))}</code></td>"
                f"<td><code>{html.escape(fp)}</code></td>"
                f"<td>{html.escape(str(item.get('manufacturer') or '缺失/未验证'))}</td>"
                f"<td class='num'>{_fmt_num(item.get('power_w'), ' W', 1) if item.get('power_w') is not None else '缺失/未验证'}</td>"
                f"<td class='num'>{_fmt_num(item.get('flux_lm'), ' lm', 0) if item.get('flux_lm') is not None else '缺失/未验证'}</td>"
                f"<td class='num'>{_fmt_num(cct, ' K', 0) if cct is not None else '缺失/未验证'}</td>"
                f"<td class='num'>{_fmt_num(cri, '', 0) if cri is not None else '缺失/未验证'}</td>"
                f"<td>{html.escape(meta_label)}</td>"
                "</tr>"
            )
        totals = (lamps or {}).get("totals") or {}
        identity_notes = [
            "权威来源：同 run <code>lamp_plan.json</code>；候选清单只按精确 "
            "<code>sku + model + ies_sha256</code> 补充元数据。",
            f"汇总：{int(totals.get('model_count') or 0)} 型号 / "
            f"{int(totals.get('count') or 0)} 盏 / {int(totals.get('group_count') or 0)} 组。",
        ]
        for warning in (lamps or {}).get("warnings") or []:
            identity_notes.append(f"元数据提示：{warning}")
        report_check = (lamps or {}).get("report_check")
        if isinstance(report_check, dict):
            identity_notes.append(
                "报告回读核对："
                + html.escape(str(report_check.get("summary") or report_check.get("code")))
            )
        ies_check = (lamps or {}).get("ies_check")
        if isinstance(ies_check, dict):
            identity_notes.append(
                "外部 IES 核对："
                + html.escape(str(ies_check.get("summary") or ies_check.get("code")))
            )
        lamps_html = (
            "".join(f"<p class='note'>{html.escape(note)}</p>" for note in identity_notes)
            + "<table><thead><tr>"
            "<th>型号</th><th>SKU</th><th class='num'>数量</th><th>IES 文件</th>"
            "<th>IES SHA-256 前 8 位</th><th>厂商</th><th class='num'>功率</th>"
            "<th class='num'>光通量</th><th class='num'>CCT</th><th class='num'>CRI</th>"
            "<th>元数据状态</th>"
            "</tr></thead><tbody>" + "".join(l_rows) + "</tbody></table>"
        )
    else:
        reasons = [
            str(item)
            for item in ((lamps or {}).get("missing") or [])
            if str(item).strip()
        ]
        detail = "；".join(reasons) or "本 run 缺少 lamp_plan.json，灯具身份未验证。"
        lamps_html = f'<div class="empty">{html.escape(detail)}</div>'

    # 4. SHA-256 资产校验卡
    if assets:
        a_rows = []
        for a in assets:
            a_rows.append(
                "<tr>"
                f"<td><code>{html.escape(str(a.get('path') or ''))}</code></td>"
                f"<td class='num'>{int(a.get('bytes') or 0):,}</td>"
                f"<td><code class='sha'>{html.escape(str(a.get('sha256') or ''))}</code></td>"
                "</tr>"
            )
        assets_html = (
            "<table><thead><tr><th>资产路径</th><th class='num'>字节数</th><th>SHA-256</th></tr></thead>"
            "<tbody>" + "".join(a_rows) + "</tbody></table>"
        )
    else:
        assets_html = '<div class="empty">无资产校验记录。</div>'

    svg_block = _sanitize_inline_svg(overlay_svg)
    extra_blocks: List[str] = []
    for svg_title, svg_raw in (extra_svgs or {}).items():
        clean_svg = _sanitize_inline_svg(svg_raw)
        if "<svg" in clean_svg:
            extra_blocks.append(
                f'<section class="card"><h2>{html.escape(str(svg_title))}</h2>'
                f'<div class="svgbox">{clean_svg}</div></section>'
            )

    dimming_block = ""
    if isinstance(dimming_plan, dict) and dimming_plan.get("ok"):
        bef = dimming_plan.get("before") or {}
        aft = dimming_plan.get("after") or {}
        dlt = dimming_plan.get("delta") or {}
        dimming_block = (
            '<section class="card"><h2>DALI 调光优化预估（仅直接照度预估轨，供 DIALux 复核）</h2>'
            '<table><thead><tr><th>状态</th><th class="num">预估平均照度</th><th class="num">预估 U₀</th>'
            '<th class="num">功率</th><th class="num">LPD</th><th>节能比</th></tr></thead><tbody>'
            f'<tr><td>装机额定（100%）</td><td class="num">{_fmt_num(bef.get("predicted_avg_lx"), " lx", 1)}</td>'
            f'<td class="num">{_fmt_num(bef.get("predicted_u0"), "", 3)}</td>'
            f'<td class="num">{_fmt_num(bef.get("installed_power_w"), " W", 1)}</td>'
            f'<td class="num">{_fmt_num(bef.get("installed_lpd_w_m2"), " W/m²", 2)}</td><td>基准</td></tr>'
            f'<tr><td>DALI 调光后运行</td><td class="num">{_fmt_num(aft.get("predicted_avg_lx"), " lx", 1)}</td>'
            f'<td class="num">{_fmt_num(aft.get("predicted_u0"), "", 3)}</td>'
            f'<td class="num">{_fmt_num(aft.get("dimmed_power_w"), " W", 1)}</td>'
            f'<td class="num">{_fmt_num(aft.get("dimmed_lpd_w_m2"), " W/m²", 2)}</td>'
            f'<td><span class="pill ok">-{_fmt_num(dlt.get("power_saving_pct"), "%", 1)}</span></td></tr>'
            '</tbody></table></section>'
        )

    note_block = (
        f'<section class="card"><h2>补充说明</h2><p>{html.escape(note.strip())}</p></section>'
        if note.strip()
        else ""
    )
    art_root: Optional[Path] = None
    for a in (man.get("artifacts") or []):
        if isinstance(a, dict) and a.get("path"):
            p = Path(str(a["path"]))
            if p.parent.is_dir():
                art_root = p.parent
                break
    discovered = _discover_meta_artifacts(art_root)
    meta_block = _meta_html_sections({
        "assumptions": assumptions if assumptions is not None else discovered["assumptions"],
        "sensitivity_report": sensitivity_report if sensitivity_report is not None else discovered["sensitivity_report"],
        "decision_gates": decision_gates if decision_gates is not None else discovered["decision_gates"],
    })

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>光枢方案报告 · {rid_str} ({rev_str})</title>
<style>
  :root {{ --bg:#faf8f5; --surface:#ffffff; --fg:#1f1c18; --muted:#6b645c; --line:#e6dfd6; --accent:#d97706; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:24px; background:var(--bg); color:var(--fg); font:14px/1.6 "Segoe UI","Microsoft YaHei",sans-serif; }}
  .wrap {{ max-width:1040px; margin:0 auto; display:flex; flex-direction:column; gap:16px; }}
  header {{ background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:18px 20px; display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; }}
  h1 {{ margin:0; font-size:20px; }}
  h2 {{ margin:0 0 10px; font-size:16px; border-left:3px solid var(--accent); padding-left:8px; }}
  .meta {{ color:var(--muted); font-size:13px; }}
  .card {{ background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:16px 20px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:10px; }}
  .kpi {{ border:1px solid var(--line); border-radius:8px; padding:10px 12px; background:#fffdf9; }}
  .kpi .k {{ font-size:12px; color:var(--muted); }}
  .kpi .v {{ font-size:17px; font-weight:600; margin-top:2px; }}
  .pill {{ display:inline-block; padding:2px 9px; border-radius:999px; font-size:12px; font-weight:600; }}
  .pill.ok {{ background:#dcfce7; color:#166534; }}
  .pill.warn {{ background:#fef3c7; color:#92400e; }}
  .pill.info {{ background:#e0f2fe; color:#075985; }}
  .pill.muted {{ background:#f3f4f6; color:#4b5563; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ border-bottom:1px solid var(--line); padding:7px 8px; text-align:left; vertical-align:top; }}
  th {{ color:var(--muted); font-weight:600; }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  code {{ font-family:Consolas,monospace; font-size:12px; background:#f5f2ed; padding:1px 5px; border-radius:4px; }}
  code.sha {{ word-break:break-all; }}
  .svgbox {{ overflow:auto; max-height:520px; border:1px solid var(--line); border-radius:8px; background:#fff; padding:8px; }}
  .svgbox svg {{ max-width:100%; height:auto; display:block; margin:0 auto; }}
  .empty {{ color:var(--muted); font-size:13px; padding:8px 0; }}
  .note {{ color:var(--muted); font-size:12px; margin:8px 0 0; }}
  footer {{ color:var(--muted); font-size:12px; text-align:center; padding:8px 0; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>光枢照明方案交付报告 · {rev_str}</h1>
      <div class="meta">运行编号 <code>{rid_str}</code> · 阶段 <code>{stage_str}</code> · 生成于 {ts_str}</div>
    </div>
    <span class="pill {badge_cls}">{html.escape(badge_txt)}</span>
  </header>
  {note_block}
  <section class="card"><h2>实测指标总览（仅限 DIALux 实算）</h2><div class="kpis">{''.join(summary_cards)}</div></section>
  <section class="card"><h2>逐桌工作面达标明细</h2>{surfaces_html}</section>
  <section class="card"><h2>计算点照度明细（无 U₀ 项）</h2>{points_html}</section>
  <section class="card"><h2>平面核对图（overlay.svg）</h2><div class="svgbox">{svg_block}</div></section>
  {''.join(extra_blocks)}
  {dimming_block}
  <section class="card"><h2>灯具选型与 IES 指纹身份</h2>{lamps_html}</section>
  <section class="card"><h2>交付资产 SHA-256 校验卡</h2>{assets_html}</section>
  {meta_block}
  <footer>数字纪律：本表仅列 DIALux 实测与资产实算哈希；未布测项明标「—」，严禁以进程内 <code>predicted_</code> 预估值充当实测结论。</footer>
</div>
</body>
</html>
"""

