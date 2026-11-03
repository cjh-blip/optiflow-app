"""P0-E 验收：产品壳起后端跑一次，磁盘上真有项目文件与 job 记录。

用法（optiflow-app 根目录）：

    python scripts/verify_persist.py

两段，缺一不可：

A 段（正向）：起真产品壳入口 ``standalone/app.py --serve``，显式给 GUANGSHU_HOME，
  POST /api/run 起一条真流水线，等它跑完，检查
  ``<home>/projects/*.gsproj.json``（含 results 与 versions）与 ``<home>/jobs/*.json``。
  走的是 HTTP 端点，不是直接调 Python 函数 —— 验的是产品路径，不是库功能。

B 段（反向）：不给业务根，用 PlatformService 直接跑同一条流水线，
  确认磁盘上什么都没新增。拿不到根就不落盘，不能落到某个谁也找不到的地方。

为什么 A 段必须显式给根：``core._writable_base()`` 在开发态返回 standalone 目录
（打包态才是 %LOCALAPPDATA%\\Guangshu）。直接把开发目录当业务根无妨，但这个脚本
要证明「环境变量能穿透到注册表单例」，所以指定一个干净目录看结果。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "standalone" / "app.py"
OPTIFLOW = Path(os.environ.get("VERIFY_OPTIFLOW_REPO", r"D:\dev\OptiFlow-p0-progress"))
#: 解析器仓（dialux-compiler）。不显式给的话 core 会拿 sys.executable 旁边去找，必然找错。
PARSER_REPO = Path(os.environ.get("VERIFY_PARSER_REPO", r"D:\dev\dialux-compiler"))
SANDBOX = ROOT / "build" / "persist_verify"
HOME_A = SANDBOX / "home_a"
HOME_B = SANDBOX / "home_b"
PORT = 8899


def _http(path: str, body: dict | None = None, timeout: float = 180.0):
    """本机 HTTP 必须绕开系统代理：Clash 会把 127.0.0.1 当远程流量吞掉。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f"http://127.0.0.1:{PORT}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"content-type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wait_ping(proc: subprocess.Popen, limit: float = 60.0) -> bool:
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            snap = _http("/api/ping", timeout=2.0)
            if snap.get("app") == "optiflow-plan-import":
                return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def _task():
    """B 段用的最小任务（不依赖 demo 的 flux 缺口）。"""
    sys.path.insert(0, str(OPTIFLOW / "src"))
    from optiflow.ir import Geometry, Metric, Point, Space, TaskSpec

    outline = [Point(x=0, y=0), Point(x=10, y=0), Point(x=10, y=8), Point(x=0, y=8)]
    return TaskSpec(
        kind="layout",
        spaces=[Space(id="r1", name="验证房间",
                      geometry=Geometry(kind="room", outline=outline, height=3.0),
                      work_plane=0.75,
                      reflectance={"ceiling": 0.7, "wall": 0.5, "floor": 0.2})],
        constraints=[Metric(name="illuminance_avg", target=500.0, unit="lx")],
        extra={"flux": 3000.0, "fixture_name": "验证灯具"},
    )


def part_a() -> int:
    print("A 段（正向）：产品壳起后端 + 显式业务根")
    if HOME_A.exists():
        shutil.rmtree(HOME_A, ignore_errors=True)
    HOME_A.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["GUANGSHU_HOME"] = str(HOME_A)
    env["GUANGSHU_OPTIFLOW"] = str(OPTIFLOW)
    env["PYTHONIOENCODING"] = "utf-8"

    proc = subprocess.Popen(
        [sys.executable, str(APP), "--serve", "--no-open", "--port", str(PORT),
         "--optiflow", str(OPTIFLOW), "--repo", str(PARSER_REPO)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", env=env, cwd=str(ROOT))
    try:
        if not _wait_ping(proc):
            out = proc.stdout.read()[-1500:] if proc.stdout else ""
            print(f"  后端起不来。输出尾部：\n{out}")
            return 1
        print(f"  后端就绪            : http://127.0.0.1:{PORT}")

        samples = _http("/api/samples", timeout=10.0)
        dxf = samples.get("dxf")
        if not dxf:
            print(f"  取不到示例图纸：{samples}")
            return 1
        print(f"  示例图纸            : {dxf}")

        started = _http("/api/run", {"dxf": dxf, "dxf_lum": samples.get("dxf_lum"),
                                     "ceil_h": 4.0, "flux": 3000, "target_lux": 500})
        if not started.get("ok"):
            print(f"  /api/run 失败       : {started.get('error')}")
            return 1
        job_id = started["job_id"]
        print(f"  job_id              : {job_id}（{started.get('rooms')} 间房）")

        deadline = time.monotonic() + 300
        snap: dict = {}
        polls = 0
        while time.monotonic() < deadline:
            try:
                snap = _http(f"/api/job/{job_id}", timeout=60.0)
            except Exception as exc:  # noqa: BLE001
                # 算法步是纯 Python 数値计算，会抢 GIL，后端一时答不上来。
                # 这不是任务失败，也不是接口坏了，重试即可。
                polls += 1
                print(f"  （第 {polls} 次进度查询没答上来：{type(exc).__name__}，重试）")
                time.sleep(1.0)
                continue
            if snap.get("status") in ("done", "failed", "cancelled", "interrupted"):
                break
            time.sleep(0.5)
        print(f"  任务终态            : {snap.get('status')} / "
              f"stage={snap.get('stage')} / {snap.get('percent')}% / "
              f"steps={len(snap.get('steps') or [])}")
        print(f"  说明                : {snap.get('message', '')[:120]}")
        if snap.get("status") not in ("done", "failed"):
            # 校验不达标算 failed，这是真实结果（照度 406.7 对目标 500）。
            # 持久化与「达不达标」无关：跑过就该留下痕迹。
            print(f"  失败：任务没有正常收尾（{snap.get('status')}）")
            return 1

        projects = sorted((HOME_A / "projects").glob("*.gsproj.json")) \
            if (HOME_A / "projects").is_dir() else []
        jobs = sorted((HOME_A / "jobs").glob("*.json")) \
            if (HOME_A / "jobs").is_dir() else []
        print(f"  磁盘 projects       : {[p.name for p in projects]}")
        print(f"  磁盘 jobs           : {[p.name for p in jobs]}")
        if not projects:
            print("  失败：没有生成项目文件")
            return 1
        if not jobs:
            print("  失败：没有生成 job 记录")
            return 1

        doc = json.loads(projects[0].read_text(encoding="utf-8"))
        derived = doc.get("derived") or {}
        print(f"  项目文件字节        : {projects[0].stat().st_size}")
        print(f"  inputs / results / versions : "
              f"{len(doc.get('inputs') or [])} / {len(derived.get('results') or [])} / "
              f"{len(derived.get('versions') or [])}")
        ok = (doc.get("schema_version") is not None
              and doc.get("inputs") and derived.get("results") and derived.get("versions"))
        print(f"  A 段结论            : {'通过' if ok else '不通过'}")
        return 0 if ok else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def part_b() -> int:
    print("\nB 段（反向）：不给业务根，应该什么都不写")
    if HOME_B.exists():
        shutil.rmtree(HOME_B, ignore_errors=True)
    HOME_B.mkdir(parents=True, exist_ok=True)
    before = {p for p in HOME_B.rglob("*")}

    sys.path.insert(0, str(OPTIFLOW / "src"))
    import optiflow.service as svc
    from optiflow.adapters.fake import FakeAdapter
    from optiflow.orchestrator import Pipeline, Step
    from optiflow.registry import AdapterRegistry
    from optiflow.service import PlatformService

    bare = PlatformService(AdapterRegistry(), project=None)
    print(f"  state_root          : {bare.state_root}")
    print(f"  job_store           : {bare.job_store}")
    print(f"  interrupted_jobs    : {bare.interrupted_jobs}")

    original = svc.get_pipeline
    svc.get_pipeline = lambda name, **kw: Pipeline(goal="反向验证", steps=[
        Step(name="alpha", kind="layout", requires=("simulation",),
             build=lambda ctx: ctx.task)])
    try:
        registry = AdapterRegistry()
        registry.register(FakeAdapter(duration=0.05))
        runner = PlatformService(registry, project=None, timeout=10.0)
        out = runner.run_sync("lighting_plan", _task())
        print(f"  跑完一条真流水线    : status={out.get('status')} "
              f"steps={len(out.get('steps') or [])}")
    finally:
        svc.get_pipeline = original

    after = {p for p in HOME_B.rglob("*")}
    added = sorted(str(p.relative_to(HOME_B)) for p in (after - before))
    print(f"  该目录新增文件      : {added}")
    ok = (bare.state_root is None and bare.job_store is None and not added)
    print(f"  B 段结论            : {'通过' if ok else '不通过'}")
    return 0 if ok else 1


def main() -> int:
    if not APP.is_file():
        print(f"找不到产品壳入口：{APP}")
        return 1
    if not (OPTIFLOW / "src" / "optiflow").is_dir():
        print(f"找不到平台仓：{OPTIFLOW}（可用环境变量 VERIFY_OPTIFLOW_REPO 指定）")
        return 1
    rc_a = part_a()
    rc_b = part_b()
    print(f"\n验收结论：{'通过' if rc_a == 0 and rc_b == 0 else '不通过'}")
    return 0 if rc_a == 0 and rc_b == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
