# -*- coding: utf-8 -*-
"""选灯与送灯编排：有图纸灯位时按图纸定盏数，没有图纸才做面积粗估。

产品口径（2026-11-25 定）：
- **图纸灯位优先**：`spaces[].luminaires[]` 里有的灯位，N 直接取图纸数量，
  `layout_source="external"`；这一步不再用面积反算。
- **没有图纸灯位才走 fallback**：N = ceil(面积 × 目标照度 ÷ 单灯光通)，
  结果里必须标 `layout_source="algorithm"`，说明这是建议灯位。
- 送灯分两条路：图纸灯位走「导入型号 → 按坐标逐盏落位」，算法灯位才走
  DIALux 自动排布。图纸灯位绝不能进自动排布——那会把坐标和数量一起覆盖掉。
  （2026-11-26 更正：此前这里写的是"应走 STF 几何占位 + 替换配光"，
  那两条路已被实测证伪——STF 载不动灯具，替换配光是空操作。）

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
REAL_IMPORT = "dialux.real.import_luminaire"
REAL_PLACE_AT = "dialux.real.place_luminaire_at"


def _polygon_area(poly: List[List[float]]) -> float:
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
                   - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly))) / 2.0)


def _lib_candidates() -> List[Path]:
    """灯库查找链（依次尝试，取第一个存在的）：
    随包样例 → 收编的平台灯库(26 件带 IES)。

    为什么要这一步：2026-12-10 以前只认 `samples/lamp_lib.json`，而那个文件从没
    随包发出去过，于是 `pick()` 在任何机器上都必然报「灯库不可读」。
    """
    here = Path(__file__).resolve().parent
    return [
        here / "samples" / "lamp_lib.json",
        here / "optiflow_repo" / "assets" / "ies" / "lamp_library.json",
        here.parent / "assets" / "ies" / "lamp_library.json",
    ]


def _resolve_lib(criteria: Dict[str, Any]) -> Path:
    raw = (criteria.get("lamp_lib") or os.environ.get(LIB_ENV) or "").strip()
    if raw:
        return Path(raw).expanduser()
    for cand in _lib_candidates():
        if cand.is_file():
            return cand
    return DEFAULT_LIB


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
        # 字段名有三种写法：本仓自有 `ies`/`ies_path`，平台灯库导出的 `ies_file`。
        ies = raw.get("ies") or raw.get("ies_path") or raw.get("ies_file")
        if not ies:
            continue
        ies_path = Path(ies).expanduser()
        if not ies_path.is_absolute():
            ies_path = (base / ies_path).resolve()
        if not ies_path.is_file():
            continue
        row = {**raw, "ies_path": str(ies_path)}
        # 平台的 26 件灯库只给 `flux_lm_photometric`（由 IES 配光积分得来），
        # `flux_lm` 是厂商额定值、多为 null。不补这一格，下游一律把它们
        # 当成「没有光通量」筛掉——那会让内置灯库看起来是空的。
        if row.get("flux_lm") in (None, 0) and row.get("flux_lm_photometric"):
            row["flux_lm"] = row["flux_lm_photometric"]
            row.setdefault("flux_source", "ies_integrated")
        rows.append(row)
    return rows



def _drawing_luminaires(room: Dict[str, Any]) -> List[Dict[str, Any]]:
    """IR 里的图纸灯位；N 由这份清单决定，不参与面积反算。

    ``z`` 原样带出，缺就是缺——不在这里补一个默认层高。层高猜错的后果是
    整片灯位在 DIALux 里偏到别的高度，而数量校验看不出来。
    """
    rows: List[Dict[str, Any]] = []
    for raw in room.get("luminaires") or []:
        if not isinstance(raw, dict):
            continue
        try:
            x = float(raw["x"])
            y = float(raw["y"])
        except (KeyError, TypeError, ValueError):
            continue
        rot = raw.get("rotation")
        try:
            rot_z = float(rot) if rot is not None else 0.0
        except (TypeError, ValueError):
            rot_z = 0.0
        rows.append({"kind": raw.get("kind"), "x": x, "y": y,
                     "z": raw.get("z"), "rot_z": rot_z})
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


def _placements_of(item: Dict[str, Any]) -> Dict[str, Any]:
    """把一条选灯推荐转成落灯清单；数据不全就如实拒绝，不补默认值。

    返回 ``{"ok": True, "rows": [...]}`` 或 ``{"ok": False, "error": "..."}``。
    """
    name = item.get("room_name") or item.get("room_id") or "（未命名房间）"
    raw = item.get("placements")
    if not isinstance(raw, list) or not raw:
        return {"ok": False,
                "error": f"{name}：图纸灯位标记为 external，但没有带出 placements"}
    count = item.get("count")
    if isinstance(count, int) and count != len(raw):
        return {"ok": False,
                "error": (f"{name}：灯位数 {len(raw)} 与确认数量 {count} 不一致，"
                          "先核对图纸再送灯")}
    missing_z = [i + 1 for i, p in enumerate(raw) if p.get("z") is None]
    if missing_z:
        return {"ok": False,
                "error": (f"{name}：第 {missing_z[:5]} 个灯位缺 z（安装高度）。"
                          "层高不能猜——先确认层高再送灯，否则整片灯位会偏高度")}
    rows = []
    for p in raw:
        try:
            rows.append({"x": float(p["x"]), "y": float(p["y"]), "z": float(p["z"]),
                         "rot_z": float(p.get("rot_z") or 0.0)})
        except (KeyError, TypeError, ValueError) as e:
            return {"ok": False, "error": f"{name}：灯位坐标不可用（{e}）"}
    return {"ok": True, "rows": rows}


def send(lum_pick_path: str) -> Dict[str, Any]:
    """送灯：图纸灯位按坐标逐盏落位，算法灯位交给 DIALux 自动排布。

    两条路的分工（2026-11-26 定）：

    - ``layout_source=external``：灯位是图纸给定的事实，不能被排布逻辑覆盖。
      先 ``import_luminaire`` 把型号导进工程灯具目录（落灯是从目录里挑原型），
      再 ``place_luminaire_at`` 按坐标逐盏落位。数量必须与确认数量一致。
    - ``layout_source=algorithm``：没有图纸灯位，N 本来就是建议值，
      走 ``place_luminaires`` 让 DIALux 按空间排布。

    以前 external 在这里被直接拒绝，并提示走「STF 几何占位 + 替换配光」——
    那两条路都已被实测证伪（STF 载不动灯具、替换配光是空操作），
    等于把唯一可行的路堵死了。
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

    imported: set[str] = set()
    results: List[Dict[str, Any]] = []
    for item in items:
        item = item or {}
        ies = item.get("ies_path")
        if not ies or not Path(ies).is_file():
            return {"ok": False, "error": f"推荐项缺可用 IES：{item.get('name')}"}

        if item.get("layout_source") != "external":
            try:
                rec = _call_real(REAL_PLACE, {"ies": ies})
            except Exception as e:  # noqa: BLE001 - 壳层给人话
                return {"ok": False, "error": f"送灯失败（{Path(ies).name}）：{str(e)[-300:]}"}
            results.append({"room": item.get("room_name"), "mode": "auto_layout",
                            "ies": ies, "ok": bool(rec.get("ok", True)), "receipt": rec})
            continue

        plan = _placements_of(item)
        if not plan["ok"]:
            return {"ok": False, "error": plan["error"]}

        # 型号要先入目录，否则落灯时从目录里挑不到原型。
        # 同一份 IES 只导一次：工程里已经有的型号重复导入会堆出一串同名条目。
        #
        # 但导入这一步"成功"不可信：实测 evo 不回报是否接受文件（走完流程后
        # 工程原型数与字节数都不变）。所以这里只尽力导入、不据此判死，
        # 真正的判据交给落灯——它在目录里选不到型号时会回执
        # prototype-not-found 并列出实际有哪些型号，那才是可核对的证据。
        import_note = ""
        if ies not in imported:
            try:
                imp = _call_real(REAL_IMPORT, {"ies": ies})
                if not imp.get("ok", True):
                    import_note = f"导入未走完（{imp.get('error') or '未知原因'}）；"
            except Exception as e:  # noqa: BLE001
                import_note = f"导入异常（{str(e)[-200:]}）；"
            imported.add(ies)

        prototype = Path(ies).stem
        try:
            rec = _call_real(REAL_PLACE_AT, {
                "placements": [{**row, "prototype": prototype} for row in plan["rows"]],
                "save": True,
            })
        except Exception as e:  # noqa: BLE001
            return {"ok": False,
                    "error": (f"按坐标落灯失败（{Path(ies).name}）：{str(e)[-300:]}")}

        # 注册表 handler 返回的是**平铺**回执（placed/requested/failed），
        # 不是 {data: {...}} 包装。以前按 data 取，永远拿到 None，
        # 界面就会显示"落 0 盏"而实际落了——读数口径必须对得上回执。
        placed = rec.get("placed") if isinstance(rec, dict) else None
        requested = (rec.get("requested") if isinstance(rec, dict) else None) \
            or len(plan["rows"])
        row_out = {"room": item.get("room_name"), "mode": "at_drawing_coords",
                   "ies": ies, "prototype": prototype,
                   "requested": requested, "placed": placed,
                   "ok": bool(rec.get("ok", True)), "receipt": rec}
        if import_note:
            row_out["import_note"] = import_note
        results.append(row_out)
    return {"ok": all(r["ok"] for r in results), "results": results}
