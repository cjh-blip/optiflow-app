"""真机方案/批量领域：evo 计数、按方案替换、落灯证据、方案/分组作业、续跑。"""
from __future__ import annotations

from pathlib import Path
import json
import sys
import time
from app_ctx import _ap

def _count_evo_luminaires(evo: str | None) -> int | None:
    """数工程里现在有几盏灯（离线读 .evo）。

    为什么不信回执里的 placed：2026-12-03 三次落灯都在第 22 盏后卡住、600 s 超时判失败，
    但解包 .evo 是 28 盏——回执说的「落了几盏」和工程里的「现在有几盏」是两件事。
    读不到就返回 None，不猜。
    """
    if not evo:
        return None
    path = Path(evo).expanduser()
    if not path.is_file():
        return None
    repo = str(getattr(_ap.core, "REPO", "") or "")
    code = (
        "import json,sys\n"
        f"sys.path.insert(0, {repo!r})\n"
        "from src.executor.evo_inspect import inspect_evo\n"
        f"print(len(inspect_evo({str(path)!r}).get('luminaires') or []))\n"
    )
    try:
        r = _ap.subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, timeout=90, encoding="utf-8", errors="replace", **_ap.core.NO_WINDOW)
        if r.returncode != 0:
            return None
        return int((r.stdout or "").strip().splitlines()[-1])
    except (OSError, ValueError, _ap.subprocess.SubprocessError):
        return None

def _project_evo(run_id: str) -> str | None:
    """这次运行打开的是哪个工程（launch 时记下的）。"""
    try:
        details = _ap._workflow().status(run_id).get("details") or {}
    except (KeyError, ValueError):
        return None
    return ((details.get("project") or {}).get("evo")) or None

def _evo_counts(evo: str | None) -> dict | None:
    """离线读 .evo 数原型：`Element` / `Prototype` 两个数不用 DIALux 也能拿。

    判定口径（2026-12-08 实测，见技能 guangshu-runtime-audit §5）：
      28 Element /  2 Prototype → 批量换型，正确终态；
      28 Element / 28 Prototype → 灯名还是逐盏唯一，批量能力不存在。
    读不到就返回 None，不猜一个数糊过去。
    """
    import collections
    import re
    import zipfile

    if not evo:
        return None
    path = Path(evo).expanduser()
    if not path.is_file():
        return None
    try:
        with zipfile.ZipFile(path) as z:
            raw = z.read("Project/ProjectData/ProjectData.dat")
    except (KeyError, OSError, zipfile.BadZipFile):
        return None
    types = collections.Counter(
        re.findall(r"=\s*([A-Za-z_]+)\s*\(", raw.decode("utf-8-sig", "replace")))
    return {"elements": int(types.get("LuminaireElement", 0)),
            "prototypes": int(types.get("LuminairePrototype", 0))}

def _plan_models(plan: dict) -> list[str]:
    """方案里要用的型号（去重，保持方案里的顺序）。"""
    out: list[str] = []
    for g in plan.get("groups") or []:
        model = str(g.get("model") or g.get("sku") or "").strip()
        if model and model not in out:
            out.append(model)
    return out

def _replace_from_plan(run_id: str | None, evo: str | None = None,
                       ensure_import: bool = True,
                       plan_path: str | None = None,
                       trace_path: str | None = None,
                       assume_selected: bool = False,
                       stf_path: str | None = None,
                       include_furniture: bool = False,
                       ir_path: str | None = None) -> dict:
    """把「落灯方案」变成 DIALux 里的批量换型：一次型号一次调用。

    为什么不去点画布：STF 导入时灯位已经按补灯图的坐标就位（占位符，2026-10-05
    真机复验 36/36）。缺的只是配光——按型号「更换该类型的所有灯具」即可，
    动作数 = 型号数（本例 2），不是灯数（28），且位置不动。

    前置（缺一不可，缺了就明说，不猜）：
      1. `lamp_plan.json`：型号 ↔ 灯位组 ↔ 盏数；
      2. `stf_luminaires.json` 的灯名 == 型号名：否则 DIALux 里的原型名对不上，
         换型会找不到源类型（那时要重跑「生成 DIALux 输入」）。
    """
    explicit_plan = bool(plan_path)
    plan_path = Path(plan_path) if plan_path else (
        _ap._run_artifact_file_strict(run_id, "lamp_plan.json")
        if run_id else _ap._run_artifact_file(run_id, "lamp_plan.json")
    )
    if plan_path is None:
        raise ValueError("还没有落灯方案（lamp_plan.json）：先勾型号、点「生成落灯方案」")
    if not plan_path.is_file():
        if explicit_plan:
            raise ValueError(f"指定的落灯方案不存在：{plan_path}")
        raise ValueError("本 run 缺少 lamp_plan.json；不会读取其他 run 或全局旧文件顶替")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"落灯方案读不了：{e}") from e
    models = _ap._plan_models(plan)
    if not models:
        raise ValueError("落灯方案里没有型号：`groups[].model` 全空")

    trace_path = Path(trace_path) if trace_path else (
        _ap._run_artifact_file_strict(run_id, "stf_luminaires.json")
        if run_id else _ap._run_artifact_file(run_id, "stf_luminaires.json")
    )
    if trace_path is None:
        trace_path = Path("")
    try:
        trace = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else {}
    except (OSError, ValueError):
        trace = {}
    lamps = [t for t in (trace.get("lamps") or []) if t.get("model")]
    if not lamps:
        raise ValueError(
            "STF 还是按图纸符号命名的（stf_luminaires.json 里没有型号）："
            "先在「灯具选择」生成落灯方案，再重跑「生成 DIALux 输入」，让 STF 带上型号名")

    by_model: dict[str, list[dict]] = {}
    for t in lamps:
        by_model.setdefault(str(t["model"]), []).append(t)
    # 两个型号清洗后同名（`A B` 与 `A-B`）→ DIALux 里是同一个原型，
    # 第二次换型会找不到源类型。当场拒，别换到一半才发现。
    stf_names = {m: _ap.core.lum_name_for({"model": m}) for m in models}
    clash = len(set(stf_names.values())) != len(stf_names)
    if clash:
        dupes = sorted({n for n in stf_names.values()
                        if list(stf_names.values()).count(n) > 1})
        raise ValueError(f"型号名清洗后重名：{dupes}。改一个型号名再来换型")
    plan_count = {m: sum(int(g.get("count") or 0) for g in plan.get("groups") or []
                         if str(g.get("model") or g.get("sku") or "").strip() == m)
                  for m in models}
    drift = {m: {"plan": plan_count.get(m, 0), "stf": len(by_model.get(m) or [])}
             for m in models if plan_count.get(m, 0) != len(by_model.get(m) or [])}
    if drift:
        raise ValueError(
            f"落灯方案与 STF 灯位对不上：{drift}。图纸改过就重跑「生成 DIALux 输入」再换型")

    evo = str(evo or "").strip() or (_ap._project_evo(run_id) if run_id else None)
    counts = _ap._evo_counts(evo)
    imported = False
    auto_launched = False
    out_evo: Path | None = None
    effective_import = bool(ensure_import) and not bool(assume_selected)
    if effective_import:
        import app_scene
        app_scene._guard_stf_overwrite(evo)
        # 总是重导 STF（2026-12-11）：盏数相等不代表「全是占位符」——换了一半的
        # 工程也是 28 盏（16 真 + 12 占位），只按盏数判会跳过导入，把剩余占位符
        # 错当成第一个型号换掉。重导回 28 占位符再按型号换，动作数=型号数。
        stf = Path(stf_path) if stf_path else _ap._run_artifact_file(run_id, "room.stf")
        if not stf.is_file() and plan_path:
            cand_stf = Path(plan_path).with_name("room.stf")
            if cand_stf.is_file():
                stf = cand_stf
        if not stf.is_file():
            raise ValueError("还没有 STF：先点「生成 DIALux 输入」")
        if not _ap._dialux_pids():
            launch_evo = evo if (evo and Path(evo).expanduser().is_file()) else ""
            _ap._registry_call("dialux.real.launch_dialux", {"evo": launch_evo})
            auto_launched = True
        _ap._registry_call("dialux.real.import_stf", {"stf": str(stf)})
        imported = True
        # DIALux 导入 STF 后把结果存回同目录的 room.evo（与 room.stf 同茎），
        # 不是前端「工程 .evo」字段——那可能还指向另一个空工程或留空。以 room.evo 为准。
        out_evo = stf.with_suffix(".evo")
        if not out_evo.is_file():
            out_evo = _ap._run_artifact_file(run_id, "room.evo")
        counts = _ap._evo_counts(out_evo) if out_evo.is_file() else None
        if counts is None or int(counts.get("elements") or 0) == 0:
            raise ValueError(
                "STF 导入动作已跑，但工程里还是 0 个灯位（DIALux 没重建场景）。"
                "看 DIALux 有没有弹报错框：点掉后重试；还不行就截当前 DIALux 界面发我")

    calls: list[dict] = []
    for model in models:
        group = next(g for g in plan.get("groups") or []
                     if str(g.get("model") or g.get("sku") or "").strip() == model)
        ies = str(group.get("ies_path") or "")
        want = str(group.get("ies_sha256") or "")
        if want:
            check = _ap._verify_ies_fingerprint(ies, want)
            if not check.get("ok"):
                # 身份链：型号文件被换过就不换型（否则报告里的灯与选的对不上）。
                raise _ap._IdentityError(check.get("message") or "IES 指纹校验没通过")
        name = stf_names[model]
        rec = _ap._registry_call("dialux.real.replace_luminaires", {
            "ies": ies, "source_prototype": name,
            # DIALux 给 STF 占位原型起的是它自己的名字（占位符 N），型号名对不上；
            # 带上盏数与占位符序号，驱动按序号匹配占位项。
            "source_count": len(by_model.get(model) or []),
            "source_ordinal": models.index(model) + 1,
            "assume_selected": bool(assume_selected),
            "prototype_name": model, "scope": "all"})
        steps = (rec.get("data") or {}).get("steps") if isinstance(rec.get("data"), dict) else rec.get("steps")
        calls.append({"model": model, "source_prototype": name, "ies": ies,
                      "count": len(by_model.get(model) or []), "steps": steps,
                      "ok": bool(rec.get("ok", True))})

    expected = {"elements": int(plan.get("total_count") or sum(plan_count.values())),
                "prototypes": len(models)}
    verdict = "未验"
    if counts:
        verdict = ("批量换型（正确终态）"
                   if counts["prototypes"] == expected["prototypes"] and
                   counts["elements"] == expected["elements"]
                   else "与方案对不上：看 elements/prototypes 两个数")
    res = {"ok": all(c["ok"] for c in calls), "models": len(models),
           "calls": calls, "imported_stf": imported, "auto_launched": auto_launched,
           "expected": expected, "evo_counts": counts, "verdict": verdict,
           "note": "位置来自 STF（补灯图坐标）；这里只换配光，不动几何。"}
    if effective_import and include_furniture:
        app_scene._append_furniture_to_receipt(
            res, run_id, evo=str(out_evo) if out_evo is not None else evo,
            ir_path=ir_path, plan=plan)
    if out_evo is not None and out_evo.is_file():
        res["evo"] = str(out_evo)
    return res

def _placements_requested(params: dict) -> int | None:
    """这次请求了几盏——调用方手里的事实，回执丢了也还在。"""
    rows = params.get("placements")
    if isinstance(rows, list) and rows:
        return len(rows)
    return None

def _placement_evidence(receipt: dict | None, before: int | None,
                        evo: str | None, requested_hint: int | None = None) -> tuple[dict, str]:
    """落灯的证据：**回执说的** 与 **工程里真有的** 分开记。

    回执里的 `placed` 只数「步骤流里 ok 的盏」——步骤流断在 22 盏，它就报 22；
    而工程里可能已经是 28 盏（2026-12-03 三次都这样）。
    所以这里同时记 baseline（落之前几盏）、after（落之后几盏）、expected（应该几盏），
    对不上就写进 mismatch，别让「回执说 22、文件里 28」这种矛盾沉在日志里。

    ``requested_hint`` 给「回执根本没回来」时用（超时/被杀）：请求了几盏是调用方
    手里就有的事实，不该因为回执丢了就变成 null。

    ``already`` 是落灯前去重掉的盏数（工程里已有、这次跳过）。它一出现，
    「工程里本来就有灯」就不再是问题——**同一批灯重跑一遍**，灯数不变才是对的；
    真正要拦的是「本来有灯，却一盏都没抵掉，又落了一整套」（56 盏的来历）。
    """
    data = (receipt or {}).get("data")
    if not isinstance(data, dict):
        # 壳侧 handler 把回执平铺成 {steps, requested, placed, ...}，没有 "data" 这层；
        # dc runner 的原生回执才有 {data: {...}}。两种都认，别因层级不同把 already 读丢。
        data = receipt or {}
    requested = data.get("requested")
    if requested is None:
        requested = requested_hint
    placed = data.get("placed")
    failed = data.get("failed")
    already = data.get("already")
    try:
        already = int(already or 0)
    except (TypeError, ValueError):
        already = 0
    after = _ap._count_evo_luminaires(evo)
    expected = None
    if before is not None:
        if requested is not None:
            # 期望 = 基准 + 本次**打算**落的盏数（清单减去已在工程里抵掉的）。
            # 不能写成 基准 + placed：那等于拿回执给自己打分，少落也自洽。
            expected = int(before) + max(0, int(requested) - already)
        elif placed is not None:
            expected = int(before) + int(placed)
    out = {"requested": requested, "placed": placed, "failed": failed,
           "already": already or None,
           "baseline": before, "after": after, "expected": expected,
           "deduped": bool(data.get("deduped"))}
    bits = []
    if placed is not None and requested is not None:
        bits.append(f"回执落 {placed}/{requested} 盏")
    if already:
        bits.append(f"工程里已有 {already} 盏与清单重合，已跳过（幂等重跑）")
    if after is not None:
        bits.append(f"工程里现在 {after} 盏")
    if before:
        # 落灯是**加法**：工程里本来就有灯，再落一遍就是 N+M。
        # 但若 already>0，说明这一批正是拿已有那批抵掉的，不算重复。
        out["preexisting"] = int(before)
        if not already:
            bits.append(f"工程里本来就有 {before} 盏，且与清单不重合（落灯是加法，不清场）")
    if expected is not None and after is not None and after != expected:
        bits.append(f"与期望 {expected} 盏不一致（落多了或落了两次）")
        out["mismatch"] = True
    if (failed or 0) > 0:
        bits.append(f"{failed} 盏没落成")
    out["blocked"] = bool(out.get("mismatch") or (failed or 0) > 0
                          or (out.get("preexisting") and not already))
    return out, "；".join(bits) or "完成"

def _run_plan_job(run_id: str, body: dict) -> None:
    """按方案换型：复合动作（一次型号一次 replace），与 readout 同一种 job 形状。

    为什么不进 `_REAL_ACTIONS`：那张表里的每一项都对应**平台的一条命令**
    （`test_every_http_real_action_is_registered` 钉着）。这里是壳的编排，
    底下只走既有的 `dialux.real.replace_luminaires`，所以和 readout 一样
    单开一个入口，不假装平台多了一条命令。
    """
    global _REAL_ACTIVE
    import app_real

    job = _ap._REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _ap._append_step(job, ev))
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _ap._release_all_input_keys()
        _ap._end_activity(run_id, "换型收尾")
        app_real.set_step_sink(None)

    try:
        receipt = _ap._replace_from_plan(
            run_id, evo=body.get("evo"),
            ensure_import=bool(body.get("ensure_import", True)),
            plan_path=body.get("plan_path"), trace_path=body.get("trace_path"),
            assume_selected=bool(body.get("assume_selected")),
            stf_path=body.get("stf_path"),
            include_furniture=bool(body.get("include_furniture")),
            ir_path=body.get("ir_path"))
        counts = receipt.get("evo_counts") or {}
        detail = (f"{receipt.get('models')} 个型号换型；"
                  f"原型 {counts.get('prototypes', '?')} / 灯 {counts.get('elements', '?')}；"
                  f"{receipt.get('verdict')}")
        try:
            note_kw: dict = {}
            if receipt.get("evo") and Path(str(receipt["evo"])).is_file():
                note_kw["artifacts"] = [{"key": "dialux_project", "path": str(receipt["evo"]),
                                         "source": "dialux_project", "step": "import_stf"}]
            details = {"real": {"action": "replace_from_plan",
                                "ok": bool(receipt.get("ok"))},
                       # 验收证据：型号数、每次调用的源原型、.evo 里的两数
                       "replace": receipt, "placement": {"mode": "batch_by_model"}}
            if receipt.get("evo"):
                details["project"] = {"evo": str(receipt["evo"])}
            _ap._note_action(
                run_id, stage="inputs_ready",
                details=details,
                receipt={"action": "replace_from_plan", "ok": bool(receipt.get("ok")),
                         "detail": detail},
                **note_kw)
        except Exception as exc:  # noqa: BLE001 - 换型已成功，清单失败不能反手判死
            print(f"[replace] manifest update failed: {exc}", flush=True)
        _cleanup()
        _ap._job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        _ap._job_failed(run_id, job, exc, "replace_from_plan", cleanup=_cleanup)
    finally:
        _cleanup()
        with _ap._REAL_LOCK:
            if _ap._REAL_ACTIVE == run_id:
                _ap._REAL_ACTIVE = None

def _find_latest_artifact(name: str) -> Path | None:
    """按 mtime 找最近一次落盘的同名产物（work/ 与 runs/*/artifacts/）。

    只用于「方案/STF 必须成对」的兜底；找到的是路径，不是内容猜测。
    """
    cands: list[Path] = [_ap.WORK / name]
    try:
        cands += [d / "artifacts" / name for d in (_ap.WORK.parent / "runs").glob("run-*")]
    except OSError:
        pass
    files = [p for p in cands if p.is_file()]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None

def _plan_pair_ok(plan_path: Path, trace_path: Path | None = None) -> bool:
    """方案与回溯表必须同源同代：型号一致、模型不空。

    2026-12-10 真机：work/lamp_plan.json 是新的，但 work/stf_luminaires.json
    停在 16:43（旧图纸符号表）。只看方案存在会选到这对错配，换型永远失败。
    """
    if not plan_path.is_file():
        return False
    trace_path = trace_path or plan_path.with_name("stf_luminaires.json")
    if not trace_path.is_file():
        return False
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    models = [str(g.get("model") or g.get("sku") or "").strip()
              for g in plan.get("groups") or []]
    models = [m for m in models if m]
    trace_models = [str(m).strip() for m in (trace.get("models") or []) if str(m).strip()]
    return bool(models) and set(models) == set(trace_models)

def _latest_valid_plan_pair() -> tuple[Path | None, Path | None]:
    """按方案+回溯表配对选最新有效的一对（work/ 与 runs/*/artifacts/）。"""
    # 这里不能写死 WORK：有的调用方（测试/迁移）会临时替换 WORK 根，
    # 而 runs/ 仍在同一个根下。用 app 模块里的 WORK 现取值，才不会搜错目录。
    cands: list[Path] = [_ap.WORK / "lamp_plan.json"]
    try:
        cands += [d / "artifacts" / "lamp_plan.json" for d in (_ap.WORK.parent / "runs").glob("run-*")]
    except OSError:
        pass
    plans = [p for p in cands if p.is_file()]
    plans.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for p in plans:
        t = p.with_name("stf_luminaires.json")
        if _ap._plan_pair_ok(p, t):
            return p, t
    return (plans[0], plans[0].with_name("stf_luminaires.json")) if plans else (None, None)

def _ensure_lamp_plan_for_inputs(body: dict, out_dir: Path) -> dict:
    """生成输入前确保本次 run 有 lamp_plan.json + stf_luminaires.json。

    不猜型号，只搬已经落盘的方案：缺就明说，不伪造。返回给回执的 detail 用。
    """
    pair: list[Path] = []
    explicit = str(body.get("plan_path") or "").strip()
    if explicit and Path(explicit).is_file():
        pair.append(Path(explicit))
    if not pair:
        here = out_dir / "lamp_plan.json"
        if here.is_file():
            pair.append(here)
    if not pair:
        latest = _ap._find_latest_artifact("lamp_plan.json")
        if latest:
            pair.append(latest)
    if not pair:
        return {"ok": False, "detail": "没有落灯方案，STF 将按图纸符号命名"}

    plan_src = pair[0]
    trace_src = plan_src.with_name("stf_luminaires.json")
    if not trace_src.is_file():
        trace_src = _ap._find_latest_artifact("stf_luminaires.json") or Path()
    moved = []
    for src in (plan_src, trace_src):
        if src.is_file() and src.resolve() != (out_dir / src.name).resolve():
            (out_dir / src.name).write_bytes(src.read_bytes())
            moved.append(src.name)
    return {"ok": True, "plan": str(out_dir / "lamp_plan.json"),
            "trace": str(out_dir / "stf_luminaires.json"),
            "reused": str(plan_src), "copied": moved}

def _refresh_stf_for_plan(rid: str | None, plan: Path) -> None:
    """若已有落灯方案但 STF 还是旧图纸符号，自动用同 run 的 ir.json 重刷 STF 与回溯表。"""
    ir_p: Path | None = None
    if rid:
        try:
            cand = _ap._workflow().artifact_path(rid, "ir")
            if cand and Path(cand).is_file():
                ir_p = Path(cand)
        except Exception:
            ir_p = None
        if ir_p is None:
            cand = _ap._run_artifact_file(rid, "ir.json")
            if cand.is_file():
                ir_p = cand
    if ir_p is None:
        try:
            raw_ir = json.loads(plan.read_text(encoding="utf-8")).get("ir")
            if raw_ir and Path(str(raw_ir)).is_file():
                ir_p = Path(str(raw_ir))
        except (OSError, ValueError):
            ir_p = None
    if ir_p is not None and ir_p.is_file():
        _ap._registry_call("dialux.inputs", {"ir": str(ir_p), "out_dir": str(plan.parent)})


def _start_plan_job(body: dict) -> str:
    """按方案换型：先确认方案在（不在就 400，不占真机），再起线程。

    **方案 / 回溯表 / STF / 工程路径在这里定死并随 body 传下去**：`_reserve_real`
    可能因为原 run 已终态而新开一次运行，新 run 的 artifacts 里没有方案与 STF——
    到那时再去按 run 找，就会「200 之后报找不到方案或 STF」。
    """
    rid = str(body.get("run_id") or "").strip() or None
    plan = _ap._run_artifact_file(rid, "lamp_plan.json") if rid else None
    trace = plan.with_name("stf_luminaires.json") if plan else None
    if plan and plan.is_file() and not _ap._plan_pair_ok(plan, trace):
        _refresh_stf_for_plan(rid, plan)
    if not (plan and _ap._plan_pair_ok(plan, trace)):
        plan, trace = _ap._latest_valid_plan_pair()
    if not plan or not plan.is_file():
        raise ValueError("还没有落灯方案：先勾型号、点「生成落灯方案」")
    payload = dict(body)
    payload["plan_path"] = str(plan)
    payload["trace_path"] = str(trace) if trace and trace.is_file() else None
    stf_cand = plan.with_name("room.stf")
    if stf_cand.is_file():
        payload["stf_path"] = str(stf_cand)
    payload["evo"] = str(body.get("evo") or "").strip() or (_ap._project_evo(rid) if rid else None)
    import app_scene
    app_scene._attach_plan_ir(payload, plan)
    run_id = _ap._reserve_real("real:replace_from_plan", payload, "replace_from_plan")
    _ap.threading.Thread(target=_ap._run_plan_job, args=(run_id, payload),
                     daemon=True, name=f"replace-plan-{run_id}").start()
    return run_id

def _group_facts(body: dict) -> tuple[dict, dict]:
    """从请求 + 磁盘 + 真机状态算事实。每一项都带证据串，报错时直接给人看。

    三态：True（验到了）/ False（确定没有）/ None（验不了，不拦也不冒充）。
    """
    import group as G

    facts: dict = {}
    details: dict = {}

    def _path_fact(key: str, raw, what: str) -> None:
        raw = str(raw or "").strip()
        if not raw:
            facts[key] = False
            details[key] = f"没有填{what}"
            return
        p = Path(raw).expanduser()
        facts[key] = p.is_file()
        details[key] = str(p) if p.is_file() else f"{what}不存在：{raw}"

    _path_fact("dxf", body.get("dxf"), "布局图")
    _path_fact("evo", body.get("evo"), "DIALux 工程")
    _path_fact("ies", body.get("ies"), "灯型号")

    rid = str(body.get("run_id") or "").strip() or None
    ir = _ap._run_artifact_file(rid, "ir.json")
    facts["ir"] = ir.is_file()
    details["ir"] = str(ir) if ir.is_file() else "还没解析：没有 IR"

    stf = _ap._run_artifact_file(rid, "room.stf")
    facts["stf"] = stf.is_file()
    details["stf"] = str(stf) if stf.is_file() else "还没生成 STF"

    pids = _ap._dialux_pids()
    if pids:
        # 进程在 ≠ 工程加载完。2026-11-30 那次 120 秒就是这么被坑的，
        # 所以这里只能给 warn：不拦，但也不写"验过"。
        facts["dialux_ready"] = None
        details["dialux_ready"] = f"pid={pids[0]}；工程是否加载完没验"
    else:
        facts["dialux_ready"] = False
        details["dialux_ready"] = "DIALux 没在运行"

    rep = _ap._run_artifact_file(rid, "report.json")
    avg = None
    if rep.is_file():
        try:
            avg = (json.loads(rep.read_text(encoding="utf-8")) or {}).get("avg_lx")
        except Exception:  # noqa: BLE001 - 坏文件按没有处理
            avg = None
    facts["metrics"] = avg is not None
    details["metrics"] = f"Ē={avg} lx" if avg is not None else "还没有实测数据"

    zips = list((_ap.WORK / "deliver").glob("*/**/*.zip")) if (_ap.WORK / "deliver").is_dir() else []
    facts["zip"] = bool(zips)
    details["zip"] = str(zips[-1]) if zips else "还没打过包"

    for key in G.UNVERIFIABLE:
        facts.setdefault(key, None)
    return facts, details

def _run_group_action(aid: str, body: dict) -> dict:
    """跑一个行动。返回回执 dict；失败抛异常（runner 统一落 job）。

    组内产物（ir.json / STF / 报告）随请求里的 run_id 落 ``runs/<id>/artifacts/``；
    没有 run_id（手工/旧调用）仍落 WORK，与原来一致。
    """
    dxf = str(body.get("dxf") or "").strip()
    dxf_lum = str(body.get("dxf_lum") or "").strip() or None
    evo = str(body.get("evo") or "").strip()
    ies = str(body.get("ies") or "").strip()
    pdf = str(body.get("pdf") or _ap.WORK / "report.pdf")
    ceil_h = float(body.get("ceil_h") or _ap.core.DEFAULT_CEIL_H)
    rid = str(body.get("run_id") or "").strip() or None
    out_dir = _ap._run_artifact_dir(rid) if rid else _ap.WORK

    if aid == "parse":
        r = _ap.core.run_parser(dxf, dxf_lum, out_dir / "ir.json", ceil_h)
        if not r.get("ok"):
            raise RuntimeError(r.get("error") or "解析失败")
        return {"ir": r.get("ir_path")}

    if aid == "inputs":
        r = _ap.core.make_inputs(str(_ap._run_artifact_file(rid, "ir.json")), out_dir)
        if not r.get("ok"):
            raise RuntimeError("生成 DIALux 输入失败（STF 或家具模型没出来）")
        return {"stf": r.get("stf")}

    if aid == "launch":
        return _ap._registry_call("dialux.real.launch_dialux", {"evo": evo})

    if aid == "import":
        return _ap._registry_call("dialux.real.import_luminaire", {"ies": ies})

    if aid == "place":
        if _ap._run_artifact_file(rid, "lamp_plan.json").is_file():
            # 有落灯方案：位置全部来自 STF（补灯图坐标），这一步只按型号换配光。
            # 不再逐盏点画布（613 s / 1-8 成功），也不走自动布灯（会丢坐标）。
            return _ap._replace_from_plan(rid, evo=evo or None)
        ir = json.loads(_ap._run_artifact_file(rid, "ir.json").read_text(encoding="utf-8"))
        lum = [one for st in (ir.get("storeys") or []) for sp in (st.get("spaces") or [])
               for one in (sp.get("luminaires") or [])]
        if not lum:
            raise RuntimeError("这张图没解析出灯位：换一张带灯位的布局图")
        placements = [{"x": one["x"], "y": one["y"], "z": one.get("z", 0),
                       "rot_z": one.get("rot_z", 0)} for one in lum]
        return _ap._registry_call("dialux.real.place_luminaire_at",
                              {"placements": placements, "save": True})

    if aid == "readout":
        values = _ap._readout_once(pdf, rid)
        return {"values": values}

    if aid == "deliver":
        out = _ap._build_delivery(body.get("run_id") or "", evo or None, pdf or None)
        if not out.get("ok"):
            raise RuntimeError(out.get("error") or "打包失败")
        return out

    raise KeyError(f"未知行动：{aid}")

def _run_group_job(run_id: str, body: dict, from_id: str | None) -> None:
    """从 from_id 起跑完整组。跳过的不重放、不标 done；每步先体检。"""
    global _REAL_ACTIVE
    import app_real
    import group as G

    job = _ap._REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _ap._append_step(job, ev))
    short = "group"
    done: list[str] = []          # 已跑完的行动：失败回执也要说得清跑到哪
    residual: list[str] = []      # 本组结束时 DIALux 里可能留下什么（干净成功＝空表）
    current = ""                  # 正在跑的行动 id：失败归因要用它，不能用 "group"
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _ap._release_all_input_keys()
        _ap._end_activity(run_id, "配置组收尾")
        app_real.set_step_sink(None)

    try:
        _ap._begin_activity(run_id, "group")
        plan = G.planned(from_id)
        skip = G.skipped(from_id)
        base = G.summarize(plan, skip)

        # 被切片跳过的行动先落一条"未做"，让人一眼看出本次从哪接入
        for a in skip:
            _ap._append_step(job, {"name": f"skip-{a.id}", "title": f"{a.label}（本次未做）",
                               "ok": True, "detail": "从中间接入，未执行", "progress": None})

        for a in plan:
            facts, details = _ap._group_facts(body)
            pf = G.preflight(a, facts, details)
            if not pf["ok"]:
                raise RuntimeError(G.describe_missing(a, pf["missing"]))
            for chk in pf["checks"]:
                _ap._append_step(job, {
                    "name": f"pre-{a.id}-{chk['fact']}",
                    "title": f"{chk['label']}：{'验过' if chk['level'] == 'ok' else ('没验' if chk['level'] == 'warn' else '缺')}",
                    "ok": chk["level"] != "fail",
                    "detail": chk["detail"], "progress": None,
                })
            t0 = time.time()
            current = a.id
            out = _ap._run_group_action(a.id, body)
            if isinstance(out, dict):                 # 每步回执自带 residual（app_real 注入）
                residual.extend(out.get("residual") or [])
            done.append(a.id)
            _ap._append_step(job, {"name": f"act-{a.id}", "title": a.label, "ok": True,
                               "detail": f"{time.time() - t0:.1f}s", "progress": None})

        receipt = {**base, "done": done, "ok": True, "residual": residual}
        try:
            _ap._note_action(run_id, stage="real_results" if "readout" in done else "inputs_ready",
                         details={"group": {"entry": base["entry"], "done": done}},
                         receipt={"action": "group", "ok": True,
                                  "detail": f"跑了 {len(done)} 步，跳过 {len(skip)} 步"})
        except Exception as exc:  # noqa: BLE001 - 组织层成功，清单失败不能反手判死
            print(f"[group] manifest update failed: {exc}", flush=True)
        _cleanup()
        _ap._job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        # 组级残留：与每步同一条规则——干净成功空表、失败逐条说清，未知不装「无残留」。
        # 失败没有回执可挂（_job_failed 只存 error），所以走一条 STEP；有真机步骤跑过时才断言「无法判断」。
        part = getattr(exc, "residual", None)
        if part is not None:
            residual.extend(part)
        elif done:
            residual.append(f"「{current or short}」失败（{type(exc).__name__}）"
                            "无法判断 DIALux 内可能留下什么")
        if residual:
            _ap._append_step(job, {"name": "group-residual", "title": "这一组的残留（不回滚）",
                               "ok": False, "detail": "；".join(residual)[:400],
                               "progress": None})
        _ap._job_failed(run_id, job, exc, short, cleanup=_cleanup)
    finally:
        _cleanup()
        with _ap._REAL_LOCK:
            if _ap._REAL_ACTIVE == run_id:
                _ap._REAL_ACTIVE = None

def _start_group_job(body: dict) -> str:
    """校验起点 → 占住真机 → 起线程。"""
    import group as G

    from_id = str(body.get("from") or "").strip() or None
    if from_id is not None:
        G.action(from_id)              # 未知起点当场报，别等跑起来
    run_id = _ap._reserve_real("group", body, "group")
    _ap.threading.Thread(target=_ap._run_group_job, args=(run_id, dict(body), from_id),
                     daemon=True, name=f"group-{run_id}").start()
    return run_id

def _default_resume_executor(step_id: str, ctx: dict) -> dict:
    """Task 3.1 A2 续跑默认步骤调度器（离线步走 core，真机步走注册表）。"""
    run_id = str(ctx["run_id"])
    art_dir = Path(ctx["artifact_dir"])
    manifest = ctx.get("manifest") or {}
    if step_id == "parse_inputs":
        ir_p = art_dir / "ir.json"
        if not ir_p.is_file():
            inp = manifest.get("input") or {}
            dxf = str(inp.get("path") or "").strip()
            if not dxf:
                raise RuntimeError("缺少 ir.json 与上游 dxf 路径，无法恢复 parse_inputs")
            parsed = _ap.core.parse(dxf, None, _ap.core.DEFAULT_CEIL_H, art_dir / "ir.json")
            if not parsed.get("ok"):
                raise RuntimeError(str(parsed.get("error") or "DXF 解析失败"))
            ir_p = Path(parsed["ir_path"])
        out = _ap.core.make_inputs(str(ir_p), art_dir)
        return {"detail": f"生成 STF + {out.get('models', 0)} 个模型"}

    if step_id == "import_stf":
        stf_p = art_dir / "room.stf"
        evo_p = art_dir / "room.evo"
        _ap._registry_call("dialux.real.import_stf", {"stf": str(stf_p), "out": str(evo_p)})
        return {"detail": "已洁净重导 STF 到 room.evo"}

    if step_id == "replace_from_plan":
        evo_p = art_dir / "room.evo"
        res = _ap._replace_from_plan({"run_id": run_id, "evo": str(evo_p)})
        return {"detail": f"已按方案整批换型（{res.get('total_count', 0)} 盏）"}

    if step_id == "calc_objects":
        ep_p = art_dir / "eval_plan.json"
        if not ep_p.is_file():
            return {"detail": "无 eval_plan.json，跳过放置计算对象"}
        ep = json.loads(ep_p.read_text(encoding="utf-8"))
        evo_p = art_dir / "room.evo"
        surfaces = ep.get("surfaces") or []
        points = ep.get("points") or []
        if surfaces:
            _ap._registry_call("dialux.real.calc_surfaces", {"evo": str(evo_p), "surfaces": surfaces})
        if points:
            _ap._registry_call("dialux.real.calc_points", {"evo": str(evo_p), "points": points, "dedupe": False})
        return {"detail": f"放置工作面 {len(surfaces)} / 计算点 {len(points)}"}

    if step_id == "calculate_report":
        pdf_p = art_dir / "report.pdf"
        vals = _ap._readout_once(str(pdf_p), run_id)
        return {"detail": f"重算导出完成（{len(vals)} 项）"}

    raise RuntimeError(f"未知续跑步骤：{step_id}")

def _resume_workflow(run_id: str, b: dict) -> tuple[int, dict]:
    wf = _ap._workflow()
    dry_run = bool(b.get("dry_run", False))
    allow_failed = bool(b.get("allow_failed", False))
    try:
        if dry_run:
            plan = wf.plan_resume(run_id)
            return 200, {"ok": True, "dry_run": True, **plan}
        exec_fn = _ap._RESUME_EXECUTOR if _ap._RESUME_EXECUTOR is not None else _ap._default_resume_executor
        out = wf.resume(run_id, exec_fn, dry_run=False, allow_failed=allow_failed)
        return 200, out
    except KeyError as exc:
        return 404, _ap._fail("not_found", str(exc))
    except ValueError as exc:
        return 409, _ap._fail("resume_rejected", str(exc))
