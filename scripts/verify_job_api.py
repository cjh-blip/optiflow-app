"""P0-F 后端侧验收：不点界面，直接用 HTTP 把运行 / 进度 / 取消跑通。

昨天卡在「路径填不进 WebView2 输入框」，那是验证手段的问题，不是产品缺陷。
这个脚本绕开界面，直接打后端三个端点：

  起后端 → POST /api/run 提两条 → 轮询 /api/job/<id> 到终态
        → 再提一条立刻 POST /api/job/cancel → 确认 status 变 cancelled

跑法（仓库根目录，需要先起后端或让脚本自己起）：
    python scripts/verify_job_api.py
    python scripts/verify_job_api.py --base http://127.0.0.1:8899   # 已有后端
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = ROOT / "standalone" / "samples"
#: 平台仓（optiflow 源码树）。不显式给的话 core 会去 sys.executable 旁边找，必然找错。
OPTIFLOW = Path(os.environ.get("VERIFY_OPTIFLOW_REPO", r"D:\dev\OptiFlow-p0-progress"))
#: 解析器仓（dialux-compiler）。同上。
PARSER_REPO = Path(os.environ.get("VERIFY_PARSER_REPO", r"D:\dev\dialux-compiler"))


def _opener() -> urllib.request.OpenerDirector:
    # 本机 Clash 会把 127.0.0.1 当远程流量：必须显式绕过代理，否则请求静默失败。
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(base: str, path: str, payload: dict | None = None, *, timeout: float = 600.0) -> dict:
    url = f"{base}{path}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method="GET" if payload is None else "POST")
    try:
        with _opener().open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:      # 4xx/5xx 也带 JSON body
        body = exc.read().decode("utf-8", "replace")
        try:
            return json.loads(body)
        except ValueError:
            return {"ok": False, "error": f"HTTP {exc.code}: {body[:300]}"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_backend(base: str, timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if call(base, "/api/ping", timeout=5).get("ok"):
                return
        except Exception:  # noqa: BLE001 - 起服务期间连不上是正常的
            pass
        time.sleep(0.3)
    raise SystemExit(f"后端在 {timeout}s 内没就绪：{base}")


def wait_job(base: str, job_id: str, timeout: float = 300.0) -> dict:
    """等任务到终态。算法步抢 GIL，单次查询可能超时，所以这里必须容错。"""
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        try:
            last = call(base, f"/api/job/{job_id}", timeout=30)
        except Exception as exc:  # noqa: BLE001
            last = {"status": "?", "note": f"查询超时（{type(exc).__name__}），继续等"}
        if last.get("status") in ("done", "failed", "cancelled"):
            return last
        time.sleep(1.0)
    raise SystemExit(f"任务 {job_id} 在 {timeout}s 内没到终态，最后：{last}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="P0-F 后端 API 验收")
    ap.add_argument("--base", help="已有后端地址；不给就自己起一个")
    args = ap.parse_args(argv)

    proc = None
    base = args.base
    home = Path(tempfile.mkdtemp(prefix="gs_api_verify_"))
    if not base:
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        env = dict(os.environ)
        env["GUANGSHU_HOME"] = str(home)       # 业务根指到临时目录，不污染真数据
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "standalone" / "app.py"),
             "--serve", "--no-open", "--port", str(port),
             "--optiflow", str(OPTIFLOW), "--repo", str(PARSER_REPO)],
            cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        print(f"① 起后端 {base}（业务根 {home}）")
    else:
        print(f"① 用已有后端 {base}")

    try:
        wait_backend(base)
        print("   后端就绪")

        samples = call(base, "/api/samples")
        layout = samples.get("layout") or samples.get("dxf")
        if not layout:
            raise SystemExit(f"拿不到示例图纸：{json.dumps(samples, ensure_ascii=False)[:300]}")
        print(f"   示例图纸: {layout}")

        # 目标 300：示例图纸（97.66 m²）flux 3000 实测算出 344.1lx / U₀ 0.588，
        # 能过校验。目标写 400 或 500 都会在 plan 步停下（344.1 不够），
        # 那样就只能看到一步流水，看不到两条 job 跑完的样子。
        payload = {"dxf": layout, "flux": 3000, "target_lux": 300, "ceil_h": 4.0}

        print("\n② 提两条流水线")
        ids = []
        for i in (1, 2):
            r = call(base, "/api/run", payload)
            if not r.get("ok"):
                raise SystemExit(f"  第 {i} 条提交失败：{r.get('error')}")
            ids.append(r["job_id"])
            print(f"   第 {i} 条 job_id={r['job_id']} 房间={r.get('rooms')}")

        print("\n③ 轮询两条到终态")
        for job_id in ids:
            snap = wait_job(base, job_id)
            steps = snap.get("steps") or []
            print(f"   {job_id}: status={snap.get('status')} stage={snap.get('stage')} "
                  f"percent={snap.get('percent')} 步数={len(steps)}")
            for st in steps:
                names = {c.get("name"): c.get("passed") for c in (st.get("checks") or [])}
                mets = {m.get("name"): m.get("value") for m in (st.get("metrics") or [])}
                print(f"     - {st.get('name')} adapter={st.get('adapter')} "
                      f"job={st.get('job_id')} checks={names}")
                brief = {k: mets[k] for k in
                         ("illuminance_avg", "uniformity_u0", "fixture_count", "area")
                         if k in mets}
                print(f"       metrics: {brief}")

        print("\n④ 再提一条，立刻取消")
        r = call(base, "/api/run", payload)
        if not r.get("ok"):
            raise SystemExit(f"  提交失败：{r.get('error')}")
        cancel_id = r["job_id"]
        before = call(base, f"/api/job/{cancel_id}")
        print(f"   取消前: {cancel_id} status={before.get('status')} stage={before.get('stage')}")
        c = call(base, "/api/job/cancel", {"job_id": cancel_id})
        print(f"   cancel 返回: ok={c.get('ok')} status={c.get('status')}")
        after = wait_job(base, cancel_id, timeout=180)
        print(f"   取消后: status={after.get('status')} stage={after.get('stage')} "
              f"percent={after.get('percent')}")

        ok = after.get("status") == "cancelled"
        print(f"\n验收结论：{'通过' if ok else '不通过'}（取消后 status={after.get('status')}）")
        return 0 if ok else 1
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            print("\n⑤ 已停后端")


if __name__ == "__main__":
    raise SystemExit(main())
