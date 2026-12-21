"""灯具领域：IR->选型/任务、灯具目录/候选/映射、图纸分组与净高解析。"""
from __future__ import annotations

from pathlib import Path
import hashlib
import json
from app_ctx import _ap

def _selection_from_ir(ir_path: str, prototypes: dict | None = None) -> dict:
    """从 IR 生成「外部灯位」选灯快照：按灯型分组，坐标原样进 placements。

    为什么要有这条：`RunManifest.select()` 要求先 confirmed、再选灯，选灯快照是
    「落灯数 == 选灯数」那条校验的唯一依据。界面上的选灯入口（P2）还没接，
    但图纸灯位本来就在 IR 里——先让后端能把这份快照造出来，链路才跑得通。

    型号来自调用方给的 `prototypes`（`{kind: sku}`）。**没给就写灯型，不编型号**：
    数量必须是真的，型号空着比编一个强。
    """
    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    lums = [o for st in (ir.get("storeys") or []) for sp in (st.get("spaces") or [])
            for o in (sp.get("luminaires") or [])]
    if not lums:
        raise ValueError("这张图没解析出灯位，不能按外部灯位选灯")
    protos = {str(k): str(v) for k, v in (prototypes or {}).items()}
    groups: dict[tuple[str, str], int] = {}
    placements: list[dict] = []
    for one in lums:
        kind = str(one.get("kind") or "")
        sku = protos.get(kind) or ""
        groups[(sku, kind)] = groups.get((sku, kind), 0) + 1
        placements.append({
            "x": float(one["x"]), "y": float(one["y"]),
            "z": None if one.get("z") is None else float(one["z"]),
            "rotation": [0.0, 0.0, float(one.get("rot_z") or 0.0)],
            "sku": sku,
        })
    items = [{"count": n, "sku": sku or kind, "name": sku or kind}
             for (sku, kind), n in groups.items()]
    return {"items": items, "layout_source": "external",
            "placements": placements, "basis": "图纸灯位（外部给定）"}

def _task_from_ir(ir_path: str, *, flux: float, target_lux: float,
                  ceil_h: float | None = None, room_type: str | None = None):
    """把解析出的 IR 收成平台 TaskSpec。

    只取房间轮廓与净高：布灯需要的就是这些。灯具不进 TaskSpec——
    plan 步自己算灯位，export 步读它写出的 plan.json。

    层高口径（2026-11-03 定死）：**IR 里有 ceil_h 就用 IR 的**；没有才用调用方
    给的值；调用方也没给才用 DEFAULT_CEIL_H，而且要**把「按 X m 假设」写进
    assumptions 带出去**——藏在参数默认值里的假设，用户永远看不见。
    """
    from optiflow.ir import Geometry, Metric, Point, Space, TaskSpec

    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    spaces = []
    assumed: list[str] = []
    for storey in ir.get("storeys") or []:
        for item in storey.get("spaces") or []:
            poly = item.get("polygon") or []
            if len(poly) < 3 or str(item.get("name", "")).startswith("家具_"):
                continue
            space_id = str(item.get("id") or f"space-{len(spaces)}")
            raw_h = item.get("ceil_h")
            if ceil_h:
                height = float(ceil_h)         # 调用方显式指定，最硬
            else:
                height = float(raw_h or _ap.core.DEFAULT_CEIL_H)
                assumed.append(
                    f"空间 {space_id} 未指定层高，按 {height:.1f} m 计算"
                    "（IR 的 ceil_h 来自解析配置 default_ceil_h，属于可核对的假设，"
                    "不是图纸实测；层高直接影响房间指数与利用系数，有实测值请重填）")
            spaces.append(Space(
                id=space_id,
                name=str(item.get("name") or ""),
                room_type=room_type or None,
                geometry=Geometry(
                    kind="room",
                    height=height,
                    outline=[Point(x=float(p[0]), y=float(p[1])) for p in poly],
                ),
                work_plane=0.75,
                reflectance={"ceiling": 0.7, "wall": 0.5, "floor": 0.2},
            ))
    if not spaces:
        raise ValueError("IR 里没有可用房间，无法布灯")
    return TaskSpec(
        kind="layout",
        spaces=spaces,
        # 只把界面上真能填的东西变成约束。U₀ 是真实要求，但界面没这个输入，
        # 在这里偷偷加一条 0.6 的硬指标，等于让用户为看不见的门槛失败。
        constraints=[Metric(name="illuminance_avg", target=target_lux, unit="lx")],
        extra={"flux": flux, "fixture_name": "界面任务", "assumptions": assumed},
    )

def _sha256_file_cached(path: Path) -> str | None:
    """IES 指纹（带缓存）。同一文件按 (mtime, size) 只算一次哈希。

    为什么必须缓存：26 件灯库每刷一次面板就把 26 个文件全哈希一遍，磁盘上没什么
    但没必要。缓存键带 mtime/size，文件被换过就自动重算。
    """
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    hit = _ap._SHA_CACHE.get(key)
    if hit:
        return hit
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    digest = h.hexdigest()
    if len(_ap._SHA_CACHE) > 256:
        _ap._SHA_CACHE.clear()
    _ap._SHA_CACHE[key] = digest
    return digest

def _verify_ies_fingerprint(ies_path: str | Path, expected: str) -> dict:
    """校验「用户选的那份 IES」与「现在要送进去的那份」是不是同一个文件。

    这是身份链的闸门：不一致就**不送**，并说清两边各是什么。宁可不送，
    也不静默把另一份灯送进 DIALux——那会让交付报告里的数字与用户选的灯脱钩。
    """
    p = Path(str(ies_path)).expanduser()
    if not p.is_file():
        return {"ok": False, "code": "ies_missing",
                "message": f"IES 文件不存在：{p}"}
    want = str(expected or "").strip().lower()
    if not want:
        return {"ok": False, "code": "fingerprint_missing",
                "message": "没有要核对的指纹：先选灯，再按选中项校验",
                "path": str(p)}
    got = _ap._sha256_file_cached(p)
    if got is None:
        return {"ok": False, "code": "ies_unreadable",
                "message": f"IES 读不了：{p}", "path": str(p)}
    if got != want:
        return {"ok": False, "code": "fingerprint_mismatch",
                "message": (f"文件被换过：记录里是 {want[:8]}…，现在这份是 {got[:8]}…。"
                            "这不是用户当时选的那盏灯，不能送进 DIALux。"),
                "path": str(p), "expected": want, "actual": got}
    return {"ok": True, "path": str(p), "sha256": got}

class _IdentityError(ValueError):
    """身份链拒绝（指纹不一致/缺失）。单独成类，好让 HTTP 层给出可断言的 code。"""

def _num_or_none(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None

def _lamp_catalog(body: dict) -> dict:
    """灯库条目清单（只读）：内置 26 件 + 外部 JSON，带筛选与 IES 可用性。

    三件必须守住的诚实口径：

    1. **IES 缺件的条目照样列出**，标 ``ies_ok=false`` 并给路径。列表里看不到，
       比看到了但到导入那步才失败更难排查。
    2. **光通量缺 ``flux_lm`` 时用 ``flux_lm_photometric``**（IES 配光积分），
       并在 ``flux_source`` 里说明来源。平台的 26 件灯库只有后者，不补这一格
       会让内置灯库看起来是空的。
    3. 不做「一键在线获取」的承诺：``how`` 只说清本地怎么补。
    """
    import lamp_pick as LP

    criteria = body.get("criteria") if isinstance(body.get("criteria"), dict) else {}
    explicit = str(body.get("lib_path") or "").strip()
    lib = Path(explicit).expanduser() if explicit else LP._resolve_lib(criteria)
    if not lib.is_file():
        return {"ok": False, "code": "lamp_lib_missing",
                "message": f"灯库读不到：{lib}",
                "how": "把灯库 JSON 放到 standalone/samples/lamp_lib.json，或用 lib_path 指定",
                "lib": str(lib)}
    try:
        doc = json.loads(lib.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "code": "lamp_lib_unreadable",
                "message": f"灯库读不了：{str(e)[-200:]}", "lib": str(lib)}
    raw_items = doc.get("items") if isinstance(doc, dict) else doc
    if not isinstance(raw_items, list):
        return {"ok": False, "code": "lamp_lib_unreadable",
                "message": "灯库 items 不是数组", "lib": str(lib)}

    rows: list[dict] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        ies = item.get("ies") or item.get("ies_path") or item.get("ies_file") or ""
        ies_path, ies_ok = None, False
        if ies:
            cand = Path(str(ies)).expanduser()
            if not cand.is_absolute():
                cand = lib.parent / cand
            ies_path = str(cand)
            ies_ok = cand.is_file()
        flux = _ap._num_or_none(item.get("flux_lm"))
        flux_source = str(item.get("flux_source") or "")
        if not flux and _ap._num_or_none(item.get("flux_lm_photometric")):
            flux = _ap._num_or_none(item.get("flux_lm_photometric"))
            flux_source = flux_source or "ies_integrated"
        rows.append({
            "sku": str(item.get("sku") or item.get("model") or ""),
            "manufacturer": str(item.get("manufacturer") or ""),
            "model": str(item.get("model") or item.get("name") or ""),
            "kind": str(item.get("kind") or ""),
            "power_w": _ap._num_or_none(item.get("power_w") if item.get("power_w") is not None
                                    else item.get("watt")),
            "flux_lm": flux,
            "flux_source": flux_source,
            "cct_k": _ap._num_or_none(item.get("cct_k")),
            "cri": _ap._num_or_none(item.get("cri")),
            "beam_angle_deg": _ap._num_or_none(item.get("beam_angle_deg")),
            "size_m": item.get("size_m"),
            "ies_file": str(ies),
            "ies_path": ies_path,
            "ies_ok": ies_ok,
            "ies_sha256": (_ap._sha256_file_cached(Path(ies_path)) if ies_ok else None),
            "source_url": str(item.get("source_url") or ""),
            "fetched_at": str(item.get("fetched_at") or ""),
            "source_note": str(item.get("source_note") or ""),
        })

    q = str(body.get("q") or "").strip().lower()
    kind = str(body.get("kind") or "").strip().lower()
    cct = _ap._num_or_none(body.get("cct_k"))
    max_power = _ap._num_or_none(body.get("max_power"))
    min_flux = _ap._num_or_none(body.get("min_flux"))
    ies_only = bool(body.get("ies_only"))

    def _keep(r: dict) -> bool:
        if ies_only and not r["ies_ok"]:
            return False
        if q and q not in f"{r['sku']} {r['model']} {r['manufacturer']}".lower():
            return False
        if kind:
            rk = r["kind"].lower()
            if kind == "point":
                if rk not in {"point", "downlight", "panel"}:
                    return False
            elif rk != kind:
                return False
        if cct is not None and r["cct_k"] is not None and abs(r["cct_k"] - cct) > 1:
            return False
        if max_power is not None and (r["power_w"] is None or r["power_w"] > max_power):
            return False
        if min_flux is not None and (r["flux_lm"] is None or r["flux_lm"] < min_flux):
            return False
        return True

    shown = [r for r in rows if _keep(r)]

    def _efficacy(r: dict) -> float:
        if not r["flux_lm"] or not r["power_w"]:
            return -1.0
        return r["flux_lm"] / r["power_w"]

    shown.sort(key=lambda r: (-_efficacy(r), r["sku"]))
    limit = int(_ap._num_or_none(body.get("limit")) or 0)
    if limit > 0:
        shown = shown[:limit]

    return {"ok": True, "lib": str(lib), "total": len(rows), "count": len(shown),
            "ies_ready": sum(1 for r in rows if r["ies_ok"]), "items": shown,
            "filters": {"q": q, "kind": kind, "cct_k": cct, "max_power": max_power,
                        "min_flux": min_flux, "ies_only": ies_only, "limit": limit or None},
            "note": ("IES 缺失的条目会列出但标 ies_ok=false，不能直接送进 DIALux；"
                     "光通量来自 IES 配光积分时 flux_source=ies_integrated。")}

def _resolve_selected_models(body: dict, catalog: dict) -> tuple[list[dict], list[str]]:
    """合并本地灯库与在线取件条目（selected_items / lampgate 缓存），返回 (可用模型列表, 未就绪列表)。"""
    skus = body.get("skus")
    if isinstance(skus, str):
        skus = [s.strip() for s in skus.split(",") if s.strip()]
    if not isinstance(skus, list):
        return [], []
    wanted = [str(s).strip() for s in skus if str(s).strip()]
    by_sku = {str(r.get("sku") or ""): r for r in (catalog.get("items") or []) if r.get("sku")}

    sel_map: dict[str, dict] = {}
    raw_selected = body.get("selected_items")
    if isinstance(raw_selected, list):
        for it in raw_selected:
            if not isinstance(it, dict):
                continue
            for k in (it.get("sku"), it.get("item_id")):
                if k:
                    sel_map[str(k).strip()] = it

    ready: list[dict] = []
    not_ready: list[str] = []
    seen_ids: set[str] = set()
    for sku in wanted:
        if sku in seen_ids:
            continue
        seen_ids.add(sku)
        local_row = by_sku.get(sku)
        if local_row is not None:
            if local_row.get("ies_ok"):
                ready.append(local_row)
            else:
                not_ready.append(sku)
            continue

        item = sel_map.get(sku)
        ies_path_str = str((item or {}).get("ies_path") or "").strip()
        expected_sha = str((item or {}).get("ies_sha256") or "").strip()

        # 若前端未传 ies_path，或传了 ieslib: item_id，向本地网关缓存再查一次真文件
        if not ies_path_str and sku.startswith("ieslib:"):
            try:
                import app_lampgate
                v = app_lampgate.verify(
                    {"item_id": sku, "ies_sha256": expected_sha or None},
                    _ap._verify_ies_fingerprint,
                )
                if v.get("ok") and v.get("ies_path"):
                    ies_path_str = str(v["ies_path"])
                    expected_sha = str(v.get("ies_sha256") or expected_sha or "")
            except Exception:  # noqa: BLE001
                pass

        if not ies_path_str:
            not_ready.append(sku)
            continue
        ies_p = Path(ies_path_str).expanduser()
        if not ies_p.is_file():
            not_ready.append(sku)
            continue
        actual_sha = _ap._sha256_file_cached(ies_p)
        if expected_sha and actual_sha.lower() != expected_sha.lower():
            not_ready.append(sku)
            continue

        src_row = item or {}
        ready.append({
            "sku": sku,
            "item_id": src_row.get("item_id") or sku,
            "model": src_row.get("model") or sku,
            "manufacturer": src_row.get("manufacturer") or "",
            "kind": str(src_row.get("kind") or "").lower(),
            "power_w": _ap._num_or_none(src_row.get("power_w")),
            "flux_lm": _ap._num_or_none(src_row.get("flux_lm")),
            "flux_source": src_row.get("flux_source") or "ies_integrated",
            "cct_k": _ap._num_or_none(src_row.get("cct_k")),
            "ies_path": str(ies_p),
            "ies_sha256": actual_sha,
            "ies_file": src_row.get("ies_file") or ies_p.name,
            "source_url": src_row.get("source_url") or "",
            "fetched_at": src_row.get("fetched_at") or "",
            "source_note": src_row.get("source_note") or src_row.get("note") or "",
            "ies_ok": True,
        })
    return ready, not_ready


def _lamp_candidates(body: dict) -> dict:
    """把界面多选的灯写成**候选清单**（不是选灯快照）。

    为什么只写清单：选灯快照（``workflow.select``）里的每一条都要带「这个型号落几盏」，
    而这个数字只能来自图纸灯位与型号的对应关系。界面此刻只知道「用户挑了哪几个型号」，
    不知道「哪个型号对应图纸里的哪组灯」。**替用户猜这个映射就是假成功**——
    所以这里只落清单，并把「下一步要什么」写进回执。
    """
    skus = body.get("skus")
    if isinstance(skus, str):
        skus = [s.strip() for s in skus.split(",") if s.strip()]
    if not isinstance(skus, list) or not skus:
        return {"ok": False, "code": "no_selection",
                "message": "没有选中任何灯具：先在列表里勾选型号"}
    catalog = _ap._lamp_catalog({k: v for k, v in body.items()
                               if k not in ("skus", "selected_items")})
    if not catalog.get("ok"):
        return catalog
    chosen, not_ready = _resolve_selected_models(body, catalog)
    if not chosen and not not_ready:
        return {"ok": False, "code": "no_match",
                "message": f"选中的型号在灯库里找不到：{sorted(str(s) for s in skus)}"}
    if not_ready:
        return {"ok": False, "code": "ies_missing",
                "message": f"这些型号的 IES 文件尚未下载或不可用，请先点「下载 IES」：{not_ready}",
                "items": chosen}

    missing: list[str] = []
    run_id = str(body.get("run_id") or "").strip()
    out_dir = _ap._run_artifact_dir(run_id) if run_id else _ap.WORK
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "lamp_candidates.json"
    payload = {
        "kind": "lamp_candidates",
        "note": ("候选清单，不是选灯快照：每条不含盏数。盏数只能由图纸灯位与型号的"
                 "对应关系决定，界面不猜。"),
        "lib": catalog["lib"],
        "items": [{"sku": r["sku"], "model": r["model"], "manufacturer": r["manufacturer"],
                   "kind": r["kind"], "power_w": r["power_w"], "flux_lm": r["flux_lm"],
                   "flux_source": r["flux_source"], "cct_k": r["cct_k"], "cri": r.get("cri"),
                   "ies_path": r["ies_path"], "ies_sha256": r["ies_sha256"],
                   "ies_file": r["ies_file"], "source_url": r["source_url"],
                   "fetched_at": r["fetched_at"], "source_note": r["source_note"]}
                  for r in chosen],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(path), "count": len(chosen),
            "skus": [r["sku"] for r in chosen], "missing_skus": missing,
            "next": ("若单选：把 ies_path 填进「型号 .ies」后走既有导入型号流程；"
                     "若多选：需要的盏数映射来自图纸灯位，下一步再接批量落灯。"),
            "note": payload["note"]}


def _lamp_mapping(body: dict) -> dict:
    """图纸灯位 ↔ 用户选中的型号：能确定就给方案，有歧义就 ask，**绝不猜**。

    为什么要这条：落灯快照每一条都要写「这个型号落几盏」，而这个数字只能来自
    图纸。界面只知道「用户挑了哪几个型号」。两边对不上时替用户选一个，
    就会造出「灯是错的、但流程全绿」——比报错更危险。

    规则（写死在这里，改规则要先改这段注释）：

    1. 图纸灯位按「同一房间 + 去掉序号符号 + 类型」分组，序号只表示第几盏；
    2. 类型兼容表：图纸 ``point`` 可配 ``point/downlight/panel``，``linear`` 只配 ``linear``；
       图纸类型认不出 → 直接 ask，不静默降级；
    3. 一组只对上**一个**型号 → 落进方案；对上两个以上 → ask（给出候选）；
    4. 一组一个都对不上 → ask（说明缺哪一类）；
    5. 给了 ``assignments``（用户在 ask 里选过）就按选择走，但仍要过类型兼容检查。
    """
    rid = str(body.get("run_id") or "").strip() or None
    explicit = str(body.get("ir_path") or "").strip()
    ir_path = Path(explicit).expanduser() if explicit else _ap._run_artifact_file(rid, "ir.json")
    if not ir_path.is_file():
        return {"ok": False, "code": "no_ir",
                "message": "还没有解析结果（ir.json）：先解析图纸，再谈型号对应",
                "how": "点「解析」或「一条龙」跑一次"}

    catalog = _ap._lamp_catalog({k: v for k, v in body.items()
                             if k not in ("skus", "selected_items", "assignments", "run_id", "ir_path")})
    if not catalog.get("ok"):
        return catalog
    skus = body.get("skus")
    if isinstance(skus, str):
        skus = [s.strip() for s in skus.split(",") if s.strip()]
    if not isinstance(skus, list) or not skus:
        return {"ok": False, "code": "no_selection", "message": "先勾选至少一个型号"}
    models, not_ready = _resolve_selected_models(body, catalog)
    if not models:
        return {"ok": False, "code": "no_usable_model",
                "message": f"选中的型号还没有可用 IES（请先点行尾「下载 IES」）：{not_ready or sorted(str(s) for s in skus)}"}

    try:
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "code": "ir_unreadable", "message": f"IR 读不了：{e}"}

    groups = _ap._drawing_groups(ir)
    if not groups:
        return {"ok": False, "code": "no_drawing_luminaires",
                "message": "这张图的 IR 里没有灯位：布局图/灯具图都没给出灯的位置"}

    compat = {"point": {"point", "downlight", "panel"}, "linear": {"linear"}}
    asks: list[dict] = []
    chosen: dict[str, dict] = {}
    overrides = body.get("assignments") if isinstance(body.get("assignments"), dict) else {}

    for g in groups:
        allowed = compat.get(g["kind"])
        if allowed is None:
            asks.append({"group": g["id"], "reason": "unknown_kind",
                         "question": (f"{g['space']} 的 {g['symbol']}（{g['count']} 盏）"
                                      f"类型认不出（kind={g['kind'] or '空'}），"
                                      "这一组该用哪类型号？"),
                         "options": [{"sku": m["sku"], "model": m["model"]} for m in models]})
            continue
        typed_pool = [m for m in models if str(m.get("kind") or "").lower() in allowed]
        untyped_pool = [m for m in models if not str(m.get("kind") or "").strip()]
        pool = typed_pool + untyped_pool
        pick = overrides.get(g["id"])
        if pick:
            by_sku = {m["sku"] for m in pool}
            if pick not in by_sku:
                asks.append({"group": g["id"], "reason": "override_incompatible",
                             "question": (f"{g['space']} 的 {g['symbol']} 是 {g['kind']} 型，"
                                          f"选的 {pick} 类型对不上"),
                             "options": [{"sku": m["sku"], "model": m["model"]} for m in pool]})
                continue
            chosen[g["id"]] = next(m for m in pool if m["sku"] == pick)
            continue
        if len(typed_pool) == 1 and not untyped_pool:
            chosen[g["id"]] = typed_pool[0]
        elif untyped_pool and not typed_pool:
            asks.append({"group": g["id"], "reason": "online_unclassified",
                         "question": (f"{g['space']} 的 {g['symbol']}（{g['count']} 盏、"
                                      f"{g['kind']} 型）：所选在线灯具未标点式/线性分类，请点击确认是否配给这一组："),
                         "options": [{"sku": m["sku"], "model": m["model"],
                                      "power_w": m["power_w"], "flux_lm": m["flux_lm"]}
                                     for m in untyped_pool]})
        elif len(pool) > 1:
            asks.append({"group": g["id"], "reason": "ambiguous",
                         "question": (f"{g['space']} 的 {g['symbol']}（{g['count']} 盏、"
                                      f"{g['kind']} 型）对上 {len(pool)} 个型号，用哪个？"),
                         "options": [{"sku": m["sku"], "model": m["model"],
                                      "power_w": m["power_w"], "flux_lm": m["flux_lm"]}
                                     for m in pool]})
        else:
            asks.append({"group": g["id"], "reason": "no_compatible_model",
                         "question": (f"{g['space']} 的 {g['symbol']} 是 {g['kind']} 型，"
                                      "但选中型号里没有这一类；要么补选一个，要么改类型"),
                         "options": [{"sku": m["sku"], "model": m["model"], "kind": m["kind"]}
                                     for m in models]})

    used = {m["sku"] for m in chosen.values()}
    unused = sorted({m["sku"] for m in models} - used)

    if asks:
        return {"ok": False, "status": "ask", "code": "need_mapping_decision",
                "message": f"{len(asks)} 组灯位需要你定型号，界面不替你猜",
                "groups": groups, "questions": asks, "unused_skus": unused,
                "how": "选完把 assignments 传回来（group → sku），或在界面上逐个点"}

    plan = {
        "kind": "lamp_plan",
        "note": "落灯方案：每组图纸灯位对应一个型号与盏数。盏数来自图纸，不来自估算。",
        "ir": str(ir_path),
        "groups": [{"id": g["id"], "space": g["space"], "symbol": g["symbol"],
                    "kind": g["kind"], "count": g["count"], "dims": g["dims"],
                    "sku": chosen[g["id"]]["sku"], "model": chosen[g["id"]]["model"],
                    "ies_path": chosen[g["id"]]["ies_path"],
                    "ies_sha256": chosen[g["id"]]["ies_sha256"]} for g in groups],
        "total_count": sum(g["count"] for g in groups),
        "unused_skus": unused,
    }
    out_dir = _ap._run_artifact_dir(rid) if rid else _ap.WORK
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "lamp_plan.json"
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "status": "ok", "plan_path": str(path),
            "total_count": plan["total_count"], "groups": plan["groups"],
            "unused_skus": unused,
            "note": ("方案只做「型号 ↔ 灯位组」的对应；真正的批量落灯还要接 DIALux，"
                     "本步不碰真机。")}

def _drawing_groups(ir: dict) -> list[dict]:
    """按「房间 + 去序号符号 + 类型」把图纸灯位分组。

    符号里的 ``-0``/``-12`` 是第几盏，不是型号：``CIRCLE-r7.6-7`` 与
    ``CIRCLE-r7.6-8`` 是同一组。不归并就会得出「28 组各 1 盏」，
    与 DIALux 里 28 个原型那个坑是同一个形状。
    """
    def base(sym: str) -> str:
        # 「去序号」的规则只此一份（core.lum_symbol_base）：STF 灯名与落灯分组
        # 用的是同一条规则，两边各写一遍迟早会漂开。
        return _ap.core.lum_symbol_base(sym) or "（无符号）"

    out: dict[tuple, dict] = {}
    for st in ir.get("storeys") or []:
        for sp in st.get("spaces") or []:
            if str(sp.get("name", "")).startswith("家具_"):
                continue
            for lum in sp.get("luminaires") or []:
                sym = base(lum.get("symbol"))
                kind = str(lum.get("kind") or "").lower()
                key = (str(sp.get("id") or sp.get("name") or ""), sym, kind)
                g = out.get(key)
                if g is None:
                    g = {"id": f"{key[0]}|{sym}|{kind}", "space": str(sp.get("name") or key[0]),
                         "symbol": sym, "kind": kind,
                         "dims": lum.get("dims") or {}, "count": 0, "z_missing": 0}
                    out[key] = g
                g["count"] += 1
                if lum.get("z") is None:
                    g["z_missing"] += 1
    return list(out.values())

def _sample_meta(dxf: str) -> dict:
    """按路径找随包样例元数据；自定义 DXF 返回空字典，不猜参数。"""
    try:
        target = Path(dxf).resolve()
        for s in _ap.core.sample_paths().get("samples") or []:
            if s.get("dxf") and Path(s["dxf"]).resolve() == target:
                return s
    except Exception:
        return {}
    return {}

def _sample_room_type(dxf: str) -> str | None:
    return str(_ap._sample_meta(dxf).get("room_type") or "") or None

def _sample_ceiling_height(dxf: str) -> float | None:
    value = _ap._sample_meta(dxf).get("ceiling_height")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None

def _q(path: str, key: str, default: str = "") -> str:
    """URL query 参数取值（无值回 default）。"""
    from urllib.parse import parse_qs, urlparse

    return (parse_qs(urlparse(path).query).get(key) or [default])[0]

def _resolve_ceil(b: dict) -> float | None:
    """净高只认显式输入或样本元数据，不再用 2.8 之类的隐藏默认值。"""
    raw = b.get("ceil_h")
    if raw not in (None, ""):
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None
    return _ap._sample_ceiling_height(str(b.get("dxf") or ""))


def _lamp_recommend(body: dict) -> tuple[int, dict]:
    """POST /api/lamps/recommend：基于内置灯库与图纸灯位组合毫秒级推荐 Top-K 方案。"""
    rid = str(body.get("run_id") or "").strip() or None
    explicit = str(body.get("ir_path") or body.get("ir") or "").strip()
    ir_path = Path(explicit).expanduser() if explicit else _ap._run_artifact_file(rid, "ir.json")
    if not ir_path.is_file():
        return 400, _ap._fail(
            "no_ir",
            "还没有解析结果（ir.json）：先在第 1 步解析图纸，再一键快速选灯",
            how="点第 1 步「解析并核对」跑一次",
        )
    try:
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return 400, _ap._fail("ir_unreadable", f"IR 读不了：{exc}")

    _ap.core._ensure_optiflow_summary()
    from optiflow.algo.photometry_eval import recommend_lamp_plans
    from optiflow.eval_plan import _extract_spaces_and_main

    _, main = _extract_spaces_and_main(ir)
    room_poly = list(main.get("polygon") or [])
    if len(room_poly) < 3:
        return 400, _ap._fail("invalid_ir", "IR 中缺少有效主房间轮廓（顶点数 < 3）")

    ceil_h = _num_or_none(body.get("ceil_h"))
    if ceil_h is None:
        ceil_h = float(main.get("ceil_h") or main.get("ceiling_height_m") or _ap.core.DEFAULT_CEIL_H)

    # 与 _drawing_groups 严格同源的 group.id 规则，确保「采用」直接对上 /api/lamps/map
    grouped: dict[tuple[str, str, str], dict] = {}
    for st in ir.get("storeys") or []:
        for sp in st.get("spaces") or []:
            if str(sp.get("name", "")).startswith("家具_"):
                continue
            sp_key = str(sp.get("id") or sp.get("name") or "")
            sp_name = str(sp.get("name") or sp_key)
            for lum in sp.get("luminaires") or []:
                sym = _ap.core.lum_symbol_base(lum.get("symbol")) or "（无符号）"
                kind = str(lum.get("kind") or "").lower()
                key = (sp_key, sym, kind)
                g = grouped.get(key)
                if g is None:
                    g = {
                        "id": f"{key[0]}|{sym}|{kind}",
                        "space": sp_name,
                        "symbol": sym,
                        "kind": kind,
                        "dims": lum.get("dims") or {},
                        "positions": [],
                    }
                    grouped[key] = g
                g["positions"].append(lum)

    lamp_groups = list(grouped.values())
    if not lamp_groups:
        return 400, _ap._fail("no_drawing_luminaires", "这张图的 IR 里没有灯位：布局图/灯具图都没给出灯的位置")

    cat_query = {
        "ies_only": True,
        "lib_path": body.get("lib_path"),
        "cct_k": body.get("cct_k"),
        "max_power": body.get("max_power"),
        "min_flux": body.get("min_flux"),
    }
    catalog = _ap._lamp_catalog({k: v for k, v in cat_query.items() if v is not None})
    if not catalog.get("ok"):
        return 400, catalog

    res = recommend_lamp_plans(
        room_poly,
        lamp_groups,
        ceiling_h_m=float(ceil_h),
        library_entries=catalog.get("items") or [],
        target_lx=float(body.get("target_lx") or 300.0),
        u0_min=float(body.get("u0_min") or 0.60),
        workplane_m=float(body.get("workplane_m") or 0.75),
        maintenance_factor=float(body.get("maintenance_factor") or 0.80),
        spacing=float(body.get("spacing") or 0.50),
        top_k=int(body.get("top_k") or 3),
    )
    if not res.get("ok"):
        return 400, _ap._fail(
            str(res.get("code") or "recommend_failed"),
            str(res.get("error") or "快速选灯推荐失败"),
            run_id=rid,
        )
    return 200, {
        **res,
        "run_id": rid,
        "ir_path": str(ir_path),
        "ceil_h_m": float(ceil_h),
        "library_count": len(catalog.get("items") or []),
    }
