# -*- coding: utf-8 -*-
"""国标判据：内置复核表 + 用户覆盖 + PDF 导入识别候选。

三层（低到高）：
1. 内置表 ``criteria/criteria_meeting_room.json``：按 GB/T 50034-2024 原文人工复核过，
   只有 ``status=verified`` 的行参与判定，每条带 标准号/表号/条款号/原文；
2. 用户覆盖 ``criteria_overrides.json``：手改或从「导入国标 PDF」识别候选确认后写入，
   只覆盖数值，不覆盖溯源；
3. 判定 = 内置表 ∪ 用户覆盖。

判定只影响达标显示与报告对标，不参与解析、落灯、计算。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Tuple

HERE = Path(__file__).resolve().parent
BUILTIN_TABLE = HERE / "criteria" / "criteria_meeting_room.json"
OVERRIDES_NAME = "criteria_overrides.json"

#: 六项指标 key → 判据表 metric（CCT 不在复核表里，维持静态文案）
METRIC_TO_RULE = {
    "e_avg": "illuminance_avg",
    "u0": "uniformity_u0",
    "ugr": "ugr",
    "ra": "ra",
    "lpd": "lpd_target",
}


def _builtin_rules() -> Dict[str, Dict[str, Any]]:
    """内置表的 verified 行：metric → rule。表坏掉返回空表（调用方如实说）。"""
    try:
        data = json.loads(BUILTIN_TABLE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    scenes = data.get("scenes") or {} if isinstance(data, dict) else {}
    out: Dict[str, Dict[str, Any]] = {}
    for scene in scenes.values():
        for rule in scene.get("criteria") or []:
            if rule.get("status") != "verified":
                continue
            out[str(rule.get("metric"))] = rule
    return out


def overrides_path(lib_dir: Path | str) -> Path:
    return Path(lib_dir) / OVERRIDES_NAME


def _read_overrides(lib_dir: Path | str) -> Tuple[Dict[str, Any], str]:
    """返回 (覆盖表, 异常说明)。文件没有/坏了都不算错，说明里讲清楚。"""
    src = overrides_path(lib_dir)
    if not src.is_file():
        return {}, ""
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, "本机覆盖文件坏了，已忽略"
    if not isinstance(data, dict):
        return {}, "本机覆盖文件不是对象，已忽略"
    return data, ""


def effective(lib_dir: Path | str) -> Tuple[Dict[str, Dict[str, Any]], str]:
    """当前生效判据：内置 verified 行 + 用户覆盖。返回 (rules, 来源说明)。"""
    rules = _builtin_rules()
    over, note = _read_overrides(lib_dir)
    if not rules:
        return {}, "内置判据表缺失或损坏（本机无可用判据）"
    n = 0
    for metric, val in over.items():
        if metric in rules and val is not None:
            rules[metric] = {**rules[metric], "value": val, "overridden": True}
            n += 1
    parts = [f"内置 GB/T 50034-2024 复核表（{len(rules)} 条）"]
    if n:
        parts.append(f"本机覆盖 {n} 项")
    if note:
        parts.append(note)
    return rules, "＋".join(parts)


def save_overrides(values: Dict[str, Any], lib_dir: Path | str) -> Dict[str, Any]:
    """只收认识且是数字（或 None=撤销覆盖）的项；写盘并返回净化后的覆盖表。"""
    allowed = set(METRIC_TO_RULE.values())
    out: Dict[str, Any] = {}
    for metric, raw in (values or {}).items():
        if metric not in allowed:
            continue
        if raw is None or raw == "":
            out[metric] = None
            continue
        try:
            out[metric] = float(raw)
        except (TypeError, ValueError):
            continue
    src = overrides_path(lib_dir)
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def reset_overrides(lib_dir: Path | str) -> Dict[str, Any]:
    """恢复默认：覆盖表写成空对象（不删文件，保持有据可查）。"""
    return save_overrides({}, lib_dir)


def judge(metric: str, value: Any, rules: Dict[str, Dict[str, Any]]) -> Tuple[bool | None, str]:
    """(达标?, 判据显示串)。value 为 None 或没有判据 → (None, 串)，即「无法判」。"""
    rule = rules.get(metric)
    clause = clause_of(rule) if rule else "无判据"
    if rule is None or value is None:
        return None, clause
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None, clause
    op = rule.get("op") or ">="
    thr = rule.get("value")
    if thr is None:
        return None, clause
    try:
        thr = float(thr)
    except (TypeError, ValueError):
        return None, clause
    if op in (">=", "≥"):
        return v >= thr, clause
    if op in ("<=", "≤"):
        return v <= thr, clause
    return None, clause


def clause_of(rule: Dict[str, Any] | None) -> str:
    """判据显示串：'≥ 300 lx（GB/T 50034-2024 表 5.3.2）'。"""
    if not rule:
        return "无判据"
    op = rule.get("op") or ">="
    val = rule.get("value")
    unit = rule.get("unit") or ""
    std = rule.get("standard") or ""
    table = rule.get("table") or ""
    where = f"（{std} {table}）" if std or table else ""
    v = "" if val is None else f" {val:g}"
    return f"{op}{v} {unit}{where}".strip()
