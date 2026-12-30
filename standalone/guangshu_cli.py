# -*- coding: utf-8 -*-
"""光枢（Guangshu）AI-Native 命令行入口（纯 JSON 输出 + 标准 MCP stdio 启动）。

用法：
  python standalone/guangshu_cli.py describe
  python standalone/guangshu_cli.py overview
  python standalone/guangshu_cli.py proposals [--status pending]
  python standalone/guangshu_cli.py mcp [--transport stdio]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import core  # noqa: E402
from version import VERSION as APP_VERSION  # noqa: E402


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
        "cli_commands": ["describe", "overview", "proposals", "mcp"],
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

    sub.add_parser("describe", help="输出光枢全部命令目录（23+ 工具）、MCP 配置与安全审批边界")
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
