"""第⑤段：从 DIALux 报告 PDF 抽数 → 渲染成我们自己的报告（Mrite 式：数据先结构化，再套模板）。

纪律：
- **只抽数，不猜数**。抓不到就写 null 并在报告里显式标"未取到"。
- 多工作面各自独立一行、永不合并；整房工作面（WP1）仅作参考，不参与桌面达标否决。
- 计算点只有照度 E，严禁出现 `u0` / `uniformity` 键，严禁把 `-` 转成 `0`。
- 旧账守卫改为「冻结 SHA-256 指纹 + 计算时间戳 `not_before` + 09-10 历史时间闸」，放行本轮合法同值重算。
- 价格/节能：价格待选型表；节能与 LPD 报告里自带。

用法：python report.py --pdf <报告.pdf> [--out-html <out.html>] [--out-json <out.json>] [--not-before <ts>]
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent.parent          # standalone/ (or optiflow-plan-import/)
for _cand in (HERE, HERE.parent / "standalone"):
    _s = str(_cand)
    if _cand.is_dir() and _s not in sys.path:
        sys.path.insert(0, _s)

try:
    import criteria as criteria_mod  # noqa: E402
except ImportError:
    criteria_mod = None

OLD_ACCOUNT = {"avg": 856, "min": 329, "max": 1079, "u0": 0.38}   # 09-10 那次历史数值锚点
FROZEN_OLD_ACCOUNT_SHA256: frozenset[str] = frozenset()
_LEGACY_0910_CUTOFF_TS = 1789430400.0                              # 2026-09-15T00:00:00Z

_DEFAULT_RULES: dict[str, dict[str, Any]] = {
    "illuminance_avg": {
        "metric": "illuminance_avg",
        "label": "维持平均照度 Ē",
        "op": ">=",
        "value": 300,
        "unit": "lx",
        "standard": "GB/T 50034-2024",
        "table": "表 5.3.2",
    },
    "uniformity_u0": {
        "metric": "uniformity_u0",
        "label": "照度均匀度 U₀",
        "op": ">=",
        "value": 0.6,
        "unit": "-",
        "standard": "GB/T 50034-2024",
        "table": "表 5.3.2",
    },
    "ugr": {
        "metric": "ugr",
        "label": "统一眩光值 UGR",
        "op": "<=",
        "value": 19,
        "unit": "-",
        "standard": "GB/T 50034-2024",
        "table": "表 5.3.2",
    },
    "ra": {
        "metric": "ra",
        "label": "显色指数 Ra",
        "op": ">=",
        "value": 80,
        "unit": "-",
        "standard": "GB/T 50034-2024",
        "table": "表 5.3.2",
    },
    "lpd_target": {
        "metric": "lpd_target",
        "label": "照明功率密度 LPD（目标值）",
        "op": "<=",
        "value": 6.5,
        "unit": "W/m²",
        "standard": "GB/T 50034-2024",
        "table": "表 6.3.5",
    },
}

_NUM_RE = r"[-+]?\d+(?:[.,]\d+)?"
_LX_LINE_RE = re.compile(rf"^({_NUM_RE})\s*lx$", re.I)
_BARE_FLOAT_RE = re.compile(rf"^({_NUM_RE})$")
_TARGET_LINE_RE = re.compile(rf"^\(?\s*[≥>]=?\s*{_NUM_RE}(?:\s*lx)?\s*\)?$", re.I)
_HEIGHT_EDGE_RE = re.compile(
    rf"^高度[:：]\s*({_NUM_RE})\s*m(?:\s*[,，]\s*边缘区[:：]\s*({_NUM_RE})\s*m)?$",
    re.I,
)
_SURF_PROP_RE = re.compile(
    r"^(?:(?:直角照度|垂直照度|水平照度).*?(?:自适应|网格|固定)|(?:直角照度|垂直照度)(?:\s*\(.*\))?)$"
)
_SURF_INDEX_RE = re.compile(r"^(WP\d+|CS\d+|S\d+)$", re.I)
_POINT_INDEX_RE = re.compile(r"^(CP\d+|P\d+)$", re.I)
_SUMMARY_AVG_LABEL_RE = re.compile(r"^(?:Ē直角|Ē(?:\s*\([^)]*\))?)$")
_SUMMARY_U0_LABEL_RE = re.compile(r"^Uo?\s*\(\s*g1\s*\)$", re.I)
_POINT_LABELS = {"e", "e平均", "照度", "水平照度", "垂直照度"}
_DASH_TOKENS = {"-", "–", "—"}

_SURF_HEADER_NOISE = {
    "属性", "ē", "(目标)", "e最小", "e最大", "uo (g1)", "g2", "索引",
    "尺寸", "计算", "目标", "合格", "作业面", "计算元件", "摘要", "结果", "计算点",
}
_NOT_A_POINT_SUBSTR = (
    "工作面", "作业面", "结果", "摘要", "计算元件", "灯具", "维护", "反射", "能耗",
)
_NOT_A_POINT_EXACT = {"属性", "计算", "尺寸", "目标", "合格", "索引"}
_DESK_NAME_HINTS = ("linearc", "计算面", "桌面", "桌", "工位", "desk", "table")


def _effective_rules(criteria_dir: Path | str | None = None) -> tuple[dict[str, dict[str, Any]], str]:
    if criteria_mod is not None:
        base = criteria_dir if criteria_dir is not None else getattr(criteria_mod, "HERE", HERE)
        rules, src = criteria_mod.effective(base)
        if rules:
            return rules, src
    return {k: dict(v) for k, v in _DEFAULT_RULES.items()}, "内置 GB/T 50034-2024 默认复核表"


def _clause_of(rule: dict[str, Any] | None) -> str:
    if criteria_mod is not None:
        return criteria_mod.clause_of(rule)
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


def _judge_metric(metric: str, val: Any, rules: dict[str, dict[str, Any]]) -> tuple[bool | None, str]:
    if criteria_mod is not None:
        return criteria_mod.judge(metric, val, rules)
    rule = rules.get(metric)
    clause = _clause_of(rule)
    if rule is None or val is None:
        return None, clause
    try:
        v = float(val)
        thr = float(rule.get("value"))
    except (TypeError, ValueError):
        return None, clause
    op = rule.get("op") or ">="
    if op in (">=", "≥"):
        return v >= thr, clause
    if op in ("<=", "≤"):
        return v <= thr, clause
    return None, clause


def extract_text(pdf: Path) -> str:
    try:
        import fitz                                     # PyMuPDF
        with fitz.open(str(pdf)) as doc:
            return "\n".join(page.get_text() for page in doc)
    except ImportError:
        pass
    try:
        import pypdf                                    # 退路
        r = pypdf.PdfReader(str(pdf))
        return "\n".join((p.extract_text() or "") for p in r.pages)
    except ImportError:
        raise SystemExit("需要 PyMuPDF 或 pypdf 来读 PDF 文本层")


def _platform_report_roots() -> list[Path]:
    roots: list[Path] = []
    raw_env = os.environ.get("GUANGSHU_OPTIFLOW", "").strip()
    for candidate in (
        Path(raw_env).expanduser() if raw_env else None,
        HERE / "optiflow_repo",
        HERE / "standalone" / "optiflow_repo",
        HERE.parent / "standalone" / "optiflow_repo",
        HERE.parent / "optiflow",
        HERE.parent / "OptiFlow",
    ):
        if candidate is not None and candidate not in roots:
            roots.append(candidate)
    return roots


def _platform_report_extract(pdf: Path) -> tuple[dict[str, Any] | None, str]:
    for root in _platform_report_roots():
        src_dir = root / "src"
        if not (src_dir / "optiflow" / "adapters" / "dialux" / "report.py").is_file():
            continue
        raw = str(src_dir)
        if raw not in sys.path:
            sys.path.insert(0, raw)
        try:
            from optiflow.adapters.dialux.report import extract as platform_extract

            return platform_extract(pdf), ""
        except Exception as exc:  # noqa: BLE001
            return None, f"platform_report_extract_failed:{str(exc)[-160:]}"
    return None, "platform_report_parser_not_found"


def _apply_platform_luminaires(src: Path, d: dict[str, Any]) -> None:
    pkg, reason = _platform_report_extract(src)
    rows = (pkg or {}).get("luminaires") if isinstance(pkg, dict) else None
    if not isinstance(rows, list) or not rows:
        d["luminaire_types"] = []
        d["luminaire_count"] = None
        d["luminaire_model"] = None
        d["luminaire_models"] = []
        d["luminaire_identity_status"] = "unverified"
        d["luminaire_identity_reason"] = reason or "platform_report_luminaire_table_missing"
        return

    converted: list[dict[str, Any]] = []
    model_missing = False
    count_missing = False
    for row in rows:
        if not isinstance(row, dict):
            continue
        manufacturer = str(row.get("manufacturer") or "").strip() or None
        model = str(row.get("model") or "").strip() or None
        if not model or (
            manufacturer and model.casefold() == manufacturer.casefold()
        ):
            model = None
            model_missing = True
        try:
            count = int(row.get("count"))
        except (TypeError, ValueError):
            count = None
            count_missing = True
        converted.append({
            "count": count,
            "model": model,
            "manufacturer": manufacturer,
            "sku": row.get("sku"),
            "flux_lm": row.get("flux_lm"),
            "watt": row.get("power_w"),
            "power_w": row.get("power_w"),
            "efficacy": row.get("efficacy_lm_w"),
            "efficacy_lm_w": row.get("efficacy_lm_w"),
        })

    models = list(dict.fromkeys(
        str(row["model"]) for row in converted if row.get("model")
    ))
    d["luminaire_types"] = converted
    d["luminaire_count"] = (
        None if count_missing else sum(int(row["count"] or 0) for row in converted)
    )
    d["luminaire_models"] = models
    d["luminaire_model"] = " / ".join(models) if models else None
    missing = list((pkg or {}).get("_missing") or [])
    d["luminaire_identity_missing"] = missing
    if model_missing or count_missing or "luminaires.table" in missing:
        d["luminaire_identity_status"] = "partial"
        d["luminaire_identity_reason"] = (
            "platform_report_model_or_count_missing"
        )
    else:
        d["luminaire_identity_status"] = "verified_from_pdf_spans"
        d["luminaire_identity_reason"] = ""


def num(pat, text, cast=float):
    m = re.search(pat, text, re.I)
    if not m:
        return None
    try:
        return cast(m.group(1).replace(",", ""))
    except (ValueError, AttributeError):
        return None


def _to_float(raw: str) -> float:
    return float(raw.replace(",", ""))


def _parse_lx(line: str) -> float | None:
    m = _LX_LINE_RE.match(line.strip())
    return _to_float(m.group(1)) if m else None


def _parse_bare_float(line: str) -> float | None:
    s = line.strip()
    m = _BARE_FLOAT_RE.match(s)
    if not m:
        return None
    return _to_float(m.group(1))


def _is_target_or_dash(line: str) -> bool:
    s = line.strip()
    return s in _DASH_TOKENS or bool(_TARGET_LINE_RE.match(s))


def _is_surf_header_noise(line: str) -> bool:
    s = line.strip()
    if not s or re.fullmatch(r"\d+", s):
        return True
    if s.lower() in _SURF_HEADER_NOISE:
        return True
    if s.startswith("高度:") or s.startswith("高度：") or "应用场所:" in s:
        return True
    return False


def _classify_surface_role(name: str, index: str | None) -> str:
    nm = (name or "").strip().lower()
    if any(tok in nm for tok in _DESK_NAME_HINTS):
        return "desk"
    if nm.startswith("工作面") or nm.startswith("workplane") or (index and index.upper() == "WP1"):
        return "room_workplane"
    return "desk"


def _prefer_surface_name(old: str, new: str) -> str:
    o, n = (old or "").strip(), (new or "").strip()
    if not o or o in {"工作面", "计算面"}:
        return n or o
    if not n or n in {"工作面", "计算面"}:
        return o
    return n if len(n) > len(o) else o


def _upsert_surface(surfaces: list[dict[str, Any]], item: dict[str, Any]) -> None:
    idx = item.get("index")
    name = (item.get("name") or "").strip()
    target = None
    if idx:
        idx_u = idx.upper()
        for s in surfaces:
            if (s.get("index") or "").upper() == idx_u:
                target = s
                break
    if target is None and name:
        for s in surfaces:
            s_idx = s.get("index")
            if (s.get("name") or "").strip() == name and (not idx or not s_idx or idx.upper() == s_idx.upper()):
                target = s
                break
    if target is None:
        surfaces.append(item)
        return
    target["name"] = _prefer_surface_name(target.get("name", ""), name)
    if not target.get("index") and idx:
        target["index"] = idx
    target["role"] = _classify_surface_role(target["name"], target.get("index"))
    for key in ("height_m", "avg_lx", "min_lx", "max_lx", "u0", "g2"):
        if target.get(key) is None and item.get(key) is not None:
            target[key] = item[key]


def _read_surface_readings(lines: list[str], start: int) -> tuple[dict[str, Any] | None, int]:
    """从计算元件面块参数行之后读取 Ē / E最小 / E最大 / U₀ / g2 / 索引。"""
    n = len(lines)
    j = start
    if j >= n:
        return None, start
    avg_lx = _parse_lx(lines[j])
    if avg_lx is None:
        return None, start
    j += 1

    if j < n and _is_target_or_dash(lines[j]):
        j += 1

    min_lx = max_lx = None
    if j + 1 < n:
        lx1 = _parse_lx(lines[j])
        lx2 = _parse_lx(lines[j + 1])
        if lx1 is not None and lx2 is not None:
            min_lx, max_lx = lx1, lx2
            j += 2

    u0 = g2 = None
    if j < n:
        cand = _parse_bare_float(lines[j])
        if cand is not None and ("." in lines[j] or cand <= 1.0):
            u0 = cand
            j += 1
            if j < n and _is_target_or_dash(lines[j]):
                j += 1
            if j < n:
                cand2 = _parse_bare_float(lines[j])
                if cand2 is not None and ("." in lines[j] or cand2 <= 1.0):
                    g2 = cand2
                    j += 1

    index = None
    if j < n:
        m_idx = _SURF_INDEX_RE.match(lines[j])
        if m_idx:
            index = m_idx.group(1).upper()
            j += 1

    return {
        "avg_lx": avg_lx,
        "min_lx": min_lx,
        "max_lx": max_lx,
        "u0": u0,
        "g2": g2,
        "index": index,
    }, j


def _is_point_block_at_height(lines: list[str], height_idx: int) -> bool:
    if height_idx >= 1 and lines[height_idx - 1].lower() in _POINT_LABELS and not _SURF_PROP_RE.match(lines[height_idx - 1]):
        return True
    return False


def _extract_surfaces_and_points(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    n = len(lines)
    surfaces: list[dict[str, Any]] = []
    consumed_height_indices: set[int] = set()

    # 1. 计算元件页工作面块（含属性行 + 可选高度行，或直接高度行）
    i = 0
    while i < n:
        ln = lines[i]
        if _SURF_PROP_RE.match(ln):
            raw_name = lines[i - 1] if i >= 1 and not _is_surf_header_noise(lines[i - 1]) else "工作面"
            j = i + 1
            height_m = None
            if j < n:
                hm = _HEIGHT_EDGE_RE.match(lines[j])
                if hm:
                    height_m = _to_float(hm.group(1))
                    consumed_height_indices.add(j)
                    j += 1
            readings, next_i = _read_surface_readings(lines, j)
            if readings is not None:
                role = _classify_surface_role(raw_name, readings["index"])
                _upsert_surface(surfaces, {
                    "name": raw_name,
                    "index": readings["index"],
                    "role": role,
                    "height_m": height_m,
                    "avg_lx": readings["avg_lx"],
                    "min_lx": readings["min_lx"],
                    "max_lx": readings["max_lx"],
                    "u0": readings["u0"],
                    "g2": readings["g2"],
                    "compliant": None,
                })
                i = next_i
                continue
        i += 1

    # 1b. 无属性行、直接 <名称> -> 高度: ... -> 读数 的工作面块
    for i, ln in enumerate(lines):
        if i in consumed_height_indices or _is_point_block_at_height(lines, i):
            continue
        hm = _HEIGHT_EDGE_RE.match(ln)
        if not hm:
            continue
        has_edge = hm.group(2) is not None
        readings, _ = _read_surface_readings(lines, i + 1)
        if readings is None:
            continue
        if readings["u0"] is None and readings["index"] is None and not has_edge:
            continue
        raw_name = lines[i - 1] if i >= 1 and not _is_surf_header_noise(lines[i - 1]) else "工作面"
        _upsert_surface(surfaces, {
            "name": raw_name,
            "index": readings["index"],
            "role": _classify_surface_role(raw_name, readings["index"]),
            "height_m": _to_float(hm.group(1)),
            "avg_lx": readings["avg_lx"],
            "min_lx": readings["min_lx"],
            "max_lx": readings["max_lx"],
            "u0": readings["u0"],
            "g2": readings["g2"],
            "compliant": None,
        })

    # 2. 摘要结果表：Ē直角 / Uo (g1) 成对行
    i = 0
    while i < n:
        if _SUMMARY_AVG_LABEL_RE.match(lines[i]):
            raw_name = lines[i - 1] if i >= 1 and not _is_surf_header_noise(lines[i - 1]) else "工作面"
            j = i + 1
            avg_lx = _parse_lx(lines[j]) if j < n else None
            if avg_lx is not None:
                j += 1
                if j < n and _is_target_or_dash(lines[j]):
                    j += 1
                idx = None
                if j < n:
                    m_idx = _SURF_INDEX_RE.match(lines[j])
                    if m_idx:
                        idx = m_idx.group(1).upper()
                        j += 1
                u0 = None
                k = j
                if k < n and lines[k] == raw_name:
                    k += 1
                if k < n and _SUMMARY_U0_LABEL_RE.match(lines[k]):
                    k += 1
                    if k < n:
                        u0 = _parse_bare_float(lines[k])
                        if u0 is not None:
                            k += 1
                            if k < n and _is_target_or_dash(lines[k]):
                                k += 1
                            if k < n and _SURF_INDEX_RE.match(lines[k]):
                                if idx is None:
                                    idx = lines[k].upper()
                                k += 1
                            j = k
                _upsert_surface(surfaces, {
                    "name": raw_name,
                    "index": idx,
                    "role": _classify_surface_role(raw_name, idx),
                    "height_m": None,
                    "avg_lx": avg_lx,
                    "min_lx": None,
                    "max_lx": None,
                    "u0": u0,
                    "g2": None,
                    "compliant": None,
                })
                i = j
                continue
        i += 1

    # 3. 计算点：兼容真机 4 行（标签 -> 高度 -> 数值 [-> CPn]）与紧凑 3 行（标签 -> 数值 [-> CPn]）
    points: list[dict[str, Any]] = []
    seen_pts: set[str] = set()
    for i in range(1, n - 1):
        lbl = lines[i].lower()
        if lbl not in _POINT_LABELS or _SURF_PROP_RE.match(lines[i]):
            continue
        name = lines[i - 1]
        if (
            not name
            or re.fullmatch(r"\d+", name)
            or name in _NOT_A_POINT_EXACT
            or any(tok in name for tok in _NOT_A_POINT_SUBSTR)
        ):
            continue

        height_m = None
        val_idx = i + 1
        if val_idx < n:
            hm = _HEIGHT_EDGE_RE.match(lines[val_idx])
            if hm:
                height_m = _to_float(hm.group(1))
                val_idx += 1
        if val_idx >= n:
            continue
        if lines[val_idx] in _DASH_TOKENS:
            continue
        lx_val = _parse_lx(lines[val_idx])
        if lx_val is None:
            continue

        tail = " ".join(lines[val_idx + 1:val_idx + 3])
        if "Uo" in tail or "≥" in tail:
            continue
        if val_idx + 1 < n and _parse_lx(lines[val_idx + 1]) is not None:
            continue

        pt_index = None
        if val_idx + 1 < n:
            m_pt = _POINT_INDEX_RE.match(lines[val_idx + 1])
            if m_pt:
                pt_index = m_pt.group(1).upper()

        dedup_key = pt_index or name
        if dedup_key in seen_pts:
            continue
        seen_pts.add(dedup_key)
        # 计算点硬约束：绝不包含 u0 或任何含 uniform 的键
        points.append({
            "name": name,
            "index": pt_index,
            "height_m": height_m,
            "lx": lx_val,
            "judged": "point",
            "compliant": None,
        })

    return surfaces, points


def parse_numbers(text: str) -> dict:
    t = re.sub(r"[ \t\u00a0]+", " ", text)              # 压掉多余空白，抗换行/对齐差异
    t1 = re.sub(r"\s+", " ", text)                       # 再把换行也压平：表格里常把 “lm/\nW” 拆两行

    d: dict[str, Any] = {
        "avg_lx": None, "min_lx": None, "max_lx": None, "u0": None, "g2": None,
        "workplane_m": None, "lpd_w_m2": None, "lpd_per100": None,
        "energy_kwh_a": None, "energy_kwh_a_max": None, "room_rect": None,
        "luminaire_count": None, "luminaire_types": [],
        "luminaire_model": None, "flux_total_lm": None, "power_total_w": None,
        "efficacy_lm_w": None, "cct_k": None, "cri": None, "pages": None,
        "surfaces": [], "points": [], "room_workplane": None, "desktop_summary": None,
        "pdf_sha256": None, "pdf_mtime": None,
    }

    # ① 多工作面与计算点抽取（结构化列表）
    surfaces, points = _extract_surfaces_and_points(text)
    d["surfaces"] = surfaces
    d["points"] = points

    room_wps = [s for s in surfaces if s.get("role") == "room_workplane"]
    desk_surfaces = [s for s in surfaces if s.get("role") == "desk"]
    if room_wps:
        d["room_workplane"] = dict(room_wps[0])

    if desk_surfaces:
        avg_cands = [s for s in desk_surfaces if s.get("avg_lx") is not None]
        u0_cands = [s for s in desk_surfaces if s.get("u0") is not None]
        min_cands = [s for s in desk_surfaces if s.get("min_lx") is not None]
        max_cands = [s for s in desk_surfaces if s.get("max_lx") is not None]
        g2_cands = [s for s in desk_surfaces if s.get("g2") is not None]
        h_cands = [s for s in desk_surfaces if s.get("height_m") is not None]

        worst_avg = min(avg_cands, key=lambda s: s["avg_lx"]) if avg_cands else None
        worst_u0 = min(u0_cands, key=lambda s: s["u0"]) if u0_cands else None

        d["avg_lx"] = worst_avg["avg_lx"] if worst_avg else None
        d["u0"] = worst_u0["u0"] if worst_u0 else None
        d["min_lx"] = min(s["min_lx"] for s in min_cands) if min_cands else None
        d["max_lx"] = max(s["max_lx"] for s in max_cands) if max_cands else None
        d["g2"] = min(s["g2"] for s in g2_cands) if g2_cands else None
        if h_cands:
            d["workplane_m"] = h_cands[0]["height_m"]

        d["desktop_summary"] = {
            "count": len(desk_surfaces),
            "min_avg_lx": d["avg_lx"],
            "worst_avg_surface": worst_avg["name"] if worst_avg else None,
            "min_u0": d["u0"],
            "worst_u0_surface": worst_u0["name"] if worst_u0 else None,
            "passed_count": None,
            "failed_count": None,
            "all_compliant": None,
        }
    elif surfaces:
        first = surfaces[0]
        d["avg_lx"] = first.get("avg_lx")
        d["min_lx"] = first.get("min_lx")
        d["max_lx"] = first.get("max_lx")
        d["u0"] = first.get("u0")
        d["g2"] = first.get("g2")
        if first.get("height_m") is not None:
            d["workplane_m"] = first["height_m"]

    # ①b 经典单工作面正则退路（保 sample_report.pdf / 扁平一行 stub 向后兼容）
    if d["avg_lx"] is None and d["u0"] is None and not desk_surfaces:
        m = re.search(
            r"([\d.]+)\s*lx\s*\(≥\s*[\d.]+\s*lx\)\s*([\d.]+)\s*lx\s*([\d.]+)\s*lx\s*"
            r"([\d.]+)\s*\(≥\s*[\d.]+\s*\)\s*([\d.]+)",
            t,
        )
        if m:
            d["avg_lx"], d["min_lx"], d["max_lx"], d["u0"], d["g2"] = (
                float(m.group(1)), float(m.group(2)), float(m.group(3)),
                float(m.group(4)), float(m.group(5)),
            )
        else:
            d["avg_lx"] = (
                num(r"([\d.,]+)\s*lx\s+≥\s*[\d.,]+\s*lx", t)
                or num(r"(\d[\d.,]*)\s*lx\s*\(≥", t)
            )
            d["u0"] = num(r"Uo?\s*\(\s*g1\s*\)\s*([\d.]+)", t)

    # ② 灯具清单：报告里是「每型一行」→ 各型件数相加才是总数
    seen = set()
    for mm in re.finditer(r"([\d.]+) W ([\d]+) lm ([\d.]+) lm/ ?W (\d+) ([A-Za-z\u4e00-\u9fff][^ ]{0,24})", t1):
        key = (mm.group(5).strip(), int(mm.group(4)), float(mm.group(2)))
        if key in seen:          # 灯具列表在报告里每页都印一遍 → 同一行只算一次
            continue
        seen.add(key)
        d["luminaire_types"].append({
            "model": key[0],
            "count": key[1],
            "flux_lm": float(mm.group(2)),
            "watt": float(mm.group(1)),
            "efficacy": float(mm.group(3)),
        })
    if d["luminaire_types"]:
        d["luminaire_count"] = sum(x["count"] for x in d["luminaire_types"])

    if d["workplane_m"] is None:
        d["workplane_m"] = num(r"高度(?:工作面)?[:：]?\s*([\d.,]+)\s*m", t)
    d["lpd_w_m2"] = num(r"([\d.,]+)\s*W/m²", t)
    d["lpd_per100"] = num(r"([\d.,]+)\s*W/m²/100\s*lx", t)
    d["energy_kwh_a"] = num(r"消耗量\s*([\d.,]+)\s*kWh/a", t) or num(r"([\d.,]+)\s*kWh/a", t)
    d["energy_kwh_a_max"] = num(r"最大\.?\s*([\d.,]+)\s*kWh/a", t)
    d["flux_total_lm"] = num(r"Φ总数\s*([\d.,]+)", t)
    d["power_total_w"] = num(r"P总数\s*([\d.,]+)", t)
    d["efficacy_lm_w"] = num(r"发光效率\s*([\d.,]+)\s*lm/W", t)
    d["cct_k"] = num(r"色温\s*(\d+)\s*K", t, int)
    d["cri"] = num(r"CRI\s*(\d+)", t, int)

    m = re.search(r"(\d+[.,]\d+)\s*m\s*x\s*(\d+[.,]\d+)\s*m", t)
    if m:
        d["room_rect"] = [float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))]
    m = re.search(r"(LEDPanel[A-Za-z0-9\-_]+)", t)
    if m:
        d["luminaire_model"] = m.group(1)

    # Task 2.3 三层照度口径与垂直照度/双 LPD 结构（向后兼容增量字段）
    d["illuminance_layers"] = {
        "desktop_workplanes": d.get("desktop_summary"),
        "room_grid": None,
        "room_workplane": d.get("room_workplane"),
        "note": "三层照度口径分轨：主作业面作达标判据，全室网格/WP1作审计参考",
    }
    d["vertical_illuminance"] = {
        "status": "未布测",
        "surfaces": [],
    }
    d["lpd_summary"] = {
        "installed_w_m2": d.get("lpd_w_m2"),
        "dimmed_w_m2": None,
    }
    return d


def _evaluate_surfaces_and_points(d: dict[str, Any], rules: dict[str, dict[str, Any]]) -> None:
    """对 surfaces 逐面、对 points 逐点写回 compliant，并汇总 desktop_summary。"""
    desk_surfaces: list[dict[str, Any]] = []
    for surf in d.get("surfaces") or []:
        ok_avg, _ = _judge_metric("illuminance_avg", surf.get("avg_lx"), rules)
        ok_u0, _ = _judge_metric("uniformity_u0", surf.get("u0"), rules)
        if ok_avg is False or ok_u0 is False:
            surf["compliant"] = False
        elif ok_avg is True and ok_u0 is True:
            surf["compliant"] = True
        else:
            surf["compliant"] = None
        if surf.get("role") == "desk":
            desk_surfaces.append(surf)
        elif d.get("room_workplane") and surf.get("name") == d["room_workplane"].get("name"):
            d["room_workplane"]["compliant"] = surf["compliant"]

    for pt in d.get("points") or []:
        ok_pt, _ = _judge_metric("illuminance_avg", pt.get("lx"), rules)
        pt["compliant"] = ok_pt

    if desk_surfaces:
        passed = sum(1 for s in desk_surfaces if s.get("compliant") is True)
        failed = sum(1 for s in desk_surfaces if s.get("compliant") is False)
        if failed > 0:
            all_ok: bool | None = False
        elif passed == len(desk_surfaces):
            all_ok = True
        else:
            all_ok = None
        summary = d.get("desktop_summary") or {}
        summary.update({
            "count": len(desk_surfaces),
            "passed_count": passed,
            "failed_count": failed,
            "all_compliant": all_ok,
        })
        d["desktop_summary"] = summary
        if isinstance(d.get("illuminance_layers"), dict):
            d["illuminance_layers"]["desktop_workplanes"] = summary
            d["illuminance_layers"]["room_workplane"] = d.get("room_workplane")


def _desk_metric_row(
    metric: str,
    label: str,
    desk_surfaces: list[dict[str, Any]],
    field: str,
    fmt,
    rules: dict[str, dict[str, Any]],
) -> tuple[str, str, str, bool | None]:
    clause = _clause_of(rules.get(metric))
    vals = [(s, s.get(field)) for s in desk_surfaces if s.get(field) is not None]
    if not vals:
        return (label, clause, "未取到", None)
    worst_s, worst_v = min(vals, key=lambda pair: pair[1])
    verdicts = [_judge_metric(metric, v, rules)[0] for _, v in vals]
    if any(v is False for v in verdicts):
        ok: bool | None = False
    elif all(v is True for v in verdicts):
        ok = True
    else:
        ok = None
    got = f"{fmt(worst_v)}（{len(vals)} 桌最低，最差：{worst_s['name']}）"
    return (label, clause, got, ok)


def judge(d: dict, rules: dict | None = None) -> list:
    """对标国标。rules 缺省用内置复核表；每行 (名称, 判据串, 实测串, 达标?)。

    存在桌面计算面时，Ē / U₀ 仅按各桌面逐面核对，整房 WP1 绝不参与桌面达标否决。
    """
    if rules is None:
        rules, _src = _effective_rules()
    _evaluate_surfaces_and_points(d, rules)

    desk_surfaces = [s for s in (d.get("surfaces") or []) if s.get("role") == "desk"]
    rows = []

    if desk_surfaces:
        rows.append(_desk_metric_row(
            "illuminance_avg", "维持平均照度 Ē", desk_surfaces, "avg_lx", lambda v: f"{v:.0f} lx", rules
        ))
        rows.append(_desk_metric_row(
            "uniformity_u0", "照度均匀度 U₀", desk_surfaces, "u0", lambda v: f"{v:.2f}", rules
        ))
        other_checks = (
            ("ugr", "统一眩光值 UGR", d.get("ugr"), lambda v: f"{v:.1f}"),
            ("ra", "显色指数 Ra", d.get("cri"), lambda v: f"{v}"),
            ("lpd_target", "照明功率密度 LPD", d.get("lpd_w_m2"), lambda v: f"{v:.2f} W/m²"),
        )
    else:
        other_checks = (
            ("illuminance_avg", "维持平均照度 Ē", d.get("avg_lx"), lambda v: f"{v:.0f} lx"),
            ("uniformity_u0", "照度均匀度 U₀", d.get("u0"), lambda v: f"{v:.2f}"),
            ("ugr", "统一眩光值 UGR", d.get("ugr"), lambda v: f"{v:.1f}"),
            ("ra", "显色指数 Ra", d.get("cri"), lambda v: f"{v}"),
            ("lpd_target", "照明功率密度 LPD", d.get("lpd_w_m2"), lambda v: f"{v:.2f} W/m²"),
        )

    for metric, label, val, fmt in other_checks:
        if val is None:
            rows.append((label, _clause_of(rules.get(metric)), "未取到", None))
            continue
        ok, clause = _judge_metric(metric, val, rules)
        rows.append((label, clause, fmt(val), ok))

    if d.get("cct_k") is not None:
        ok = 3300 <= d["cct_k"] <= 5300
        rows.append(("相关色温 CCT", "3300–5300 K", f"{d['cct_k']} K", ok))
    return rows


def check_old_account(
    src: Path,
    d: dict[str, Any],
    *,
    not_before: float | None = None,
    frozen_sha256s: set[str] | frozenset[str] | None = None,
) -> tuple[bool, str | None]:
    """校验 PDF 是否为旧账残留：指纹命中 / 早于本次计算时间戳 / 09-10 历史样本，绝不误杀当日重算。"""
    st = src.stat()
    mtime = float(st.st_mtime)
    sha256 = hashlib.sha256(src.read_bytes()).hexdigest()
    d["pdf_sha256"] = sha256
    d["pdf_mtime"] = mtime

    frozen = set(FROZEN_OLD_ACCOUNT_SHA256)
    if frozen_sha256s:
        frozen.update(frozen_sha256s)
    if sha256 in frozen:
        return True, "这份 PDF 的内容指纹命中历史冻结旧账样本，不是本轮算的；先在 DIALux 里重算再导出"

    if not_before is not None and mtime < float(not_before):
        return True, "这份 PDF 的修改时间早于本轮计算开始时间，疑为旧报告残留；请先在 DIALux 里重新计算并导出"

    has_desks = any(s.get("role") == "desk" for s in (d.get("surfaces") or []))
    if (
        not_before is None
        and not has_desks
        and d.get("avg_lx") is not None
        and d.get("u0") is not None
        and abs(d["avg_lx"] - OLD_ACCOUNT["avg"]) < 0.5
        and abs(d["u0"] - OLD_ACCOUNT["u0"]) < 0.005
        and mtime < _LEGACY_0910_CUTOFF_TS
    ):
        return True, "这份报告是 09-10 的旧结果，不是本轮算的；先在 DIALux 里重算再导出"

    return False, None


def render_html(d: dict, rows: list, src: Path, criteria_src: str = "") -> str:
    def cell(v, unit="", nd=0):
        return "未取到" if v is None else (f"{v:.{nd}f}{unit}" if isinstance(v, float) else f"{v}{unit}")

    def mark(pass_):
        if pass_ is None:
            return '<span class="na">待核</span>'
        return '<span class="ok">达标</span>' if pass_ else '<span class="bad">未达标</span>'

    trs = "\n".join(
        f"<tr><td>{html.escape(str(n))}</td><td class='t'>{html.escape(str(th))}</td>"
        f"<td class='v'>{html.escape(str(got))}</td><td>{mark(p)}</td></tr>"
        for n, th, got, p in rows
    )

    desk_sum = d.get("desktop_summary") or {}
    avg_sub = ""
    u0_sub = ""
    if desk_sum.get("count"):
        avg_sub = f'<div class="subk">桌面最低（最差：{html.escape(str(desk_sum.get("worst_avg_surface") or "—"))}）</div>'
        u0_sub = f'<div class="subk">桌面最低（最差：{html.escape(str(desk_sum.get("worst_u0_surface") or "—"))}）</div>'

    surfaces = d.get("surfaces") or []
    surfaces_html = ""
    if len(surfaces) > 1 or desk_sum.get("count"):
        s_rows = []
        for s in surfaces:
            role_txt = "整房参考（不参与桌面否决）" if s.get("role") == "room_workplane" else "桌面计算面"
            verdict_html = (
                '<span class="na">参考</span>'
                if s.get("role") == "room_workplane"
                else mark(s.get("compliant"))
            )
            mm_txt = f"{cell(s.get('min_lx'))} / {cell(s.get('max_lx'))} lx"
            s_rows.append(
                f"<tr><td>{html.escape(str(s.get('name') or '—'))}</td>"
                f"<td class='t'>{role_txt}</td>"
                f"<td>{cell(s.get('height_m'), ' m', 3)}</td>"
                f"<td class='v'>{cell(s.get('avg_lx'), ' lx')}</td>"
                f"<td>{mm_txt}</td>"
                f"<td class='v'>{cell(s.get('u0'), '', 2)}</td>"
                f"<td>{verdict_html}</td></tr>"
            )
        surfaces_html = (
            "<h2>逐工作面明细（每工作面独立一行，不合并）</h2>\n"
            "<table><tr><th>工作面</th><th>口径</th><th>高度</th><th>Ē</th>"
            "<th>E最小 / E最大</th><th>U₀</th><th>判定</th></tr>"
            + "\n".join(s_rows)
            + "</table>"
        )

    points = d.get("points") or []
    points_html = ""
    if points:
        p_rows = []
        for pt in points:
            p_rows.append(
                f"<tr><td>{html.escape(str(pt.get('name') or '—'))}</td>"
                f"<td>{cell(pt.get('height_m'), ' m', 3)}</td>"
                f"<td class='v'>{cell(pt.get('lx'), ' lx')}</td>"
                f"<td>{mark(pt.get('compliant'))}</td></tr>"
            )
        points_html = (
            "<h2>计算点明细（只判照度 E，不判 U₀）</h2>\n"
            "<table><tr><th>计算点</th><th>高度</th><th>实测照度 E</th><th>判定</th></tr>"
            + "\n".join(p_rows)
            + "</table>"
        )

    room_wp = d.get("room_workplane")
    room_wp_note = ""
    if room_wp and desk_sum.get("count"):
        room_wp_note = (
            f" <b>整房参考工作面</b>：{html.escape(str(room_wp.get('name') or 'WP1'))} "
            f"Ē={cell(room_wp.get('avg_lx'), ' lx')}，U₀={cell(room_wp.get('u0'), '', 2)}"
            "（仅作总览参考，不参与桌面达标否决）。"
        )

    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>照明设计报告 · 光枢</title><style>
body{{font:14px/1.7 "Segoe UI","Microsoft YaHei",system-ui;color:#1d1a16;background:#fdfaf6;margin:0;padding:40px}}
.wrap{{max-width:860px;margin:0 auto}}
h1{{font-size:24px;margin:0 0 4px}} .sub{{color:#6b625a;margin:0 0 26px}}
h2{{font-size:16px;margin:30px 0 10px;padding-bottom:6px;border-bottom:1px solid #e6dfd5}}
table{{width:100%;border-collapse:collapse;margin-top:6px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #eee6db;font-size:13.5px}}
th{{color:#6b625a;font-weight:500;font-size:12.5px}}
td.v{{font-variant-numeric:tabular-nums;font-weight:600}}
td.t{{color:#6b625a}}
.ok{{color:#2f7a4f;font-weight:600}} .bad{{color:#b4552d;font-weight:600}} .na{{color:#8a8177}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.card{{background:#f4efe8;border-radius:10px;padding:12px 14px}}
.card .k{{font-size:12px;color:#6b625a}} .card .v{{font-size:20px;font-weight:640;font-variant-numeric:tabular-nums}}
.card .subk{{font-size:11.5px;color:#6b625a;margin-top:2px}}
.note{{font-size:12.5px;color:#6b625a;margin-top:26px;border-top:1px solid #e6dfd5;padding-top:12px}}
</style></head><body><div class="wrap">
<h1>示例房间 · 照明设计报告</h1>
<p class="sub">光枢 · 抽数自动化 ｜ 生成日期 {date.today().isoformat()} ｜ 数据来源 {html.escape(src.name)}</p>

<h2>一、结果概览</h2>
<div class="two">
  <div class="card"><div class="k">维持平均照度 Ē</div><div class="v">{cell(d['avg_lx'],' lx')}</div>{avg_sub}</div>
  <div class="card"><div class="k">照度均匀度 U₀</div><div class="v">{cell(d['u0'],'',2)}</div>{u0_sub}</div>
  <div class="card"><div class="k">最小 / 最大照度</div><div class="v">{cell(d['min_lx'])} / {cell(d['max_lx'])} lx</div></div>
  <div class="card"><div class="k">功率密度</div><div class="v">{cell(d['lpd_w_m2'],' W/m²',2)}</div></div>
</div>

<h2>二、对标国标（判据：{html.escape(criteria_src or '内置复核表')}）</h2>
<table><tr><th>项目</th><th>要求</th><th>实测</th><th>判定</th></tr>{trs}</table>

{surfaces_html}
{points_html}

<h2>三、灯具与配置</h2>
<table>
<tr><th>项</th><th>值</th></tr>
<tr><td>灯具型号</td><td>{html.escape(str(d['luminaire_model'] or '未取到'))}</td></tr>
<tr><td>数量</td><td>{cell(d['luminaire_count'],' 件')}</td></tr>
<tr><td>总光通 / 总功率</td><td>{cell(d['flux_total_lm'])} lm ／ {cell(d['power_total_w'],' W',1)}</td></tr>
<tr><td>光效</td><td>{cell(d['efficacy_lm_w'],' lm/W',1)}</td></tr>
<tr><td>色温 / 显色</td><td>{cell(d['cct_k'],' K')} ／ Ra {cell(d['cri'])}</td></tr>
<tr><td>工作面高度</td><td>{cell(d['workplane_m'],' m',3)}</td></tr>
<tr><td>房间外包</td><td>{'×'.join(f'{v:.3f}' for v in d['room_rect'])+' m' if d['room_rect'] else '未取到'}</td></tr>
</table>

<h2>四、能耗与节能</h2>
<table><tr><th>项</th><th>值</th></tr>
<tr><td>能耗估算</td><td>{cell(d['energy_kwh_a'],' kWh/a',0)}（上限 {cell(d['energy_kwh_a_max'],' kWh/a',0)}）</td></tr>
<tr><td>功率密度指标</td><td>{cell(d['lpd_per100'],' W/m²/100 lx',2)}</td></tr>
</table>

<h2>五、价格</h2>
<p class="note">待选型表接入（口径归选型环节）。</p>

<p class="note">
<b>配置与口径声明</b>（数字必须连着配置读，否则不可比）：本页数据取自 {html.escape(src.name)}；
工作面对应高度 {cell(d['workplane_m'],' m',3)}；灯位与维护系数以该工程设置为准。{room_wp_note}
</p>
</div></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out-html", default=None)
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--criteria-dir", default=None,
                    help="判据覆盖目录（criteria_overrides.json 所在）；缺省用内置复核表")
    ap.add_argument("--not-before", type=float, default=None,
                    help="本次计算开始时间戳（早于此时间的 PDF 视作旧报告残留）")
    a = ap.parse_args()
    src = Path(a.pdf)
    if not src.exists():
        raise SystemExit(f"找不到报告：{src}")

    text = extract_text(src)
    d = parse_numbers(text)
    _apply_platform_luminaires(src, d)
    try:
        import fitz
        with fitz.open(str(src)) as doc:
            d["pages"] = doc.page_count
    except Exception:
        pass

    is_old, old_msg = check_old_account(src, d, not_before=a.not_before)
    if is_old:
        print(json.dumps({
            "ok": False,
            "code": "report.old_account",
            "message": old_msg,
            "error": old_msg,
        }, ensure_ascii=False))
        return 2

    rules, criteria_src = _effective_rules(a.criteria_dir)
    rows = judge(d, rules)
    if a.out_html:
        Path(a.out_html).write_text(render_html(d, rows, src, criteria_src), encoding="utf-8")
    if a.out_json:
        Path(a.out_json).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "pages": d.get("pages"), "values": d,
                      "judged": [{"name": n, "pass": p} for n, _, _, p in rows]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
