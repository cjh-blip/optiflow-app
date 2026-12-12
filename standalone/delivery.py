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

    md: List[str] = [f"# {proj} 交付摘要", ""]
    md += _inventory_section(picked, prefix)
    md += _metrics_section(metrics)
    md += _verdict_section(metrics)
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
