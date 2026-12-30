# -*- coding: utf-8 -*-
"""光枢桌面壳协作外壳集成（Phase 1–3 薄接线，严格复用 optiflow.* 单一真相源）。

路由：
- GET  / , /index.html                   ：注入 CSRF Token 并下发 HttpOnly; SameSite=Strict Cookie
- GET  /api/events                       ：events.jsonl → SSE 实时流
- GET  /api/runs/{run_id}/assets         ：列出运行隔离资产清单
- GET  /api/runs/{run_id}/assets/{key}   ：白名单内联下载（nosniff；SVG 附 CSP sandbox）
- GET  /api/proposals                    ：提案列表与槽位状态
- POST /api/proposals                    ：PROPOSE_ONLY 新建提案（201）
- POST /api/proposals/{id}/accept        ：人类审批接受（Cookie+CSRF，409 STALE_CONFLICT）
- POST /api/proposals/{id}/reject        ：人类审批拒绝（Cookie+CSRF）
- POST /api/proposals/undo               ：按槽位撤销回滚（Cookie+CSRF）
- GET  /api/collab/settings              ：人类审批保护的脱敏配置读取（绝不回传明文 api_key）
- GET  /api/ai-connect                   ：从 commands.py / mcp.py 实时派生的接入配置与工具目录
- POST /api/commands/call                ：只读命令免人类锁，非只读命令强制 Cookie+CSRF
"""
from __future__ import annotations

import inspect
import json
import mimetypes
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from app_ctx import _ap

_DISCONNECT_ERRORS = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError)
_SIMPLE_HOST_RE = re.compile(r"^(?:\[[0-9a-fA-F:]+\]|[A-Za-z0-9.\-]+)(?::\d{1,5})?$")
_SHUTDOWN_EVENT = threading.Event()
_LOCK = threading.RLock()

_STATE: dict[str, Any] = {
    "base": None,
    "event_bus": None,
    "asset_store": None,
    "proposals": None,
    "guard": None,
}

_CONTENT_TYPES = {
    ".svg": "image/svg+xml; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


def signal_shutdown() -> None:
    """唤醒所有挂起的 SSE 流以便服务优雅退出。"""
    _SHUTDOWN_EVENT.set()


def reset_shutdown_event() -> None:
    """供测试重启服务时复位退出事件。"""
    _SHUTDOWN_EVENT.clear()


def _ensure_optiflow() -> None:
    _ap.core._ensure_optiflow_summary()


def _guard():
    _ensure_optiflow()
    from optiflow.human_auth import HumanApprovalGuard

    with _LOCK:
        if _STATE["guard"] is None:
            _STATE["guard"] = HumanApprovalGuard()
        return _STATE["guard"]


def _stores():
    """按当前 _ap.BASE 返回 (event_bus, asset_store, proposals)；BASE 变更时自动重建。"""
    _ensure_optiflow()
    from optiflow.event_bus import EventBus
    from optiflow.proposals import ProposalStore
    from optiflow.run_assets import RunAssetStore

    base = Path(_ap.BASE).resolve()
    with _LOCK:
        if _STATE["base"] != base or _STATE["proposals"] is None:
            event_bus = None
            asset_store = None
            try:
                wf = _ap._workflow()
                if Path(wf.state_root).resolve() == base:
                    event_bus = getattr(wf, "events", None)
                    asset_store = getattr(wf, "assets", None)
            except Exception:  # noqa: BLE001 - 单测或轻量启动态可能未初始化 workflow
                pass
            _STATE["base"] = base
            _STATE["event_bus"] = event_bus if event_bus is not None else EventBus(base)
            _STATE["asset_store"] = asset_store if asset_store is not None else RunAssetStore(base)
            _STATE["proposals"] = ProposalStore(base)
        return _STATE["event_bus"], _STATE["asset_store"], _STATE["proposals"]


def _base_url(handler) -> str:
    host_hdr = (handler.headers.get("Host") or "").strip()
    if host_hdr and _SIMPLE_HOST_RE.match(host_hdr):
        return f"http://{host_hdr}"
    bound_host, bound_port = handler.server.server_address[:2]
    host_str = str(bound_host)
    if ":" in host_str and not host_str.startswith("["):
        host_str = f"[{host_str}]"
    return f"http://{host_str}:{bound_port}"


def _has_traversal_segment(segments: list[str]) -> bool:
    for seg in segments:
        decoded = unquote(seg)
        if not decoded or decoded in (".", ".."):
            return True
        if "/" in decoded or "\\" in decoded or ":" in decoded or "\x00" in decoded:
            return True
        if ".." in Path(decoded).parts:
            return True
    return False


def _parse_bool_flag(raw: str | None) -> bool:
    if raw is None:
        return False
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _parse_optional_int(raw: str | None, name: str) -> int | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return int(str(raw).strip())
    except ValueError as exc:
        raise ValueError(f"查询参数 {name} 必须是整数：{raw!r}") from exc


def _compute_diff_rows(current_state: dict[str, Any], proposal_patch: dict[str, Any]) -> list[dict[str, Any]]:
    """Build deterministic side-by-side diff rows between current official state and proposal patch."""
    cur = current_state if isinstance(current_state, dict) else {}
    pat = proposal_patch if isinstance(proposal_patch, dict) else {}
    keys = sorted(set(cur.keys()) | set(pat.keys()))
    rows: list[dict[str, Any]] = []
    for k in keys:
        c_val = cur.get(k)
        p_val = pat.get(k)
        if k in pat or c_val != p_val:
            rows.append({"field": str(k), "current": c_val, "proposed": p_val})
    return rows


def build_stale_conflict_payload(proposals, proposal_id: str, exc: Any) -> dict[str, Any]:
    """Assemble enriched HTTP 409 STALE_CONFLICT JSON payload with side-by-side diff_rows."""
    cur_state = getattr(exc, "current_state", None)
    if not isinstance(cur_state, dict):
        try:
            cur_state = (proposals.get_slot(exc.slot_key) or {}).get("official_state") or {}
        except Exception:  # noqa: BLE001
            cur_state = {}
    prop_patch = getattr(exc, "proposal_patch", None)
    if not isinstance(prop_patch, dict):
        try:
            prop_patch = (proposals.get_proposal(proposal_id) or {}).get("patch") or {}
        except Exception:  # noqa: BLE001
            prop_patch = {}
    diff_rows = getattr(exc, "diff_rows", None)
    if not isinstance(diff_rows, list):
        diff_rows = _compute_diff_rows(cur_state, prop_patch)
    payload: dict[str, Any] = {
        "ok": False,
        "code": "STALE_CONFLICT",
        "error": str(exc),
        "slot_key": exc.slot_key,
        "expected_rev": exc.expected_rev,
        "actual_rev": exc.actual_rev,
        "current_state": cur_state,
        "proposal_patch": prop_patch,
        "diff_rows": diff_rows,
    }
    for extra in ("base_checksum", "current_checksum"):
        val = getattr(exc, extra, None)
        if val is not None:
            payload[extra] = val
    return payload


def accept_proposal_compat(
    proposals,
    proposal_id: str,
    *,
    expected_base_rev: int | None = None,
    note: str = "",
    force_override: bool = False,
) -> dict[str, Any]:
    """Call ProposalStore.accept_proposal with force_override compatibility across platform snapshots."""
    sig = inspect.signature(proposals.accept_proposal)
    if "force_override" in sig.parameters:
        try:
            return proposals.accept_proposal(
                proposal_id,
                expected_base_rev=expected_base_rev,
                note=note,
                force_override=bool(force_override),
            )
        except ValueError:
            if not force_override:
                raise
    elif not force_override:
        return proposals.accept_proposal(
            proposal_id,
            expected_base_rev=expected_base_rev,
            note=note,
        )

    # Compatibility path for snapshots where ProposalStore lacks force_override or rejects stale re-accept
    with proposals._lock:
        if proposal_id not in proposals._data["proposals"]:
            raise KeyError(proposal_id)
        prop = proposals._data["proposals"][proposal_id]
        if prop.get("status") not in ("pending", "stale"):
            raise ValueError(f"Proposal {proposal_id} cannot be force-overridden (status={prop.get('status')})")
        slot_key = prop["slot_key"]
        slot = proposals._data["slots"].get(slot_key)
        actual_rev = int(slot["rev"]) if isinstance(slot, dict) else 0
        orig_status = prop.get("status")
        orig_base_rev = prop.get("base_rev")
        orig_base_rev_label = prop.get("base_rev_label")
        prop["status"] = "pending"
        prop["base_rev"] = actual_rev
        prop["base_rev_label"] = f"r{actual_rev}"
        try:
            res = proposals.accept_proposal(
                proposal_id,
                expected_base_rev=actual_rev,
                note=note or "force_override",
            )
        except Exception:
            prop["status"] = orig_status
            prop["base_rev"] = orig_base_rev
            prop["base_rev_label"] = orig_base_rev_label
            raise
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        stored = proposals._data["proposals"][proposal_id]
        stored["forced_override"] = True
        stored["overridden_from_rev"] = actual_rev
        stored["updated_at"] = now
        proposals._persist()
        if isinstance(res.get("proposal"), dict):
            res["proposal"]["forced_override"] = True
            res["proposal"]["overridden_from_rev"] = actual_rev
        res["forced_override"] = True
        res["overridden_from_rev"] = actual_rev
        return res


def _require_human_auth(handler) -> bool:
    """校验 HttpOnly Cookie + X-OptiFlow-Human-Token + 回环 Host/Origin/Referer。

    绝不读取或信任请求体中的 ``caller`` 字段。
    """
    ok, reason = _guard().verify_request(handler.headers)
    if not ok:
        handler._json(
            {
                "ok": False,
                "error": f"需要人类审批权限：{reason}",
                "code": "HUMAN_AUTH_REQUIRED",
            },
            401,
        )
        return False
    return True


_LEGACY_BACK_TO_V2_SNIPPET = (
    '<a id="gs-back-to-v2" href="/" '
    'style="position:fixed;top:10px;right:16px;z-index:99999;'
    'display:inline-flex;align-items:center;gap:6px;'
    'padding:7px 14px;border-radius:999px;background:#2563EB;color:#FFFFFF;'
    'font:600 12.5px/1.2 -apple-system,BlinkMacSystemFont,Segoe UI,PingFang SC,Microsoft YaHei UI,sans-serif;'
    'text-decoration:none;box-shadow:0 6px 18px rgba(37,99,235,0.32);'
    'border:1px solid rgba(255,255,255,0.22);cursor:pointer;">'
    '← 返回 v2.0 智能体</a>'
    '<script>(function(){try{var q=new URLSearchParams(location.search);var t=q.get("t");'
    'var a=document.getElementById("gs-back-to-v2");'
    'if(a&&t){a.href="/?t="+encodeURIComponent(t);}}catch(_){}})();</script>'
)


def serve_index(handler, *, force_legacy: bool = False) -> bool:
    """下发主页面（默认 v2.0.1 三栏智能体界面；?legacy=1 或 /legacy 返回经典版）。"""
    guard = _guard()
    parsed = urlparse(handler.path)
    query = parse_qs(parsed.query)
    use_legacy = force_legacy or parsed.path.rstrip("/") == "/legacy" or query.get("legacy") == ["1"]
    v2_path = _ap.HERE / "ui_v2.html"
    target = (_ap.HERE / "ui.html") if (use_legacy or not v2_path.is_file()) else v2_path
    html = target.read_text(encoding="utf-8")
    if use_legacy:
        if "</body>" in html:
            html = html.replace("</body>", _LEGACY_BACK_TO_V2_SNIPPET + "</body>", 1)
        elif "</BODY>" in html:
            html = html.replace("</BODY>", _LEGACY_BACK_TO_V2_SNIPPET + "</BODY>", 1)
        else:
            html = html + _LEGACY_BACK_TO_V2_SNIPPET
    body = guard.inject_into_html(html).encode("utf-8")
    handler.send_response(200)
    handler.send_header("content-type", "text/html; charset=utf-8")
    handler.send_header("cache-control", "no-store")
    handler.send_header("set-cookie", guard.cookie_header_value())
    if _ap.TOKEN:
        handler.send_header(
            "set-cookie",
            f"gs_token={_ap.TOKEN}; HttpOnly; SameSite=Strict; Path=/",
        )
    handler.send_header("content-length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
    return True


def _handle_sse(handler, query: dict[str, list[str]]) -> None:
    event_bus, _, _ = _stores()
    raw_since = (query.get("since") or [None])[0]
    if raw_since is None or not str(raw_since).strip():
        raw_since = handler.headers.get("Last-Event-ID")
    try:
        since = _parse_optional_int(raw_since, "since") or 0
        max_events = _parse_optional_int((query.get("max_events") or [None])[0], "max_events")
        if max_events is not None and max_events < 0:
            raise ValueError("查询参数 max_events 不能为负数")
        run_id = (query.get("run_id") or [None])[0] or None
        if run_id is not None:
            event_bus.run_log_path(run_id)
    except ValueError as exc:
        handler._json({"ok": False, "error": str(exc)}, 400)
        return

    once = _parse_bool_flag((query.get("once") or [None])[0])
    close_after = once or (max_events is not None)
    handler.send_response(200)
    handler.send_header("content-type", "text/event-stream; charset=utf-8")
    handler.send_header("cache-control", "no-cache")
    handler.send_header("connection", "close" if close_after else "keep-alive")
    handler.send_header("x-accel-buffering", "no")
    handler.end_headers()
    handler.close_connection = True
    try:
        handler.wfile.flush()
        for chunk in event_bus.iter_sse(
            since,
            run_id=run_id,
            stop_event=_SHUTDOWN_EVENT,
            max_events=max_events,
            once=once,
        ):
            handler.wfile.write(chunk)
            handler.wfile.flush()
    except _DISCONNECT_ERRORS:
        return


def _handle_run_assets(handler, path: str) -> bool:
    _, asset_store, _ = _stores()
    raw_parts = [p for p in path.split("/") if p]
    if len(raw_parts) == 4 and raw_parts[3] == "assets":
        if _has_traversal_segment([raw_parts[2]]):
            handler._json({"ok": False, "error": f"没有这个运行资产：{path}"}, 404)
            return True
        run_id = unquote(raw_parts[2])
        try:
            assets = asset_store.list_assets(run_id)
        except (KeyError, ValueError):
            handler._json({"ok": False, "error": f"没有这个运行资产：{path}"}, 404)
            return True
        handler._json({"ok": True, "run_id": run_id, "assets": assets})
        return True
    if len(raw_parts) == 5 and raw_parts[3] == "assets":
        if _has_traversal_segment([raw_parts[2], raw_parts[4]]):
            handler._json({"ok": False, "error": f"没有这个运行资产：{path}"}, 404)
            return True
        run_id = unquote(raw_parts[2])
        key = unquote(raw_parts[4])
        try:
            asset_path = asset_store.resolve_asset_path(run_id, key)
        except (KeyError, ValueError):
            handler._json({"ok": False, "error": f"没有这个运行资产：{path}"}, 404)
            return True
        data = asset_path.read_bytes()
        suf = asset_path.suffix.lower()
        ctype = _CONTENT_TYPES.get(suf) or mimetypes.guess_type(str(asset_path))[0] or "application/octet-stream"
        handler.send_response(200)
        handler.send_header("content-type", ctype)
        handler.send_header("content-length", str(len(data)))
        handler.send_header("x-content-type-options", "nosniff")
        handler.send_header("cache-control", "no-store")
        if suf == ".svg":
            handler.send_header("content-security-policy", "sandbox")
        handler.end_headers()
        handler.wfile.write(data)
        return True
    return False


def _load_raw_ai_settings() -> dict[str, Any]:
    cfg_path = Path(_ap.BASE) / "ai_config.json"
    if not cfg_path.is_file():
        return {"provider": "openai_compat", "model": "", "base_url": "", "api_key": ""}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def dispatch_get(handler) -> bool:
    """协作外壳 GET 路由分发，命中返回 True。"""
    parsed = urlparse(handler.path)
    path = parsed.path.rstrip("/") or "/"
    query = parse_qs(parsed.query)

    if path in ("/", "/index.html", "/v2"):
        return serve_index(handler, force_legacy=False)

    if path == "/legacy":
        return serve_index(handler, force_legacy=True)

    if path == "/api/events":
        _handle_sse(handler, query)
        return True

    if path.startswith("/api/runs/"):
        return _handle_run_assets(handler, path)

    if path == "/api/proposals":
        _, _, proposals = _stores()
        status = (query.get("status") or [None])[0] or None
        slot_key = (query.get("slot_key") or [None])[0] or None
        room_id = (query.get("room_id") or [None])[0] or None
        handler._json({
            "ok": True,
            "proposals": proposals.list_proposals(
                status=status,
                slot_key=slot_key,
                room_id=room_id,
            ),
            "slots": proposals.list_slots(),
        })
        return True

    if path == "/api/collab/settings":
        if not _require_human_auth(handler):
            return True
        _ensure_optiflow()
        from optiflow.human_auth import sanitize_settings

        handler._json({"ok": True, **sanitize_settings(_load_raw_ai_settings())})
        return True

    if path == "/api/ai-connect":
        _ensure_optiflow()
        from optiflow.ai_connect import build_ai_connect_payload

        handler._json({"ok": True, **build_ai_connect_payload(base_url=_base_url(handler))})
        return True

    return False


def dispatch_post(handler, b: dict) -> bool:
    """协作外壳 POST 路由分发，命中返回 True。"""
    path = urlparse(handler.path).path.rstrip("/") or "/"

    if path == "/api/proposals":
        event_bus, _, proposals = _stores()
        try:
            proposal = proposals.create_proposal(
                slot_key=b.get("slot_key"),
                room_id=b.get("room_id"),
                run_id=b.get("run_id"),
                title=str(b.get("title") or ""),
                summary=str(b.get("summary") or ""),
                source=str(b.get("source") or "ai"),
                patch=b.get("patch"),
                intent_text=b.get("intent_text"),
                current_state=b.get("current_state"),
                metrics_diff=b.get("metrics_diff"),
                assets=b.get("assets"),
                base_rev=b.get("base_rev"),
            )
            event_bus.emit(
                "proposal.created",
                {
                    "proposal_id": proposal["proposal_id"],
                    "slot_key": proposal["slot_key"],
                    "room_id": proposal.get("room_id"),
                    "title": proposal.get("title"),
                    "status": proposal.get("status"),
                    "base_rev": proposal.get("base_rev"),
                    "base_rev_label": proposal.get("base_rev_label"),
                },
                run_id=proposal.get("run_id"),
            )
            handler._json(proposal, 201)
        except ValueError as exc:
            handler._json({"ok": False, "error": str(exc)}, 400)
        return True

    if path == "/api/proposals/undo":
        if not _require_human_auth(handler):
            return True
        event_bus, _, proposals = _stores()
        slot_key = str(b.get("slot_key") or "").strip()
        if not slot_key:
            handler._json({"ok": False, "error": "缺少必填字段 slot_key"}, 400)
            return True
        try:
            res = proposals.undo_slot(slot_key, note=str(b.get("note") or ""))
            event_bus.emit(
                "proposal.undone",
                {
                    "slot_key": slot_key,
                    "undone_proposal_id": res.get("undone_proposal_id"),
                    "restored_from_rev": res.get("restored_from_rev"),
                    "rev": res.get("rev"),
                    "rev_label": res.get("rev_label"),
                },
            )
            handler._json({"ok": True, **res})
        except ValueError as exc:
            handler._json({"ok": False, "error": str(exc)}, 400)
        return True

    if path.startswith("/api/proposals/") and path.endswith("/accept"):
        if not _require_human_auth(handler):
            return True
        parts = [p for p in path.split("/") if p]
        if len(parts) != 4:
            handler._json({"ok": False, "error": f"没有这个路径：{path}"}, 404)
            return True
        event_bus, _, proposals = _stores()
        from optiflow.proposals import StaleConflictError

        proposal_id = unquote(parts[2])
        exp_raw = b.get("expected_base_rev") if b.get("expected_base_rev") is not None else b.get("expected_revision")
        expected_base_rev = int(exp_raw) if exp_raw is not None else None
        force_override = b.get("force_override") is True
        try:
            res = accept_proposal_compat(
                proposals,
                proposal_id,
                expected_base_rev=expected_base_rev,
                note=str(b.get("note") or ""),
                force_override=force_override,
            )
        except StaleConflictError as exc:
            handler._json(build_stale_conflict_payload(proposals, proposal_id, exc), 409)
            return True
        except KeyError as exc:
            handler._json({"ok": False, "error": str(exc)}, 404)
            return True
        except ValueError as exc:
            handler._json({"ok": False, "error": str(exc)}, 400)
            return True
        event_bus.emit(
            "proposal.accepted",
            {
                "proposal_id": proposal_id,
                "slot_key": res["slot"]["slot_key"],
                "prev_rev": res["prev_rev"],
                "new_rev": res["new_rev"],
                "new_rev_label": res["new_rev_label"],
            },
            run_id=res["proposal"].get("run_id"),
        )
        handler._json({"ok": True, **res})
        return True

    if path.startswith("/api/proposals/") and path.endswith("/reject"):
        if not _require_human_auth(handler):
            return True
        parts = [p for p in path.split("/") if p]
        if len(parts) != 4:
            handler._json({"ok": False, "error": f"没有这个路径：{path}"}, 404)
            return True
        event_bus, _, proposals = _stores()
        proposal_id = unquote(parts[2])
        try:
            proposal = proposals.reject_proposal(proposal_id, note=str(b.get("note") or ""))
        except KeyError as exc:
            handler._json({"ok": False, "error": str(exc)}, 404)
            return True
        except ValueError as exc:
            handler._json({"ok": False, "error": str(exc)}, 400)
            return True
        event_bus.emit(
            "proposal.rejected",
            {
                "proposal_id": proposal_id,
                "slot_key": proposal["slot_key"],
                "status": proposal["status"],
            },
            run_id=proposal.get("run_id"),
        )
        handler._json({"ok": True, **proposal})
        return True

    if path == "/api/commands/call":
        _ensure_optiflow()
        from optiflow.ai_connect import is_read_only_command
        from optiflow.commands import call as call_command

        cmd_id = str(b.get("command") or "").strip()
        if not cmd_id:
            handler._json({"ok": False, "error": "缺少必填字段 command"}, 400)
            return True
        if not is_read_only_command(cmd_id) and not _require_human_auth(handler):
            return True
        params = b.get("params") if b.get("params") is not None else {}
        if not isinstance(params, dict):
            handler._json({"ok": False, "error": "字段 params 必须是 JSON 对象"}, 400)
            return True
        try:
            res = call_command(cmd_id, params)
            handler._json({"ok": True, "command": cmd_id, "result": res})
        except KeyError as exc:
            handler._json({"ok": False, "error": str(exc)}, 404)
        except ValueError as exc:
            handler._json({"ok": False, "error": str(exc)}, 400)
        except RuntimeError as exc:
            handler._json({"ok": False, "error": str(exc)}, 409)
        return True

    return False
