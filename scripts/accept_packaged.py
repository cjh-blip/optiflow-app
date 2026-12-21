"""出包后的验收：静态（必做）＋ 运行时冒烟（可选，给了 --smoke-port 才跑）。

    python -B scripts/accept_packaged.py <dist_dir>                     # 只做静态验收
    python -B scripts/accept_packaged.py <dist_dir> --smoke-port 8791   # 再起服务打一遍

静态项：backend 体积、`optiflow_repo` 落在包内何处、`assets/ies` 份数、`.venv` 是否不存在、
`origin` 是否指回包内、`lamps` 数量与 `problems`、坏路径反例（必须 0 盏 + 命名原因）。

为什么必须**从产物**读：源仓里一切正常也不代表打出来的包里正常——快照可能停在旧日期
（2026-10-30 真事），也可能被 scrub 改写（2026-12-08 真事：`.ies` 里的 825 被改成 800）。
两者都能让包"看着完整、其实装的是另一份数据"。静态结构对也不代表**能跑**：包内的
pandas/numpy/fitz 来自打包解释器的基座，所以才有可选的运行时冒烟。

退出码（契约，别改）：
    0 静态验收全过（未开 smoke 时也只可能是 0）
    1 静态验收失败
    2 包路径不存在
    3 smoke 失败（进程死了 / 90 s 内没 ping 通）
    4 端口已被占用（单独一个码，不混进 3）

冒烟细节：先探端口（占用即 rc=4，不抢）、再起 `--serve --no-open --port N --log <tmp>`、
90 s 内轮询 `/api/ping`，通了再打 `/api/samples` 与 `/api/real/status`（只 ping 不够：ping 可能
只是静态字符串，走不到灯库与真机轨道）；进程中途死掉会打印它的退出码 + 日志最后 20 行；
`finally` 里先 taskkill 再兜底 /F。

自测（不需要真构建）：
  `D:\\tmp_fakedist`     只有空 `GuangshuBackend/_internal/`（无 `optiflow_repo`）
                       → 「FAIL: optiflow_repo not in the package」rc=1
  `D:\\tmp_fakedist_full` 复制了真快照 → 静态 PASS rc=0；无 exe 时加 `--smoke-port` 得 rc=3；
                       端口被占用得 rc=4（探端口排在 exe 检查之前，所以没有 exe 也能测 4）
  不存在的路径 → rc=2
（两个夹具 2026-12-08 建的，没了照这两个形状再造：前者空壳，后者拷真快照。）

两条纪律：查 rc 时**别接管道**（`| tail` 报的是 tail 的退出码，见 AGENTS.md 第 9 条）；
状态码用 `curl -w '%{http_code}'` 取，不要 grep 输出。本脚本用 `-B` 跑，不往产物写 `.pyc`。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PING_BUDGET_S = 90.0


def _http_req(url: str, *, method: str = "GET", headers: dict | None = None,
              body: dict | None = None, timeout: int = 10) -> tuple[int, dict, bytes]:
    """绕过系统代理直连回环地址（本机 127.0.0.1:7890 会劫持回环）。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = dict(headers or {})
    if body is not None:
        hdrs.setdefault("content-type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()


def _minimal_room3d_ir() -> dict:
    return {
        "schema_version": "0.1",
        "project": {"name": "smoke_room3d", "source": {"editor": "guangshu-room3d-proto"}, "units": "m"},
        "storeys": [{
            "level": 0, "elevation": 0, "name": "1F",
            "spaces": [{
                "id": "R1", "name": "冒烟会议室",
                "polygon": [[0.0, 0.0], [6.0, 0.0], [6.0, 5.0], [0.0, 5.0]],
                "area_m2": 30.0, "ceil_h": 3.0, "elevation": 0, "workplane_m": 0.75,
                "ceil_reflect": 0.7, "wall_reflect": 0.5, "floor_reflect": 0.2,
                "surface_reflectances": {"ceiling": 0.7, "wall": 0.5, "floor": 0.2},
                "openings": [], "furniture": [],
                "luminaires": [{
                    "id": "L1", "symbol": "PANEL600", "x": 3.0, "y": 2.5, "z": 3.0,
                    "catalog_match": False, "kind": "area", "dims": {"w_mm": 600.0, "h_mm": 600.0},
                    "mount": "recessed", "rotation": [0, 0, 0],
                    "params": {"flux_lm": 3000.0, "power_w": 30.0, "tilt_deg": 0.0, "c0_deg": 0.0, "dimming": 1.0},
                }],
            }],
        }],
        "_meta": {"rooms": 1, "luminaires": 1, "rooms_closed": 1, "workplane_m": 0.75},
    }


def curl_code(url: str, timeout: int = 2) -> str:
    """返回 HTTP 状态码字符串；连不上返回 '000'。--noproxy 必须给，本机代理会吃掉回环。"""
    try:
        out = subprocess.run(
            ["curl.exe", "-s", "-o", "NUL", "-w", "%{http_code}", "--noproxy", "*",
             "--max-time", str(timeout), url],
            capture_output=True, text=True, timeout=timeout + 3,
        )
        return (out.stdout or "000").strip() or "000"
    except Exception:
        return "000"


def tail(path: pathlib.Path, n: int = 20) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return "(读不到日志)"
    return "\n".join(lines[-n:])


def main() -> int:
    ap = argparse.ArgumentParser(description="出包后的验收（静态 + 可选运行时冒烟）")
    ap.add_argument("dist", help="包含 GuangshuBackend/ 的 dist 目录")
    ap.add_argument("--smoke-port", type=int, default=None,
                    help="给了就起 backend 服务并冒烟（不给 = 只做静态验收，不启动任何进程）")
    args = ap.parse_args()

    dist = pathlib.Path(args.dist).resolve()
    cands = [dist / "GuangshuBackend", dist / "光枢" / "backend", dist / "光枢图纸导入" / "backend"]
    root = next((c for c in cands if c.is_dir()), None)
    if root is None:
        print("NOT FOUND: no packaged backend under", dist)
        return 2

    print("backend dir   :", root)
    print("backend size  : %.1f MB" % (sum(f.stat().st_size for f in root.rglob("*") if f.is_file()) / 1e6))

    snap = None
    for p in root.rglob("optiflow_repo"):
        if (p / "src" / "optiflow").is_dir():
            snap = p
            break
    print("packaged repo :", snap)
    if snap is None:
        print("FAIL: optiflow_repo not in the package")
        return 1

    ies = snap / "assets" / "ies"
    n_ies = len(list(ies.glob("*.ies")))
    print("ies files     :", n_ies)
    print("index present :", (ies / "lamp_library.json").exists())
    venv = (snap / ".venv").exists()
    print("venv in pkg   :", venv, "(must be False)")
    pyc_dirs = len(list(snap.rglob("__pycache__")))
    egg = len(list((snap / "src").glob("*.egg-info")))
    print("pycache dirs  :", pyc_dirs, "(warn only)" if pyc_dirs else "")
    print("egg-info dirs :", egg, "(warn only)" if egg else "")

    sys.path.insert(0, str(snap / "src"))
    import optiflow  # noqa: E402 - 必须先插包内 src
    import optiflow.lamp_library as ll  # noqa: E402

    print("optiflow file :", optiflow.__file__)
    in_pkg = str(pathlib.Path(optiflow.__file__).resolve()).startswith(str(root))
    print("origin in pkg :", in_pkg)
    print("default index :", ll.default_library_path())
    lib, why = ll.load_lamp_library()
    items = (lib or {}).get("items") or []
    problems = (lib or {}).get("problems") or []
    print("lamps         :", len(items), "| why:", why, "| problems:", len(problems))
    for p in problems[:5]:                      # 前 5 条点名，其余只报数
        print("   problem    :", p)
    if len(problems) > 5:
        print(f"   … 另有 {len(problems) - 5} 条")
    print("origin path   :", (lib or {}).get("origin"))
    neg, negwhy = ll.load_lamp_library(explicit=r"D:\no\such\dir")
    n_neg = 0 if neg is None else len((neg or {}).get("items") or [])
    print("negative case :", n_neg, "| why:", negwhy)

    # 期望值从**源仓索引**取，不写死 26：源仓加一盏灯，这里自动跟上，不会静默放宽
    src_root = pathlib.Path(os.environ.get("GUANGSHU_OPTIFLOW", r"D:\dev\OptiFlow"))
    src_ies = src_root / "assets" / "ies"
    expect = None
    if (src_ies / "lamp_library.json").exists():
        try:
            expect = len(json.loads((src_ies / "lamp_library.json").read_text(encoding="utf-8")).get("items") or [])
            print("expected      :", expect, "(源自", src_ies / "lamp_library.json", ")")
        except Exception as exc:
            print("expected      : 读不到源仓索引 ->", exc)
    else:
        # 说"跳过数量断言（只做 >0）"是错的：下面 n_expect 会退化成 1，等于把"不知道"当成"期望 1 盏"。
        # 现在改成显式失败——期望值确定不了，就不给 PASS。
        print("expected      : 源仓索引不存在 —— 期望值无法确定，判 FAIL")

    # 逐字节比对：光度被改写时 problems 是空的（文件能解析，只是数值不同），
    # 只有哈希能发现——2026-12-08 scrub 把 825 改成 800 就是这么漏过去的。
    mism = []
    if src_ies.is_dir():
        for f in sorted(ies.glob("*")):
            s = src_ies / f.name
            if not s.exists():
                mism.append(f"{f.name}: 源仓无此文件")
            elif hashlib.sha256(f.read_bytes()).hexdigest() != hashlib.sha256(s.read_bytes()).hexdigest():
                mism.append(f"{f.name}: 字节不同")
        for s in sorted(src_ies.glob("*")):
            if not (ies / s.name).exists():
                mism.append(f"{s.name}: 包里缺这个文件")
        print("hash compare  :", f"{len(list(ies.glob('*')))} 个文件，不符 {len(mism)}",
              "(源仓 assets/ies 不可达，跳过)" if not src_ies.is_dir() else "")
        for m in mism[:5]:
            print("   MISM       :", m)
    else:
        print("hash compare  : 源仓 assets/ies 不可达，跳过（这条不通过也不算 PASS）")

    n_expect = expect if expect is not None else 1
    if n_ies != n_expect or len(items) != n_expect:
        print(f"COUNT MISMATCH: 期望 {n_expect} / 包内 .ies {n_ies} / 索引可加载 {len(items)}")
    # 一条跑不了就跳过的检查，比没有这条检查更危险——所以源仓不可达时直接判 FAIL，
    # 而不是把「哈希比对没做」当成「哈希比对通过」。（2026-12-08：PDF 判空、.ies 被改写、
    # grep 空输出被读成 0、problems 算了不入判决，四件事同一个形状。）
    # Room3D 静态离线资源检查（v1.14.0）
    room3d_dir = None
    for p in root.rglob("room3d"):
        if (p / "index.html").is_file():
            room3d_dir = p
            break
    room3d_req = (
        "index.html",
        "js/app.js",
        "vendor/three.module.js",
        "vendor/three.core.js",
        "data/furniture_presets.json",
    )
    room3d_missing = (
        list(room3d_req) if room3d_dir is None
        else [rel for rel in room3d_req if not (room3d_dir / rel).is_file()]
    )
    print("room3d dir    :", room3d_dir)
    print("room3d missing:", room3d_missing if room3d_missing else "none")

    static_ok = (in_pkg and n_ies == n_expect and not venv
                 and len(items) == n_expect and not problems and n_neg == 0
                 and not mism and src_ies.is_dir() and not room3d_missing)
    print("static verdict:", "PASS" if static_ok else "FAIL")

    if args.smoke_port is None:
        return 0 if static_ok else 1

    # ---------------------------------------------------------------- smoke
    port = args.smoke_port
    url = f"http://127.0.0.1:{port}"
    exe = root / "GuangshuBackend.exe"
    # 先探端口再谈起进程：契约要求"占用即 rc=4、不去抢"，所以这一步必须排在 exe 检查之前
    if curl_code(f"{url}/api/ping") != "000":
        print(f"SMOKE: 端口 {port} 已被占用，不去抢（先关掉占用者或换端口）")
        return 4
    if not exe.exists():
        print(f"SMOKE: 找不到 {exe} —— 没有可起的后端")
        return 3

    smoke_home = pathlib.Path(tempfile.mkdtemp(prefix=f"guangshu_smoke_home_{port}_"))
    smoke_env = os.environ.copy()
    smoke_env.setdefault("GUANGSHU_HOME", str(smoke_home))
    logf = pathlib.Path(tempfile.gettempdir()) / f"guangshu_smoke_{port}.log"
    print("SMOKE: 起", exe.name, "--serve --no-open --port", port, "| log:", logf, "| home:", smoke_env["GUANGSHU_HOME"])
    proc = subprocess.Popen(
        [str(exe), "--serve", "--no-open", "--port", str(port), "--log", str(logf)],
        env=smoke_env,
    )
    try:
        deadline = time.time() + PING_BUDGET_S
        code = "000"
        while time.time() < deadline:
            rc = proc.poll()
            if rc is not None:
                print(f"SMOKE FAIL: 进程提前退出 rc={rc}；日志最后 20 行：")
                print(tail(logf))
                return 3
            code = curl_code(f"{url}/api/ping", timeout=3)
            if code == "200":
                break
            time.sleep(1.0)
        if code != "200":
            print(f"SMOKE FAIL: {PING_BUDGET_S:.0f}s 内 /api/ping 没通（最后状态 {code}）；日志最后 20 行：")
            print(tail(logf))
            return 3

        print("SMOKE ping    : 200")
        for ep in ("/api/samples", "/api/real/status"):
            sc = curl_code(f"{url}{ep}", timeout=5)
            print(f"SMOKE {ep:<18}: {sc}")
            if sc != "200":
                print("SMOKE FAIL: 只读端点没有 200 —— ping 通了但服务没真起来")
                print(tail(logf))
                return 3

        # Room3D 打包态静态 + MIME + 路径穿越拦截 + 保存/回读闭环
        c_idx, _, b_idx = _http_req(f"{url}/room3d/index.html", timeout=5)
        c_js, h_js, b_js = _http_req(f"{url}/room3d/js/app.js", timeout=5)
        ct_js = h_js.get("content-type", "").lower()
        c_trav, _, _ = _http_req(f"{url}/room3d/../../standalone/app.py", timeout=5)
        print(f"SMOKE room3d index: {c_idx} ({len(b_idx)} B) | js: {c_js} ({ct_js}) | traversal: {c_trav}")
        if c_idx != 200 or c_js != 200 or "javascript" not in ct_js or len(b_js) < 100:
            print("SMOKE FAIL: Room3D 静态资源或 MIME 异常")
            print(tail(logf))
            return 3
        if c_trav == 200:
            print("SMOKE FAIL: Room3D 路径穿越未被拦截")
            return 3

        c_sv, _, b_sv = _http_req(
            f"{url}/api/room3d/save", method="POST",
            body={"ir": _minimal_room3d_ir(), "name": "冒烟会议室"}, timeout=20,
        )
        if c_sv != 200:
            print(f"SMOKE FAIL: /api/room3d/save -> {c_sv}: {b_sv[:300]!r}")
            print(tail(logf))
            return 3
        sv_obj = json.loads(b_sv.decode("utf-8"))
        rid = sv_obj.get("run_id") or ""
        c_sc, _, b_sc = _http_req(f"{url}/api/room3d/scene?run_id={rid}", timeout=10)
        sc_obj = json.loads(b_sc.decode("utf-8")) if c_sc == 200 else {}
        sc_ok = (c_sc == 200 and sc_obj.get("ok") is True and len(((sc_obj.get("ir") or {}).get("storeys") or [{}])[0].get("spaces", [{}])[0].get("luminaires", [])) == 1)
        print(f"SMOKE room3d save/scene: save={c_sv} run_id={rid} scene={c_sc} ok={sc_ok}")
        if not sc_ok:
            print("SMOKE FAIL: Room3D save/scene 回读不一致")
            print(tail(logf))
            return 3

        print("SMOKE verdict : PASS")
        return 0 if static_ok else 1
    finally:
        if proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid)], capture_output=True)
            try:
                proc.wait(timeout=5)
            except Exception:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)
        print("SMOKE: 已停进程", proc.pid)


if __name__ == "__main__":
    raise SystemExit(main())
