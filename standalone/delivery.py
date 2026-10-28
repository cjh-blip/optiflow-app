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

import json
import zipfile
from dataclasses import dataclass, field
from datetime import date as _date
from pathlib import Path
from typing import Any, Dict, List, Optional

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
