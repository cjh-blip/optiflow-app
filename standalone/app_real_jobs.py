"""真机作业领域：DIALux 进程/树、真机 run 生命周期、算完读数与结果核对。"""
from __future__ import annotations

from pathlib import Path
import time
from app_ctx import _ap

def _dialux_pids() -> list[int]:
    """当前在跑的 DIALux 进程。只读 tasklist，不碰窗口。"""
    try:
        r = _ap.subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq DIALux_x64.exe",
             "/NH", "/FO", "CSV"],
            capture_output=True, timeout=5, **_ap.core.NO_WINDOW)
    except (OSError, _ap.subprocess.TimeoutExpired):
        return []
    text = (r.stdout or b"").decode("mbcs", "replace")
    pids: list[int] = []
    for line in text.splitlines():
        cols = [c.strip('" ') for c in line.split('","')]
        if len(cols) >= 2 and cols[1].isdigit():
            pids.append(int(cols[1]))
    return pids

def _dialux_tree_dump(pid: int) -> dict:
    """只读诊断：dump DIALux 主窗口的 UIA 树，定位灯具面板真实控件名。

    只在真机排障时用；不碰状态、不改工程。跑 dc 的 dump_dialux_tree.ps1。
    """
    try:
        ps1 = Path(getattr(_ap.core, "REPO", "") or "") / "src/executor/uia/dump_dialux_tree.ps1"
    except Exception:
        ps1 = None
    if not ps1 or not ps1.is_file():
        return {"ok": False, "error": f"dump 脚本缺失：{ps1}"}
    try:
        r = _ap.subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(ps1), "-TargetPid", str(int(pid))],
            capture_output=True, timeout=60, text=True, encoding="utf-8",
            errors="replace", **_ap.core.NO_WINDOW)
    except (OSError, _ap.subprocess.SubprocessError) as e:
        return {"ok": False, "error": f"dump 跑不起来：{e}"}
    out = (r.stdout or "").strip()
    if not out or out.startswith("NO_"):
        return {"ok": False, "error": out or "无输出", "stderr": (r.stderr or "")[-500:]}
    return {"ok": True, "pid": int(pid), "lines": out.splitlines()}

def _last_real_result() -> dict:
    """最近一次登记过实算结果的运行；没有就返回空字典，不编。"""
    try:
        runs = _ap._workflow().list_runs()
    except Exception:
        return {}
    for run in runs:
        detail = (run.get("details") or {}).get("real_results") or {}
        if not detail:
            continue
        return {
            "run_id": run.get("run_id"),
            "at": run.get("updated_at"),
            "lux": (detail.get("metrics") or {}).get("E_avg"),
            "note": detail.get("note") or "",
        }
    return {}

def _real_job_snapshot(run_id: str) -> dict | None:
    with _ap._REAL_LOCK:
        job = _ap._REAL_JOBS.get(run_id)
        if job is None:
            return None
        out = dict(job)
        out["steps"] = list(job.get("steps") or [])
        out.pop("params", None)
    try:
        out["manifest_stage"] = _ap._workflow().status(run_id).get("stage")
    except Exception:
        out["manifest_stage"] = out.get("stage") or "queued"
    end = out.pop("finished_at", None) or time.time()
    started = out.pop("started_at", None) or end
    out["elapsed"] = round(end - started, 1)
    out["ok"] = True
    return out

def _append_step(job: dict, ev: dict) -> None:
    """runner 的 STEP 事件 → job 的步骤流（进度、消息一起更新）。"""
    with _ap._REAL_LOCK:
        job["steps"].append({
            "name": str(ev.get("name") or "step"),
            "title": str(ev.get("title") or ev.get("name") or "step"),
            "ok": bool(ev.get("ok")),
            "detail": str(ev.get("detail") or ""),
            "progress": ev.get("progress"),
            "at": time.time(),
        })
        if ev.get("progress") is not None:
            try:
                job["percent"] = float(ev["progress"])
            except (TypeError, ValueError):
                pass
        if ev.get("title") or ev.get("name"):
            job["message"] = str(ev.get("title") or ev.get("name"))

def _job_done(job: dict, receipt: dict, run_id: str | None = None) -> None:
    """终态写入与解锁必须同锁原子完成：调用方看到 done 的瞬间，_REAL_ACTIVE 必须已为 None。"""
    global _REAL_ACTIVE
    with _ap._REAL_LOCK:
        job["status"] = "done"
        job["receipt"] = receipt
        job["percent"] = 100.0
        job["message"] = "完成"
        job["finished_at"] = time.time()
        if run_id is not None and _ap._REAL_ACTIVE == run_id:
            _ap._REAL_ACTIVE = None

def _begin_activity(run_id: str, action: str) -> None:
    """动作开始：把运行标回 running，并留「在途」标记。

    死在动作中间时，这个标记就是重启后唯一能认出「没收尾」的证据——
    光看 status 会把它当成「就绪」。写失败不影响动作本身。
    """
    try:
        _ap._workflow().begin_activity(run_id, action, run_id)
    except Exception as exc:  # noqa: BLE001 - 清单写不动，动作照跑
        print(f"[activity] begin skipped: {exc}", flush=True)

def _end_activity(run_id: str, note: str = "") -> None:
    try:
        _ap._workflow().end_activity(run_id, note)
    except Exception as exc:  # noqa: BLE001 - 收尾写不动，不能盖掉动作结果
        print(f"[activity] end skipped: {exc}", flush=True)

def _job_failed(run_id: str, job: dict, exc: BaseException, short: str,
                cleanup=None) -> None:
    """失败落到 job 上，不甩给 HTTP 线程；清单登记与收尾清理先于终态/解锁原子落地。"""
    global _REAL_ACTIVE
    with _ap._REAL_LOCK:
        cancelled = bool(job.get("cancel_requested"))
    err_str = str(exc)[-500:]
    msg = ("已取消" if cancelled else "失败：") + err_str
    code = getattr(exc, "code", None)
    try:
        _ap._note_action(run_id, receipt={"action": short, "ok": False,
                                      "detail": msg[:200]})
    except Exception:  # noqa: BLE001 - 动作已失败，清单再失败也不能盖掉原文
        pass
    if cleanup is not None:
        try:
            cleanup()
        except Exception:  # noqa: BLE001 - 清理异常不盖掉原始失败
            pass
    with _ap._REAL_LOCK:
        job["status"] = "cancelled" if cancelled else "failed"
        job["error"] = err_str
        job["message"] = msg
        # 异常带 code 就一起带出去（结构化错误：脚本/走查要断言，人只看 message）
        if code:
            job["code"] = str(code)
        job["finished_at"] = time.time()
        if _ap._REAL_ACTIVE == run_id:
            _ap._REAL_ACTIVE = None

def _run_real_job(run_id: str, command: str, params: dict) -> None:
    """后台跑一个真机动作，把每一步写进 job；终态与解锁同锁原子落地。"""
    global _REAL_ACTIVE
    import app_real

    job = _ap._REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _ap._append_step(job, ev))
    short = command.rsplit(".", 1)[-1]
    evo = _ap._project_evo(run_id) or (params.get("evo") if short == "launch_dialux" else None)
    placing = short == "place_luminaire_at"
    before = _ap._count_evo_luminaires(evo) if placing else None
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _ap._release_all_input_keys()
        _ap._end_activity(run_id, f"动作收尾：{short}")
        app_real.set_step_sink(None)

    try:
        _ap._begin_activity(run_id, short)
        # run_id 是**传输层字段**（把这次动作挂到哪一次运行上），不是动作参数。
        # 以前整个 body 原样丢给注册表，于是带上 run_id 就报「不认识参数」，
        # 真机动作只能各开一次运行 —— 六步轨道因此永远串不到同一条清单上。
        # 只剥这一个键：其余多给的键仍然照旧报错，不静默吞拼错的参数名。
        cmd_params = {k: v for k, v in params.items() if k != "run_id"}
        if placing and evo and not cmd_params.get("evo"):
            # 去重的依据是"工程里已经有哪些灯"：壳知道这次开的是哪个 .evo，
            # 调用方不知道。不带下去，dc 只能照落——重跑一次就多一套灯。
            cmd_params["evo"] = str(Path(evo).expanduser())
        receipt = _ap._registry_call(command, cmd_params)
        stage = "real_results" if command in (
            "dialux.real.ugr", "dialux.real.export_report", "dialux.real.calculate") \
            else "inputs_ready"
        details: dict = {"real": {"action": short, "ok": True}}
        detail_text = "完成"
        ok_flag = True
        extra_msg: str | None = None
        if short == "launch_dialux" and evo:
            details["project"] = {"evo": str(Path(evo).expanduser())}
        if placing:
            details["placement"], detail_text = _ap._placement_evidence(
                receipt, before, evo, requested_hint=_ap._placements_requested(params))
            if details["placement"].get("blocked"):
                # 动作本身跑完了，但灯数对不上 / 工程里本来就有灯——这是要人看的事实，不是成功。
                ok_flag = False
                details["real"]["ok"] = False
                extra_msg = f"落灯完成但灯数不对：{detail_text}"
        try:
            _ap._note_action(
                run_id, stage=stage, details=details,
                receipt={"action": short, "ok": ok_flag, "detail": detail_text})
        except Exception as exc:  # noqa: BLE001 - 动作已成功，清单失败不能反手判死
            print(f"[real] manifest update failed: {exc}", flush=True)
        _cleanup()
        _ap._job_done(job, receipt, run_id=run_id)
        if extra_msg is not None:
            with _ap._REAL_LOCK:
                job["message"] = extra_msg
    except Exception as exc:  # noqa: BLE001 - 真机失败要落到 job，不甩给 HTTP 线程
        if placing:
            # 失败也要记账：文件里到底多了几盏，是判断「真失败」还是「假失败」的唯一依据。
            try:
                evidence, text = _ap._placement_evidence(
                    None, before, evo, requested_hint=_ap._placements_requested(params))
                _ap._note_action(run_id, details={"placement": evidence})
                if (evidence.get("after") is not None
                        and evidence.get("expected") == evidence.get("after")
                        and not evidence.get("failed")):
                    # 回执说失败、工程里盏数却齐了——这是「假失败」，按事实改判。
                    # 2026-12-03 三次落灯都这样：第 22 盏后卡死 600 s，
                    # 但 .evo 里 28 盏早就落了、也存了。
                    _ap._note_action(
                        run_id, stage="inputs_ready",
                        details={"real": {"action": short, "ok": True, "note": "回执超时，按工程盏数改判"}},
                        receipt={"action": short, "ok": True, "detail": text})
                    _cleanup()
                    with _ap._REAL_LOCK:
                        job["status"] = "done"
                        job["error"] = None
                        job["message"] = f"落灯完成（收尾没回来）：{text}"
                        job["finished_at"] = time.time()
                        if _ap._REAL_ACTIVE == run_id:
                            _ap._REAL_ACTIVE = None
                    return
            except Exception as inner:  # noqa: BLE001 - 记账失败不能盖掉原始错误
                print(f"[real] placement evidence failed: {inner}", flush=True)
        _ap._job_failed(run_id, job, exc, short, cleanup=_cleanup)
    finally:
        _cleanup()
        with _ap._REAL_LOCK:
            if _ap._REAL_ACTIVE == run_id:
                _ap._REAL_ACTIVE = None

def _readout_once(pdf: str, run_id: str | None = None) -> dict:
    """计算 → 导出 PDF → 抽数，返回 values。三段缺一不可，顺序不能换。

    ``run_id`` 给了就把 report.html/json 落进该运行的 artifacts/；
    没给（CLI 一条龙、旧调用方）仍落 WORK，保持原契约不变。
    """
    calc_started_at = time.time()
    _ap._registry_call("dialux.real.calculate", {})
    try:
        _ap._registry_call("dialux.real.export_report", {"pdf": pdf})
    except Exception as exc:  # noqa: BLE001 - 导出失败要给人话，不甩 UIA 扫描日志
        raise RuntimeError(
            f"计算完成了，但「导出报告」没通过：{str(exc)[:200]}。\n"
            "默认先走 DIALux 原生「另存为 → PDF」含完整渲染，失败会自动退回打印对话框。\n"
            "绕法：在 DIALux 里手工另存/导出一次 PDF，填进「DIALux 报告 PDF」再点「从 PDF 取实测」，实测值照样能出。"
        ) from exc
    out_dir = _ap._run_artifact_dir(run_id) if run_id else _ap.WORK
    import inspect
    if "not_before" in inspect.signature(_ap.core.extract_report).parameters:
        rep = _ap.core.extract_report(pdf, out_dir / "report.html", out_dir / "report.json",
                                  not_before=calc_started_at - 2.0)
    else:
        rep = _ap.core.extract_report(pdf, out_dir / "report.html", out_dir / "report.json")
    if not rep.get("ok"):
        # 把脚本给的 code 带进异常里：job 快照要能给出 code + message 两个平级字段，
        # 别让界面只能原样打印一句 JSON。
        err = RuntimeError(rep.get("message") or rep.get("error") or "抽数失败")
        err.code = str(rep.get("code") or "report.failed")
        raise err
    return rep.get("values") or {}

def _real_results_check(manifest: dict | None, actual_count) -> tuple[bool, str]:
    """实算灯具数与选灯快照对不上，就不许往下走。

    平台那边 `RunManifest.record_real_results()` 本来就守着这条：没有选灯快照直接拒绝，
    数量不等抛 `QuantityMismatch`。但壳的读数走 `record_action(stage="real_results")`，
    整条校验被绕过——2026-12-03 展示层核出：`run-7cc4c7f161` 没有 selection，
    图纸 28 盏、DIALux 里 56 盏，数量校验一次都没跑，报告照样出了。

    这里不假装做过校验：**有快照就真比；没有快照就明写「未核对」**，并把原因带进清单，
    让交付包和页面都能看见「这个数没人对过」。
    """
    if manifest is None:
        return True, "清单读不到，落灯数未核对"
    sel = manifest.get("selection") or {}
    if not sel:
        return True, "没有选灯快照，落灯数未核对"
    selected = sel.get("total_count")
    if selected is None:
        selected = sum(int(i.get("count") or 0) for i in (sel.get("items") or []))
    try:
        selected = int(selected)
    except (TypeError, ValueError):
        return True, "选灯快照里没有可用的总数，落灯数未核对"
    if actual_count is None:
        return False, f"选灯 {selected} 件，但报告里读不到灯具数量"
    try:
        actual = int(actual_count)
    except (TypeError, ValueError):
        return False, f"选灯 {selected} 件，报告里的灯具数量不是整数：{actual_count!r}"
    if actual != selected:
        return False, (f"选灯 {selected} 件，DIALux 实际 {actual} 件；"
                       "数量不一致，不能出报告/交付")
    return True, f"落灯数与选灯一致（{selected} 件）"

def _run_readout_job(run_id: str, pdf: str) -> None:
    """算完读数：计算 → 导出 PDF → 抽数，三段串成一个 job。

    为什么合成一个动作：分开点三次，用户会在第二次和第三次之间忘掉自己算的是哪一轮，
    而报告只认「当前结果」。合并不改变任何一段的行为，只是把它们绑在同一次动作里，
    并且最终回执直接带分轨结果，界面不用再补一次 /api/report。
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
        _ap._end_activity(run_id, "读数收尾")
        app_real.set_step_sink(None)

    try:
        _ap._begin_activity(run_id, "readout")
        values = _ap._readout_once(pdf, run_id)
        try:
            manifest = _ap._workflow().status(run_id)
        except (KeyError, ValueError):
            manifest = None
        estimate, actual = _ap._report_split(values, manifest)
        plan_path = _ap._run_artifact_file_strict(run_id, "lamp_plan.json")
        plan = _ap._read_json_opt(plan_path) if plan_path is not None else None
        report_identity = _ap._lamp_report_verify(plan, values)
        ies_identity = _ap._verify_lamp_plan_ies(plan, plan_path=plan_path)
        identity_failures: list[str] = []
        if not report_identity.get("ok"):
            identity_failures.append(
                f"报告灯具身份未通过：{report_identity.get('summary') or report_identity.get('code')}"
            )
        if not ies_identity.get("ok"):
            identity_failures.append(
                f"外部 IES 指纹未通过：{ies_identity.get('summary') or ies_identity.get('code')}"
            )
        # 数量校验：有选灯快照就必须对上；没有就明写「未核对」，不许静默通过。
        ok_count, count_note = _ap._real_results_check(manifest, values.get("luminaire_count"))
        if not ok_count or identity_failures:
            note_parts = ([count_note] if not ok_count else [])
            note_parts.extend(identity_failures)
            fail_note = "；".join(note_parts)
            try:
                _ap._note_action(
                    run_id,
                    details={"real": {"action": "readout", "ok": False, "note": fail_note}},
                    receipt={"action": "real_results", "ok": False, "detail": fail_note})
                _ap._workflow().fail(run_id, fail_note)
            except Exception as exc:  # noqa: BLE001 - 落账失败也要把异常抛出去
                print(f"[readout] count-check persist failed: {exc}", flush=True)
            raise RuntimeError(fail_note)
        receipt = {"ok": True, "pdf": pdf, "values": values,
                   "estimate": estimate, "actual": actual,
                   "criteria": _ap._criteria_payload()["criteria"],
                   "count_check": count_note,
                   "lamp_identity_check": report_identity,
                   "ies_identity_check": ies_identity}
        artifacts = [{"key": "dialux_report_pdf", "path": pdf,
                      "source": "dialux_report", "step": "readout"},
                     {"key": "report_json", "path": str(_ap._run_artifact_dir(run_id) / "report.json"),
                      "source": "report", "step": "readout"}]
        evo_art = _ap._run_artifact_file_strict(run_id, "room.evo")
        evo_summary = None
        if evo_art is not None and evo_art.is_file():
            artifacts.append({"key": "dialux_project", "path": str(evo_art),
                              "source": "dialux_project", "step": "readout"})
            try:
                sel = (manifest or {}).get("selection") or {}
                sel_count = sel.get("total_count")
                if sel_count is None and sel.get("items"):
                    sel_count = sum(int(i.get("count") or 0) for i in sel["items"])
                stf_art = _ap._run_artifact_file_strict(run_id, "room.stf")
                evo_raw = _ap.core.inspect_evo_fast(
                    evo_art,
                    expected_count=int(sel_count) if sel_count is not None else None,
                    expected_stf_path=stf_art if (stf_art and stf_art.is_file()) else None,
                    expected_lamp_plan=plan if plan and plan.get("groups") else None,
                )
                evo_summary = {
                    "ok": evo_raw.get("ok"),
                    "luminaire_count": evo_raw.get("luminaire_count"),
                    "prototype_count": evo_raw.get("prototype_count"),
                    "replacement_mode": evo_raw.get("replacement_mode"),
                    "parse_ms": evo_raw.get("parse_ms"),
                    "verify": evo_raw.get("verify"),
                }
            except Exception as exc:  # noqa: BLE001 - 容器快检失败不打断已有读数结果
                evo_summary = {"ok": False, "error": str(exc)[-200:]}
        verify = (evo_summary or {}).get("verify") if isinstance(evo_summary, dict) else None
        if isinstance(verify, dict) and not verify.get("ok"):
            verify_note = (
                f".evo 逐原型核对未通过：{verify.get('summary') or verify.get('code')}"
            )
            try:
                _ap._note_action(
                    run_id,
                    details={"real": {"action": "readout", "ok": False,
                                      "note": verify_note}},
                    receipt={"action": "real_results", "ok": False,
                             "detail": verify_note})
                _ap._workflow().fail(run_id, verify_note)
            except Exception as exc:  # noqa: BLE001
                print(f"[readout] evo-check persist failed: {exc}", flush=True)
            raise RuntimeError(verify_note)
        try:
            _ap._note_action(
                run_id, stage="real_results", artifacts=artifacts,
                details={"real": {"action": "readout", "ok": True},
                         # `real_results` 才是清单里「实算记录」那个键：交付包用它判断
                         # 「这次到底算没算过」、也用它列六项指标。以前这里只写了 `real`，
                         # 于是交付包会把一次真算过的运行写成「本次没有实算记录」——
                         # 那是假话，而且是对自己不利的假话。
                         "real_results": {"source": "dialux_report",
                                          "metrics": (actual.get("metrics") or {}),
                                          "values": values,
                                          "actual_count": values.get("luminaire_count"),
                                          "count_check": count_note,
                                           "lamp_identity_check": report_identity,
                                           "ies_identity_check": ies_identity,
                                          **({"evo_check": evo_summary} if evo_summary else {})},
                         "report": {"fields": len(values)}},
                receipt={"action": "readout", "ok": True,
                         "detail": f"{len(actual.get('metrics') or {})} 项实测"})
        except Exception as exc:  # noqa: BLE001 - 读数已成功，清单失败不能反手判死
            print(f"[readout] manifest update failed: {exc}", flush=True)
        _cleanup()
        _ap._job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        _ap._job_failed(run_id, job, exc, "readout", cleanup=_cleanup)
    finally:
        _cleanup()
        with _ap._REAL_LOCK:
            if _ap._REAL_ACTIVE == run_id:
                _ap._REAL_ACTIVE = None

def _reserve_real(kind: str, body: dict, action: str) -> str:
    """占住真机 → 建 run → 建 job。任何一个真机动作都必须先过这一关。"""
    global _REAL_ACTIVE
    with _ap._REAL_LOCK:
        if _ap._REAL_ACTIVE is not None:
            raise RuntimeError("真机忙：同一时刻只允许一个真机动作，等当前这次结束")
        _ap._REAL_ACTIVE = "__pending__"
    try:
        run_id = _ap._ensure_run(body, kind=kind)
    except Exception:
        with _ap._REAL_LOCK:
            _ap._REAL_ACTIVE = None
        raise
    with _ap._REAL_LOCK:
        _ap._REAL_ACTIVE = run_id
        _ap._REAL_JOBS[run_id] = {
            "run_id": run_id, "action": action, "params": dict(body),
            "status": "running", "stage": "real", "percent": 0.0,
            "message": "已受理，等待真机…", "started_at": time.time(),
            "finished_at": None, "steps": [], "receipt": None,
            "error": None, "cancel_requested": False,
        }
    return run_id

def _start_real_job(name: str, body: dict) -> str:
    """校验 → 占住真机 → 起线程。同一时刻只允许一个真机动作。

    带 ``ies_sha256`` 的动作先过指纹闸：与现场文件不一致就**不起线程**。
    这是身份链的落点——用户选的灯与送进 DIALux 的灯必须是同一份文件。
    """
    spec = _ap._REAL_ACTIONS.get(name)
    if spec is None:
        raise KeyError(f"未知真机动作：{name}")
    command, required = spec
    if name == "import_stf" and not body.get("stf"):
        # 不让人去手抄 STF 路径：这次运行自己生成的 room.stf 就是默认值。
        rid = str(body.get("run_id") or "").strip() or None
        p = _ap._run_artifact_file(rid, "room.stf")
        if not p.is_file():
            raise ValueError("还没有 STF：先点「生成 DIALux 输入」")
        body["stf"] = str(p)
    missing = [k for k in required if body.get(k) in (None, "", [])]
    if missing:
        raise ValueError("缺少参数：" + "、".join(missing))
    if body.get("ies") and body.get("ies_sha256"):
        check = _ap._verify_ies_fingerprint(body["ies"], body["ies_sha256"])
        if not check.get("ok"):
            raise _ap._IdentityError(check.get("message") or "IES 指纹校验没通过")
    if name == "place_luminaires":
        # 堵死自动布灯：同一份图纸已经有落灯方案时，DIALux 的「按空间排布」会
        # 把补灯图给的坐标丢掉——快，但是错的。落灯只走「STF 带坐标 + 按型号换配光」。
        rid = str(body.get("run_id") or "").strip() or None
        if _ap._run_artifact_file(rid, "lamp_plan.json").is_file():
            raise ValueError(
                "这张图有落灯方案：自动布灯会把补灯图给的坐标覆盖掉。"
                "改点「按方案换型」（/api/real/replace_from_plan）——位置来自 STF，只换配光")
    run_id = _ap._reserve_real(f"real:{name}", body, name)
    _ap.threading.Thread(target=_ap._run_real_job, args=(run_id, command, dict(body)),
                     daemon=True, name=f"real-{name}-{run_id}").start()
    return run_id

def _start_readout_job(body: dict) -> str:
    """算完读数：pdf 落到 WORK/report.pdf（没给就用默认位置）。"""
    pdf = str(body.get("pdf") or _ap.WORK / "report.pdf")
    out = Path(pdf).expanduser()
    if out.suffix.lower() != ".pdf":
        raise ValueError("pdf 必须是 .pdf 文件路径（不是目录）")
    if not out.parent.is_dir():
        raise ValueError(f"pdf 所在目录不存在：{out.parent}")
    run_id = _ap._reserve_real("real:readout", body, "readout")
    _ap.threading.Thread(target=_ap._run_readout_job, args=(run_id, str(out)),
                     daemon=True, name=f"readout-{run_id}").start()
    return run_id
