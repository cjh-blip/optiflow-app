# -*- coding: utf-8 -*-
"""选灯与送灯编排：有图纸灯位时按图纸定盏数，没有图纸才做面积粗估。

产品口径（2026-11-25 定）：
- **图纸灯位优先**：`spaces[].luminaires[]` 里有的灯位，N 直接取图纸数量，
  `layout_source="external"`；这一步不再用面积反算。
- **没有图纸灯位才走 fallback**：N = ceil(面积 × 目标照度 ÷ 单灯光通)，
  结果里必须标 `layout_source="algorithm"`，说明这是建议灯位。
- 送灯：图纸灯位不能走 DIALux 的自动排布（那会把坐标丢掉）；
  应走 STF 几何占位 + 替换配光，未接通前 `send` 会明确拒绝。

灯库是外部数据（与平台 `lamp_library` 同一份 schema），路径链：
`criteria["lamp_lib"]` > 环境变量 `GUANGSHU_LAMP_LIB` > `standalone/samples/lamp_lib.json`。
IES 相对路径按灯库文件所在目录解析。任何缺失都给人话，不编造灯具。
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List

LIB_ENV = "GUANGSHU_LAMP_LIB"
DEFAULT_LIB = Path(__file__).resolve().parent / "samples" / "lamp_lib.json"
REAL_PLACE = "dialux.real.place_luminaires"


def _polygon_area(poly: List[List[float]]) -> float:
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
                   - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly))) / 2.0)


def _resolve_lib(criteria: Dict[str, Any]) -> Path:
    raw = (criteria.get("lamp_lib") or os.environ.get(LIB_ENV) or "").strip()
    return Path(raw).expanduser() if raw else DEFAULT_LIB


def _load_items(lib_path: Path) -> List[Dict[str, Any]]:
    doc = json.loads(lib_path.read_text(encoding="utf-8"))
    items = doc.get("items") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError("灯库 items 缺失或为空")
    base = lib_path.parent
    rows = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        ies = raw.get("ies") or raw.get("ies_path")
        if not ies:
            continue
        ies_path = Path(ies).expanduser()
        if not ies_path.is_absolute():
            ies_path = (base / ies_path).resolve()
        if not ies_path.is_file():
            continue
        rows.append({**raw, "ies_path": str(ies_path)})
    return rows


def _drawing_luminaires(room: Dict[str, Any]) -> List[Dict[str, Any]]:
    """IR 里的图纸灯位；N 由这份清单决定，不参与面积反算。"""
    rows: List[Dict[str, Any]] = []
    for raw in room.get("luminaires") or []:
        if not isinstance(raw, dict):
            continue
        try:
            x = float(raw["x"])
            y = float(raw["y"])
        except (KeyError, TypeError, ValueError):
            continue
        rows.append({"kind": raw.get("kind"), "x": x, "y": y,
                     "z": raw.get("z")})
    return rows


def pick(ir_path: str, criteria: Dict[str, Any]) -> Dict[str, Any]:
    """IR → 每个房间一条推荐（含数量、IES、选型理由）。"""
    ir_file = Path(ir_path)
    if not ir_file.is_file():
        return {"ok": False, "error": f"IR 不存在：{ir_file}"}
    lib_path = _resolve_lib(criteria or {})
    if not lib_path.is_file():
        return {"ok": False,
                "error": f"灯库不可读：{lib_path}（设 GUANGSHU_LAMP_LIB 指向灯库 JSON）"}
    try:
        items = _load_items(lib_path)
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"灯库不可读：{str(e)[-200:]}"}
    if not items:
        return {"ok": False, "error": f"灯库里没有带可用 IES 的条目：{lib_path}"}

    target = float((criteria or {}).get("E_avg")
                   or (criteria or {}).get("target_lux") or 300)
    max_ugr = (criteria or {}).get("UGR", (criteria or {}).get("max_ugr", 19))
    usable = [row for row in items
              if float(row.get("flux_lm") or 0) > 0
              and (row.get("ugr") is None or max_ugr is None or float(row["ugr"]) <= float(max_ugr))]
    if not usable:
        return {"ok": False, "error": f"灯库里没有 UGR ≤ {max_ugr} 且光通有效的灯具"}

    def efficacy(row: Dict[str, Any]) -> float:
        watt = float(row.get("watt") or row.get("power_w") or 0)  # 灯库字段名两种写法都要认
        return float(row["flux_lm"]) / watt if watt > 0 else float(row["flux_lm"])

    usable.sort(key=efficacy, reverse=True)
    best = usable[0]

    ir = json.loads(ir_file.read_text(encoding="utf-8"))
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    rooms = [s for s in spaces
             if not str(s.get("name", "")).startswith("家具_") and len(s.get("polygon") or []) >= 3]
    if not rooms:
        return {"ok": False, "error": "IR 里没有可用房间（polygon ≥ 3 点）"}

    flux = float(best["flux_lm"])
    luminaires = []
    for room in rooms:
        area = _polygon_area(room["polygon"])
        drawing = _drawing_luminaires(room)
        if drawing:
            # 图纸已经给出灯位：N 是输入，不是算法的输出。
            count = len(drawing)
            layout_source = "external"
            count_source = "drawing"
            count_basis = "IR spaces[].luminaires[]"
        else:
            count = max(1, math.ceil(area * target / flux))
            layout_source = "algorithm"
            count_source = "area_fallback"
            count_basis = "ceil(area * target_lux / flux)"
        item = {
            "room_id": room.get("id"),
            "room_name": room.get("name"),
            "room_area_m2": round(area, 3),
            "target_lux": target,
            "sku": best.get("sku"),
            "name": best.get("name"),
            "flux": flux,
            "watt": best.get("watt") or best.get("power_w"),
            "ugr": best.get("ugr"),
            "ies_path": best["ies_path"],
            "count": count,
            "layout_source": layout_source,
            "count_source": count_source,
            "count_basis": count_basis,
        }
        if drawing:
            # 下游替换配光按坐标逐一对应；先原样带出，不在选灯层重排。
            item["placements"] = drawing
        luminaires.append(item)
    return {"ok": True, "luminaires": luminaires,
            "library": {"path": str(lib_path), "picked": best.get("sku")}}


def _call_real(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """送灯只走既有注册表动作；壳层负责 import app_real 完成登记。"""
    import app_real  # noqa: F401  确保 dialux.real.* 已登记
    from optiflow.commands import call

    return call(action, params)


def send(lum_pick_path: str) -> Dict[str, Any]:
    """送灯（仅限算法建议灯位）：每盏一个 IES 原型，排布交给 DIALux。

    图纸灯位（layout_source=external）不能走这条：自动排布会覆盖坐标与数量，
    应走 STF 几何占位 + 替换配光；在替换动作接通前这里明确拒绝。
    """
    src = Path(lum_pick_path)
    if not src.is_file():
        return {"ok": False, "error": f"选灯结果不存在：{src}"}
    try:
        doc = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"选灯结果读不了：{str(e)[-200:]}"}
    items = doc.get("luminaires") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not items:
        return {"ok": False, "error": "选灯结果里没有 luminaires"}

    results = []
    for item in items:
        ies = (item or {}).get("ies_path")
        if not ies or not Path(ies).is_file():
            return {"ok": False, "error": f"推荐项缺可用 IES：{(item or {}).get('name')}"}
        if (item or {}).get("layout_source") == "external":
            return {
                "ok": False,
                "error": ("图纸灯位已固定，不能走 DIALux 自动排布（会丢坐标）；"
                          "请走 STF 几何占位 + 替换配光链路"),
            }
        try:
            rec = _call_real(REAL_PLACE, {"ies": ies})
        except Exception as e:  # noqa: BLE001 - 壳层给人话
            return {"ok": False, "error": f"送灯失败（{Path(ies).name}）：{str(e)[-300:]}"}
        results.append({"ies": ies, "ok": bool(rec.get("ok", True)), "receipt": rec})
    return {"ok": all(r["ok"] for r in results), "results": results}
