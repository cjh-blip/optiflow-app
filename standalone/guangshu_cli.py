# -*- coding: utf-8 -*-
"""光枢（Guangshu）AI-Native 命令行入口（纯 JSON 输出 + 标准 MCP stdio + 端到端流水线）。

用法：
  python standalone/guangshu_cli.py describe
  python standalone/guangshu_cli.py overview
  python standalone/guangshu_cli.py proposals [--status pending]
  python standalone/guangshu_cli.py call <action> [--params-json '{}'] [--params-file path]
  python standalone/guangshu_cli.py run-pipeline --ir <ir.json> --ies <file.ies> --out-dir <dir> [选项]
  python standalone/guangshu_cli.py mcp [--transport stdio]
"""
from __future__ import annotations

import argparse
import collections
import copy
import datetime
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import core  # noqa: E402
from version import VERSION as APP_VERSION  # noqa: E402

_REAL_ACTION_DEFAULT = Path(r"D:\dev\dialux-compiler\scripts\real_action.py")
_COMPILER_ROOT_DEFAULT = Path(r"D:\dev\dialux-compiler")
_SHARED_STF_SYMBOL = "GS_SRC_SHARED_LUMINAIRE"
_TRUTHY = ("1", "true", "yes", "on")


def _data_root() -> Path:
    env_home = (os.environ.get("GUANGSHU_HOME") or "").strip()
    return Path(env_home).expanduser() if env_home else Path(core.BASE)


def _safe_read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _print_json(data: Any) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _ensure_platform() -> None:
    os.environ.setdefault("GUANGSHU_HOME", str(_data_root()))
    core._ensure_optiflow_summary()
    if os.environ.get("GUANGSHU_MCP_PLATFORM_ONLY", "").strip().lower() in _TRUTHY:
        return
    for mod_name in ("app_commands", "app_real"):
        try:
            __import__(mod_name)
        except Exception as exc:  # noqa: BLE001 - 缺依赖降级，不阻断 CLI
            print(f"[guangshu_cli] 跳过壳侧动作 {mod_name}: {type(exc).__name__}: {exc}", file=sys.stderr)


def _cmd_describe() -> dict[str, Any]:
    _ensure_platform()
    from optiflow.ai_connect import build_ai_connect_payload

    payload = build_ai_connect_payload()
    return {
        "ok": True,
        "product": "guangshu",
        "version": APP_VERSION,
        "data_root": str(_data_root()),
        "approval_policy": "PROPOSE_ONLY",
        "cli_commands": ["describe", "overview", "proposals", "call", "run-pipeline", "mcp"],
        **payload,
    }


def _load_projects_overview(base: Path, runs: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]], dict[str, str]]:
    run_pid_map: dict[str, str] = {}
    counts: dict[str, int] = {}
    for r in runs:
        rid = str(r.get("run_id") or "")
        if not rid:
            continue
        meta = _safe_read_json(base / "runs" / rid / "artifacts" / "agent_meta.json")
        pid = str((meta or {}).get("project_id") or "default").strip() if isinstance(meta, dict) else "default"
        pid = pid or "default"
        run_pid_map[rid] = pid
        counts[pid] = counts.get(pid, 0) + 1

    raw = _safe_read_json(base / "agent_projects.json")
    projects: list[dict[str, Any]] = []
    seen: set[str] = set()
    if isinstance(raw, dict) and isinstance(raw.get("projects"), list):
        for item in raw["projects"]:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("id") or "").strip()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            projects.append({
                "id": pid,
                "name": str(item.get("name") or ("默认工程" if pid == "default" else pid)),
                "created_at": item.get("created_at"),
                "run_count": counts.get(pid, 0),
            })
    if "default" not in seen:
        projects.insert(0, {"id": "default", "name": "默认工程", "created_at": None, "run_count": counts.get("default", 0)})
        seen.add("default")
    active = str((raw or {}).get("active_project_id") or "default").strip() if isinstance(raw, dict) else "default"
    if active not in seen:
        active = "default"
    return active, projects, run_pid_map


def _cmd_overview() -> dict[str, Any]:
    _ensure_platform()
    from optiflow.proposals import ProposalStore
    from optiflow.run_manifest import ManifestStore

    base = _data_root()
    runs = [m.to_dict() for m in ManifestStore(base).list()]
    active_pid, projects, run_pid_map = _load_projects_overview(base, runs)
    store = ProposalStore(base)
    pending = store.list_proposals(status="pending")
    recent_runs = [
        {
            "run_id": str(r.get("run_id") or ""),
            "project_id": run_pid_map.get(str(r.get("run_id") or ""), "default"),
            "stage": r.get("stage"),
            "created_at": r.get("created_at"),
            "updated_at": r.get("updated_at"),
            "title": str(((r.get("input") or {}).get("filename")) or r.get("run_id") or ""),
        }
        for r in runs[:20]
        if r.get("run_id")
    ]
    return {
        "ok": True,
        "product": "guangshu",
        "version": APP_VERSION,
        "data_root": str(base),
        "active_project_id": active_pid,
        "projects": projects,
        "runs_count": len(runs),
        "recent_runs": recent_runs,
        "pending_proposals_count": len(pending),
        "pending_proposals": pending,
        "slots_count": len(store.list_slots()),
    }


def _cmd_proposals(status: str, slot_key: str | None, room_id: str | None) -> dict[str, Any]:
    _ensure_platform()
    from optiflow.proposals import ProposalStore

    base = _data_root()
    store = ProposalStore(base)
    eff_status = None if status == "all" else status
    items = store.list_proposals(status=eff_status, slot_key=slot_key or None, room_id=room_id or None)
    return {
        "ok": True,
        "data_root": str(base),
        "status": status,
        "count": len(items),
        "proposals": items,
        "slots": store.list_slots(),
    }


def _cmd_call(action: str, params_json: str, params_file: str) -> dict[str, Any]:
    _ensure_platform()
    from optiflow.commands import call as cmd_call

    if params_file:
        params = json.loads(Path(params_file).read_text(encoding="utf-8"))
    else:
        params = json.loads(params_json or "{}")
    if not isinstance(params, dict):
        raise ValueError("参数必须是 JSON 对象")
    result = cmd_call(action, params)
    if isinstance(result, dict):
        return result
    return {"ok": True, "action": action, "result": result}


def _inspect_evo_counts(evo_path: Path) -> dict[str, Any] | None:
    if not evo_path.is_file():
        return None
    try:
        with zipfile.ZipFile(evo_path) as z:
            raw = z.read("Project/ProjectData/ProjectData.dat").decode("utf-8-sig", "replace")
        types = collections.Counter(re.findall(r"=\s*([A-Za-z_]+)\s*\(", raw))
        st = evo_path.stat()
        return {
            "elements": int(types.get("LuminaireElement", 0)),
            "prototypes": int(types.get("LuminairePrototype", 0)),
            "size_bytes": int(st.st_size),
            "mtime": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(),
            "mtime_ts": float(st.st_mtime),
        }
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


def _run_real_action(action: str, params: dict[str, Any], params_file: Path, real_action_py: Path) -> dict[str, Any]:
    params_file.write_text(json.dumps(params, ensure_ascii=False, indent=2), encoding="utf-8")
    t0 = time.monotonic()
    cmd = [sys.executable, str(real_action_py), action, "--params-file", str(params_file)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **core.NO_WINDOW)
    elapsed = round(time.monotonic() - t0, 2)
    steps: list[dict[str, Any]] = []
    receipt: dict[str, Any] = {}
    for raw in (proc.stdout or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("type") == "step":
            steps.append(obj)
        elif obj.get("type") == "receipt":
            receipt = obj
    if not receipt:
        receipt = {"type": "receipt", "ok": proc.returncode == 0, "action": action, "data": {}, "err": (proc.stderr or "").strip()[:500]}
    return {
        "action": action,
        "returncode": int(proc.returncode),
        "elapsed_s": elapsed,
        "steps_count": len(steps),
        "receipt": receipt,
    }


def _render_pdf_key_pages(pdf_path: Path, out_dir: Path) -> list[dict[str, str]]:
    images: list[dict[str, str]] = []
    try:
        import fitz  # type: ignore
    except ImportError:
        return images
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf_path))
    try:
        for i, page in enumerate(doc, 1):
            txt = page.get_text()
            if any(k in txt for k in ("摘要", "工作面", "灯具位置图")):
                target = out_dir / f"page_{i:02d}.png"
                pix = page.get_pixmap(dpi=135, alpha=False)
                pix.save(str(target))
                caption = f"DIALux 报表第 {i} 页"
                if "摘要" in txt:
                    caption = f"DIALux 摘要页（第 {i} 页）"
                elif "灯具位置图" in txt:
                    caption = f"灯具位置图（第 {i} 页）"
                elif "工作面" in txt:
                    caption = f"工作面等照度分布（第 {i} 页）"
                images.append({"path": str(target), "caption": caption})
                if len(images) >= 4:
                    break
    finally:
        doc.close()
    return images


def _run_pipeline(
    *,
    ir_path: Path,
    ies_path: Path,
    out_dir: Path,
    prototype_name: str = "",
    project_name: str = "",
    skip_furniture: bool = False,
    reuse_pid: int = 0,
    calc_timeout: int = 300,
    real_action_py: Path = _REAL_ACTION_DEFAULT,
    compiler_root: Path = _COMPILER_ROOT_DEFAULT,
    action_runner: Any = None,
) -> dict[str, Any]:
    _ensure_platform()
    if str(compiler_root) not in sys.path:
        sys.path.insert(0, str(compiler_root))
    from optiflow.commands import call as cmd_call
    from optiflow.furniture_catalog import plan_furniture_from_ir
    from src.exporter.stf import write_stf
    from src.validator import validate_ir

    out_dir.mkdir(parents=True, exist_ok=True)
    ir = json.loads(ir_path.read_text(encoding="utf-8"))
    proj_name = str(project_name or (ir.get("project") or {}).get("name") or ir_path.stem).strip()
    proto_name = str(prototype_name or ies_path.stem).strip()
    runner = action_runner or (lambda act, params, pf: _run_real_action(act, params, pf, real_action_py))
    log: list[dict[str, Any]] = []

    # 1. Validate IR & normalize luminaires to one shared prototype for 1-shot batch swap
    violations = validate_ir(ir)
    errors = [v for v in violations if v.get("severity") == "ERROR"]
    if errors:
        raise ValueError(f"IR 校验未通过: {errors}")

    ir_stf = copy.deepcopy(ir)
    lums = [lum for st in ir_stf.get("storeys") or [] for sp in st.get("spaces") or [] for lum in sp.get("luminaires") or []]
    if not lums:
        raise ValueError("IR 中没有任何灯具记录，无法执行端到端建房换灯")
    orig_symbols = {str(lum.get("symbol") or "") for lum in lums}
    shared_sym = next(iter(orig_symbols)) if len(orig_symbols) == 1 and next(iter(orig_symbols)) else _SHARED_STF_SYMBOL
    for lum in lums:
        lum["symbol"] = shared_sym

    stf_path = out_dir / f"{proj_name}.stf"
    write_stf(ir_stf, stf_path, project_name=proj_name, close_polygon=True, encoding="gbk")

    # 2. Plan 3D furniture
    furn_plan = plan_furniture_from_ir(ir)
    furn_path = out_dir / f"{proj_name}_家具3D清单.json"
    furn_path.write_text(json.dumps(furn_plan, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3. Launch DIALux via WMI (unless --reuse-pid provided)
    pid = int(reuse_pid or 0)
    if pid <= 0:
        res_launch = runner("launch_dialux", {}, out_dir / "_pipe_1_launch.json")
        log.append(res_launch)
        if not res_launch["receipt"].get("ok"):
            return {"ok": False, "failed_step": "launch_dialux", "log": log}
        pid = int((res_launch["receipt"].get("data") or {}).get("pid") or 0)

    # 4. Import STF -> <project_name>.evo
    res_stf = runner("import_stf", {"stf": str(stf_path), "target_pid": pid}, out_dir / "_pipe_2_import_stf.json")
    log.append(res_stf)
    if not res_stf["receipt"].get("ok"):
        return {"ok": False, "failed_step": "import_stf", "pid": pid, "log": log}
    evo_path = stf_path.with_suffix(".evo")
    evo_after_stf = _inspect_evo_counts(evo_path)

    # 5. Batch replace placeholder prototype with real IES
    res_rep = runner(
        "replace_luminaires",
        {
            "ies": str(ies_path),
            "source_prototype": shared_sym,
            "source_count": len(lums),
            "source_ordinal": 1,
            "prototype_name": proto_name,
            "scope": "all",
        },
        out_dir / "_pipe_3_replace.json",
    )
    log.append(res_rep)
    if not res_rep["receipt"].get("ok"):
        return {"ok": False, "failed_step": "replace_luminaires", "pid": pid, "evo_after_stf": evo_after_stf, "log": log}
    evo_after_rep = _inspect_evo_counts(evo_path)

    # 6. Place 3D furniture batch (optional)
    furn_summary: dict[str, Any] = {"skipped": True}
    furn_items = furn_plan.get("items") or []
    if not skip_furniture and furn_items:
        res_furn = runner(
            "place_furniture",
            {"items": furn_items, "target_pid": pid, "save": True},
            out_dir / "_pipe_4_furniture.json",
        )
        log.append(res_furn)
        furn_summary = res_furn["receipt"].get("data") or {"ok": False, "err": res_furn["receipt"].get("err")}

    # 7. Calculate with SaveAfter
    evo_before_calc = _inspect_evo_counts(evo_path)
    res_calc = runner(
        "calculate",
        {"target_pid": pid, "timeout_s": int(calc_timeout), "save_after": True},
        out_dir / "_pipe_5_calculate.json",
    )
    log.append(res_calc)
    if not res_calc["receipt"].get("ok"):
        return {"ok": False, "failed_step": "calculate", "pid": pid, "furniture": furn_summary, "log": log}
    evo_after_calc = _inspect_evo_counts(evo_path)
    evo_saved_after_calc = bool(
        evo_before_calc and evo_after_calc and evo_after_calc["mtime_ts"] > evo_before_calc["mtime_ts"]
    )

    # 8. Export official PDF report
    pdf_path = out_dir / f"{proj_name}_DIALux报告.pdf"
    res_pdf = runner(
        "export_report",
        {"pdf": str(pdf_path), "mode": "auto", "render_full": True, "target_pid": pid},
        out_dir / "_pipe_6_report.json",
    )
    log.append(res_pdf)
    if not res_pdf["receipt"].get("ok"):
        return {"ok": False, "failed_step": "export_report", "pid": pid, "furniture": furn_summary, "log": log}

    # 9. Render key PDF pages & assemble Chinese report
    images = _render_pdf_key_pages(pdf_path, out_dir / "report_pages") if pdf_path.is_file() else []
    report_res = cmd_call(
        "report.assemble_from_pdf",
        {"report_pdf": str(pdf_path), "project_name": proj_name, "images": images},
    )
    md_path = out_dir / f"{proj_name}_照明设计报告.md"
    if isinstance(report_res, dict) and report_res.get("markdown"):
        md_path.write_text(str(report_res["markdown"]), encoding="utf-8")

    summary = {
        "ok": True,
        "project_name": proj_name,
        "pid": pid,
        "shared_stf_symbol": shared_sym,
        "luminaire_count": len(lums),
        "stf_path": str(stf_path),
        "evo_path": str(evo_path),
        "pdf_path": str(pdf_path),
        "report_md_path": str(md_path),
        "report_images_count": len(images),
        "evo_after_stf": evo_after_stf,
        "evo_after_replace": evo_after_rep,
        "evo_after_calc": evo_after_calc,
        "evo_saved_after_calc": evo_saved_after_calc,
        "furniture": furn_summary,
        "log": log,
    }
    receipt_path = out_dir / f"{proj_name}_pipeline_receipt.json"
    receipt_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    summary["receipt_path"] = str(receipt_path)
    return summary


def _cmd_mcp(transport: str, self_check: bool) -> int:
    _ensure_platform()
    if transport != "stdio":
        print(
            json.dumps(
                {"ok": False, "code": "unsupported_transport", "error": f"当前仅支持 stdio 传输：{transport}"},
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2
    from optiflow import mcp as optiflow_mcp

    argv = ["--self-check"] if self_check else []
    return int(optiflow_mcp.main(argv))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="guangshu",
        description="光枢（Guangshu）AI-Native 照明设计工作台命令行入口（机器可读 JSON 输出）",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("describe", help="输出光枢全部命令目录（含 dialux.real 真机动作）、MCP 配置与安全审批边界")
    sub.add_parser("overview", help="输出工程项目、近期运行与待审批提案概览")

    p_props = sub.add_parser("proposals", help="列出 PROPOSE_ONLY 提案队列与槽位状态")
    p_props.add_argument(
        "--status",
        default="pending",
        choices=["pending", "accepted", "rejected", "stale", "undone", "all"],
        help="按提案状态过滤（默认 pending）",
    )
    p_props.add_argument("--slot-key", default=None, help="按槽位键过滤")
    p_props.add_argument("--room-id", default=None, help="按房间名过滤")

    p_call = sub.add_parser("call", help="调用任意已登记命令（平台 / 壳侧 / dialux.real.*）")
    p_call.add_argument("action", help="命令 id（例如 service.capabilities）")
    p_call.add_argument("--params-json", default="{}", help="JSON 参数对象")
    p_call.add_argument("--params-file", default="", help="UTF-8 JSON 参数文件路径")

    p_pipe = sub.add_parser("run-pipeline", help="从 IR + IES 一键跑完 DIALux 建模、家具、计算、PDF 与中文报告")
    p_pipe.add_argument("--ir", required=True, help="IR JSON 文件绝对路径")
    p_pipe.add_argument("--ies", required=True, help="真实 IES 文件绝对路径")
    p_pipe.add_argument("--out-dir", required=True, help="输出目录")
    p_pipe.add_argument("--prototype-name", default="", help="目标灯具原型名（默认取 IES 文件名）")
    p_pipe.add_argument("--project-name", default="", help="工程名（默认取 IR project.name）")
    p_pipe.add_argument("--skip-furniture", action="store_true", help="跳过 3D 家具装填")
    p_pipe.add_argument("--reuse-pid", type=int, default=0, help="复用已在运行的 DIALux PID")
    p_pipe.add_argument("--calc-timeout", type=int, default=300, help="计算超时时间（秒）")

    p_mcp = sub.add_parser("mcp", help="启动标准 MCP Server（默认 stdio）")
    p_mcp.add_argument("--transport", default="stdio", choices=["stdio"], help="MCP 传输协议（默认 stdio）")
    p_mcp.add_argument("--self-check", action="store_true", help="仅自检工具清单后退出")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "describe":
            _print_json(_cmd_describe())
            return 0
        if args.cmd == "overview":
            _print_json(_cmd_overview())
            return 0
        if args.cmd == "proposals":
            _print_json(_cmd_proposals(args.status, args.slot_key, args.room_id))
            return 0
        if args.cmd == "call":
            res = _cmd_call(args.action, args.params_json, args.params_file)
            _print_json(res)
            return 0 if not (isinstance(res, dict) and res.get("ok") is False) else 1
        if args.cmd == "run-pipeline":
            res = _run_pipeline(
                ir_path=Path(args.ir),
                ies_path=Path(args.ies),
                out_dir=Path(args.out_dir),
                prototype_name=args.prototype_name,
                project_name=args.project_name,
                skip_furniture=bool(args.skip_furniture),
                reuse_pid=int(args.reuse_pid),
                calc_timeout=int(args.calc_timeout),
            )
            _print_json(res)
            return 0 if res.get("ok") else 1
        if args.cmd == "mcp":
            return _cmd_mcp(args.transport, args.self_check)
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps({"ok": False, "error": str(exc), "type": type(exc).__name__}, ensure_ascii=False, indent=2),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
