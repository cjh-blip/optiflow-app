# -*- coding: utf-8 -*-
"""Milestone 2.2：lampgate 网关接线 + Step 2 在线源切换的离线回归测试。

全部离线：不起外网、不读用户灯库以外的东西。HTTP 走真实的 ``app.Handler``
（与 ``test_photometry_dimming_viz_wiring.py`` 同一套 ``ThreadingHTTPServer`` /
``ProxyHandler({})`` helper），平台层用 monkeypatch 注入，避免真联网。

覆盖：
1. POST /api/lampgate/search source=local → 真实本地 NVC 命中；
2. POST /api/lampgate/search source=ieslibrary → 归一化条目 + 转发 max_power/min_flux；
3. POST /api/lampgate/search 未知源 → ok False / code unknown_source；
4. POST /api/lampgate/fetch → 缓存命中 / blocked_by_allowlist / fetch_budget_exceeded；
5. POST /api/lamps/verify → 既支持 {ies_path, ies_sha256} 也支持 {item_id, ies_sha256}
   （含 fingerprint_mismatch / ies_missing）；
6. 构建产物 standalone/ui.html 含 lamp-source / ieslibrary / lampgate 路由。
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
STANDALONE = HERE / "standalone"
TOOLS = STANDALONE / "tools"
for p in (STANDALONE, TOOLS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import app  # noqa: E402
import app_lampgate  # noqa: E402
from build_ui import build_ui  # noqa: E402

_IES_DIR = STANDALONE / "optiflow_repo" / "assets" / "ies"
_SAMPLE_IES = _IES_DIR / "nvc_npn4502_40w.ies"


# ---------------------------------------------------------------- HTTP 测试 helper

def _http_post_json(url: str, payload: dict) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


@pytest.fixture()
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "BASE", tmp_path)
    monkeypatch.setattr(app, "WORK", tmp_path / "work")
    monkeypatch.setattr(app, "TOKEN", "")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        srv.shutdown()
        srv.server_close()


def _seed_ieslib_cache(root: Path, url: str, data: bytes) -> str:
    """按内容寻址缓存布局落一份「已取件」记录，返回 sha256。"""
    sha = hashlib.sha256(data).hexdigest()
    idx = root / "ieslibrary" / "_index.json"
    idx.parent.mkdir(parents=True, exist_ok=True)
    idx.write_text(json.dumps({url: {"sha256": sha, "bytes": len(data)}}), encoding="utf-8")
    cp = root / "ieslibrary" / sha[:2] / f"{sha}.ies"
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_bytes(data)
    return sha


# ---------------------------------------------------------------- 1) 本地检索

def test_search_local_real_nvc_match(server):
    st, body = _http_post_json(server + "/api/lampgate/search",
                               {"source": "local", "q": "NLI4961", "limit": 5})
    assert st == 200 and body["ok"] is True
    assert body["source"] == "local"
    items = body["items"]
    assert items, "本地灯库应命中 NLI4961"
    assert any("nli4961" in str(it.get("item_id") or "").lower() for it in items)
    assert all(it.get("ies_ok") is True for it in items)


# ---------------------------------------------------------------- 2) 在线检索 + 转发

def test_search_ieslibrary_normalizes_and_forwards_filters(server, monkeypatch):
    lampgate = app_lampgate._import_lampgate()
    captured: dict = {}

    def fake_search_lamps(**kwargs):
        captured.update(kwargs)
        return {
            "ok": True, "source": "ieslibrary", "code": "ok",
            "total_raw": 9, "total": 1, "count": 1,
            "items": [{
                "item_id": "ieslib:XYZ", "source": "ieslibrary", "model": "P-1",
                "power_w": None, "flux_lm": None, "flux_source": "pending_fetch",
                "ies_ok": True, "note": None,
            }],
        }

    monkeypatch.setattr(lampgate, "search_lamps", fake_search_lamps)

    st, body = _http_post_json(
        server + "/api/lampgate/search",
        {"source": "ieslibrary", "q": "panel", "kind": "",
         "max_power_w": 40, "min_flux_lm": 2000, "limit": 24},
    )
    assert st == 200 and body["ok"] is True and body["source"] == "ieslibrary"
    item = body["items"][0]
    assert item["item_id"] == "ieslib:XYZ" and item["flux_source"] == "pending_fetch"
    assert captured["source"] == "ieslibrary" and captured["limit"] == 24
    assert captured["max_power_w"] == 40 and captured["min_flux_lm"] == 2000

    # 兼容旧字段名：max_power / min_flux 也要被翻成 max_power_w / min_flux_lm
    captured.clear()
    st2, _ = _http_post_json(server + "/api/lampgate/search",
                             {"source": "ieslibrary", "q": "x", "max_power": 30, "min_flux": 1000})
    assert st2 == 200
    assert captured["max_power_w"] == 30 and captured["min_flux_lm"] == 1000


# ---------------------------------------------------------------- 3) 未知源

def test_search_unknown_source(server):
    st, body = _http_post_json(server + "/api/lampgate/search", {"source": "bogus", "q": "x"})
    assert st == 200 and body["ok"] is False and body["code"] == "unknown_source"


# ---------------------------------------------------------------- 4) 取件

def test_fetch_cached_success(server, tmp_path):
    data = _SAMPLE_IES.read_bytes()
    url = "https://ieslibrary.com/browse/download/ies/CACHED1"
    sha = _seed_ieslib_cache(tmp_path / "cache", url, data)
    st, body = _http_post_json(server + "/api/lampgate/fetch",
                               {"source_url": url, "cache_dir": str(tmp_path / "cache")})
    assert st == 200 and body["ok"] is True
    assert body["item_id"] == "ieslib:CACHED1"
    assert body["ies_ok"] is True and body["ies_sha256"] == sha
    assert Path(body["ies_path"]).is_file()


def test_fetch_blocked_by_allowlist(server, tmp_path):
    st, body = _http_post_json(
        server + "/api/lampgate/fetch",
        {"source_url": "https://evil.example.com/x.ies", "cache_dir": str(tmp_path / "cache")},
    )
    assert st == 200 and body["ok"] is False and body["code"] == "blocked_by_allowlist"


def test_fetch_budget_exceeded(server):
    st, body = _http_post_json(
        server + "/api/lampgate/fetch",
        {"items": [{"item_id": "a"}, {"item_id": "b"}, {"item_id": "c"}, {"item_id": "d"}]},
    )
    assert st == 200 and body["ok"] is False and body["code"] == "fetch_budget_exceeded"


# ---------------------------------------------------------------- 5) 校验（两种入口）

def test_verify_local_path(server, tmp_path):
    data = _SAMPLE_IES.read_bytes()
    sha = hashlib.sha256(data).hexdigest()

    st, body = _http_post_json(server + "/api/lamps/verify",
                               {"ies_path": str(_SAMPLE_IES), "ies_sha256": sha})
    assert st == 200 and body["ok"] is True and body["sha256"] == sha

    st2, b2 = _http_post_json(server + "/api/lamps/verify",
                              {"ies_path": str(_SAMPLE_IES), "ies_sha256": "deadbeef"})
    assert st2 == 200 and b2["ok"] is False and b2["code"] == "fingerprint_mismatch"

    st3, b3 = _http_post_json(server + "/api/lamps/verify",
                              {"ies_path": str(tmp_path / "nope.ies"), "ies_sha256": sha})
    assert st3 == 200 and b3["ok"] is False and b3["code"] == "ies_missing"


def test_verify_gateway_item(server, tmp_path):
    data = _SAMPLE_IES.read_bytes()
    url = "https://ieslibrary.com/browse/download/ies/GW1"
    sha = _seed_ieslib_cache(tmp_path / "cache", url, data)
    cache_dir = str(tmp_path / "cache")

    st, body = _http_post_json(server + "/api/lamps/verify",
                               {"item_id": "ieslib:GW1", "ies_sha256": sha, "cache_dir": cache_dir})
    assert st == 200 and body["ok"] is True and body["ies_sha256"] == sha

    st2, b2 = _http_post_json(server + "/api/lamps/verify",
                              {"item_id": "ieslib:GW1", "ies_sha256": "deadbeef", "cache_dir": cache_dir})
    assert st2 == 200 and b2["ok"] is False and b2["code"] == "fingerprint_mismatch"

    st3, b3 = _http_post_json(server + "/api/lamps/verify",
                              {"item_id": "ieslib:NOPE", "ies_sha256": sha, "cache_dir": cache_dir})
    assert st3 == 200 and b3["ok"] is False and b3["code"] == "ies_missing"


# ---------------------------------------------------------------- 6) 构建产物接线

def test_built_ui_contains_lampgate_wiring(tmp_path):
    out = tmp_path / "ui.html"
    build_ui(STANDALONE / "ui_src", out)
    text = out.read_text("utf-8-sig")
    assert 'id="lamp-source"' in text, "缺少 Step 2 在线源切换 #lamp-source"
    assert 'value="ieslibrary"' in text, "缺少 ieslibrary 选项"
    assert "/lampgate/search" in text, "前端未接 /lampgate/search"
    assert "/lampgate/fetch" in text, "前端未接 /lampgate/fetch"


def test_map_online_cached_item_ask_then_ok(server, tmp_path):
    """在线源已取件条目（kind 为空）经 selected_items 进 /api/lamps/map：先 ask 再确认落盘。"""
    ies_file = tmp_path / "online_2x2.ies"
    ies_bytes = _SAMPLE_IES.read_bytes()
    ies_file.write_bytes(ies_bytes)
    sha = hashlib.sha256(ies_bytes).hexdigest()

    ir_file = tmp_path / "ir.json"
    ir_file.write_text(
        json.dumps(
            {
                "storeys": [
                    {
                        "spaces": [
                            {
                                "id": "R1",
                                "name": "小会议室",
                                "polygon": [[0, 0], [8, 0], [8, 6], [0, 6]],
                                "luminaires": [
                                    {"x": 2.0, "y": 2.0, "z": 3.5, "symbol": "CIRCLE-r10-1", "kind": "point"},
                                    {"x": 6.0, "y": 4.0, "z": 3.5, "symbol": "CIRCLE-r10-2", "kind": "point"},
                                ],
                            }
                        ]
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    selected_item = {
        "item_id": "ieslib:ONLINE1",
        "sku": "ieslib:ONLINE1",
        "model": "2X2 CLM LED LUMINAIRE",
        "manufacturer": "COOPER",
        "kind": "",
        "power_w": 50.0,
        "flux_lm": 4473.0,
        "ies_path": str(ies_file),
        "ies_sha256": sha,
        "ies_ok": True,
    }
    st1, b1 = _http_post_json(
        server + "/api/lamps/map",
        {
            "skus": ["ieslib:ONLINE1"],
            "selected_items": [selected_item],
            "ir_path": str(ir_file),
        },
    )
    assert st1 == 200 and b1["status"] == "ask"
    assert b1["questions"] and b1["questions"][0]["options"][0]["sku"] == "ieslib:ONLINE1"
    gid = b1["questions"][0]["group"]

    st2, b2 = _http_post_json(
        server + "/api/lamps/map",
        {
            "skus": ["ieslib:ONLINE1"],
            "selected_items": [selected_item],
            "ir_path": str(ir_file),
            "assignments": {gid: "ieslib:ONLINE1"},
        },
    )
    assert st2 == 200 and b2["status"] == "ok" and b2["total_count"] == 2
    plan = json.loads(Path(b2["plan_path"]).read_text(encoding="utf-8"))
    assert plan["groups"][0]["ies_path"] == str(ies_file)
    assert plan["groups"][0]["ies_sha256"] == sha


def test_local_point_filter_matches_panel_and_downlight(server):
    """本地库按 kind=point 筛选需兼容 panel/downlight，避免点式筛选出 0 件。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(server + "/api/lamps?kind=point&ies_only=1", timeout=20) as resp:
        assert resp.status == 200
        g_body = json.loads(resp.read().decode("utf-8"))
    assert g_body["ok"] is True and g_body["count"] == 19
    assert {it["kind"] for it in g_body["items"]} == {"panel", "downlight"}

    st, p_body = _http_post_json(server + "/api/lampgate/search", {"source": "local", "kind": "point", "limit": 50})
    assert st == 200 and p_body["ok"] is True and p_body["count"] == 19
    assert {it["kind"] for it in p_body["items"]} == {"panel", "downlight"}
