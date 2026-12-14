"""HTTP 层：请求分发 Handler（所有 /api/* 路由与静态文件服务）。"""
from __future__ import annotations

from version import VERSION as APP_VERSION
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import app_lampgate
import criteria as criteria_mod
import json
import mimetypes
import shutil
import time
from app_ctx import _ap

class Handler(BaseHTTPRequestHandler):
    server_version = "guangshu/0.1"
    def log_message(self, fmt, *args):     # 安静点
        pass

    def _authorized(self) -> bool:
        """token 校验：壳传了 --token 就必须带凭据。
        先看 header（页面里 fetch 包装自动带），再看 query ?t=（人工直接粘地址调试用）。
        根白名单：路由本身已经是 if 白名单链，未命中一律 404，不提供服务端目录遍历的可能。"""
        if not _ap.TOKEN:
            return True
        if (self.headers.get("authorization") or "") == f"Bearer {_ap.TOKEN}":
            return True
        tail = self.path.split("?", 1)
        if len(tail) == 2:
            for kv in tail[1].split("&"):
                k, _, v = kv.partition("=")
                if k == "t" and v == _ap.TOKEN:
                    return True
        return False

    def _deny(self):
        self._json(_ap._fail("unauthorized", "缺少或错误的访问凭据（token）"), 401)

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("content-length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except ValueError:
            return {}

    def do_GET(self):
        global LAST_HIT
        _ap.LAST_HIT = time.time()                             # 心跳：任何请求都刷新存活时间
        if not self._authorized():                         # 没有凭据：一律 401，连页面都不给
            return self._deny()
        if self.path.split("?", 1)[0] != "/api/ping":                       # 心跳不记，其余都记（出事时能看出浏览器到底来没来）
            print(f"[req] GET {self.path}", flush=True)
        if self.path == "/api/ping":                       # 探针：给“是否已有实例在跑”用
            return self._json({"ok": True, "app": _ap.APP_ID, "version": APP_VERSION})
        if self.path == "/api/debug/dialux_tree":          # 只读诊断：dump DIALux 控件树
            pids = _ap._dialux_pids()
            if not pids:
                return self._json({"ok": False, "error": "DIALux 没在运行"})
            return self._json(_ap._dialux_tree_dump(pids[0]))
        if self.path.startswith("/api/debug/dialux_invoke"):  # 诊断：点/切指定控件
            pids = _ap._dialux_pids()
            if not pids:
                return self._json({"ok": False, "error": "DIALux 没在运行"})
            aid = _ap._q(self.path, "aid", "")
            toggle = _ap._q(self.path, "toggle", "") in ("1", "true", "yes")
            if not aid:
                return self._json({"ok": False, "error": "缺 aid"})
            try:
                ps1 = Path(getattr(_ap.core, "REPO", "") or "") / "src/executor/uia/invoke_dialux_control.ps1"
                cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                       "-File", str(ps1), "-TargetPid", str(pids[0]), "-AutomationId", aid]
                if toggle:
                    cmd += ["-Toggle"]
                r = _ap.subprocess.run(cmd, capture_output=True, timeout=30, text=True,
                                   encoding="utf-8", errors="replace", **_ap.core.NO_WINDOW)
                return self._json({"ok": r.returncode == 0,
                                   "out": (r.stdout or "").strip(),
                                   "err": (r.stderr or "")[-400:]})
            except (OSError, _ap.subprocess.SubprocessError) as e:
                return self._json({"ok": False, "error": str(e)})
        if self.path == "/api/samples":                    # 示例图纸（随包携带，到别人机器上也存在）
            return self._json(_ap.core.sample_paths())
        if self.path.startswith("/api/lamps"):             # 灯库清单（只读）：GET 用查询串筛选
            return self._json(_ap._lamp_catalog({
                "lib_path": _ap._q(self.path, "lib_path", ""),
                "q": _ap._q(self.path, "q", ""),
                "kind": _ap._q(self.path, "kind", ""),
                "cct_k": _ap._q(self.path, "cct_k", ""),
                "max_power": _ap._q(self.path, "max_power", ""),
                "min_flux": _ap._q(self.path, "min_flux", ""),
                "limit": _ap._q(self.path, "limit", ""),
                "ies_only": _ap._q(self.path, "ies_only", "") in ("1", "true", "yes"),
            }))
        if self.path.startswith("/api/pick"):              # 文件选择器：起子进程弹原生对话框
            kind = _ap._q(self.path, "kind", "dxf")
            if kind not in ("dxf", "dxf_lum", "pdf", "ies", "evo"):
                return self._json(_ap._fail("bad_request", f"不认识的 kind：{kind}"), 400)
            try:
                r = _ap.core.run_pick(kind, timeout=600)
            except Exception as exc:  # noqa: BLE001
                return self._json(_ap._fail("pick_failed", str(exc)[-300:]))
            if not r.get("ok"):
                return self._json(_ap._fail("pick_failed", r.get("err", "选择失败")))
            return self._json({"ok": True, "path": r["path"], "cancelled": r.get("cancelled", False)})
        if self.path == "/api/group":                      # 行动表（只读；事实依赖路径，走 POST preflight）
            import group as G
            return self._json({
                "ok": True,
                "actions": [{"id": a.id, "label": a.label, "need": list(a.need),
                             "produces": a.produces, "hint": a.hint} for a in G.ACTIONS],
            })
        if self.path == "/api/criteria":                   # 当前生效国标判据（内置复核表＋本机覆盖）
            return self._json(_ap._criteria_payload())
        if self.path == "/api/real/status":                # 只读：六步轨道第 4 格先有东西可画
            pids = _ap._dialux_pids()
            last = _ap._last_real_result()
            return self._json({
                "ok": True,
                "dialux_running": bool(pids),
                "pid": pids[0] if pids else None,
                "project": None,
                "unsaved_changes": None,
                "last_calc_at": last.get("at"),
                "last_calc_lux": last.get("lux"),
                "last_run_id": last.get("run_id"),
                "note": "project / unsaved_changes 还要读 DIALux 窗口，只读端点不做；当前返回 null",
            })
        if self.path.startswith("/api/real/job/"):         # 真机动作进度（也可走 /api/job/<run_id>）
            rid = self.path[len("/api/real/job/"):].split("?")[0]
            snap = _ap._real_job_snapshot(rid)
            if snap is None:
                return self._json(_ap._fail("not_found", f"未知真机任务 {rid}"), 404)
            return self._json({"ok": True, **snap})
        if self.path.split("?", 1)[0] in ("/", "/index.html"):   # 带 ?t=token 调试时也算首页
            page = (_ap.HERE / "ui.html").read_bytes()
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.send_header("content-length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        if self.path == "/api/workflows":                 # 运行清单列表（可选按项目过滤）
            try:
                q = self.path.split("?", 1)[1] if "?" in self.path else ""
                project_id = None
                for kv in q.split("&"):
                    if kv.startswith("project_id="):
                        project_id = kv.split("=", 1)[1] or None
                return self._json({"ok": True, "runs": _ap._workflow().list_runs(project_id)})
            except Exception as e:
                return self._json(_ap._fail("internal_error", str(e)), 500)
        if self.path.startswith("/api/workflows/"):       # 运行状态与产物（解析阶段/流水线阶段合一）
            raw = self.path.split("?", 1)[0]
            parts = [p for p in raw.split("/") if p]
            if len(parts) == 3:
                try:
                    return self._json({"ok": True, **_ap._run_snapshot(parts[2])})
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_ap._fail("bad_request", str(e)), 400)
            if len(parts) == 4 and parts[3] == "resume":
                try:
                    return self._json({"ok": True, **_ap._workflow().plan_resume(parts[2])})
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_ap._fail("bad_request", str(e)), 400)
            if len(parts) == 5 and parts[3] == "artifacts":
                try:
                    path = _ap._workflow().artifact_path(parts[2], parts[4])
                    data = path.read_bytes()
                    self.send_response(200)
                    self.send_header("content-type",
                                     mimetypes.guess_type(str(path))[0]
                                     or "application/octet-stream")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_ap._fail("bad_request", str(e)), 400)
            return self._json(_ap._fail("not_found", "没有这个路径"), 404)
        if self.path.startswith("/api/job/"):              # 任务进度（界面进度区/流水区就靠它）
            job_id = self.path[len("/api/job/"):].split("?")[0]
            if job_id.startswith("run-"):                  # 兼容旧界面：/api/job 也认 run_id
                try:
                    return self._json({"ok": True, **_ap._run_snapshot(job_id)})
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)
            try:
                return self._json({"ok": True, **_ap._platform().status(job_id)})
            except KeyError as e:
                return self._json(_ap._fail("not_found", str(e)), 404)
        if self.path.startswith("/file/"):                 # 预览产物（SVG / HTML）
            rel = self.path[len("/file/"):].split("?")[0]
            # 两处落脚：work/ 是旧口径；runs/<run_id>/artifacts/ 是 12-09 起的按 run 隔离。
            # 只认这两棵树，别把 BASE 下任意文件都放出去。
            target = (_ap.WORK / rel).resolve()
            root = _ap.WORK.resolve()
            if rel.startswith("runs/"):
                target = (_ap.BASE / rel).resolve()
                root = _ap.BASE.resolve()
            if root in target.parents and target.exists():
                data = target.read_bytes()
                self.send_response(200)
                self.send_header("content-type", mimetypes.guess_type(str(target))[0] or "application/octet-stream")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        self.send_error(404)

    def do_POST(self):
        global LAST_HIT
        _ap.LAST_HIT = time.time()
        if not self._authorized():
            return self._deny()
        print(f"[req] POST {self.path}", flush=True)
        b = self._body()
        try:
            if self.path == "/api/criteria":               # 保存判据覆盖（只影响达标显示）
                values = b.get("values")
                if not isinstance(values, dict):
                    return self._json(_ap._fail("bad_request", "values 必须是对象"), 400)
                criteria_mod.save_overrides(values, _ap.WORK)
                return self._json(_ap._criteria_payload())

            if self.path == "/api/criteria/reset":         # 恢复默认（覆盖表写空，不删文件）
                criteria_mod.reset_overrides(_ap.WORK)
                return self._json(_ap._criteria_payload())

            if self.path == "/api/criteria/ingest":        # 导入国标 PDF：切条文入库 → 抽数值候选（人审）
                pdf = str(b.get("pdf") or "").strip()
                if not pdf:
                    return self._json(_ap._fail("missing_pdf", "先选国标 PDF 路径"), 400)
                import criteria_lib
                lib_dir = _ap.WORK / "criteria_lib"
                r = criteria_lib.ingest_pdf(pdf, str(lib_dir))
                if not r.get("ok"):
                    return self._json(_ap._fail("ingest_failed", r.get("error") or "国标入库失败"))
                cands = criteria_lib.extract_values(str(lib_dir))
                return self._json({"ok": True, "clauses": r.get("clauses") or 0,
                                   "candidates": cands, "note": r.get("note"),
                                   "lib_dir": str(lib_dir)})

            if self.path == "/api/parse":
                ceil_h = _ap._resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_ap._fail("missing_ceiling_height", _ap.MISSING_CEIL_ERROR), 400)
                try:
                    p = _ap._parse_cached(b.get("dxf", ""), b.get("dxf_lum"), ceil_h)
                except Exception as e:
                    return self._json(_ap._fail("bad_request", str(e)[-500:]))
                s = dict(p["summary"])                       # 摘要平铺回顶层（ui 读法不变），回执随行
                s["ir_path"] = p["ir_path"]
                s["state"] = p["state"]
                s["evidence"] = {**p["evidence"], "artifacts": {"ir": p["ir_path"]}}
                run_id = _ap._ensure_run(b)
                snap = _ap._note_action(
                    run_id,
                    stage="parsed",
                    artifacts=[{"key": "ir", "path": p["ir_path"],
                                "source": "input", "step": "parse"}],
                    details={"parse": _ap._parse_details(p["summary"])},
                    receipt={"action": "parse", "ok": True,
                             "detail": f"{p['summary'].get('room', {}).get('points', 0)} 点 / "
                                       f"{p['summary'].get('luminaires', {}).get('total', 0)} 灯"})
                s["run_id"] = run_id
                s["manifest_stage"] = snap["stage"]
                return self._json(s)

            if self.path == "/api/overlay":
                ceil_h = _ap._resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_ap._fail("missing_ceiling_height", _ap.MISSING_CEIL_ERROR), 400)
                try:
                    ir_path = str(b.get("ir_path") or "").strip()
                    if not ir_path or not Path(ir_path).is_file():
                        ir_path = _ap._parse_cached(
                            b.get("dxf", ""), b.get("dxf_lum"), ceil_h)["ir_path"]
                except Exception as e:
                    return self._json(_ap._fail("bad_request", str(e)[-500:]))
                run_id = _ap._ensure_run(b)
                ov = _ap.core.make_overlay(b.get("dxf", ""), ir_path,
                                       _ap._run_artifact_dir(run_id) / "overlay.svg", b.get("dxf_lum"))
                if ov.get("ok"):                              # 表无同形动作（要 SVG+stats，表里是 PNG）：回执在端点层补
                    st = ov.get("stats") or {}
                    ov["state"] = {"svg_chars": len(ov.get("svg") or ""),
                                   "lines": st.get("lines"), "furniture": st.get("furniture"),
                                   "lamps": st.get("lamps"), "lines_clipped": st.get("lines_clipped")}
                    ov["evidence"] = {"inputs": {"dxf": b.get("dxf", ""), "dxf_lum": b.get("dxf_lum")},
                                      "artifacts": {"svg": ov.get("path"), "ir": ir_path}}
                snap = _ap._note_action(
                    run_id,
                    details={"overlay": ov.get("stats") or {}},
                    receipt={"action": "overlay", "ok": bool(ov.get("ok")),
                             "detail": f"{len(ov.get('svg') or '')} 字符"})
                ov["run_id"] = run_id
                ov["manifest_stage"] = snap["stage"]
                return self._json(ov)

            if self.path == "/api/select":                    # 选灯：外部灯位可由 IR 直接生成
                run_id = str(b.get("run_id") or "").strip()
                if not run_id:
                    return self._json(_ap._fail("missing_run_id", "缺少 run_id"), 400)
                try:
                    payload = b.get("selection")
                    if not payload:
                        ir_path = _ap._workflow().artifact_path(run_id, "ir")
                        payload = _ap._selection_from_ir(str(ir_path), b.get("prototypes"))
                    out = _ap._workflow().select(run_id, payload,
                                             basis=str(b.get("basis") or ""))
                    sel = out.get("selection") or {}
                    return self._json({
                        "ok": True, "run_id": run_id,
                        "manifest_stage": out.get("stage"),
                        "items": sel.get("items") or [],
                        "placements": len(sel.get("placements") or []),
                        "total_count": sum(int(i.get("count") or 0)
                                           for i in (sel.get("items") or [])),
                    })
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_ap._fail("select_rejected", str(e)), 409)

            if self.path == "/api/inputs":
                ceil_h = _ap._resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_ap._fail("missing_ceiling_height", _ap.MISSING_CEIL_ERROR), 400)
                run_id = _ap._ensure_run(b)
                art_dir = _ap._run_artifact_dir(run_id)
                if b.get("interior"):
                    raw_int = b.get("interior")
                    if isinstance(raw_int, dict):
                        (art_dir / "interior.json").write_text(
                            json.dumps(raw_int, ensure_ascii=False, indent=2), encoding="utf-8")
                    else:
                        int_p = Path(str(raw_int)).expanduser()
                        if not int_p.is_file():
                            return self._json(_ap._fail("missing_interior", f"找不到 interior 文件：{raw_int}"), 400)
                        shutil.copy2(int_p, art_dir / "interior.json")
                plan_copy = _ap._ensure_lamp_plan_for_inputs(b, art_dir)
                try:
                    ir_path = str(b.get("ir_path") or "").strip()
                    if not ir_path or not Path(ir_path).is_file():
                        ir_path = _ap._parse_cached(
                            b.get("dxf", ""), b.get("dxf_lum"), ceil_h)["ir_path"]
                    r = _ap._registry_call("dialux.inputs", {"ir": ir_path, "out_dir": str(art_dir)})
                except Exception as e:
                    return self._json(_ap._fail("bad_request", str(e)[-500:]))
                artifacts = [{"key": "stf", "path": r["stf"],
                              "source": "input", "step": "inputs"}] if r.get("stf") else []
                snap = _ap._note_action(
                    run_id,
                    stage="inputs_ready",
                    artifacts=artifacts,
                    details={"inputs": {"stf": r.get("stf"), "models": r.get("models"),
                                        "furniture_dir": r.get("furniture_dir"),
                                        "plan_reuse": plan_copy}},
                    receipt={"action": "inputs", "ok": True,
                             "detail": f"STF + {r.get('models', 0)} 个模型"})
                return self._json({**r, "ok": True, "run_id": run_id,
                                   "manifest_stage": snap["stage"]})

            if self.path == "/api/lampgate/search":         # 在线灯具网关：检索（本地 / ieslibrary / exa）
                return self._json(app_lampgate.search(b))

            if self.path == "/api/lampgate/fetch":          # 在线灯具网关：按需取件（缓存 + 白名单 + 预算）
                return self._json(app_lampgate.fetch(b))

            if self.path == "/api/lamps":                    # 灯库清单（POST：筛选参数走 body）
                return self._json(_ap._lamp_catalog(b))

            if self.path == "/api/lamps/map":                # 图纸灯位 ↔ 型号：能定就给方案，歧义就 ask
                return self._json(_ap._lamp_mapping(b))

            if self.path == "/api/lamps/verify":             # 身份闸：核对记录里那份 IES 还在不在、是不是同一份
                return self._json(app_lampgate.verify(b, _ap._verify_ies_fingerprint))

            if self.path == "/api/lamps/select":             # 多选 → 候选清单（不是选灯快照）
                return self._json(_ap._lamp_candidates(b))

            if self.path == "/api/lamps/recommend":          # v0.13.0 一键快速选灯（多组灯位组合推荐 Top-3）
                code, payload = _ap._lamp_recommend(b)
                return self._json(payload, code)

            if self.path == "/api/furniture/match":          # v0.13.0 结合家具库 494 条实测包围盒匹配类别与高度
                code, payload = _ap._furniture_match(b)
                return self._json(payload, code)

            if self.path == "/api/report":
                if not b.get("pdf"):
                    return self._json(_ap._fail("missing_pdf", "缺少 pdf 路径"), 400)
                run_id = _ap._ensure_run(b, kind="report")
                rpt_dir = _ap._run_artifact_dir(run_id)
                rep = _ap.core.extract_report(b["pdf"], rpt_dir / "report.html", rpt_dir / "report.json")
                if rep.get("ok"):                             # 表无同形动作（抽数 ≠ 组装报告）：回执在端点层补
                    rep["state"] = {"fields": len(rep.get("values") or {})}
                    rep["evidence"] = {"inputs": {"pdf": b["pdf"]},
                                       "artifacts": {"html": rep.get("html"),
                                                     "json": str(rpt_dir / "report.json")}}
                    try:
                        manifest = _ap._workflow().status(run_id)
                    except (KeyError, ValueError):
                        manifest = None
                    rep["estimate"], rep["actual"] = _ap._report_split(
                        rep.get("values") or {}, manifest)
                    rep["criteria"] = _ap._criteria_payload()["criteria"]
                    # values 原样保留：旧界面直接读 avg_lx，不许因为分轨就把它搬走
                artifacts = []
                report_json = rpt_dir / "report.json"
                if rep.get("ok") and report_json.is_file():
                    artifacts.append({"key": "report_json", "path": str(report_json),
                                      "source": "report", "step": "report"})
                snap = _ap._note_action(
                    run_id,
                    artifacts=artifacts,
                    details={"report": {"fields": len(rep.get("values") or {})}},
                    receipt={"action": "report", "ok": bool(rep.get("ok")),
                             "detail": f"{len(rep.get('values') or {})} 个字段"})
                rep["run_id"] = run_id
                rep["manifest_stage"] = snap["stage"]
                if not rep.get("ok"):
                    # 失败也要是结构化回执：code 给脚本断言，message 给人看。
                    return self._json(_ap._fail(str(rep.get("code") or "report.failed"),
                                            str(rep.get("message") or rep.get("error") or "抽数失败"),
                                            run_id=run_id), 400)
                return self._json(rep)

            if self.path == "/api/deliver":                    # 交付包：一个 zip + 缺件清单
                try:
                    return self._json(_ap._build_delivery(
                        str(b.get("run_id") or ""), b.get("evo"), b.get("pdf"),
                        str(b.get("note") or "")))
                except Exception as e:  # noqa: BLE001 - 打包失败要落到回执，不甩堆栈给界面
                    return self._json(_ap._fail("bad_request", f"打包失败：{e}"[-300:]), 500)

            if self.path == "/api/evo/inspect":               # D2-A .evo 容器 STEP 毫秒级快检
                evo_path = str(b.get("evo") or "").strip()
                rid = str(b.get("run_id") or "").strip()
                if not evo_path and rid:
                    cand_evo = _ap._run_artifact_file(rid, "room.evo")
                    if cand_evo.is_file():
                        evo_path = str(cand_evo)
                if not evo_path:
                    return self._json(_ap._fail("missing_evo", "缺少 evo 工程路径"), 400)
                exp_count = b.get("expected_count")
                exp_stf = None
                if rid:
                    try:
                        man = _ap._workflow().status(rid)
                    except (KeyError, ValueError):
                        man = None
                    if exp_count is None and man:
                        sel = man.get("selection") or {}
                        exp_count = sel.get("total_count")
                        if exp_count is None and sel.get("items"):
                            exp_count = sum(int(i.get("count") or 0) for i in sel["items"])
                    stf_cand = _ap._run_artifact_file(rid, "room.stf")
                    if stf_cand.is_file():
                        exp_stf = stf_cand
                res = _ap.core.inspect_evo_fast(
                    evo_path,
                    expected_count=int(exp_count) if exp_count is not None else None,
                    expected_stf_path=exp_stf,
                    require_real_products=bool(b.get("require_real_products", False)),
                )
                if res.get("ok"):
                    res["scene_routing"] = _ap._scene_routing_from_evo(res)
                return self._json(res, 200 if res.get("ok") else 400)

            if self.path == "/api/eval_plan":                 # Task 2.1：评估口径三态路由 + UGR 坐席点 + 全室网格
                rid = str(b.get("run_id") or "").strip()
                ir_path = str(b.get("ir") or "").strip()
                if not ir_path and rid:
                    cand_ir = _ap._run_artifact_file(rid, "ir.json")
                    if cand_ir.is_file():
                        ir_path = str(cand_ir)
                if not ir_path:
                    return self._json(_ap._fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）"), 400)
                if not Path(ir_path).expanduser().is_file():
                    return self._json(_ap._fail("missing_ir", f"找不到 IR 文件：{ir_path}"), 400)
                run_id = _ap._ensure_run(b, kind="eval_plan")
                out_path = _ap._run_artifact_dir(run_id) / "eval_plan.json"
                res = _ap.core.build_eval_plan(
                    ir_path,
                    out_path,
                    answers=b.get("answers") if isinstance(b.get("answers"), dict) else None,
                    resolve_unanswered=b.get("resolve_unanswered"),
                    room_type=b.get("room_type"),
                )
                if not res.get("ok"):
                    return self._json(_ap._fail(str(res.get("code") or "eval_plan_failed"),
                                            str(res.get("error") or "评估计划生成失败"), run_id=run_id), 400)
                snap = _ap._note_action(
                    run_id,
                    artifacts=[{"key": "eval_plan", "path": str(out_path),
                                "source": "input", "step": "eval_plan"}],
                    details={"eval_plan": res["plan"]["summary"]},
                    receipt={"action": "eval_plan", "ok": True,
                             "detail": (f"面 {res['plan']['summary']['surface_count']} / "
                                        f"点 {res['plan']['summary']['point_count']} / "
                                        f"问 {res['plan']['summary']['ask_count']}")},
                )
                return self._json({
                    "ok": True,
                    "run_id": run_id,
                    "manifest_stage": snap["stage"],
                    "path": str(out_path),
                    "plan": res["plan"],
                })

            if self.path == "/api/handoff/export":            # Task 3.3：一键导出标准交接 ZIP（含 task.md + manifest_sha256）
                try:
                    code, payload = _ap._handoff_export(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_ap._fail("handoff_export_failed", f"交接包导出失败：{exc}"[-300:]), 500)

            if self.path == "/api/handoff/ingest":            # Task 3.3：外部复算 .evo/.pdf 拖回验收入库
                try:
                    code, payload = _ap._handoff_ingest(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_ap._fail("handoff_ingest_failed", f"外部成果入库失败：{exc}"[-300:]), 500)

            if self.path == "/api/interior/merge":            # Task 2.4：补充室内构件与分区挂高 Z 合并
                try:
                    code, payload = _ap._interior_merge(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_ap._fail("interior_merge_failed", f"室内语境合并失败：{exc}"[-300:]), 500)

            if self.path == "/api/photometry/evaluate":      # Task 6.1：A1 进程内 IES 评估与等照度图
                try:
                    code, payload = _ap._photometry_evaluate(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_ap._fail("photometry_eval_failed", f"光度预估失败：{exc}"[-300:]), 500)

            if self.path == "/api/photometry/dimming":       # Task 6.1B：DALI 调光线性优化
                try:
                    code, payload = _ap._photometry_dimming(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_ap._fail("photometry_dimming_failed", f"DALI 调光优化失败：{exc}"[-300:]), 500)

            if self.path == "/api/compare":                  # Task 6.3：多方案并排指标对比
                try:
                    code, payload = _ap._compare_variants_http(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_ap._fail("compare_failed", f"方案对比失败：{exc}"[-300:]), 500)

            if self.path == "/api/group/preflight":           # 按当前填的路径体检每一步（只读、不起任务）
                import group as G
                facts, details = _ap._group_facts(b)
                rows = []
                for a in G.ACTIONS:
                    pf = G.preflight(a, facts, details)
                    rows.append({"id": a.id, "label": a.label, "ok": pf["ok"],
                                 "checks": pf["checks"],
                                 "hint": "" if pf["ok"] else G.describe_missing(a, pf["missing"])})
                return self._json({
                    "ok": True,
                    "facts": [G.verdict(k, v, details.get(k, "")) for k, v in facts.items()],
                    "actions": rows,
                })

            if self.path == "/api/group/run":                 # 从某一步起跑整组（切片，不是恢复）
                try:
                    run_id = _ap._start_group_job(b)
                except KeyError as e:
                    return self._json(_ap._fail("unknown_entry", str(e).strip("'\"")), 400)
                except RuntimeError as e:
                    return self._json(_ap._fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_ap._fail("missing_param", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path == "/api/real/readout":              # 算完读数：计算 → 导出 PDF → 抽数
                try:
                    run_id = _ap._start_readout_job(b)
                except RuntimeError as e:
                    return self._json(_ap._fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_ap._fail("missing_param", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path == "/api/real/replace_from_plan":   # 按方案换型：一次型号一次
                try:
                    run_id = _ap._start_plan_job(b)
                except RuntimeError as e:
                    return self._json(_ap._fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_ap._fail("missing_plan", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path == "/api/real/setup_scene":         # v0.13.0 场景分流：有家具跳过，无则 STF 建房+自动装填家具
                try:
                    run_id = _ap._start_scene_job(b)
                except RuntimeError as e:
                    return self._json(_ap._fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_ap._fail("missing_param", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path.startswith("/api/real/"):            # 真机动作：异步起，轮询 /api/job/<run_id>
                raw = self.path.split("?", 1)[0]
                name = raw[len("/api/real/"):]
                if not name or "/" in name:
                    self.send_error(404)
                    return
                try:
                    run_id = _ap._start_real_job(name, b)
                except KeyError as e:
                    return self._json(_ap._fail("unknown_action", str(e).strip("'\"")), 404)
                except _ap._IdentityError as e:
                    # 身份链拒绝：与「缺参数」不是一回事，单独给 code 便于脚本断言。
                    return self._json(_ap._fail("fingerprint_rejected", str(e)), 409)
                except RuntimeError as e:
                    return self._json(_ap._fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_ap._fail("missing_param", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path == "/api/all":
                if not b.get("dxf"):
                    return self._json(_ap._fail("missing_dxf", "缺少 dxf 路径"), 400)
                ceil_h = _ap._resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_ap._fail("missing_ceiling_height", _ap.MISSING_CEIL_ERROR), 400)
                # 和分步动作走同一条链：解析走缓存（同一张图不解析第二遍），
                # 产物落清单，回执带 run_id / manifest_stage。以前这里是第四条并行链。
                steps = _ap._registry_steps()
                seen: dict = {}

                def _parse_for_all(*, dxf, dxf_lum, out, ceil_h):  # noqa: ARG001
                    got = _ap._parse_cached(str(dxf), dxf_lum, ceil_h)
                    seen["ir"] = got.get("ir_path")
                    return got

                steps["parse"] = _parse_for_all
                run_id = _ap._ensure_run(b, kind="all")
                out_dir = _ap._run_artifact_dir(run_id)
                res = _ap.core.run_all(b["dxf"], b.get("dxf_lum"), b.get("pdf"), out_dir,
                                   ceil_h, steps=steps)
                try:
                    arts = []
                    if seen.get("ir"):
                        arts.append({"key": "ir", "path": str(seen["ir"]),
                                     "source": "input", "step": "parse"})
                    for key, rel, step, src_kind in (
                            ("overlay_svg", "overlay.svg", "overlay", "other"),
                            ("report_json", "report.json", "report", "report")):
                        if (out_dir / rel).is_file():
                            arts.append({"key": key, "path": str(out_dir / rel),
                                         "source": src_kind, "step": step})
                    snap = _ap._note_action(
                        run_id,
                        stage="inputs_ready" if res.get("ok") else None,
                        artifacts=arts,
                        details={"all": {"ok": bool(res.get("ok"))}},
                        receipt={"action": "all", "ok": bool(res.get("ok")),
                                 "detail": "一条龙完成" if res.get("ok")
                                 else str(res.get("error") or "")[:200]})
                    res["run_id"] = run_id
                    res["manifest_stage"] = snap["stage"]
                except Exception as exc:  # noqa: BLE001 - 一条龙已经跑完，落账失败不能反手判死
                    print(f"[all] manifest update failed: {exc}", flush=True)
                return self._json(res)

            if self.path == "/api/run":                         # 起一条真流水线：解析先异步跑，立刻返回 run_id
                if not b.get("dxf"):
                    return self._json(_ap._fail("missing_dxf", "缺少 dxf 路径"), 400)
                dxf_lum = str(b.get("dxf_lum") or "").strip() or None
                try:
                    ceil_h = _ap._resolve_ceil(b)
                    if ceil_h is None:
                        return self._json(_ap._fail("missing_ceiling_height", _ap.MISSING_CEIL_ERROR), 400)
                    cfg = _ap._run_parse_config(ceil_h)
                    if dxf_lum:
                        # 有灯具图就不能走 start_parse：那条链只吃一张图，run 的解析
                        # 会少掉「识别到家具/灯位」两项，同一张图两个分母。
                        # 这里只建运行，解析交给下面那个线程（走 IR 缓存）。
                        run_id = _ap._ensure_run(b, kind="dxf")
                    else:
                        run_id = _ap._workflow().start_parse("default", b["dxf"], config=cfg)
                except Exception as e:                      # 入口校验失败当场说清楚
                    return self._json(_ap._fail("bad_request", str(e)[-400:]))
                room_type = str(b.get("room_type") or "") or _ap._sample_room_type(b["dxf"])
                _ap.threading.Thread(
                    target=_ap._run_pipeline_after_parse, args=(run_id,),
                    kwargs={"flux": float(b.get("flux") or 3000.0),
                            "target_lux": float(b.get("target_lux") or 300.0),
                            "room_type": room_type,
                            "dxf_lum": dxf_lum, "dxf": b["dxf"],
                            "ceil_h": ceil_h},
                    daemon=True, name=f"optiflow-run-{run_id}").start()
                # 兼容旧界面：它仍只认 job_id，轮询 /api/job/<id>。把 run_id 同时
                # 当 job_id 返回，/api/job 路由看到 run- 前缀会转到工作流快照。
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "queued", "rooms": 0})

            if self.path.startswith("/api/workflows/") and self.path.endswith("/confirm"):
                # 人工确认入口：五阶段界面点「核对无误」走这里。
                # 自动确认（/api/run）与人工确认会争同一个 run；confirm 的
                # allow_existing 只给自动线程用，人工这条走默认严格语义，
                # 已确认过再改内容要开新运行（下游产物绑的是旧确认）。
                run_id = [p for p in self.path.split("/") if p][2]
                payload = b.get("confirmations") or {}
                if not isinstance(payload, dict):
                    return self._json(_ap._fail("bad_request", "confirmations 必须是对象"), 400)
                try:
                    payload = {**payload, "confirmation_mode": "manual"}
                    snap = _ap._workflow().confirm(run_id, payload)
                    return self._json({"ok": True, **snap})
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_ap._fail("conflict", str(e)), 409)

            if self.path.startswith("/api/workflows/") and self.path.endswith("/cancel"):
                run_id = [p for p in self.path.split("/") if p][2]
                try:
                    snap = _ap._workflow().status(run_id)
                    job_id = (snap.get("details") or {}).get("job_id")
                    _ap._workflow().cancel(run_id)
                    if job_id:
                        try:
                            _ap._platform().cancel(str(job_id))
                        except KeyError:
                            pass
                    return self._json({"ok": True, **_ap._run_snapshot(run_id)})
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)

            if self.path.startswith("/api/workflows/") and self.path.endswith("/resume"):
                run_id = [p for p in self.path.split("/") if p][2]
                try:
                    code, payload = _ap._resume_workflow(run_id, b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_ap._fail("resume_failed", f"断点续跑失败：{exc}"[-300:]), 500)

            if self.path == "/api/job/cancel":                 # 停止按钮走这里
                job_id = str(b.get("job_id") or "")
                real = _ap._REAL_JOBS.get(job_id)
                if real is not None and real.get("status") == "running":
                    import app_real
                    with _ap._REAL_LOCK:
                        real["cancel_requested"] = True
                        real["message"] = "取消中：已请求，等当前步骤收尾"
                    app_real.cancel_active()
                    return self._json({"ok": True, **_ap._real_job_snapshot(job_id)})
                if job_id.startswith("run-"):
                    try:
                        snap = _ap._workflow().status(job_id)
                        child = (snap.get("details") or {}).get("job_id")
                        _ap._workflow().cancel(job_id)
                        if child:
                            try:
                                _ap._platform().cancel(str(child))
                            except KeyError:
                                pass
                        return self._json({"ok": True, **_ap._run_snapshot(job_id)})
                    except KeyError as e:
                        return self._json(_ap._fail("not_found", str(e)), 404)
                try:
                    return self._json({"ok": True, **_ap._platform().cancel(job_id)})
                except KeyError as e:
                    return self._json(_ap._fail("not_found", str(e)), 404)

            self.send_error(404)
        except Exception as e:                                  # 任何异常都回 JSON，不给裸 500
            self._json(_ap._fail("internal_error", f"{type(e).__name__}: {e}"), 500)
