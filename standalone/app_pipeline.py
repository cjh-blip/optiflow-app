"""解析与流水线领域：IR 缓存、解析、run 快照、进度/评分、注册表调用。"""
from __future__ import annotations

from pathlib import Path
from datetime import datetime
import hashlib
import json
import time
from app_ctx import _ap

def _run_parse_config(ceil_h: float | None) -> dict:
    """工作流解析用的 ParseConfig：只写调用方显式给的层高。

    不再用 2.8 兜底：没有样本元数据、用户也没填时，入口应当拒绝，
    而不是把一个看不见的假设写进 IR。
    """
    cfg = json.loads(_ap.core.CONFIG.read_text(encoding="utf-8"))
    if ceil_h is None:
        cfg.pop("default_ceil_h", None)
    else:
        cfg["default_ceil_h"] = float(ceil_h)
    return cfg

def _fail(code: str, message: str, hint: str | None = None, **extra) -> dict:
    """统一失败回执：``code`` + ``message`` 两个平级字段，其余是兼容。

    为什么不是一句话：界面除了原样打印没有别的选择，脚本还得正则去拆
    （2026-12-03 走查里 `没做成：{"ok": false, "error": "抽到的是 09-10 旧账…"}`
    就是这么来的）。``code`` 给脚本和走查断言，``message`` 给人看；
    ``error`` / ``error_code`` 保留，旧调用方不改也能跑。
    """
    out = {
        "ok": False,
        "code": code,
        "message": message,
        "error": message,
        "error_code": code,
        "hint": hint if hint is not None else _ap.ERROR_HINTS.get(code, ""),
    }
    out.update(extra)
    return out

def _fail_from_exception(exc: Exception) -> dict:
    """异常兜底：只在入口层用。能写死 code 的地方不要走这里（异常文本会漂）。"""
    text = str(exc)
    if isinstance(exc, KeyError):
        return _ap._fail("unknown_action", text.strip("'\""))
    if isinstance(exc, RuntimeError):
        return _ap._fail("busy", text)
    if isinstance(exc, FileNotFoundError):
        return _ap._fail("missing_param", text[-300:])
    return _ap._fail("bad_request", text[-300:] or type(exc).__name__)

def _file_stamp(path: str | None) -> tuple[str, int, int]:
    """(绝对路径, mtime_ns, 字节数)。文件不在时返回 0，让解析去报人话。"""
    if not path:
        return ("", 0, 0)
    p = Path(path).expanduser()
    try:
        st = p.stat()
        return (str(p.resolve()).lower(), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return (str(p), 0, 0)

def _ir_cache_key(dxf: str, dxf_lum: str | None, ceil_h: float) -> tuple:
    """缓存键：两张图的路径/修改时间/大小 + 层高。任一变了就重解析。"""
    return (_ap._file_stamp(dxf), _ap._file_stamp(dxf_lum),
            round(float(ceil_h or _ap.core.DEFAULT_CEIL_H), 3))

def _parse_cached(dxf: str, dxf_lum: str | None, ceil_h: float) -> dict:
    """同一张图 + 同一层高只解析一次；IR 落盘到 ``work/ir_cache/``。

    之前 ``/api/parse``、``/api/overlay``、``/api/inputs`` 各解析一遍，同一张图
    点三次就解析三次（实测 1.48 s/次）。现在只认这个入口，键里带 mtime，
    图纸改过会自动失效。
    """
    key = _ap._ir_cache_key(dxf, dxf_lum, ceil_h)
    with _ap._IR_CACHE_LOCK:
        hit = _ap._IR_CACHE.get(key)
        if hit and Path(hit["ir_path"]).is_file():
            return hit

    digest = hashlib.sha1(repr(key).encode("utf-8")).hexdigest()[:12]
    out = _ap.WORK / "ir_cache" / f"ir_{digest}.json"
    parsed = _ap._registry_call("dialux.parse", {
        "dxf": dxf, "out": str(out), "dxf_lum": dxf_lum, "ceil_h": key[2]})
    if not parsed.get("ir_path") or not Path(parsed["ir_path"]).is_file():
        raise RuntimeError("解析没有产出 IR 文件")

    with _ap._IR_CACHE_LOCK:
        _ap._IR_CACHE[key] = parsed
    return parsed

def _ensure_run(b: dict, *, kind: str = "dxf") -> str:
    """沿用请求里的 run_id（未终态），否则新开一次运行。

    终态运行不再接新证据：解析失败后重试应当是新的一次运行，不是往失败单里
    继续塞产物。
    """
    wf = _ap._workflow()
    rid = str(b.get("run_id") or "").strip()
    if rid:
        try:
            if not wf.get(rid).terminal:
                return rid
        except (KeyError, ValueError):
            pass
    dxf = str(b.get("dxf") or "")
    return wf.create_run("default", {
        "kind": kind,
        "path": dxf,
        "filename": Path(dxf).name if dxf else "",
        "config": {"ceil_h": b.get("ceil_h")},
    }).run_id

def _note_action(run_id: str, **kwargs) -> dict:
    """动作回执落账：阶段、产物、回执都走清单，不在 HTTP 层拼状态。"""
    return _ap._workflow().record_action(run_id, **kwargs)

def _parse_check_passed(check: dict) -> bool:
    """兼容两种字段名：平台解析用 `passed`，壳的七项用 `pass`。

    这两个名字漂开过，结果同一张图的校验一套 4 项、一套 7 项，
    「校验全部通过」因此有两个分母。这里只读不猜：有 `pass` 就先读它。
    """
    if "pass" in check:
        return bool(check.get("pass"))
    return bool(check.get("passed"))

def _parse_details(summary: dict) -> dict:
    """清单里的解析明细：`checks` 只存一份。

    以前把 summary 原样抄进来（它自己就带 checks），外面再写一份 checks，
    同一个对象里同一份校验存两遍——改一处另一处不跟着变，两份迟早漂。
    现在 summary 里剔掉 checks，`details.parse.checks` 是唯一一份。
    """
    body = dict(summary or {})
    checks = body.pop("checks", None) or []
    return {"summary": body, "checks": checks}

def _run_pipeline_after_parse(run_id: str, *, flux: float, target_lux: float,
                              room_type: str | None, dxf_lum: str | None = None,
                              dxf: str | None = None,
                              ceil_h: float | None = None) -> None:
    """解析完成后自动确认并提交流水线；终态同步回 manifest。

    解析在 WorkflowService 的后台线程里跑，所以 /api/run 能立刻返回 run_id；
    这个线程只负责「解析好了以后把 plan/STF 那条流水线接上」，不重复解析。

    例外：**带灯具图时必须在这里自己解析**。`workflow.start_parse` 只吃一张图，
    走它 run 的校验就只有 4 项（比界面「解析」少「识别到家具/灯位」），
    同一张图两个分母。解析走 IR 缓存，命中只要几十毫秒。
    """
    wf = _ap._workflow()
    if dxf_lum:
        try:
            src = str(dxf or (wf.status(run_id).get("input") or {}).get("path") or "")
            p = _ap._parse_cached(src, dxf_lum, float(ceil_h or _ap.core.DEFAULT_CEIL_H))
            details = _ap._parse_details(p["summary"])
            _ap._note_action(
                run_id, stage="parsed",
                artifacts=[{"key": "ir", "path": p["ir_path"],
                            "source": "input", "step": "parse"}],
                details={"parse": details},
                receipt={"action": "parse", "ok": True,
                         "detail": f"{len(details['checks'])} 项校验"})
        except Exception as exc:  # noqa: BLE001 - 后台线程失败要写回清单
            wf.fail(run_id, f"{type(exc).__name__}: {exc}")
            return
    deadline = time.monotonic() + 300
    snap: dict | None = None
    while time.monotonic() < deadline:
        snap = wf.status(run_id)
        if snap["status"] in ("failed", "cancelled", "interrupted"):
            return
        if snap["stage"] in ("parsed", "confirmed"):
            break
        time.sleep(0.2)
    if snap is None or snap["stage"] not in ("parsed", "confirmed"):
        wf.fail(run_id, "解析超时：300 秒内没有到 parsed")
        return

    try:
        checks = (snap.get("details") or {}).get("parse", {}).get("checks") or []
        unmet = [c.get("name") for c in checks if not _ap._parse_check_passed(c)]
        blocking = [n for n in unmet if n in _ap.BLOCKING_PARSE_CHECKS]
        if blocking:
            wf.fail(run_id, "解析完整性检查未全过：" + "、".join(str(x) for x in blocking))
            return
        ir_path = wf.artifact_path(run_id, "ir")

        # 自动确认必须显式留痕。用户如果先一步手工确认，不能让这里再抛
        # 「已确认过」把整条运行打成败；确认内容以先落盘的那份为准。
        confirm_payload = {
            "source": "api/run",
            "dxf": (snap.get("input") or {}).get("path"),
            "room_type": room_type,
            "flux": flux,
            "target_lux": target_lux,
            "confirmation_mode": "auto",
            "note": "自动确认，未经人工核对",
        }
        if unmet:
            # 没过的项不拦，但必须跟着确认快照一起留痕：否则「校验全部通过」
            # 会被读成「解析也全过」，而事实是这几项没过。
            confirm_payload["unmet_checks"] = unmet
        current = wf.status(run_id)
        if current["stage"] == "parsed":
            # allow_existing：如果用户刚好先手工确认，复用那份，不覆盖也不报错。
            wf.confirm(run_id, confirm_payload, allow_existing=True)
        elif current["stage"] != "confirmed":
            raise ValueError(
                f"运行停在 {current['stage']}，不能起流水线（需要 parsed/confirmed）")
        confirmed = dict((wf.status(run_id).get("confirmations") or {}))
        task = _ap._task_from_ir(
            str(ir_path),
            flux=float(confirmed.get("flux", flux)),
            target_lux=float(confirmed.get("target_lux", target_lux)),
            room_type=str(confirmed.get("room_type", room_type) or "") or None)
        task.extra["confirmation_mode"] = str(
            confirmed.get("confirmation_mode") or "manual")

        # 灯位以图纸为准，算法布灯只是 fallback（dev-state 已确立的口径）。
        # 图纸给了灯位时不能再去跑算法布排：那会把 28 盏换成一版算法方案，
        # 用户拿到的 STF 就与自己图纸无关了。走 core.make_inputs 直接由 IR 落 STF。
        lum_total = _ap._luminaire_total(snap)
        if lum_total:
            r = _ap.core.make_inputs(str(ir_path), _ap._run_artifact_dir(run_id))
            if not r.get("ok"):
                raise ValueError("生成 DIALux 输入失败（外部灯位）")
            _ap._note_action(
                run_id, stage="inputs_ready",
                artifacts=[{"key": "stf", "path": r["stf"],
                            "source": "input", "step": "inputs"}],
                details={"inputs": {"stf": r.get("stf"), "models": r.get("models")},
                         "layout": {"source": "external", "fixtures": int(lum_total)}},
                receipt={"action": "inputs", "ok": True,
                         "detail": f"图纸灯位 {lum_total} 盏"})
            return

        job_id = _ap._platform().submit("lighting_plan", task)
        wf.attach_job(run_id, job_id)
    except Exception as exc:  # noqa: BLE001 - 后台线程失败要写回清单
        try:
            wf.fail(run_id, f"{type(exc).__name__}: {exc}")
        except Exception:
            pass
        return

    job_deadline = time.monotonic() + 600
    while time.monotonic() < job_deadline:
        try:
            js = _ap._platform().status(job_id)
        except KeyError:
            return
        if js["status"] in ("done", "failed", "cancelled"):
            try:
                wf.sync_job(run_id, js)
            except Exception:
                pass
            return
        time.sleep(0.5)
    try:
        wf.fail(run_id, "流水线超时：600 秒内没有到终态")
    except Exception:
        pass

def _parse_summary(manifest: dict) -> dict:
    return (((manifest.get("details") or {}).get("parse") or {}).get("summary") or {})

def _luminaire_total(manifest: dict) -> int | None:
    """解析出几盏灯。`luminaires` 在新口径下是对象，旧口径是整数，两种都认。"""
    raw = _ap._parse_summary(manifest).get("luminaires")
    if isinstance(raw, dict):
        try:
            return int(raw.get("total") or 0)
        except (TypeError, ValueError):
            return None
    if isinstance(raw, int):
        return raw
    return None

def _scoreboard(manifest: dict, steps: list | None = None) -> str:
    """一行分母：`流水线 6/6；解析 6/7（未过：识别到家具）`。

    为什么非要有这一行：`run.ok` 只覆盖流水线那几条检查，解析的七项不在里面。
    只说「校验全部通过」，等于让用户把流水线的分母当成整条运行的分母——
    2026-12-01 走查 #3 就是被这句话绊住的。
    """
    parts: list[str] = []
    if steps:
        total = sum(len(s.get("checks") or []) for s in steps)
        ok = sum(1 for s in steps for c in (s.get("checks") or [])
                 if c.get("passed") or c.get("pass"))
        if total:
            parts.append(f"流水线 {ok}/{total}")
    checks = (((manifest.get("details") or {}).get("parse") or {}).get("checks")) or []
    if checks:
        bad = [c.get("name") for c in checks if not _ap._parse_check_passed(c)]
        parts.append(f"解析 {len(checks) - len(bad)}/{len(checks)}"
                     + (f"，未过：{'、'.join(str(b) for b in bad)}" if bad else ""))
    return "；".join(parts)

def _layout_note(manifest: dict) -> str:
    """灯位从哪来。0 盏＝算法布灯，必须在同一条消息里说出来。

    给了灯具图却一盏都没解析出来时，这一步会照旧跑算法布灯并且校验全过——
    不说这一句，用户会以为算的是自己图纸上的灯。
    """
    total = _ap._luminaire_total(manifest)
    if total == 0:
        return "灯位由算法生成，未使用图纸灯位"
    if total:
        return f"灯位取自图纸 {total} 盏"
    return ""

def _elapsed_seconds(manifest: dict) -> float | None:
    """这份运行跑了多久（秒）。

    判据「cancelled 带 elapsed 才算停」是 05 清单定的，界面照它判；
    接口不给，界面就只能一直显示「取消中」（2026-12-03 走查实测 45 秒不恢复）。
    运行中按「到现在」，终态按「最后一条事件」。
    """
    def _ts(value) -> float | None:
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return float(value)
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None

    start = _ts(manifest.get("created_at"))
    if start is None:
        return None
    terminal = manifest.get("status") in ("done", "failed", "cancelled", "interrupted")
    end = None
    if terminal:
        events = manifest.get("events") or []
        if events:
            end = _ts(events[-1].get("at"))
    end = end if end is not None else time.time()
    return round(max(0.0, end - start), 1)

def _run_snapshot(run_id: str) -> dict:
    """把 manifest（解析阶段）与 job（流水线阶段）合成 UI 已认识的 job 形状。"""
    real = _ap._real_job_snapshot(run_id)
    if real is not None:
        return real
    wf = _ap._workflow()
    manifest = wf.status(run_id)
    job_id = (manifest.get("details") or {}).get("job_id")
    if job_id:
        try:
            js = _ap._platform().status(str(job_id))
            js["run_id"] = run_id
            js["manifest_stage"] = manifest.get("stage")
            js["manifest"] = manifest
            # 运行级状态以清单为准：job 的 done 只说明「流水线这段跑完了」，
            # 不代表整条运行做完了（后面还有真机/交付）。清单说 ready 就是 ready。
            js["status"] = manifest.get("status") or js.get("status")
            js["elapsed"] = _ap._elapsed_seconds(manifest)
            mode = ((manifest.get("confirmations") or {}).get("confirmation_mode"))
            js["confirmation_mode"] = mode
            if js.get("message") and not js.get("error"):
                tail = [t for t in (_ap._scoreboard(manifest, js.get("steps")),
                                    _ap._layout_note(manifest),
                                    "自动确认，未经人工核对" if mode == "auto" else "")
                        if t]
                if tail:
                    js["message"] = f"{js['message']}（{'；'.join(tail)}）"
            return js
        except KeyError:
            pass
    status = manifest.get("status") or "running"
    stage = manifest.get("stage") or "queued"
    if status in ("queued", "running"):
        status = "running" if stage not in ("queued",) else "queued"
    message = (
        manifest.get("error")
        or {
            "queued": "已排队，等待解析",
            "parsed": "解析完成，准备起流水线",
            "confirmed": "已确认，正在起流水线",
            "inputs_ready": "实算输入已生成，等你下一步",
        }.get(stage)
        or manifest.get("message")
        or stage
    )
    confirmation_mode = ((manifest.get("confirmations") or {})
                         .get("confirmation_mode"))
    if not manifest.get("error"):
        tail = [t for t in (_ap._scoreboard(manifest), _ap._layout_note(manifest),
                            "自动确认，未经人工核对" if confirmation_mode == "auto" else "")
                if t]
        if tail:
            message = f"{message}（{'；'.join(tail)}）"
    return {
        "run_id": run_id,
        "status": status,
        "stage": stage,
        "manifest_stage": stage,
        "percent": {
            "queued": 0.0, "parsed": 20.0, "confirmed": 30.0,
            "selected": 45.0, "inputs_ready": 65.0,
            "real_results": 85.0, "delivered": 100.0,
        }.get(stage, 0.0),
        "message": message,
        "elapsed": _ap._elapsed_seconds(manifest),
        "confirmation_mode": confirmation_mode,
        "error": manifest.get("error"),
        "steps": [],
        "artifacts": manifest.get("artifacts") or [],
        "manifest": manifest,
    }

def _registry_call(command_id: str, params: dict):
    """查表派发（契约 docs/action-contract.md）：端点与 --cli 共用同一条路。
    首次 import 即完成壳侧 dialux.* 登记；optiflow 缺失时由 app_commands 的 ensure 报人话。"""
    import app_commands  # noqa: F401
    import app_real  # noqa: F401  真机 UIA 五动作（dialux.real.*）也进同一张表
    from optiflow.commands import call
    return call(command_id, params)

def _registry_steps() -> dict:
    """注入 run_all 的两步查表实现（解析 / 生成输入）。惰性：调到时才碰注册表，
    注册表不可用时由 run_all 按失败回执收（step + 人话错误），不拖死其余端点。
    表外两步（SVG 核对图、报表抽数）没有同形动作，仍由 core 直调 —— 分界如实。"""
    return {
        "parse": lambda *, dxf, dxf_lum, out, ceil_h: _ap._registry_call(
            "dialux.parse", {"dxf": str(dxf), "out": str(out), "dxf_lum": dxf_lum, "ceil_h": ceil_h}),
        "inputs": lambda *, ir, out_dir: _ap._registry_call(
            "dialux.inputs", {"ir": str(ir), "out_dir": str(out_dir)}),
    }
