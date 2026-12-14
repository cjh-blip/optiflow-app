"""光枢 · 独立版（交付形态）

用法：
  python app.py                      # 起本地服务并自动开浏览器（默认 8790）
  python app.py --no-open --port N   # 只起服务
  python app.py --cli --dxf 布局图.dxf --dxf-lum 灯具图.dxf [--pdf 报告.pdf] --out 输出目录
                                     # 纯命令行一条龙（不碰界面）

设计：界面走本地 HTTP，逻辑全在 core.py；**不依赖 Hana**，也**不依赖 Node**。
"""
from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import criteria as criteria_mod  # noqa: E402  国标判据（内置复核表 + 用户覆盖）
APP_ID = "optiflow-plan-import"                          # 与 Hana App 的 id 一致，探针用
TOKEN = ""                                               # 由 --token 设置；空 = 不校验（开发态直开浏览器时）
                                                          # 非空时 /api/* 与静态页全部要求 Bearer（壳每次启动随机生成 256-bit）

# 启动计时（--boot-trace <file>）：打包态是 --noconsole，没有 stdout 可看，
# 想知道「双击到出窗那十几秒花在哪」只能落文件。每行：epoch_ms<TAB>阶段。
_BOOT_T0 = time.time()
_BOOT_TRACE: str | None = None


def _trace(stage: str, at: float | None = None) -> None:
    if not _BOOT_TRACE:
        return
    try:
        with open(_BOOT_TRACE, "a", encoding="utf-8") as fh:
            fh.write(f"{(at or time.time()) * 1000:.0f}\t{stage}\n")
    except OSError:
        pass


def _prescan_env():
    """在 import core **之前**把 --repo/--python/--optiflow/--boot-trace 写进环境变量。
    core 在 import 时解析路径；optiflow 平台仓路径要在查表前就位。顺序不能反。"""
    global _BOOT_TRACE
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--repo" and i + 1 < len(argv):
            os.environ["GUANGSHU_REPO"] = argv[i + 1]
        elif a == "--python" and i + 1 < len(argv):
            os.environ["GUANGSHU_PY"] = argv[i + 1]
        elif a == "--optiflow" and i + 1 < len(argv):
            os.environ["GUANGSHU_OPTIFLOW"] = argv[i + 1]
        elif a == "--boot-trace" and i + 1 < len(argv):
            _BOOT_TRACE = argv[i + 1]
        elif a.startswith("--repo="):
            os.environ["GUANGSHU_REPO"] = a.split("=", 1)[1]
        elif a.startswith("--python="):
            os.environ["GUANGSHU_PY"] = a.split("=", 1)[1]
        elif a.startswith("--optiflow="):
            os.environ["GUANGSHU_OPTIFLOW"] = a.split("=", 1)[1]
        elif a.startswith("--boot-trace="):
            _BOOT_TRACE = a.split("=", 1)[1]


_prescan_env()
_trace("module_enter", _BOOT_T0)          # 能记到的最早时刻：Python 解释器已起来、本模块开始执行
import core  # noqa: E402
_trace("core_imported")
import app_lampgate  # noqa: E402  在线灯具网关（lampgate）薄接线：search / fetch / verify
from version import VERSION as APP_VERSION  # noqa: E402  单一版本来源（standalone/version.py）

BASE = core.BASE          # 工作根与产物目录：可写性判定统一在 core，两种壳共用一份
WORK = core.WORK          # 产物目录（run 隔离后只放缓存与旧路径兼容）
_SHA_CACHE: dict = {}     # IES 指纹缓存：(path, mtime_ns, size) → sha256

# 业务根交给平台层：项目文件、任务记录都写到 BASE 下。用 setdefault 让外部显式
# 设的 GUANGSHU_HOME 优先（比如把数据放到另一块盘）。必须在首次调命令之前设好。
os.environ.setdefault("GUANGSHU_HOME", str(BASE))


_PLATFORM = None
SERVER_LOCK_NAME = ".server.lock"


def _pid_is_alive(pid: int) -> bool:
    """只读判断进程是否存活（洁净室纯 stdlib 实现，思路参考 BetterGI P0 单实例护栏）。"""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            k32.GetExitCodeProcess.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            k32.CloseHandle.restype = wintypes.BOOL

            handle = k32.OpenProcess(0x1000, False, pid)
            if not handle:
                return ctypes.get_last_error() == 5
            try:
                code = wintypes.DWORD(0)
                if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return code.value == 259
            finally:
                k32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def inspect_server_lock(runs_dir: Path) -> dict | None:
    """读取 runs/.server.lock；若仍由存活实例持有则返回持锁信息，否则返回 None。"""
    lock_path = Path(runs_dir) / SERVER_LOCK_NAME
    if not lock_path.is_file():
        return None
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("active", True):
        return None
    pid = data.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if not _pid_is_alive(pid):
        return None
    return {
        "pid": pid,
        "port": data.get("port"),
        "started_at": data.get("started_at"),
    }


def acquire_server_lock(runs_dir: Path, *, port: int | None = None) -> tuple[bool, dict]:
    """登记 runs/.server.lock（防止第二个 --serve 进程启动时误杀在途 run）。"""
    runs = Path(runs_dir)
    holder = inspect_server_lock(runs)
    me = os.getpid()
    if holder is not None and holder["pid"] != me:
        return False, holder
    runs.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": me,
        "port": port,
        "started_at": time.time(),
        "active": True,
    }
    lock_path = runs / SERVER_LOCK_NAME
    tmp = runs / f"{SERVER_LOCK_NAME}.{me}.tmp"
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, lock_path)
    return True, payload


def release_server_lock(runs_dir: Path) -> None:
    """进程退出时把本人持有的 .server.lock 标为 active=False（不删文件，保留审计轨迹）。"""
    lock_path = Path(runs_dir) / SERVER_LOCK_NAME
    if not lock_path.is_file():
        return
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    me = os.getpid()
    if not isinstance(data, dict) or data.get("pid") != me:
        return
    data["active"] = False
    data["released_at"] = time.time()
    tmp = lock_path.with_name(f"{SERVER_LOCK_NAME}.{me}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, lock_path)
    except OSError:
        pass


def _release_all_input_keys() -> None:
    """真机动作收尾统一释放修饰键与鼠标按键（GPL-3.0 洁净室自写，思路参考 BetterGI P0 ReleaseAll）。"""
    if os.name != "nt":
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        keyeventf_keyup = 0x0002
        # Shift / Ctrl / Alt (含左右扩展键) / LWin / RWin
        for vk in (0x10, 0xA0, 0xA1, 0x11, 0xA2, 0xA3, 0x12, 0xA4, 0xA5, 0x5B, 0x5C):
            user32.keybd_event(vk, 0, keyeventf_keyup, 0)
        # Mouse Left/Right/Middle UP: 0x0004 | 0x0010 | 0x0040
        for flag in (0x0004, 0x0010, 0x0040):
            user32.mouse_event(flag, 0, 0, 0, 0)
    except Exception:  # noqa: BLE001 - 桌面隔离或无头环境绝不因清键抛错
        pass


def _platform():
    """平台服务单例（业务根 = core.BASE）。进度轮询与持久化都要它。

    与 commands._service() 同一个构造方式（都走 home.resolve()），
    但不共用那个单例：这里要拿 status/cancel 这类平台层能力。
    """
    global _PLATFORM
    if _PLATFORM is None:
        core._ensure_optiflow_summary()          # 把平台仓 src 放进 sys.path；否则 _platform 直接 ImportError
        from optiflow.home import resolve
        from optiflow.service import build_default_service

        _PLATFORM = build_default_service(output_root=resolve())
    return _PLATFORM


def _selection_from_ir(ir_path: str, prototypes: dict | None = None) -> dict:
    """从 IR 生成「外部灯位」选灯快照：按灯型分组，坐标原样进 placements。

    为什么要有这条：`RunManifest.select()` 要求先 confirmed、再选灯，选灯快照是
    「落灯数 == 选灯数」那条校验的唯一依据。界面上的选灯入口（P2）还没接，
    但图纸灯位本来就在 IR 里——先让后端能把这份快照造出来，链路才跑得通。

    型号来自调用方给的 `prototypes`（`{kind: sku}`）。**没给就写灯型，不编型号**：
    数量必须是真的，型号空着比编一个强。
    """
    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    lums = [o for st in (ir.get("storeys") or []) for sp in (st.get("spaces") or [])
            for o in (sp.get("luminaires") or [])]
    if not lums:
        raise ValueError("这张图没解析出灯位，不能按外部灯位选灯")
    protos = {str(k): str(v) for k, v in (prototypes or {}).items()}
    groups: dict[tuple[str, str], int] = {}
    placements: list[dict] = []
    for one in lums:
        kind = str(one.get("kind") or "")
        sku = protos.get(kind) or ""
        groups[(sku, kind)] = groups.get((sku, kind), 0) + 1
        placements.append({
            "x": float(one["x"]), "y": float(one["y"]),
            "z": None if one.get("z") is None else float(one["z"]),
            "rotation": [0.0, 0.0, float(one.get("rot_z") or 0.0)],
            "sku": sku,
        })
    items = [{"count": n, "sku": sku or kind, "name": sku or kind}
             for (sku, kind), n in groups.items()]
    return {"items": items, "layout_source": "external",
            "placements": placements, "basis": "图纸灯位（外部给定）"}


def _task_from_ir(ir_path: str, *, flux: float, target_lux: float,
                  ceil_h: float | None = None, room_type: str | None = None):
    """把解析出的 IR 收成平台 TaskSpec。

    只取房间轮廓与净高：布灯需要的就是这些。灯具不进 TaskSpec——
    plan 步自己算灯位，export 步读它写出的 plan.json。

    层高口径（2026-11-03 定死）：**IR 里有 ceil_h 就用 IR 的**；没有才用调用方
    给的值；调用方也没给才用 DEFAULT_CEIL_H，而且要**把「按 X m 假设」写进
    assumptions 带出去**——藏在参数默认值里的假设，用户永远看不见。
    """
    from optiflow.ir import Geometry, Metric, Point, Space, TaskSpec

    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    spaces = []
    assumed: list[str] = []
    for storey in ir.get("storeys") or []:
        for item in storey.get("spaces") or []:
            poly = item.get("polygon") or []
            if len(poly) < 3 or str(item.get("name", "")).startswith("家具_"):
                continue
            space_id = str(item.get("id") or f"space-{len(spaces)}")
            raw_h = item.get("ceil_h")
            if ceil_h:
                height = float(ceil_h)         # 调用方显式指定，最硬
            else:
                height = float(raw_h or core.DEFAULT_CEIL_H)
                assumed.append(
                    f"空间 {space_id} 未指定层高，按 {height:.1f} m 计算"
                    "（IR 的 ceil_h 来自解析配置 default_ceil_h，属于可核对的假设，"
                    "不是图纸实测；层高直接影响房间指数与利用系数，有实测值请重填）")
            spaces.append(Space(
                id=space_id,
                name=str(item.get("name") or ""),
                room_type=room_type or None,
                geometry=Geometry(
                    kind="room",
                    height=height,
                    outline=[Point(x=float(p[0]), y=float(p[1])) for p in poly],
                ),
                work_plane=0.75,
                reflectance={"ceiling": 0.7, "wall": 0.5, "floor": 0.2},
            ))
    if not spaces:
        raise ValueError("IR 里没有可用房间，无法布灯")
    return TaskSpec(
        kind="layout",
        spaces=spaces,
        # 只把界面上真能填的东西变成约束。U₀ 是真实要求，但界面没这个输入，
        # 在这里偷偷加一条 0.6 的硬指标，等于让用户为看不见的门槛失败。
        constraints=[Metric(name="illuminance_avg", target=target_lux, unit="lx")],
        extra={"flux": flux, "fixture_name": "界面任务", "assumptions": assumed},
    )


def _workflow():
    """平台工作流门面（与 _platform() 共用业务根）。"""
    return _platform().workflow


def _run_artifact_dir(run_id: str) -> Path:
    """本次运行的产物目录（runs/<run_id>/artifacts/），写入前确保存在。

    跨 run 不再共用 work/ 固定名：report.json / room.stf / overlay.svg 这类
    「一次运行会变」的产物都落这里，内容寻址的 ir_cache 仍留在 work/。
    """
    d = _workflow().store.artifact_dir(run_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _run_artifact_file(run_id: str | None, name: str) -> Path:
    """读产物：优先这次运行自己的 artifacts/，没有再退回 work/（旧 run 兼容）。

    写点迁到 ``runs/<run_id>/artifacts/`` 之后，读点必须跟着走，否则会出现
    「产物明明生成了，状态栏还说没有 / 交付包把它当缺件」。这里不建目录——
    读不到就是读不到，不冒充。
    """
    if run_id:
        try:
            p = _workflow().store.artifact_dir(run_id) / name
        except Exception:  # noqa: BLE001 - 运行不存在时按旧路径试
            p = None
        if p is not None and p.is_file():
            return p
    return WORK / name


def _sha256_file_cached(path: Path) -> str | None:
    """IES 指纹（带缓存）。同一文件按 (mtime, size) 只算一次哈希。

    为什么必须缓存：26 件灯库每刷一次面板就把 26 个文件全哈希一遍，磁盘上没什么
    但没必要。缓存键带 mtime/size，文件被换过就自动重算。
    """
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    hit = _SHA_CACHE.get(key)
    if hit:
        return hit
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    digest = h.hexdigest()
    if len(_SHA_CACHE) > 256:
        _SHA_CACHE.clear()
    _SHA_CACHE[key] = digest
    return digest


def _verify_ies_fingerprint(ies_path: str | Path, expected: str) -> dict:
    """校验「用户选的那份 IES」与「现在要送进去的那份」是不是同一个文件。

    这是身份链的闸门：不一致就**不送**，并说清两边各是什么。宁可不送，
    也不静默把另一份灯送进 DIALux——那会让交付报告里的数字与用户选的灯脱钩。
    """
    p = Path(str(ies_path)).expanduser()
    if not p.is_file():
        return {"ok": False, "code": "ies_missing",
                "message": f"IES 文件不存在：{p}"}
    want = str(expected or "").strip().lower()
    if not want:
        return {"ok": False, "code": "fingerprint_missing",
                "message": "没有要核对的指纹：先选灯，再按选中项校验",
                "path": str(p)}
    got = _sha256_file_cached(p)
    if got is None:
        return {"ok": False, "code": "ies_unreadable",
                "message": f"IES 读不了：{p}", "path": str(p)}
    if got != want:
        return {"ok": False, "code": "fingerprint_mismatch",
                "message": (f"文件被换过：记录里是 {want[:8]}…，现在这份是 {got[:8]}…。"
                            "这不是用户当时选的那盏灯，不能送进 DIALux。"),
                "path": str(p), "expected": want, "actual": got}
    return {"ok": True, "path": str(p), "sha256": got}


class _IdentityError(ValueError):
    """身份链拒绝（指纹不一致/缺失）。单独成类，好让 HTTP 层给出可断言的 code。"""


def _num_or_none(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _lamp_catalog(body: dict) -> dict:
    """灯库条目清单（只读）：内置 26 件 + 外部 JSON，带筛选与 IES 可用性。

    三件必须守住的诚实口径：

    1. **IES 缺件的条目照样列出**，标 ``ies_ok=false`` 并给路径。列表里看不到，
       比看到了但到导入那步才失败更难排查。
    2. **光通量缺 ``flux_lm`` 时用 ``flux_lm_photometric``**（IES 配光积分），
       并在 ``flux_source`` 里说明来源。平台的 26 件灯库只有后者，不补这一格
       会让内置灯库看起来是空的。
    3. 不做「一键在线获取」的承诺：``how`` 只说清本地怎么补。
    """
    import lamp_pick as LP

    criteria = body.get("criteria") if isinstance(body.get("criteria"), dict) else {}
    explicit = str(body.get("lib_path") or "").strip()
    lib = Path(explicit).expanduser() if explicit else LP._resolve_lib(criteria)
    if not lib.is_file():
        return {"ok": False, "code": "lamp_lib_missing",
                "message": f"灯库读不到：{lib}",
                "how": "把灯库 JSON 放到 standalone/samples/lamp_lib.json，或用 lib_path 指定",
                "lib": str(lib)}
    try:
        doc = json.loads(lib.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "code": "lamp_lib_unreadable",
                "message": f"灯库读不了：{str(e)[-200:]}", "lib": str(lib)}
    raw_items = doc.get("items") if isinstance(doc, dict) else doc
    if not isinstance(raw_items, list):
        return {"ok": False, "code": "lamp_lib_unreadable",
                "message": "灯库 items 不是数组", "lib": str(lib)}

    rows: list[dict] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        ies = item.get("ies") or item.get("ies_path") or item.get("ies_file") or ""
        ies_path, ies_ok = None, False
        if ies:
            cand = Path(str(ies)).expanduser()
            if not cand.is_absolute():
                cand = lib.parent / cand
            ies_path = str(cand)
            ies_ok = cand.is_file()
        flux = _num_or_none(item.get("flux_lm"))
        flux_source = str(item.get("flux_source") or "")
        if not flux and _num_or_none(item.get("flux_lm_photometric")):
            flux = _num_or_none(item.get("flux_lm_photometric"))
            flux_source = flux_source or "ies_integrated"
        rows.append({
            "sku": str(item.get("sku") or item.get("model") or ""),
            "manufacturer": str(item.get("manufacturer") or ""),
            "model": str(item.get("model") or item.get("name") or ""),
            "kind": str(item.get("kind") or ""),
            "power_w": _num_or_none(item.get("power_w") if item.get("power_w") is not None
                                    else item.get("watt")),
            "flux_lm": flux,
            "flux_source": flux_source,
            "cct_k": _num_or_none(item.get("cct_k")),
            "cri": _num_or_none(item.get("cri")),
            "beam_angle_deg": _num_or_none(item.get("beam_angle_deg")),
            "size_m": item.get("size_m"),
            "ies_file": str(ies),
            "ies_path": ies_path,
            "ies_ok": ies_ok,
            "ies_sha256": (_sha256_file_cached(Path(ies_path)) if ies_ok else None),
            "source_url": str(item.get("source_url") or ""),
            "fetched_at": str(item.get("fetched_at") or ""),
            "source_note": str(item.get("source_note") or ""),
        })

    q = str(body.get("q") or "").strip().lower()
    kind = str(body.get("kind") or "").strip().lower()
    cct = _num_or_none(body.get("cct_k"))
    max_power = _num_or_none(body.get("max_power"))
    min_flux = _num_or_none(body.get("min_flux"))
    ies_only = bool(body.get("ies_only"))

    def _keep(r: dict) -> bool:
        if ies_only and not r["ies_ok"]:
            return False
        if q and q not in f"{r['sku']} {r['model']} {r['manufacturer']}".lower():
            return False
        if kind and r["kind"].lower() != kind:
            return False
        if cct is not None and r["cct_k"] is not None and abs(r["cct_k"] - cct) > 1:
            return False
        if max_power is not None and (r["power_w"] is None or r["power_w"] > max_power):
            return False
        if min_flux is not None and (r["flux_lm"] is None or r["flux_lm"] < min_flux):
            return False
        return True

    shown = [r for r in rows if _keep(r)]

    def _efficacy(r: dict) -> float:
        if not r["flux_lm"] or not r["power_w"]:
            return -1.0
        return r["flux_lm"] / r["power_w"]

    shown.sort(key=lambda r: (-_efficacy(r), r["sku"]))
    limit = int(_num_or_none(body.get("limit")) or 0)
    if limit > 0:
        shown = shown[:limit]

    return {"ok": True, "lib": str(lib), "total": len(rows), "count": len(shown),
            "ies_ready": sum(1 for r in rows if r["ies_ok"]), "items": shown,
            "filters": {"q": q, "kind": kind, "cct_k": cct, "max_power": max_power,
                        "min_flux": min_flux, "ies_only": ies_only, "limit": limit or None},
            "note": ("IES 缺失的条目会列出但标 ies_ok=false，不能直接送进 DIALux；"
                     "光通量来自 IES 配光积分时 flux_source=ies_integrated。")}


def _lamp_candidates(body: dict) -> dict:
    """把界面多选的灯写成**候选清单**（不是选灯快照）。

    为什么只写清单：选灯快照（``workflow.select``）里的每一条都要带「这个型号落几盏」，
    而这个数字只能来自图纸灯位与型号的对应关系。界面此刻只知道「用户挑了哪几个型号」，
    不知道「哪个型号对应图纸里的哪组灯」。**替用户猜这个映射就是假成功**——
    所以这里只落清单，并把「下一步要什么」写进回执。
    """
    skus = body.get("skus")
    if isinstance(skus, str):
        skus = [s.strip() for s in skus.split(",") if s.strip()]
    if not isinstance(skus, list) or not skus:
        return {"ok": False, "code": "no_selection",
                "message": "没有选中任何灯具：先在列表里勾选型号"}
    wanted = {str(s) for s in skus}
    catalog = _lamp_catalog({k: v for k, v in body.items() if k != "skus"})
    if not catalog.get("ok"):
        return catalog
    chosen = [r for r in catalog["items"] if r["sku"] in wanted]
    missing = sorted(wanted - {r["sku"] for r in chosen})
    not_ready = [r["sku"] for r in chosen if not r["ies_ok"]]
    if not chosen:
        return {"ok": False, "code": "no_match",
                "message": f"选中的型号在灯库里找不到：{sorted(wanted)}"}
    if not_ready:
        return {"ok": False, "code": "ies_missing",
                "message": f"这些型号的 IES 文件不可用，不能送进 DIALux：{not_ready}",
                "items": chosen}

    run_id = str(body.get("run_id") or "").strip()
    out_dir = _run_artifact_dir(run_id) if run_id else WORK
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "lamp_candidates.json"
    payload = {
        "kind": "lamp_candidates",
        "note": ("候选清单，不是选灯快照：每条不含盏数。盏数只能由图纸灯位与型号的"
                 "对应关系决定，界面不猜。"),
        "lib": catalog["lib"],
        "items": [{"sku": r["sku"], "model": r["model"], "manufacturer": r["manufacturer"],
                   "kind": r["kind"], "power_w": r["power_w"], "flux_lm": r["flux_lm"],
                   "flux_source": r["flux_source"], "cct_k": r["cct_k"],
                   "ies_path": r["ies_path"], "ies_sha256": r["ies_sha256"],
                   "ies_file": r["ies_file"], "source_url": r["source_url"],
                   "fetched_at": r["fetched_at"], "source_note": r["source_note"]}
                  for r in chosen],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(path), "count": len(chosen),
            "skus": [r["sku"] for r in chosen], "missing_skus": missing,
            "next": ("若单选：把 ies_path 填进「型号 .ies」后走既有导入型号流程；"
                     "若多选：需要的盏数映射来自图纸灯位，下一步再接批量落灯。"),
            "note": payload["note"]}


def _lamp_mapping(body: dict) -> dict:
    """图纸灯位 ↔ 用户选中的型号：能确定就给方案，有歧义就 ask，**绝不猜**。

    为什么要这条：落灯快照每一条都要写「这个型号落几盏」，而这个数字只能来自
    图纸。界面只知道「用户挑了哪几个型号」。两边对不上时替用户选一个，
    就会造出「灯是错的、但流程全绿」——比报错更危险。

    规则（写死在这里，改规则要先改这段注释）：

    1. 图纸灯位按「同一房间 + 去掉序号符号 + 类型」分组，序号只表示第几盏；
    2. 类型兼容表：图纸 ``point`` 可配 ``point/downlight/panel``，``linear`` 只配 ``linear``；
       图纸类型认不出 → 直接 ask，不静默降级；
    3. 一组只对上**一个**型号 → 落进方案；对上两个以上 → ask（给出候选）；
    4. 一组一个都对不上 → ask（说明缺哪一类）；
    5. 给了 ``assignments``（用户在 ask 里选过）就按选择走，但仍要过类型兼容检查。
    """
    rid = str(body.get("run_id") or "").strip() or None
    explicit = str(body.get("ir_path") or "").strip()
    ir_path = Path(explicit).expanduser() if explicit else _run_artifact_file(rid, "ir.json")
    if not ir_path.is_file():
        return {"ok": False, "code": "no_ir",
                "message": "还没有解析结果（ir.json）：先解析图纸，再谈型号对应",
                "how": "点「解析」或「一条龙」跑一次"}

    catalog = _lamp_catalog({k: v for k, v in body.items()
                             if k not in ("skus", "assignments", "run_id", "ir_path")})
    if not catalog.get("ok"):
        return catalog
    skus = body.get("skus")
    if isinstance(skus, str):
        skus = [s.strip() for s in skus.split(",") if s.strip()]
    if not isinstance(skus, list) or not skus:
        return {"ok": False, "code": "no_selection", "message": "先勾选至少一个型号"}
    wanted = {str(s) for s in skus}
    models = [r for r in catalog["items"] if r["sku"] in wanted and r["ies_ok"]]
    if not models:
        return {"ok": False, "code": "no_usable_model",
                "message": f"选中的型号里没有可用 IES 的：{sorted(wanted)}"}

    try:
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "code": "ir_unreadable", "message": f"IR 读不了：{e}"}

    groups = _drawing_groups(ir)
    if not groups:
        return {"ok": False, "code": "no_drawing_luminaires",
                "message": "这张图的 IR 里没有灯位：布局图/灯具图都没给出灯的位置"}

    compat = {"point": {"point", "downlight", "panel"}, "linear": {"linear"}}
    asks: list[dict] = []
    chosen: dict[str, dict] = {}
    overrides = body.get("assignments") if isinstance(body.get("assignments"), dict) else {}

    for g in groups:
        allowed = compat.get(g["kind"])
        if allowed is None:
            asks.append({"group": g["id"], "reason": "unknown_kind",
                         "question": (f"{g['space']} 的 {g['symbol']}（{g['count']} 盏）"
                                      f"类型认不出（kind={g['kind'] or '空'}），"
                                      "这一组该用哪类型号？"),
                         "options": [{"sku": m["sku"], "model": m["model"]} for m in models]})
            continue
        pool = [m for m in models if str(m.get("kind") or "").lower() in allowed]
        pick = overrides.get(g["id"])
        if pick:
            by_sku = {m["sku"] for m in pool}
            if pick not in by_sku:
                asks.append({"group": g["id"], "reason": "override_incompatible",
                             "question": (f"{g['space']} 的 {g['symbol']} 是 {g['kind']} 型，"
                                          f"选的 {pick} 类型对不上"),
                             "options": [{"sku": m["sku"], "model": m["model"]} for m in pool]})
                continue
            chosen[g["id"]] = next(m for m in pool if m["sku"] == pick)
            continue
        if len(pool) == 1:
            chosen[g["id"]] = pool[0]
        elif len(pool) > 1:
            asks.append({"group": g["id"], "reason": "ambiguous",
                         "question": (f"{g['space']} 的 {g['symbol']}（{g['count']} 盏、"
                                      f"{g['kind']} 型）对上 {len(pool)} 个型号，用哪个？"),
                         "options": [{"sku": m["sku"], "model": m["model"],
                                      "power_w": m["power_w"], "flux_lm": m["flux_lm"]}
                                     for m in pool]})
        else:
            asks.append({"group": g["id"], "reason": "no_compatible_model",
                         "question": (f"{g['space']} 的 {g['symbol']} 是 {g['kind']} 型，"
                                      "但选中型号里没有这一类；要么补选一个，要么改类型"),
                         "options": [{"sku": m["sku"], "model": m["model"], "kind": m["kind"]}
                                     for m in models]})

    used = {m["sku"] for m in chosen.values()}
    unused = sorted({m["sku"] for m in models} - used)

    if asks:
        return {"ok": False, "status": "ask", "code": "need_mapping_decision",
                "message": f"{len(asks)} 组灯位需要你定型号，界面不替你猜",
                "groups": groups, "questions": asks, "unused_skus": unused,
                "how": "选完把 assignments 传回来（group → sku），或在界面上逐个点"}

    plan = {
        "kind": "lamp_plan",
        "note": "落灯方案：每组图纸灯位对应一个型号与盏数。盏数来自图纸，不来自估算。",
        "ir": str(ir_path),
        "groups": [{"id": g["id"], "space": g["space"], "symbol": g["symbol"],
                    "kind": g["kind"], "count": g["count"], "dims": g["dims"],
                    "sku": chosen[g["id"]]["sku"], "model": chosen[g["id"]]["model"],
                    "ies_path": chosen[g["id"]]["ies_path"],
                    "ies_sha256": chosen[g["id"]]["ies_sha256"]} for g in groups],
        "total_count": sum(g["count"] for g in groups),
        "unused_skus": unused,
    }
    out_dir = _run_artifact_dir(rid) if rid else WORK
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "lamp_plan.json"
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "status": "ok", "plan_path": str(path),
            "total_count": plan["total_count"], "groups": plan["groups"],
            "unused_skus": unused,
            "note": ("方案只做「型号 ↔ 灯位组」的对应；真正的批量落灯还要接 DIALux，"
                     "本步不碰真机。")}


def _drawing_groups(ir: dict) -> list[dict]:
    """按「房间 + 去序号符号 + 类型」把图纸灯位分组。

    符号里的 ``-0``/``-12`` 是第几盏，不是型号：``CIRCLE-r7.6-7`` 与
    ``CIRCLE-r7.6-8`` 是同一组。不归并就会得出「28 组各 1 盏」，
    与 DIALux 里 28 个原型那个坑是同一个形状。
    """
    def base(sym: str) -> str:
        # 「去序号」的规则只此一份（core.lum_symbol_base）：STF 灯名与落灯分组
        # 用的是同一条规则，两边各写一遍迟早会漂开。
        return core.lum_symbol_base(sym) or "（无符号）"

    out: dict[tuple, dict] = {}
    for st in ir.get("storeys") or []:
        for sp in st.get("spaces") or []:
            if str(sp.get("name", "")).startswith("家具_"):
                continue
            for lum in sp.get("luminaires") or []:
                sym = base(lum.get("symbol"))
                kind = str(lum.get("kind") or "").lower()
                key = (str(sp.get("id") or sp.get("name") or ""), sym, kind)
                g = out.get(key)
                if g is None:
                    g = {"id": f"{key[0]}|{sym}|{kind}", "space": str(sp.get("name") or key[0]),
                         "symbol": sym, "kind": kind,
                         "dims": lum.get("dims") or {}, "count": 0, "z_missing": 0}
                    out[key] = g
                g["count"] += 1
                if lum.get("z") is None:
                    g["z_missing"] += 1
    return list(out.values())


def _run_parse_config(ceil_h: float | None) -> dict:
    """工作流解析用的 ParseConfig：只写调用方显式给的层高。

    不再用 2.8 兜底：没有样本元数据、用户也没填时，入口应当拒绝，
    而不是把一个看不见的假设写进 IR。
    """
    cfg = json.loads(core.CONFIG.read_text(encoding="utf-8"))
    if ceil_h is None:
        cfg.pop("default_ceil_h", None)
    else:
        cfg["default_ceil_h"] = float(ceil_h)
    return cfg


def _sample_meta(dxf: str) -> dict:
    """按路径找随包样例元数据；自定义 DXF 返回空字典，不猜参数。"""
    try:
        target = Path(dxf).resolve()
        for s in core.sample_paths().get("samples") or []:
            if s.get("dxf") and Path(s["dxf"]).resolve() == target:
                return s
    except Exception:
        return {}
    return {}


def _sample_room_type(dxf: str) -> str | None:
    return str(_sample_meta(dxf).get("room_type") or "") or None


def _sample_ceiling_height(dxf: str) -> float | None:
    value = _sample_meta(dxf).get("ceiling_height")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _q(path: str, key: str, default: str = "") -> str:
    """URL query 参数取值（无值回 default）。"""
    from urllib.parse import parse_qs, urlparse

    return (parse_qs(urlparse(path).query).get(key) or [default])[0]


def _resolve_ceil(b: dict) -> float | None:
    """净高只认显式输入或样本元数据，不再用 2.8 之类的隐藏默认值。"""
    raw = b.get("ceil_h")
    if raw not in (None, ""):
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None
    return _sample_ceiling_height(str(b.get("dxf") or ""))


MISSING_CEIL_ERROR = "缺少净高：该图纸没有样本元数据，请在界面填写净高后再跑"


# ── 结构化错误：一个失败回执必须同时说清「哪种失败 / 人话 / 下一步」─────────
# 界面层提过一条真事：指标页曾把「动作 package 参数类型不对（期望 json，拿到 xxx.pdf）」
# 直接甩给用户。那种句子是**实现术语**，用户拿到只会更糊涂。所以这里定死三件套：
#   error_code  给程序判分支（不改文案也能稳定匹配）
#   error       给人看的句子（保持字符串，旧界面拿它拼提示，不能变对象）
#   hint        下一步点哪里（没想清楚就别写，宁可空）
ERROR_HINTS: dict[str, str] = {
    "missing_dxf": "先选一张布局图（.dxf）",
    "missing_ceiling_height": "在「净高」里填实际净高（208 是 3.98 m），再点一次",
    "missing_pdf": "先把 DIALux 导出的报告 PDF 选上",
    "missing_param": "把必填项补全再试",
    "unknown_action": "这个动作后端没有登记，先确认界面上这个按钮该不该存在",
    "busy": "真机同一时刻只跑一个动作：等这次结束，或先点停止",
    "no_run": "这个任务找不到现场（多半是服务重启过），重新跑一次",
    "parse_failed": "解析没过：展开「检查项」看哪一条红的，常见是墙线没闭合或图层名不对",
    "deliver_incomplete": "交付包已经打出来了，但缺件清单里的东西还得补",
}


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
        "hint": hint if hint is not None else ERROR_HINTS.get(code, ""),
    }
    out.update(extra)
    return out


def _fail_from_exception(exc: Exception) -> dict:
    """异常兜底：只在入口层用。能写死 code 的地方不要走这里（异常文本会漂）。"""
    text = str(exc)
    if isinstance(exc, KeyError):
        return _fail("unknown_action", text.strip("'\""))
    if isinstance(exc, RuntimeError):
        return _fail("busy", text)
    if isinstance(exc, FileNotFoundError):
        return _fail("missing_param", text[-300:])
    return _fail("bad_request", text[-300:] or type(exc).__name__)


# ── 解析缓存与动作落账（P0：同一张图只解析一次，每个动作都有 run_id）────────
_IR_CACHE: dict[tuple, dict] = {}
_IR_CACHE_LOCK = threading.Lock()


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
    return (_file_stamp(dxf), _file_stamp(dxf_lum),
            round(float(ceil_h or core.DEFAULT_CEIL_H), 3))


def _parse_cached(dxf: str, dxf_lum: str | None, ceil_h: float) -> dict:
    """同一张图 + 同一层高只解析一次；IR 落盘到 ``work/ir_cache/``。

    之前 ``/api/parse``、``/api/overlay``、``/api/inputs`` 各解析一遍，同一张图
    点三次就解析三次（实测 1.48 s/次）。现在只认这个入口，键里带 mtime，
    图纸改过会自动失效。
    """
    key = _ir_cache_key(dxf, dxf_lum, ceil_h)
    with _IR_CACHE_LOCK:
        hit = _IR_CACHE.get(key)
        if hit and Path(hit["ir_path"]).is_file():
            return hit

    digest = hashlib.sha1(repr(key).encode("utf-8")).hexdigest()[:12]
    out = WORK / "ir_cache" / f"ir_{digest}.json"
    parsed = _registry_call("dialux.parse", {
        "dxf": dxf, "out": str(out), "dxf_lum": dxf_lum, "ceil_h": key[2]})
    if not parsed.get("ir_path") or not Path(parsed["ir_path"]).is_file():
        raise RuntimeError("解析没有产出 IR 文件")

    with _IR_CACHE_LOCK:
        _IR_CACHE[key] = parsed
    return parsed


def _ensure_run(b: dict, *, kind: str = "dxf") -> str:
    """沿用请求里的 run_id（未终态），否则新开一次运行。

    终态运行不再接新证据：解析失败后重试应当是新的一次运行，不是往失败单里
    继续塞产物。
    """
    wf = _workflow()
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
    return _workflow().record_action(run_id, **kwargs)


def _dialux_pids() -> list[int]:
    """当前在跑的 DIALux 进程。只读 tasklist，不碰窗口。"""
    try:
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq DIALux_x64.exe",
             "/NH", "/FO", "CSV"],
            capture_output=True, timeout=5, **core.NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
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
        ps1 = Path(getattr(core, "REPO", "") or "") / "src/executor/uia/dump_dialux_tree.ps1"
    except Exception:
        ps1 = None
    if not ps1 or not ps1.is_file():
        return {"ok": False, "error": f"dump 脚本缺失：{ps1}"}
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(ps1), "-TargetPid", str(int(pid))],
            capture_output=True, timeout=60, text=True, encoding="utf-8",
            errors="replace", **core.NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "error": f"dump 跑不起来：{e}"}
    out = (r.stdout or "").strip()
    if not out or out.startswith("NO_"):
        return {"ok": False, "error": out or "无输出", "stderr": (r.stderr or "")[-500:]}
    return {"ok": True, "pid": int(pid), "lines": out.splitlines()}


def _last_real_result() -> dict:
    """最近一次登记过实算结果的运行；没有就返回空字典，不编。"""
    try:
        runs = _workflow().list_runs()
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


# ── 真机动作的 HTTP 入口（P2：让界面能点，不用再开 Tk）────────────────────
_REAL_JOBS: dict[str, dict] = {}
_REAL_LOCK = threading.Lock()
_REAL_ACTIVE: str | None = None

#: 允许从 HTTP 触发的动作。只开主航道需要的，不把 9 个真机动作全暴露。
_REAL_ACTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "launch_dialux": ("dialux.real.launch_dialux", ("evo",)),
    "calculate": ("dialux.real.calculate", ()),
    "import_stf": ("dialux.real.import_stf", ("stf",)),
    "import_luminaire": ("dialux.real.import_luminaire", ("ies",)),
    "place_luminaire_at": ("dialux.real.place_luminaire_at", ("placements",)),
    "place_luminaires": ("dialux.real.place_luminaires", ("ies",)),
    "replace_luminaires": ("dialux.real.replace_luminaires", ("ies", "source_prototype")),
    "place_furniture": ("dialux.real.place_furniture", ("furniture",)),
    "calc_surfaces": ("dialux.real.calc_surfaces", ()),
    "calc_points": ("dialux.real.calc_points", ()),
    "ugr": ("dialux.real.ugr", ()),
    "export_report": ("dialux.real.export_report", ("pdf",)),
}


def _real_job_snapshot(run_id: str) -> dict | None:
    with _REAL_LOCK:
        job = _REAL_JOBS.get(run_id)
        if job is None:
            return None
        out = dict(job)
        out["steps"] = list(job.get("steps") or [])
        out.pop("params", None)
    try:
        out["manifest_stage"] = _workflow().status(run_id).get("stage")
    except Exception:
        out["manifest_stage"] = out.get("stage") or "queued"
    end = out.pop("finished_at", None) or time.time()
    started = out.pop("started_at", None) or end
    out["elapsed"] = round(end - started, 1)
    out["ok"] = True
    return out


def _append_step(job: dict, ev: dict) -> None:
    """runner 的 STEP 事件 → job 的步骤流（进度、消息一起更新）。"""
    with _REAL_LOCK:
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
    with _REAL_LOCK:
        job["status"] = "done"
        job["receipt"] = receipt
        job["percent"] = 100.0
        job["message"] = "完成"
        job["finished_at"] = time.time()
        if run_id is not None and _REAL_ACTIVE == run_id:
            _REAL_ACTIVE = None


def _begin_activity(run_id: str, action: str) -> None:
    """动作开始：把运行标回 running，并留「在途」标记。

    死在动作中间时，这个标记就是重启后唯一能认出「没收尾」的证据——
    光看 status 会把它当成「就绪」。写失败不影响动作本身。
    """
    try:
        _workflow().begin_activity(run_id, action, run_id)
    except Exception as exc:  # noqa: BLE001 - 清单写不动，动作照跑
        print(f"[activity] begin skipped: {exc}", flush=True)


def _end_activity(run_id: str, note: str = "") -> None:
    try:
        _workflow().end_activity(run_id, note)
    except Exception as exc:  # noqa: BLE001 - 收尾写不动，不能盖掉动作结果
        print(f"[activity] end skipped: {exc}", flush=True)


def _job_failed(run_id: str, job: dict, exc: BaseException, short: str,
                cleanup=None) -> None:
    """失败落到 job 上，不甩给 HTTP 线程；清单登记与收尾清理先于终态/解锁原子落地。"""
    global _REAL_ACTIVE
    with _REAL_LOCK:
        cancelled = bool(job.get("cancel_requested"))
    err_str = str(exc)[-500:]
    msg = ("已取消" if cancelled else "失败：") + err_str
    code = getattr(exc, "code", None)
    try:
        _note_action(run_id, receipt={"action": short, "ok": False,
                                      "detail": msg[:200]})
    except Exception:  # noqa: BLE001 - 动作已失败，清单再失败也不能盖掉原文
        pass
    if cleanup is not None:
        try:
            cleanup()
        except Exception:  # noqa: BLE001 - 清理异常不盖掉原始失败
            pass
    with _REAL_LOCK:
        job["status"] = "cancelled" if cancelled else "failed"
        job["error"] = err_str
        job["message"] = msg
        # 异常带 code 就一起带出去（结构化错误：脚本/走查要断言，人只看 message）
        if code:
            job["code"] = str(code)
        job["finished_at"] = time.time()
        if _REAL_ACTIVE == run_id:
            _REAL_ACTIVE = None


def _count_evo_luminaires(evo: str | None) -> int | None:
    """数工程里现在有几盏灯（离线读 .evo）。

    为什么不信回执里的 placed：2026-12-03 三次落灯都在第 22 盏后卡住、600 s 超时判失败，
    但解包 .evo 是 28 盏——回执说的「落了几盏」和工程里的「现在有几盏」是两件事。
    读不到就返回 None，不猜。
    """
    if not evo:
        return None
    path = Path(evo).expanduser()
    if not path.is_file():
        return None
    repo = str(getattr(core, "REPO", "") or "")
    code = (
        "import json,sys\n"
        f"sys.path.insert(0, {repo!r})\n"
        "from src.executor.evo_inspect import inspect_evo\n"
        f"print(len(inspect_evo({str(path)!r}).get('luminaires') or []))\n"
    )
    try:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, timeout=90, encoding="utf-8", errors="replace", **core.NO_WINDOW)
        if r.returncode != 0:
            return None
        return int((r.stdout or "").strip().splitlines()[-1])
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _project_evo(run_id: str) -> str | None:
    """这次运行打开的是哪个工程（launch 时记下的）。"""
    try:
        details = _workflow().status(run_id).get("details") or {}
    except (KeyError, ValueError):
        return None
    return ((details.get("project") or {}).get("evo")) or None


def _evo_counts(evo: str | None) -> dict | None:
    """离线读 .evo 数原型：`Element` / `Prototype` 两个数不用 DIALux 也能拿。

    判定口径（2026-12-08 实测，见技能 guangshu-runtime-audit §5）：
      28 Element /  2 Prototype → 批量换型，正确终态；
      28 Element / 28 Prototype → 灯名还是逐盏唯一，批量能力不存在。
    读不到就返回 None，不猜一个数糊过去。
    """
    import collections
    import re
    import zipfile

    if not evo:
        return None
    path = Path(evo).expanduser()
    if not path.is_file():
        return None
    try:
        with zipfile.ZipFile(path) as z:
            raw = z.read("Project/ProjectData/ProjectData.dat")
    except (KeyError, OSError, zipfile.BadZipFile):
        return None
    types = collections.Counter(
        re.findall(r"=\s*([A-Za-z_]+)\s*\(", raw.decode("utf-8-sig", "replace")))
    return {"elements": int(types.get("LuminaireElement", 0)),
            "prototypes": int(types.get("LuminairePrototype", 0))}


def _plan_models(plan: dict) -> list[str]:
    """方案里要用的型号（去重，保持方案里的顺序）。"""
    out: list[str] = []
    for g in plan.get("groups") or []:
        model = str(g.get("model") or g.get("sku") or "").strip()
        if model and model not in out:
            out.append(model)
    return out


def _replace_from_plan(run_id: str | None, evo: str | None = None,
                       ensure_import: bool = True,
                       plan_path: str | None = None,
                       trace_path: str | None = None,
                       assume_selected: bool = False) -> dict:
    """把「落灯方案」变成 DIALux 里的批量换型：一次型号一次调用。

    为什么不去点画布：STF 导入时灯位已经按补灯图的坐标就位（占位符，2026-10-05
    真机复验 36/36）。缺的只是配光——按型号「更换该类型的所有灯具」即可，
    动作数 = 型号数（本例 2），不是灯数（28），且位置不动。

    前置（缺一不可，缺了就明说，不猜）：
      1. `lamp_plan.json`：型号 ↔ 灯位组 ↔ 盏数；
      2. `stf_luminaires.json` 的灯名 == 型号名：否则 DIALux 里的原型名对不上，
         换型会找不到源类型（那时要重跑「生成 DIALux 输入」）。
    """
    plan_path = Path(plan_path) if plan_path else _run_artifact_file(run_id, "lamp_plan.json")
    if not plan_path.is_file():
        raise ValueError("还没有落灯方案（lamp_plan.json）：先勾型号、点「生成落灯方案」")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"落灯方案读不了：{e}") from e
    models = _plan_models(plan)
    if not models:
        raise ValueError("落灯方案里没有型号：`groups[].model` 全空")

    trace_path = Path(trace_path) if trace_path else _run_artifact_file(run_id, "stf_luminaires.json")
    try:
        trace = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else {}
    except (OSError, ValueError):
        trace = {}
    lamps = [t for t in (trace.get("lamps") or []) if t.get("model")]
    if not lamps:
        raise ValueError(
            "STF 还是按图纸符号命名的（stf_luminaires.json 里没有型号）："
            "先在「灯具选择」生成落灯方案，再重跑「生成 DIALux 输入」，让 STF 带上型号名")

    by_model: dict[str, list[dict]] = {}
    for t in lamps:
        by_model.setdefault(str(t["model"]), []).append(t)
    # 两个型号清洗后同名（`A B` 与 `A-B`）→ DIALux 里是同一个原型，
    # 第二次换型会找不到源类型。当场拒，别换到一半才发现。
    stf_names = {m: core.lum_name_for({"model": m}) for m in models}
    clash = len(set(stf_names.values())) != len(stf_names)
    if clash:
        dupes = sorted({n for n in stf_names.values()
                        if list(stf_names.values()).count(n) > 1})
        raise ValueError(f"型号名清洗后重名：{dupes}。改一个型号名再来换型")
    plan_count = {m: sum(int(g.get("count") or 0) for g in plan.get("groups") or []
                         if str(g.get("model") or g.get("sku") or "").strip() == m)
                  for m in models}
    drift = {m: {"plan": plan_count.get(m, 0), "stf": len(by_model.get(m) or [])}
             for m in models if plan_count.get(m, 0) != len(by_model.get(m) or [])}
    if drift:
        raise ValueError(
            f"落灯方案与 STF 灯位对不上：{drift}。图纸改过就重跑「生成 DIALux 输入」再换型")

    evo = str(evo or "").strip() or (_project_evo(run_id) if run_id else None)
    counts = _evo_counts(evo)
    imported = False
    if ensure_import:
        # 总是重导 STF（2026-12-11）：盏数相等不代表「全是占位符」——换了一半的
        # 工程也是 28 盏（16 真 + 12 占位），只按盏数判会跳过导入，把剩余占位符
        # 错当成第一个型号换掉。重导回 28 占位符再按型号换，动作数=型号数。
        stf = _run_artifact_file(run_id, "room.stf")
        if not stf.is_file():
            raise ValueError("还没有 STF：先点「生成 DIALux 输入」")
        _registry_call("dialux.real.import_stf", {"stf": str(stf)})
        imported = True
        # DIALux 导入 STF 后把结果存回 run 目录的 room.evo（与 room.stf 同茎），
        # 不是前端「工程 .evo」字段——那可能还指向另一个空工程。以 room.evo 为准。
        out_evo = _run_artifact_file(run_id, "room.evo")
        counts = _evo_counts(out_evo) if out_evo.is_file() else None
        if counts is None or int(counts.get("elements") or 0) == 0:
            raise ValueError(
                "STF 导入动作已跑，但工程里还是 0 个灯位（DIALux 没重建场景）。"
                "看 DIALux 有没有弹报错框：点掉后重试；还不行就截当前 DIALux 界面发我")

    calls: list[dict] = []
    for model in models:
        group = next(g for g in plan.get("groups") or []
                     if str(g.get("model") or g.get("sku") or "").strip() == model)
        ies = str(group.get("ies_path") or "")
        want = str(group.get("ies_sha256") or "")
        if want:
            check = _verify_ies_fingerprint(ies, want)
            if not check.get("ok"):
                # 身份链：型号文件被换过就不换型（否则报告里的灯与选的对不上）。
                raise _IdentityError(check.get("message") or "IES 指纹校验没通过")
        name = stf_names[model]
        rec = _registry_call("dialux.real.replace_luminaires", {
            "ies": ies, "source_prototype": name,
            # DIALux 给 STF 占位原型起的是它自己的名字（占位符 N），型号名对不上；
            # 带上盏数与占位符序号，驱动按序号匹配占位项。
            "source_count": len(by_model.get(model) or []),
            "source_ordinal": models.index(model) + 1,
            "assume_selected": bool(assume_selected),
            "prototype_name": model, "scope": "all"})
        steps = (rec.get("data") or {}).get("steps") if isinstance(rec.get("data"), dict) else rec.get("steps")
        calls.append({"model": model, "source_prototype": name, "ies": ies,
                      "count": len(by_model.get(model) or []), "steps": steps,
                      "ok": bool(rec.get("ok", True))})

    expected = {"elements": int(plan.get("total_count") or sum(plan_count.values())),
                "prototypes": len(models)}
    verdict = "未验"
    if counts:
        verdict = ("批量换型（正确终态）"
                   if counts["prototypes"] == expected["prototypes"] and
                   counts["elements"] == expected["elements"]
                   else "与方案对不上：看 elements/prototypes 两个数")
    return {"ok": all(c["ok"] for c in calls), "models": len(models),
            "calls": calls, "imported_stf": imported,
            "expected": expected, "evo_counts": counts, "verdict": verdict,
            "note": "位置来自 STF（补灯图坐标）；这里只换配光，不动几何。"}


def _placements_requested(params: dict) -> int | None:
    """这次请求了几盏——调用方手里的事实，回执丢了也还在。"""
    rows = params.get("placements")
    if isinstance(rows, list) and rows:
        return len(rows)
    return None


def _placement_evidence(receipt: dict | None, before: int | None,
                        evo: str | None, requested_hint: int | None = None) -> tuple[dict, str]:
    """落灯的证据：**回执说的** 与 **工程里真有的** 分开记。

    回执里的 `placed` 只数「步骤流里 ok 的盏」——步骤流断在 22 盏，它就报 22；
    而工程里可能已经是 28 盏（2026-12-03 三次都这样）。
    所以这里同时记 baseline（落之前几盏）、after（落之后几盏）、expected（应该几盏），
    对不上就写进 mismatch，别让「回执说 22、文件里 28」这种矛盾沉在日志里。

    ``requested_hint`` 给「回执根本没回来」时用（超时/被杀）：请求了几盏是调用方
    手里就有的事实，不该因为回执丢了就变成 null。

    ``already`` 是落灯前去重掉的盏数（工程里已有、这次跳过）。它一出现，
    「工程里本来就有灯」就不再是问题——**同一批灯重跑一遍**，灯数不变才是对的；
    真正要拦的是「本来有灯，却一盏都没抵掉，又落了一整套」（56 盏的来历）。
    """
    data = (receipt or {}).get("data")
    if not isinstance(data, dict):
        # 壳侧 handler 把回执平铺成 {steps, requested, placed, ...}，没有 "data" 这层；
        # dc runner 的原生回执才有 {data: {...}}。两种都认，别因层级不同把 already 读丢。
        data = receipt or {}
    requested = data.get("requested")
    if requested is None:
        requested = requested_hint
    placed = data.get("placed")
    failed = data.get("failed")
    already = data.get("already")
    try:
        already = int(already or 0)
    except (TypeError, ValueError):
        already = 0
    after = _count_evo_luminaires(evo)
    expected = None
    if before is not None:
        if requested is not None:
            # 期望 = 基准 + 本次**打算**落的盏数（清单减去已在工程里抵掉的）。
            # 不能写成 基准 + placed：那等于拿回执给自己打分，少落也自洽。
            expected = int(before) + max(0, int(requested) - already)
        elif placed is not None:
            expected = int(before) + int(placed)
    out = {"requested": requested, "placed": placed, "failed": failed,
           "already": already or None,
           "baseline": before, "after": after, "expected": expected,
           "deduped": bool(data.get("deduped"))}
    bits = []
    if placed is not None and requested is not None:
        bits.append(f"回执落 {placed}/{requested} 盏")
    if already:
        bits.append(f"工程里已有 {already} 盏与清单重合，已跳过（幂等重跑）")
    if after is not None:
        bits.append(f"工程里现在 {after} 盏")
    if before:
        # 落灯是**加法**：工程里本来就有灯，再落一遍就是 N+M。
        # 但若 already>0，说明这一批正是拿已有那批抵掉的，不算重复。
        out["preexisting"] = int(before)
        if not already:
            bits.append(f"工程里本来就有 {before} 盏，且与清单不重合（落灯是加法，不清场）")
    if expected is not None and after is not None and after != expected:
        bits.append(f"与期望 {expected} 盏不一致（落多了或落了两次）")
        out["mismatch"] = True
    if (failed or 0) > 0:
        bits.append(f"{failed} 盏没落成")
    out["blocked"] = bool(out.get("mismatch") or (failed or 0) > 0
                          or (out.get("preexisting") and not already))
    return out, "；".join(bits) or "完成"


def _run_real_job(run_id: str, command: str, params: dict) -> None:
    """后台跑一个真机动作，把每一步写进 job；终态与解锁同锁原子落地。"""
    global _REAL_ACTIVE
    import app_real

    job = _REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _append_step(job, ev))
    short = command.rsplit(".", 1)[-1]
    evo = _project_evo(run_id) or (params.get("evo") if short == "launch_dialux" else None)
    placing = short == "place_luminaire_at"
    before = _count_evo_luminaires(evo) if placing else None
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _release_all_input_keys()
        _end_activity(run_id, f"动作收尾：{short}")
        app_real.set_step_sink(None)

    try:
        _begin_activity(run_id, short)
        # run_id 是**传输层字段**（把这次动作挂到哪一次运行上），不是动作参数。
        # 以前整个 body 原样丢给注册表，于是带上 run_id 就报「不认识参数」，
        # 真机动作只能各开一次运行 —— 六步轨道因此永远串不到同一条清单上。
        # 只剥这一个键：其余多给的键仍然照旧报错，不静默吞拼错的参数名。
        cmd_params = {k: v for k, v in params.items() if k != "run_id"}
        if placing and evo and not cmd_params.get("evo"):
            # 去重的依据是"工程里已经有哪些灯"：壳知道这次开的是哪个 .evo，
            # 调用方不知道。不带下去，dc 只能照落——重跑一次就多一套灯。
            cmd_params["evo"] = str(Path(evo).expanduser())
        receipt = _registry_call(command, cmd_params)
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
            details["placement"], detail_text = _placement_evidence(
                receipt, before, evo, requested_hint=_placements_requested(params))
            if details["placement"].get("blocked"):
                # 动作本身跑完了，但灯数对不上 / 工程里本来就有灯——这是要人看的事实，不是成功。
                ok_flag = False
                details["real"]["ok"] = False
                extra_msg = f"落灯完成但灯数不对：{detail_text}"
        try:
            _note_action(
                run_id, stage=stage, details=details,
                receipt={"action": short, "ok": ok_flag, "detail": detail_text})
        except Exception as exc:  # noqa: BLE001 - 动作已成功，清单失败不能反手判死
            print(f"[real] manifest update failed: {exc}", flush=True)
        _cleanup()
        _job_done(job, receipt, run_id=run_id)
        if extra_msg is not None:
            with _REAL_LOCK:
                job["message"] = extra_msg
    except Exception as exc:  # noqa: BLE001 - 真机失败要落到 job，不甩给 HTTP 线程
        if placing:
            # 失败也要记账：文件里到底多了几盏，是判断「真失败」还是「假失败」的唯一依据。
            try:
                evidence, text = _placement_evidence(
                    None, before, evo, requested_hint=_placements_requested(params))
                _note_action(run_id, details={"placement": evidence})
                if (evidence.get("after") is not None
                        and evidence.get("expected") == evidence.get("after")
                        and not evidence.get("failed")):
                    # 回执说失败、工程里盏数却齐了——这是「假失败」，按事实改判。
                    # 2026-12-03 三次落灯都这样：第 22 盏后卡死 600 s，
                    # 但 .evo 里 28 盏早就落了、也存了。
                    _note_action(
                        run_id, stage="inputs_ready",
                        details={"real": {"action": short, "ok": True, "note": "回执超时，按工程盏数改判"}},
                        receipt={"action": short, "ok": True, "detail": text})
                    _cleanup()
                    with _REAL_LOCK:
                        job["status"] = "done"
                        job["error"] = None
                        job["message"] = f"落灯完成（收尾没回来）：{text}"
                        job["finished_at"] = time.time()
                        if _REAL_ACTIVE == run_id:
                            _REAL_ACTIVE = None
                    return
            except Exception as inner:  # noqa: BLE001 - 记账失败不能盖掉原始错误
                print(f"[real] placement evidence failed: {inner}", flush=True)
        _job_failed(run_id, job, exc, short, cleanup=_cleanup)
    finally:
        _cleanup()
        with _REAL_LOCK:
            if _REAL_ACTIVE == run_id:
                _REAL_ACTIVE = None


def _readout_once(pdf: str, run_id: str | None = None) -> dict:
    """计算 → 导出 PDF → 抽数，返回 values。三段缺一不可，顺序不能换。

    ``run_id`` 给了就把 report.html/json 落进该运行的 artifacts/；
    没给（CLI 一条龙、旧调用方）仍落 WORK，保持原契约不变。
    """
    calc_started_at = time.time()
    _registry_call("dialux.real.calculate", {})
    try:
        _registry_call("dialux.real.export_report", {"pdf": pdf})
    except Exception as exc:  # noqa: BLE001 - 导出失败要给人话，不甩 UIA 扫描日志
        raise RuntimeError(
            f"计算完成了，但「导出报告」没通过：{str(exc)[:200]}。\n"
            "默认先走 DIALux 原生「另存为 → PDF」含完整渲染，失败会自动退回打印对话框。\n"
            "绕法：在 DIALux 里手工另存/导出一次 PDF，填进「DIALux 报告 PDF」再点「从 PDF 取实测」，实测值照样能出。"
        ) from exc
    out_dir = _run_artifact_dir(run_id) if run_id else WORK
    import inspect
    if "not_before" in inspect.signature(core.extract_report).parameters:
        rep = core.extract_report(pdf, out_dir / "report.html", out_dir / "report.json",
                                  not_before=calc_started_at - 2.0)
    else:
        rep = core.extract_report(pdf, out_dir / "report.html", out_dir / "report.json")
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

    job = _REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _append_step(job, ev))
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _release_all_input_keys()
        _end_activity(run_id, "读数收尾")
        app_real.set_step_sink(None)

    try:
        _begin_activity(run_id, "readout")
        values = _readout_once(pdf, run_id)
        try:
            manifest = _workflow().status(run_id)
        except (KeyError, ValueError):
            manifest = None
        estimate, actual = _report_split(values, manifest)
        # 数量校验：有选灯快照就必须对上；没有就明写「未核对」，不许静默通过。
        ok_count, count_note = _real_results_check(manifest, values.get("luminaire_count"))
        if not ok_count:
            try:
                _note_action(
                    run_id,
                    details={"real": {"action": "readout", "ok": False, "note": count_note}},
                    receipt={"action": "real_results", "ok": False, "detail": count_note})
                _workflow().fail(run_id, count_note)
            except Exception as exc:  # noqa: BLE001 - 落账失败也要把异常抛出去
                print(f"[readout] count-check persist failed: {exc}", flush=True)
            raise RuntimeError(count_note)
        receipt = {"ok": True, "pdf": pdf, "values": values,
                   "estimate": estimate, "actual": actual,
                   "criteria": _criteria_payload()["criteria"],
                   "count_check": count_note}
        artifacts = [{"key": "dialux_report_pdf", "path": pdf,
                      "source": "dialux_report", "step": "readout"},
                     {"key": "report_json", "path": str(_run_artifact_dir(run_id) / "report.json"),
                      "source": "report", "step": "readout"}]
        evo_art = _run_artifact_file(run_id, "room.evo")
        evo_summary = None
        if evo_art.is_file():
            artifacts.append({"key": "dialux_project", "path": str(evo_art),
                              "source": "dialux_project", "step": "readout"})
            try:
                sel = (manifest or {}).get("selection") or {}
                sel_count = sel.get("total_count")
                if sel_count is None and sel.get("items"):
                    sel_count = sum(int(i.get("count") or 0) for i in sel["items"])
                stf_art = _run_artifact_file(run_id, "room.stf")
                evo_raw = core.inspect_evo_fast(
                    evo_art,
                    expected_count=int(sel_count) if sel_count is not None else None,
                    expected_stf_path=stf_art if stf_art.is_file() else None,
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
        try:
            _note_action(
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
                                          **({"evo_check": evo_summary} if evo_summary else {})},
                         "report": {"fields": len(values)}},
                receipt={"action": "readout", "ok": True,
                         "detail": f"{len(actual.get('metrics') or {})} 项实测"})
        except Exception as exc:  # noqa: BLE001 - 读数已成功，清单失败不能反手判死
            print(f"[readout] manifest update failed: {exc}", flush=True)
        _cleanup()
        _job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        _job_failed(run_id, job, exc, "readout", cleanup=_cleanup)
    finally:
        _cleanup()
        with _REAL_LOCK:
            if _REAL_ACTIVE == run_id:
                _REAL_ACTIVE = None


def _reserve_real(kind: str, body: dict, action: str) -> str:
    """占住真机 → 建 run → 建 job。任何一个真机动作都必须先过这一关。"""
    global _REAL_ACTIVE
    with _REAL_LOCK:
        if _REAL_ACTIVE is not None:
            raise RuntimeError("真机忙：同一时刻只允许一个真机动作，等当前这次结束")
        _REAL_ACTIVE = "__pending__"
    try:
        run_id = _ensure_run(body, kind=kind)
    except Exception:
        with _REAL_LOCK:
            _REAL_ACTIVE = None
        raise
    with _REAL_LOCK:
        _REAL_ACTIVE = run_id
        _REAL_JOBS[run_id] = {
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
    spec = _REAL_ACTIONS.get(name)
    if spec is None:
        raise KeyError(f"未知真机动作：{name}")
    command, required = spec
    if name == "import_stf" and not body.get("stf"):
        # 不让人去手抄 STF 路径：这次运行自己生成的 room.stf 就是默认值。
        rid = str(body.get("run_id") or "").strip() or None
        p = _run_artifact_file(rid, "room.stf")
        if not p.is_file():
            raise ValueError("还没有 STF：先点「生成 DIALux 输入」")
        body["stf"] = str(p)
    missing = [k for k in required if body.get(k) in (None, "", [])]
    if missing:
        raise ValueError("缺少参数：" + "、".join(missing))
    if body.get("ies") and body.get("ies_sha256"):
        check = _verify_ies_fingerprint(body["ies"], body["ies_sha256"])
        if not check.get("ok"):
            raise _IdentityError(check.get("message") or "IES 指纹校验没通过")
    if name == "place_luminaires":
        # 堵死自动布灯：同一份图纸已经有落灯方案时，DIALux 的「按空间排布」会
        # 把补灯图给的坐标丢掉——快，但是错的。落灯只走「STF 带坐标 + 按型号换配光」。
        rid = str(body.get("run_id") or "").strip() or None
        if _run_artifact_file(rid, "lamp_plan.json").is_file():
            raise ValueError(
                "这张图有落灯方案：自动布灯会把补灯图给的坐标覆盖掉。"
                "改点「按方案换型」（/api/real/replace_from_plan）——位置来自 STF，只换配光")
    run_id = _reserve_real(f"real:{name}", body, name)
    threading.Thread(target=_run_real_job, args=(run_id, command, dict(body)),
                     daemon=True, name=f"real-{name}-{run_id}").start()
    return run_id


def _start_readout_job(body: dict) -> str:
    """算完读数：pdf 落到 WORK/report.pdf（没给就用默认位置）。"""
    pdf = str(body.get("pdf") or WORK / "report.pdf")
    out = Path(pdf).expanduser()
    if out.suffix.lower() != ".pdf":
        raise ValueError("pdf 必须是 .pdf 文件路径（不是目录）")
    if not out.parent.is_dir():
        raise ValueError(f"pdf 所在目录不存在：{out.parent}")
    run_id = _reserve_real("real:readout", body, "readout")
    threading.Thread(target=_run_readout_job, args=(run_id, str(out)),
                     daemon=True, name=f"readout-{run_id}").start()
    return run_id


def _run_plan_job(run_id: str, body: dict) -> None:
    """按方案换型：复合动作（一次型号一次 replace），与 readout 同一种 job 形状。

    为什么不进 `_REAL_ACTIONS`：那张表里的每一项都对应**平台的一条命令**
    （`test_every_http_real_action_is_registered` 钉着）。这里是壳的编排，
    底下只走既有的 `dialux.real.replace_luminaires`，所以和 readout 一样
    单开一个入口，不假装平台多了一条命令。
    """
    global _REAL_ACTIVE
    import app_real

    job = _REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _append_step(job, ev))
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _release_all_input_keys()
        _end_activity(run_id, "换型收尾")
        app_real.set_step_sink(None)

    try:
        receipt = _replace_from_plan(
            run_id, evo=body.get("evo"),
            plan_path=body.get("plan_path"), trace_path=body.get("trace_path"),
            assume_selected=bool(body.get("assume_selected")))
        counts = receipt.get("evo_counts") or {}
        detail = (f"{receipt.get('models')} 个型号换型；"
                  f"原型 {counts.get('prototypes', '?')} / 灯 {counts.get('elements', '?')}；"
                  f"{receipt.get('verdict')}")
        try:
            _note_action(
                run_id, stage="inputs_ready",
                details={"real": {"action": "replace_from_plan",
                                  "ok": bool(receipt.get("ok"))},
                         # 验收证据：型号数、每次调用的源原型、.evo 里的两数
                         "replace": receipt, "placement": {"mode": "batch_by_model"}},
                receipt={"action": "replace_from_plan", "ok": bool(receipt.get("ok")),
                         "detail": detail})
        except Exception as exc:  # noqa: BLE001 - 换型已成功，清单失败不能反手判死
            print(f"[replace] manifest update failed: {exc}", flush=True)
        _cleanup()
        _job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        _job_failed(run_id, job, exc, "replace_from_plan", cleanup=_cleanup)
    finally:
        _cleanup()
        with _REAL_LOCK:
            if _REAL_ACTIVE == run_id:
                _REAL_ACTIVE = None




def _find_latest_artifact(name: str) -> Path | None:
    """按 mtime 找最近一次落盘的同名产物（work/ 与 runs/*/artifacts/）。

    只用于「方案/STF 必须成对」的兜底；找到的是路径，不是内容猜测。
    """
    cands: list[Path] = [WORK / name]
    try:
        cands += [d / "artifacts" / name for d in (WORK.parent / "runs").glob("run-*")]
    except OSError:
        pass
    files = [p for p in cands if p.is_file()]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None

def _plan_pair_ok(plan_path: Path, trace_path: Path | None = None) -> bool:
    """方案与回溯表必须同源同代：型号一致、模型不空。

    2026-12-10 真机：work/lamp_plan.json 是新的，但 work/stf_luminaires.json
    停在 16:43（旧图纸符号表）。只看方案存在会选到这对错配，换型永远失败。
    """
    if not plan_path.is_file():
        return False
    trace_path = trace_path or plan_path.with_name("stf_luminaires.json")
    if not trace_path.is_file():
        return False
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    models = [str(g.get("model") or g.get("sku") or "").strip()
              for g in plan.get("groups") or []]
    models = [m for m in models if m]
    trace_models = [str(m).strip() for m in (trace.get("models") or []) if str(m).strip()]
    return bool(models) and set(models) == set(trace_models)


def _latest_valid_plan_pair() -> tuple[Path | None, Path | None]:
    """按方案+回溯表配对选最新有效的一对（work/ 与 runs/*/artifacts/）。"""
    # 这里不能写死 WORK：有的调用方（测试/迁移）会临时替换 WORK 根，
    # 而 runs/ 仍在同一个根下。用 app 模块里的 WORK 现取值，才不会搜错目录。
    cands: list[Path] = [WORK / "lamp_plan.json"]
    try:
        cands += [d / "artifacts" / "lamp_plan.json" for d in (WORK.parent / "runs").glob("run-*")]
    except OSError:
        pass
    plans = [p for p in cands if p.is_file()]
    plans.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for p in plans:
        t = p.with_name("stf_luminaires.json")
        if _plan_pair_ok(p, t):
            return p, t
    return (plans[0], plans[0].with_name("stf_luminaires.json")) if plans else (None, None)


def _ensure_lamp_plan_for_inputs(body: dict, out_dir: Path) -> dict:
    """生成输入前确保本次 run 有 lamp_plan.json + stf_luminaires.json。

    不猜型号，只搬已经落盘的方案：缺就明说，不伪造。返回给回执的 detail 用。
    """
    pair: list[Path] = []
    explicit = str(body.get("plan_path") or "").strip()
    if explicit and Path(explicit).is_file():
        pair.append(Path(explicit))
    if not pair:
        here = out_dir / "lamp_plan.json"
        if here.is_file():
            pair.append(here)
    if not pair:
        latest = _find_latest_artifact("lamp_plan.json")
        if latest:
            pair.append(latest)
    if not pair:
        return {"ok": False, "detail": "没有落灯方案，STF 将按图纸符号命名"}

    plan_src = pair[0]
    trace_src = plan_src.with_name("stf_luminaires.json")
    if not trace_src.is_file():
        trace_src = _find_latest_artifact("stf_luminaires.json") or Path()
    moved = []
    for src in (plan_src, trace_src):
        if src.is_file() and src.resolve() != (out_dir / src.name).resolve():
            (out_dir / src.name).write_bytes(src.read_bytes())
            moved.append(src.name)
    return {"ok": True, "plan": str(out_dir / "lamp_plan.json"),
            "trace": str(out_dir / "stf_luminaires.json"),
            "reused": str(plan_src), "copied": moved}


def _start_plan_job(body: dict) -> str:
    """按方案换型：先确认方案在（不在就 400，不占真机），再起线程。

    **方案 / 回溯表 / 工程三样路径在这里定死并随 body 传下去**：`_reserve_real`
    可能因为原 run 已终态而新开一次运行，新 run 的 artifacts 里没有方案——
    到那时再去按 run 找，就会「200 之后报找不到方案」。
    """
    rid = str(body.get("run_id") or "").strip() or None
    plan = _run_artifact_file(rid, "lamp_plan.json") if rid else None
    trace = plan.with_name("stf_luminaires.json") if plan else None
    if not (plan and _plan_pair_ok(plan, trace)):
        plan, trace = _latest_valid_plan_pair()
    if not plan or not plan.is_file():
        raise ValueError("还没有落灯方案：先勾型号、点「生成落灯方案」")
    payload = dict(body)
    payload["plan_path"] = str(plan)
    payload["trace_path"] = str(trace) if trace.is_file() else None
    payload["evo"] = str(body.get("evo") or "").strip() or (_project_evo(rid) if rid else None)
    run_id = _reserve_real("real:replace_from_plan", payload, "replace_from_plan")
    threading.Thread(target=_run_plan_job, args=(run_id, payload),
                     daemon=True, name=f"replace-plan-{run_id}").start()
    return run_id


# ── 配置组：一条有序的行动表（口径见 group.py 抬头）────────────────────
def _group_facts(body: dict) -> tuple[dict, dict]:
    """从请求 + 磁盘 + 真机状态算事实。每一项都带证据串，报错时直接给人看。

    三态：True（验到了）/ False（确定没有）/ None（验不了，不拦也不冒充）。
    """
    import group as G

    facts: dict = {}
    details: dict = {}

    def _path_fact(key: str, raw, what: str) -> None:
        raw = str(raw or "").strip()
        if not raw:
            facts[key] = False
            details[key] = f"没有填{what}"
            return
        p = Path(raw).expanduser()
        facts[key] = p.is_file()
        details[key] = str(p) if p.is_file() else f"{what}不存在：{raw}"

    _path_fact("dxf", body.get("dxf"), "布局图")
    _path_fact("evo", body.get("evo"), "DIALux 工程")
    _path_fact("ies", body.get("ies"), "灯型号")

    rid = str(body.get("run_id") or "").strip() or None
    ir = _run_artifact_file(rid, "ir.json")
    facts["ir"] = ir.is_file()
    details["ir"] = str(ir) if ir.is_file() else "还没解析：没有 IR"

    stf = _run_artifact_file(rid, "room.stf")
    facts["stf"] = stf.is_file()
    details["stf"] = str(stf) if stf.is_file() else "还没生成 STF"

    pids = _dialux_pids()
    if pids:
        # 进程在 ≠ 工程加载完。2026-11-30 那次 120 秒就是这么被坑的，
        # 所以这里只能给 warn：不拦，但也不写"验过"。
        facts["dialux_ready"] = None
        details["dialux_ready"] = f"pid={pids[0]}；工程是否加载完没验"
    else:
        facts["dialux_ready"] = False
        details["dialux_ready"] = "DIALux 没在运行"

    rep = _run_artifact_file(rid, "report.json")
    avg = None
    if rep.is_file():
        try:
            avg = (json.loads(rep.read_text(encoding="utf-8")) or {}).get("avg_lx")
        except Exception:  # noqa: BLE001 - 坏文件按没有处理
            avg = None
    facts["metrics"] = avg is not None
    details["metrics"] = f"Ē={avg} lx" if avg is not None else "还没有实测数据"

    zips = list((WORK / "deliver").glob("*/**/*.zip")) if (WORK / "deliver").is_dir() else []
    facts["zip"] = bool(zips)
    details["zip"] = str(zips[-1]) if zips else "还没打过包"

    for key in G.UNVERIFIABLE:
        facts.setdefault(key, None)
    return facts, details


def _run_group_action(aid: str, body: dict) -> dict:
    """跑一个行动。返回回执 dict；失败抛异常（runner 统一落 job）。

    组内产物（ir.json / STF / 报告）随请求里的 run_id 落 ``runs/<id>/artifacts/``；
    没有 run_id（手工/旧调用）仍落 WORK，与原来一致。
    """
    dxf = str(body.get("dxf") or "").strip()
    dxf_lum = str(body.get("dxf_lum") or "").strip() or None
    evo = str(body.get("evo") or "").strip()
    ies = str(body.get("ies") or "").strip()
    pdf = str(body.get("pdf") or WORK / "report.pdf")
    ceil_h = float(body.get("ceil_h") or core.DEFAULT_CEIL_H)
    rid = str(body.get("run_id") or "").strip() or None
    out_dir = _run_artifact_dir(rid) if rid else WORK

    if aid == "parse":
        r = core.run_parser(dxf, dxf_lum, out_dir / "ir.json", ceil_h)
        if not r.get("ok"):
            raise RuntimeError(r.get("error") or "解析失败")
        return {"ir": r.get("ir_path")}

    if aid == "inputs":
        r = core.make_inputs(str(_run_artifact_file(rid, "ir.json")), out_dir)
        if not r.get("ok"):
            raise RuntimeError("生成 DIALux 输入失败（STF 或家具模型没出来）")
        return {"stf": r.get("stf")}

    if aid == "launch":
        return _registry_call("dialux.real.launch_dialux", {"evo": evo})

    if aid == "import":
        return _registry_call("dialux.real.import_luminaire", {"ies": ies})

    if aid == "place":
        if _run_artifact_file(rid, "lamp_plan.json").is_file():
            # 有落灯方案：位置全部来自 STF（补灯图坐标），这一步只按型号换配光。
            # 不再逐盏点画布（613 s / 1-8 成功），也不走自动布灯（会丢坐标）。
            return _replace_from_plan(rid, evo=evo or None)
        ir = json.loads(_run_artifact_file(rid, "ir.json").read_text(encoding="utf-8"))
        lum = [one for st in (ir.get("storeys") or []) for sp in (st.get("spaces") or [])
               for one in (sp.get("luminaires") or [])]
        if not lum:
            raise RuntimeError("这张图没解析出灯位：换一张带灯位的布局图")
        placements = [{"x": one["x"], "y": one["y"], "z": one.get("z", 0),
                       "rot_z": one.get("rot_z", 0)} for one in lum]
        return _registry_call("dialux.real.place_luminaire_at",
                              {"placements": placements, "save": True})

    if aid == "readout":
        values = _readout_once(pdf, rid)
        return {"values": values}

    if aid == "deliver":
        out = _build_delivery(body.get("run_id") or "", evo or None, pdf or None)
        if not out.get("ok"):
            raise RuntimeError(out.get("error") or "打包失败")
        return out

    raise KeyError(f"未知行动：{aid}")


def _run_group_job(run_id: str, body: dict, from_id: str | None) -> None:
    """从 from_id 起跑完整组。跳过的不重放、不标 done；每步先体检。"""
    global _REAL_ACTIVE
    import app_real
    import group as G

    job = _REAL_JOBS[run_id]
    app_real.set_step_sink(lambda ev: _append_step(job, ev))
    short = "group"
    done: list[str] = []          # 已跑完的行动：失败回执也要说得清跑到哪
    residual: list[str] = []      # 本组结束时 DIALux 里可能留下什么（干净成功＝空表）
    current = ""                  # 正在跑的行动 id：失败归因要用它，不能用 "group"
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        _release_all_input_keys()
        _end_activity(run_id, "配置组收尾")
        app_real.set_step_sink(None)

    try:
        _begin_activity(run_id, "group")
        plan = G.planned(from_id)
        skip = G.skipped(from_id)
        base = G.summarize(plan, skip)

        # 被切片跳过的行动先落一条"未做"，让人一眼看出本次从哪接入
        for a in skip:
            _append_step(job, {"name": f"skip-{a.id}", "title": f"{a.label}（本次未做）",
                               "ok": True, "detail": "从中间接入，未执行", "progress": None})

        for a in plan:
            facts, details = _group_facts(body)
            pf = G.preflight(a, facts, details)
            if not pf["ok"]:
                raise RuntimeError(G.describe_missing(a, pf["missing"]))
            for chk in pf["checks"]:
                _append_step(job, {
                    "name": f"pre-{a.id}-{chk['fact']}",
                    "title": f"{chk['label']}：{'验过' if chk['level'] == 'ok' else ('没验' if chk['level'] == 'warn' else '缺')}",
                    "ok": chk["level"] != "fail",
                    "detail": chk["detail"], "progress": None,
                })
            t0 = time.time()
            current = a.id
            out = _run_group_action(a.id, body)
            if isinstance(out, dict):                 # 每步回执自带 residual（app_real 注入）
                residual.extend(out.get("residual") or [])
            done.append(a.id)
            _append_step(job, {"name": f"act-{a.id}", "title": a.label, "ok": True,
                               "detail": f"{time.time() - t0:.1f}s", "progress": None})

        receipt = {**base, "done": done, "ok": True, "residual": residual}
        try:
            _note_action(run_id, stage="real_results" if "readout" in done else "inputs_ready",
                         details={"group": {"entry": base["entry"], "done": done}},
                         receipt={"action": "group", "ok": True,
                                  "detail": f"跑了 {len(done)} 步，跳过 {len(skip)} 步"})
        except Exception as exc:  # noqa: BLE001 - 组织层成功，清单失败不能反手判死
            print(f"[group] manifest update failed: {exc}", flush=True)
        _cleanup()
        _job_done(job, receipt, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        # 组级残留：与每步同一条规则——干净成功空表、失败逐条说清，未知不装「无残留」。
        # 失败没有回执可挂（_job_failed 只存 error），所以走一条 STEP；有真机步骤跑过时才断言「无法判断」。
        part = getattr(exc, "residual", None)
        if part is not None:
            residual.extend(part)
        elif done:
            residual.append(f"「{current or short}」失败（{type(exc).__name__}）"
                            "无法判断 DIALux 内可能留下什么")
        if residual:
            _append_step(job, {"name": "group-residual", "title": "这一组的残留（不回滚）",
                               "ok": False, "detail": "；".join(residual)[:400],
                               "progress": None})
        _job_failed(run_id, job, exc, short, cleanup=_cleanup)
    finally:
        _cleanup()
        with _REAL_LOCK:
            if _REAL_ACTIVE == run_id:
                _REAL_ACTIVE = None


def _start_group_job(body: dict) -> str:
    """校验起点 → 占住真机 → 起线程。"""
    import group as G

    from_id = str(body.get("from") or "").strip() or None
    if from_id is not None:
        G.action(from_id)              # 未知起点当场报，别等跑起来
    run_id = _reserve_real("group", body, "group")
    threading.Thread(target=_run_group_job, args=(run_id, dict(body), from_id),
                     daemon=True, name=f"group-{run_id}").start()
    return run_id


#: 解析完整性里「缺了就真的做不下去」的几项。名单外的（识别到家具 / 识别到灯位）
#: 只是事实陈述：图纸没画家具、没给灯具图都是正常场景，不该把整条运行判死。
#: 但**必须写进确认快照**，让人看得见「这一项没过」。
BLOCKING_PARSE_CHECKS = ("读到房间", "房间环闭合", "面积为正且在合理区间",
                         "单位识别", "房间轮廓点 ≥ 3")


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
    wf = _workflow()
    if dxf_lum:
        try:
            src = str(dxf or (wf.status(run_id).get("input") or {}).get("path") or "")
            p = _parse_cached(src, dxf_lum, float(ceil_h or core.DEFAULT_CEIL_H))
            details = _parse_details(p["summary"])
            _note_action(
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
        unmet = [c.get("name") for c in checks if not _parse_check_passed(c)]
        blocking = [n for n in unmet if n in BLOCKING_PARSE_CHECKS]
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
        task = _task_from_ir(
            str(ir_path),
            flux=float(confirmed.get("flux", flux)),
            target_lux=float(confirmed.get("target_lux", target_lux)),
            room_type=str(confirmed.get("room_type", room_type) or "") or None)
        task.extra["confirmation_mode"] = str(
            confirmed.get("confirmation_mode") or "manual")

        # 灯位以图纸为准，算法布灯只是 fallback（dev-state 已确立的口径）。
        # 图纸给了灯位时不能再去跑算法布排：那会把 28 盏换成一版算法方案，
        # 用户拿到的 STF 就与自己图纸无关了。走 core.make_inputs 直接由 IR 落 STF。
        lum_total = _luminaire_total(snap)
        if lum_total:
            r = core.make_inputs(str(ir_path), _run_artifact_dir(run_id))
            if not r.get("ok"):
                raise ValueError("生成 DIALux 输入失败（外部灯位）")
            _note_action(
                run_id, stage="inputs_ready",
                artifacts=[{"key": "stf", "path": r["stf"],
                            "source": "input", "step": "inputs"}],
                details={"inputs": {"stf": r.get("stf"), "models": r.get("models")},
                         "layout": {"source": "external", "fixtures": int(lum_total)}},
                receipt={"action": "inputs", "ok": True,
                         "detail": f"图纸灯位 {lum_total} 盏"})
            return

        job_id = _platform().submit("lighting_plan", task)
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
            js = _platform().status(job_id)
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
    raw = _parse_summary(manifest).get("luminaires")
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
        bad = [c.get("name") for c in checks if not _parse_check_passed(c)]
        parts.append(f"解析 {len(checks) - len(bad)}/{len(checks)}"
                     + (f"，未过：{'、'.join(str(b) for b in bad)}" if bad else ""))
    return "；".join(parts)


def _layout_note(manifest: dict) -> str:
    """灯位从哪来。0 盏＝算法布灯，必须在同一条消息里说出来。

    给了灯具图却一盏都没解析出来时，这一步会照旧跑算法布灯并且校验全过——
    不说这一句，用户会以为算的是自己图纸上的灯。
    """
    total = _luminaire_total(manifest)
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
    real = _real_job_snapshot(run_id)
    if real is not None:
        return real
    wf = _workflow()
    manifest = wf.status(run_id)
    job_id = (manifest.get("details") or {}).get("job_id")
    if job_id:
        try:
            js = _platform().status(str(job_id))
            js["run_id"] = run_id
            js["manifest_stage"] = manifest.get("stage")
            js["manifest"] = manifest
            # 运行级状态以清单为准：job 的 done 只说明「流水线这段跑完了」，
            # 不代表整条运行做完了（后面还有真机/交付）。清单说 ready 就是 ready。
            js["status"] = manifest.get("status") or js.get("status")
            js["elapsed"] = _elapsed_seconds(manifest)
            mode = ((manifest.get("confirmations") or {}).get("confirmation_mode"))
            js["confirmation_mode"] = mode
            if js.get("message") and not js.get("error"):
                tail = [t for t in (_scoreboard(manifest, js.get("steps")),
                                    _layout_note(manifest),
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
        tail = [t for t in (_scoreboard(manifest), _layout_note(manifest),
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
        "elapsed": _elapsed_seconds(manifest),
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
        "parse": lambda *, dxf, dxf_lum, out, ceil_h: _registry_call(
            "dialux.parse", {"dxf": str(dxf), "out": str(out), "dxf_lum": dxf_lum, "ceil_h": ceil_h}),
        "inputs": lambda *, ir, out_dir: _registry_call(
            "dialux.inputs", {"ir": str(ir), "out_dir": str(out_dir)}),
    }


# ── 六项指标：每个数说清「从哪来 / 判据 / 没取到为什么」───────────────────
# 用户最容易被糊弄的地方就是「报告里有一排数字，但不知道哪个是算的、哪个是测的」。
# 这里按固定表映射，缺的进 missing 并写明原因，不拿预估去补实测的空位。
METRIC_MAP: tuple[tuple[str, str, str, str | None, str], ...] = (
    ("e_avg", "平均照度 Ē", "lx", "avg_lx", "≥ 目标照度（GB/T 50034-2024 表 5.3.2）"),
    ("e_min", "最小照度 E_min", "lx", "min_lx", "—"),
    ("e_max", "最大照度 E_max", "lx", "max_lx", "—"),
    ("u0", "均匀度 U₀", "", "u0", "≥ 0.60（作业面）"),
    ("ugr", "眩光 UGR", "", None, "≤ 19"),
    ("ra", "显色指数 Ra", "", "cri", "≥ 80"),
    ("cct", "相关色温 CCT", "K", "cct_k", "3300–5300 K"),
    ("lpd", "功率密度 LPD", "W/m²", "lpd_w_m2", "GB 55015 限值"),
)


def _criteria_payload() -> dict:
    """当前生效判据（JSON 安全）：界面判据卡与达标标记都吃这份。"""
    rules, source = criteria_mod.effective(WORK)
    crit: dict[str, dict] = {}
    for metric, rule in rules.items():
        crit[metric] = {k: rule.get(k) for k in
                        ("label", "op", "value", "unit", "standard", "table", "clause")}
        crit[metric]["overridden"] = bool(rule.get("overridden"))
        crit[metric]["clause_text"] = criteria_mod.clause_of(rule)
    return {"ok": True, "criteria": crit, "source": source,
            "metric_keys": dict(criteria_mod.METRIC_TO_RULE)}


def _report_split(values: dict, manifest: dict | None) -> tuple[dict, dict]:
    """把一次抽数分成「预估」与「实测」两轨，每个数带 source。

    实测来自 DIALux 报告 PDF 的文本层（source=dialux_report）。
    预估只认清单里登记过的 ``details.estimate``（由设计步写入）；没有就明说没有，
    不用报告里的数反推一个「预估值」——那等于自己给自己出题自己答。
    """
    rules, _src = criteria_mod.effective(WORK)
    metrics: dict[str, dict] = {}
    missing: list[dict] = []
    for key, label, unit, field, clause in METRIC_MAP:
        if field is None:
            missing.append({"key": key, "label": label,
                            "why": "报告里没有带标签的值（DIALux 算了，但没写成可读文本）"})
            continue
        # 判据不再写死：复核表有条目的用判据串，没有的（CCT）维持静态文案
        if key in criteria_mod.METRIC_TO_RULE:
            clause = criteria_mod.clause_of(rules.get(criteria_mod.METRIC_TO_RULE[key]))
        v = values.get(field)
        if v is None:
            missing.append({"key": key, "label": label, "why": f"报告文本里没读到 `{field}`"})
            continue
        metrics[key] = {"label": label, "value": v, "unit": unit,
                        "source": "dialux_report", "clause": clause}

    est = ((manifest or {}).get("details") or {}).get("estimate") or {}
    if est:
        estimate = {"available": True, "source": est.get("source") or "lumen_method", **est}
    else:
        estimate = {"available": False, "source": "missing",
                    "reason": "这次运行没有算法预估：预估来自运行区 plan 步的 metrics，"
                              "单独抽数不产生预估"}
    actual_payload = {
        "available": bool(metrics),
        "source": "dialux_report",
        "metrics": metrics,
        "missing": missing,
    }
    if values.get("surfaces") is not None:
        actual_payload["surfaces"] = values.get("surfaces") or []
    if values.get("points") is not None:
        actual_payload["points"] = values.get("points") or []
    if values.get("room_workplane") is not None:
        actual_payload["room_workplane"] = values.get("room_workplane")
    if values.get("desktop_summary") is not None:
        actual_payload["desktop_summary"] = values.get("desktop_summary")
    return estimate, actual_payload


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _delivery_note(manifest: dict | None, entries: list, missing: list, note: str,
                   lamps: dict | None = None, evo_check: dict | None = None) -> str:
    """方案说明.md：一页纸说清「这是什么、数从哪来、还缺什么」。"""
    d = (manifest or {}).get("details") or {}
    real = d.get("real_results") or {}
    metrics = real.get("metrics") or {}
    run_id = (manifest or {}).get("run_id") or "（未绑定运行）"
    lines = [
        "# 光枢交付包",
        "",
        f"- 生成时间：{time.strftime('%Y-%m-%d %H:%M')}",
        f"- 运行编号：`{run_id}`",
        f"- 运行阶段：{(manifest or {}).get('stage') or '—'}",
    ]
    # 这份包「有没有人核对过」必须写在第一屏：数是真的，但没对过的也得说没对过。
    if real.get("count_check"):
        lines.append(f"- 落灯数核对：{real['count_check']}")
    if evo_check:
        ver = evo_check.get("verify") or {}
        if ver.get("summary"):
            lines.append(f"- 工程容器快检：{ver['summary']}")
    if not (manifest or {}).get("confirmations"):
        lines.append("- 确认快照：没有（这次没有人工或自动确认记录）")
    if not (manifest or {}).get("selection"):
        lines.append("- 选灯快照：没有（数量校验没有依据，只能按报告读取）")
    if note.strip():
        lines += ["", "## 说明", "", note.strip()]
    lines += ["", "## 六项指标（只列真有的）", ""]
    if metrics:
        lines += ["| 指标 | 值 | 来源 |", "|---|---|---|"]
        src = real.get("source") or "dialux"
        for k, v in metrics.items():
            lines.append(f"| {k} | {v} | {src} |")
    else:
        lines.append("本次没有实算记录：报告里的数字来自 DIALux 导出的 PDF，见 `报告/`。")
    # 灯具身份链：型号 + IES 哈希前 8 位。让收件人能拿同一份 IES 核对
    # 「报告里的灯」是不是「他选的那盏」——这是本次交付的可核对之处。
    lamp_items = [i for i in ((lamps or {}).get("items") or []) if isinstance(i, dict)]
    if lamp_items:
        lines += ["", "## 灯具身份（IES 指纹前 8 位）", "",
                  "| 型号 | 厂商 | 功率 W | 光通量 lm | IES 指纹 | 来源 |",
                  "|---|---|---:|---:|---|---|"]
        for i in lamp_items:
            fp = str(i.get("ies_sha256") or "")[:8] or "（无指纹）"
            src = str(i.get("source_url") or "").strip() or "用户提供"
            lines.append(f"| `{i.get('model') or i.get('sku') or '—'}` | "
                         f"{i.get('manufacturer') or '—'} | "
                         f"{i.get('power_w') if i.get('power_w') is not None else '—'} | "
                         f"{round(i['flux_lm']) if i.get('flux_lm') else '—'} | "
                         f"`{fp}` | {src} |")
        lines.append("")
        lines.append("> 指纹＝那份 IES 文件的 sha256 前 8 位。同一个型号换了文件，指纹就变，"
                     "可据此判断报告里的灯是否仍是原选定件。")
    lines += ["", "## 包内容", ""]
    if entries:
        lines += ["| 路径 | 字节 | sha256 |", "|---|---|---|"]
        for e in entries:
            lines.append(f"| `{e['path']}` | {e['bytes']} | `{e['sha256'][:16]}…` |")
    else:
        lines.append("（空包）")
    lines += ["", "## 缺件", ""]
    if missing:
        lines += ["| 缺什么 | 为什么 | 怎么补 |", "|---|---|---|"]
        for m in missing:
            lines.append(f"| {m['what']} | {m['why']} | {m['how']} |")
    else:
        lines.append("齐了。")
    lines += [
        "",
        "---",
        "",
        "数字纪律：标 `measured` / `dialux` 的是软件算出来或报告里读出来的；",
        "标 `estimated` 的是算法预估；没跑的写「缺」，不拿预估去补实测的空位。",
        "",
    ]
    return "\n".join(lines)


def _record_revision(
    manifest: dict | None,
    *,
    source: str,
    summary: str,
    assets: dict | None = None,
) -> tuple[str, list[dict]]:
    """追加可审计的工程迭代版本记录（V1 / V2 / ...），兼容无此字段的历史 run。"""
    details = (manifest or {}).get("details") or {}
    existing = details.get("revisions")
    revs: list[dict] = [dict(r) for r in existing] if isinstance(existing, list) else []
    rev = f"V{len(revs) + 1}"
    revs.append({
        "revision": rev,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": source,
        "summary": summary,
        "assets": assets or {},
    })
    return rev, revs


def _build_delivery(run_id: str, evo: str | None, pdf: str | None, note: str = "") -> dict:
    """把一次运行的产物打成一个 zip，并列出缺件。

    为什么不只用 ``workflow.deliver``：那一步只推进阶段、登记产物，交到用户手上
    仍是一堆散落的文件夹。用户要的是「一个包，能直接发给别人」。
    缺件不补假：缺就写缺，写清怎么补。
    """
    import zipfile

    manifest = None
    if run_id:
        try:
            manifest = _workflow().status(run_id)
        except KeyError:
            return _fail("no_run", f"找不到任务 {run_id}")

    stamp = time.strftime("%Y%m%d-%H%M")
    root = WORK / "deliver" / (run_id or f"manual-{stamp}")
    root.mkdir(parents=True, exist_ok=True)
    files: list[tuple[str, Path]] = []
    missing: list[dict] = []

    evo_check = None
    if evo:
        p = Path(evo).expanduser()
        if p.is_file():
            files.append((f"工程/{p.name}", p))
            try:
                sel = (manifest or {}).get("selection") or {}
                sel_count = sel.get("total_count")
                if sel_count is None and sel.get("items"):
                    sel_count = sum(int(i.get("count") or 0) for i in sel["items"])
                stf_cand = _run_artifact_file(run_id, "room.stf") if run_id else None
                evo_check = core.inspect_evo_fast(
                    p,
                    expected_count=int(sel_count) if sel_count is not None else None,
                    expected_stf_path=stf_cand if (stf_cand and stf_cand.is_file()) else None,
                )
                if (evo_check.get("verify") or {}).get("code") == "QuantityMismatch":
                    missing.append({
                        "what": "工程灯数不一致（QuantityMismatch）",
                        "why": evo_check["verify"]["summary"],
                        "how": "核对选灯数量并在 DIALux 中按方案批量换型或重导 STF",
                    })
            except Exception as exc:  # noqa: BLE001 - 容器快检异常降级为提示，不阻断已有档案打包
                evo_check = {"ok": False, "error": str(exc)[-200:]}
        else:
            missing.append({"what": "DIALux 工程（.evo）", "why": f"给的路径不存在：{evo}",
                            "how": "在 DIALux 里另存一份，再把路径填进来"})
    else:
        missing.append({"what": "DIALux 工程（.evo）", "why": "没有传工程文件",
                        "how": "DIALux → 另存为 → 选到界面的「工程文件」"})

    if pdf:
        p = Path(pdf).expanduser()
        if p.is_file():
            files.append((f"报告/{p.name}", p))
        else:
            missing.append({"what": "仿真报告（PDF）", "why": f"给的路径不存在：{pdf}",
                            "how": "DIALux 报告页导出 PDF 后重新打包"})
    else:
        missing.append({"what": "仿真报告（PDF）", "why": "没有传报告文件",
                        "how": "DIALux 报告页 → 导出 PDF → 选到「报告 PDF」"})

    for arc, rel in (("数据/report.json", "report.json"), ("数据/ir.json", "ir.json"),
                     ("数据/overlay.svg", "overlay.svg")):
        p = _run_artifact_file(run_id, rel)
        if p.is_file():
            files.append((arc, p))

    lamps = None
    cand = _run_artifact_file(run_id, "lamp_candidates.json")
    if cand.is_file():
        files.append(("数据/灯具清单.json", cand))
        try:
            lamps = json.loads(cand.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            lamps = None

    if not ((manifest or {}).get("details") or {}).get("real_results"):
        missing.append({"what": "实算记录", "why": "这次运行没有落过真机结果",
                        "how": "先送进 DIALux 算一遍，再打包（包里的数字才有出处）"})
    if not _run_artifact_file(run_id, "report.json").is_file():
        missing.append({"what": "抽数结果（report.json）", "why": "没跑过报告抽数",
                        "how": "点「抽数报告」跑一次"})

    import delivery

    entries: list[dict] = []
    for arc, src in files:
        entries.append({"path": arc, "bytes": src.stat().st_size, "sha256": _sha256_file(src)})

    rep_json_p = _run_artifact_file(run_id, "report.json")
    report_values = _read_json_opt(rep_json_p)
    if report_values and isinstance(report_values.get("values"), dict):
        report_values = report_values["values"]
    ov_svg_p = _run_artifact_file(run_id, "overlay.svg")
    overlay_svg = None
    if ov_svg_p.is_file():
        try:
            overlay_svg = ov_svg_p.read_text(encoding="utf-8")
        except OSError:
            overlay_svg = None

    extra_svgs: dict[str, str] = {}
    c0_name = (
        "c0_orientation_dimmed.svg"
        if _run_artifact_file(run_id, "c0_orientation_dimmed.svg").is_file()
        else "c0_orientation.svg"
    )
    c0_title = (
        "DALI 调光占比与 C0 朝向分布"
        if c0_name == "c0_orientation_dimmed.svg"
        else "布灯型号与 C0 朝向核对图"
    )
    for title_s, fname_s in (
        ("预估工作面等照度分布（仅直接照度）", "isolux_predicted.svg"),
        ("DALI 调光后等照度分布（仅直接照度）", "isolux_dimmed.svg"),
        (c0_title, c0_name),
        ("逐席位 UGR 眩光分布", "ugr_lollipop.svg"),
    ):
        sp_svg = _run_artifact_file(run_id, fname_s)
        if sp_svg.is_file():
            try:
                extra_svgs[title_s] = sp_svg.read_text(encoding="utf-8")
            except OSError:
                pass
    dimming_plan = _read_json_opt(_run_artifact_file(run_id, "dimming_plan.json")) if run_id else None

    rev, revisions = _record_revision(
        manifest,
        source="delivery",
        summary=f"交付打包（{len(entries)} 项资产 / 缺 {len(missing)} 项）",
        assets={e["path"]: e["sha256"] for e in entries},
    )

    note_md = _delivery_note(manifest, entries, missing, note, lamps, evo_check=evo_check)
    report_html = delivery.render_standalone_report_html(
        run_id=run_id or f"manual-{stamp}",
        manifest=manifest,
        report_values=report_values,
        overlay_svg=overlay_svg,
        lamps=lamps,
        assets=entries,
        revision=rev,
        note=note,
        extra_svgs=extra_svgs or None,
        dimming_plan=dimming_plan,
    )
    standalone_html_path = root / "方案报告.html"
    standalone_html_path.write_text(report_html, encoding="utf-8")
    if run_id:
        try:
            art_html = _run_artifact_dir(run_id) / "方案报告.html"
            art_html.write_text(report_html, encoding="utf-8")
            standalone_html_path = art_html
        except Exception:  # noqa: BLE001 - 单测伪 _workflow 没有 store 时退回 root
            pass

    missing_md = "\n".join(
        ["# 缺件清单", ""] + ([f"- **{m['what']}**：{m['why']}。补法：{m['how']}" for m in missing]
                              or ["齐了。"])
    ) + "\n"
    artifacts_json_str = json.dumps(entries, ensure_ascii=False, indent=2)
    manifest_json_str = json.dumps(manifest, ensure_ascii=False, indent=2) if manifest else None

    generated_members: list[tuple[str, bytes]] = [
        ("方案说明.md", note_md.encode("utf-8")),
        ("方案报告.html", report_html.encode("utf-8")),
        ("证据/artifacts.json", artifacts_json_str.encode("utf-8")),
        ("缺失清单.md", missing_md.encode("utf-8")),
    ]
    if manifest_json_str is not None:
        generated_members.append(("证据/manifest.json", manifest_json_str.encode("utf-8")))

    all_sha_entries: list[dict] = list(entries)
    for arc, raw_bytes in generated_members:
        all_sha_entries.append({
            "path": arc,
            "bytes": len(raw_bytes),
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
        })
    manifest_sha256 = {
        "kind": "delivery_manifest_sha256",
        "run_id": run_id or None,
        "revision": rev,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "complete": not missing,
        "missing_count": len(missing),
        "files": all_sha_entries,
        "digests": {e["path"]: e["sha256"] for e in all_sha_entries},
    }

    zip_path = root / f"光枢交付_{stamp}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for arc, src in files:
            zf.write(src, arc)
        for arc, raw_bytes in generated_members:
            zf.writestr(arc, raw_bytes)
        zf.writestr(
            "manifest_sha256.json",
            json.dumps(manifest_sha256, ensure_ascii=False, indent=2).encode("utf-8"),
        )

    if run_id:
        try:
            # 先把最终工程登记成产物（source=dialux_project），再推进阶段：
            # 平台 `deliver()` 里的「工程与报表必须同源」是按 source 找的，
            # 不先登记就等于那道闸永远看不到工程，静默放过。
            if evo and Path(evo).expanduser().is_file():
                try:
                    _note_action(run_id, artifacts=[{
                        "key": "dialux_evo", "path": str(Path(evo).expanduser()),
                        "source": "dialux_project", "step": "deliver"}])
                except Exception as exc:  # noqa: BLE001 - 登记失败不能挡住已经打好的包
                    print(f"[deliver] evo artifact skipped: {exc}", flush=True)
            # delivered 只认「有非 stale 的 DIALux 实算产物」这一条。
            # 交付包本身是 delivery 产物，不能拿它把阶段推上去——否则等于自己给自己发证。
            has_real = any((a or {}).get("source") == "dialux_report"
                           for a in ((manifest or {}).get("artifacts") or []))
            params = {
                "artifacts": [
                    {"key": "delivery_zip", "path": str(zip_path),
                     "source": "delivery", "step": "deliver"},
                    {"key": "delivery_report_html", "path": str(standalone_html_path),
                     "source": "report", "step": "deliver"},
                ],
                "details": {
                    "delivery": {
                        "zip": str(zip_path),
                        "missing": len(missing),
                        "complete": not missing,
                        "revision": rev,
                    },
                    "revision": rev,
                    "revisions": revisions,
                },
                "receipt": {"action": "deliver", "ok": True,
                            "detail": f"{rev} · {len(entries)} 个文件 / 缺 {len(missing)} 件"},
            }
            if has_real:
                params["stage"] = "delivered"
            _note_action(run_id, **params)
        except Exception as exc:  # noqa: BLE001 - 包已经打出来了，清单失败不能反手判死
            print(f"[deliver] manifest update failed: {exc}", flush=True)

    return {
        "ok": True,
        "run_id": run_id or None,
        "zip": str(zip_path),
        "bytes": zip_path.stat().st_size,
        "entries": entries,
        "missing": missing,
        "complete": not missing,
        "revision": rev,
        "manifest_sha256": manifest_sha256,
        "standalone_report_html": str(standalone_html_path),
        "hint": "" if not missing else ERROR_HINTS["deliver_incomplete"],
        **({"evo_check": evo_check} if evo_check is not None else {}),
    }


def _read_json_opt(path: Path | None) -> dict | None:
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _resolve_handoff_file(b: dict, key: str, run_id: str, default_name: str) -> Path | None:
    raw = str(b.get(key) or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if p.is_file():
            return p
    if run_id:
        p = _run_artifact_file(run_id, default_name)
        if p.is_file():
            return p
    return None


def _handoff_export(b: dict) -> tuple[int, dict]:
    """Task 3.3：一键导出标准交接包 ZIP（含 room.stf、ir/interior/eval_plan/IES 与 task.md）。"""
    import delivery

    run_id = _ensure_run(b, kind="handoff_export")
    art_dir = _run_artifact_dir(run_id)
    note = str(b.get("note") or "")

    files: list[tuple[str, Path]] = []
    missing: list[str] = []

    stf_p = _resolve_handoff_file(b, "stf", run_id, "room.stf")
    ir_p = _resolve_handoff_file(b, "ir", run_id, "ir.json")
    interior_p = _resolve_handoff_file(b, "interior", run_id, "interior.json")
    lamp_plan_p = _resolve_handoff_file(b, "lamp_plan", run_id, "lamp_plan.json")
    eval_plan_p = _resolve_handoff_file(b, "eval_plan", run_id, "eval_plan.json")
    trace_p = _resolve_handoff_file(b, "stf_luminaires", run_id, "stf_luminaires.json")
    cand_p = _resolve_handoff_file(b, "lamp_candidates", run_id, "lamp_candidates.json")

    for arc, p, req_name in (
        ("room.stf", stf_p, "room.stf"),
        ("ir.json", ir_p, "ir.json"),
        ("interior.json", interior_p, None),
        ("lamp_plan.json", lamp_plan_p, None),
        ("eval_plan.json", eval_plan_p, None),
        ("stf_luminaires.json", trace_p, None),
    ):
        if p is not None and p.is_file():
            files.append((arc, p))
        elif req_name:
            missing.append(req_name)

    lamp_plan = _read_json_opt(lamp_plan_p)
    eval_plan = _read_json_opt(eval_plan_p)
    interior = _read_json_opt(interior_p)
    ir_data = _read_json_opt(ir_p)

    # 收集原厂 IES/LDT 文件（按路径和文件名去重）
    seen_ies: set[str] = set()
    ies_meta: list[dict] = []
    ies_candidates: list[tuple[str, str | None]] = []
    for g in (lamp_plan or {}).get("groups") or []:
        if isinstance(g, dict) and g.get("ies_path"):
            ies_candidates.append((str(g["ies_path"]), g.get("ies_sha256")))
    cand_data = _read_json_opt(cand_p)
    for item in (cand_data or {}).get("items") or []:
        if isinstance(item, dict) and item.get("ies_path"):
            ies_candidates.append((str(item["ies_path"]), item.get("ies_sha256")))
    for raw_ies in b.get("ies_files") or []:
        if raw_ies:
            ies_candidates.append((str(raw_ies), None))

    for raw_path, hinted_sha in ies_candidates:
        p = Path(raw_path).expanduser()
        if not p.is_file():
            missing.append(f"ies/{p.name}")
            continue
        arc_name = f"ies/{p.name}"
        if arc_name in seen_ies:
            continue
        seen_ies.add(arc_name)
        files.append((arc_name, p))
        ies_meta.append({
            "filename": p.name,
            "sha256": hinted_sha or _sha256_file(p),
            "bytes": p.stat().st_size,
        })

    ir_summary = None
    if ir_data:
        spaces = [
            sp for st in (ir_data.get("storeys") or [])
            for sp in (st.get("spaces") or [])
            if not str(sp.get("name") or "").startswith("家具_")
        ]
        sp0 = spaces[0] if spaces else {}
        ir_summary = {
            "ceil_h": sp0.get("ceil_h"),
            "ceiling_zones": sp0.get("ceiling_zones") or [],
            "surface_reflectances": sp0.get("surface_reflectances") or {},
            "openings": sp0.get("openings") or [],
        }

    task_md = delivery.render_handoff_task_md(
        run_id,
        ir_summary=ir_summary,
        lamp_plan=lamp_plan,
        eval_plan=eval_plan,
        interior=interior,
        stf_name=stf_p.name if stf_p else "room.stf",
        ies_files=ies_meta,
        note=note,
    )
    (art_dir / "task.md").write_text(task_md, encoding="utf-8")

    out_zip = art_dir / f"handoff_{run_id}.zip"
    built = delivery.build_handoff_zip(out_zip, run_id=run_id, files=files, task_md=task_md)
    (art_dir / "handoff_manifest_sha256.json").write_text(
        json.dumps(built["manifest_sha256"], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    try:
        _note_action(
            run_id,
            artifacts=[
                {"key": "handoff_zip", "path": str(out_zip),
                 "source": "delivery", "step": "handoff_export"},
                {"key": "handoff_task_md", "path": str(art_dir / "task.md"),
                 "source": "other", "step": "handoff_export"},
            ],
            details={"handoff_export": {
                "zip": str(out_zip),
                "entries": built["entries"],
                "missing": missing,
            }},
            receipt={"action": "handoff_export", "ok": True,
                     "detail": f"{len(built['entries'])} 个文件 / 缺 {len(missing)} 项"},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[handoff/export] manifest update failed: {exc}", flush=True)

    return 200, {
        "ok": True,
        "run_id": run_id,
        "zip_path": str(out_zip),
        "task_md_path": str(art_dir / "task.md"),
        "entries": built["entries"],
        "missing": missing,
        "manifest_sha256": built["manifest_sha256"],
        "task_md": task_md,
    }


def _handoff_ingest(b: dict) -> tuple[int, dict]:
    """Task 3.3：外部复算成果（.evo / .pdf）拖回验收入库。"""
    evo_raw = str(b.get("evo") or "").strip()
    pdf_raw = str(b.get("pdf") or "").strip()
    if not evo_raw and not pdf_raw:
        return 400, _fail("missing_ingest_files", "至少提供有效的 .evo 或 .pdf 文件路径")

    evo_src = Path(evo_raw).expanduser() if evo_raw else None
    pdf_src = Path(pdf_raw).expanduser() if pdf_raw else None
    if evo_src is not None and not evo_src.is_file():
        return 400, _fail("missing_evo", f"找不到工程文件：{evo_raw}")
    if pdf_src is not None and not pdf_src.is_file():
        return 400, _fail("missing_pdf", f"找不到报告 PDF：{pdf_raw}")

    rid_in = str(b.get("run_id") or "").strip()
    if rid_in:
        try:
            manifest = _workflow().status(rid_in)
            run_id = rid_in
        except (KeyError, ValueError):
            run_id = _ensure_run(b, kind="handoff_ingest")
            manifest = _workflow().status(run_id)
    else:
        run_id = _ensure_run(b, kind="handoff_ingest")
        manifest = _workflow().status(run_id)

    art_dir = _run_artifact_dir(run_id)
    warnings: list[str] = []
    assets: dict[str, dict] = {}
    artifacts_reg: list[dict] = []

    # 期望灯数推导：显式参数 > selection > lamp_plan.json > stf_luminaires.json
    exp_count = b.get("expected_count")
    if exp_count is None:
        sel = (manifest or {}).get("selection") or {}
        exp_count = sel.get("total_count")
        if exp_count is None and sel.get("items"):
            exp_count = sum(int(i.get("count") or 0) for i in sel["items"])
    if exp_count is None:
        lp = _read_json_opt(_run_artifact_file(run_id, "lamp_plan.json"))
        if lp:
            exp_count = lp.get("total_count")
            if exp_count is None and lp.get("groups"):
                exp_count = sum(int(g.get("count") or 0) for g in lp["groups"] if isinstance(g, dict))
    if exp_count is None:
        tr = _read_json_opt(_run_artifact_file(run_id, "stf_luminaires.json"))
        if tr and isinstance(tr.get("lamps"), list):
            exp_count = len(tr["lamps"])

    evo_check = None
    quantity_mismatch = False
    if evo_src is not None:
        if evo_src.resolve().parent == art_dir.resolve():
            evo_dest = evo_src
        else:
            evo_dest = art_dir / "room_ingested.evo"
            shutil.copy2(evo_src, evo_dest)
        assets["evo"] = {
            "path": str(evo_dest),
            "bytes": evo_dest.stat().st_size,
            "sha256": _sha256_file(evo_dest),
            "source_name": evo_src.name,
        }
        artifacts_reg.append({
            "key": "ingested_evo", "path": str(evo_dest),
            "source": "dialux_project", "step": "handoff_ingest",
        })
        stf_cand = _run_artifact_file(run_id, "room.stf")
        evo_check = core.inspect_evo_fast(
            evo_dest,
            expected_count=int(exp_count) if exp_count is not None else None,
            expected_stf_path=stf_cand if stf_cand.is_file() else None,
            require_real_products=bool(b.get("require_real_products", False)),
        )
        ver_code = (evo_check.get("verify") or {}).get("code")
        if ver_code == "QuantityMismatch":
            quantity_mismatch = True
            warnings.append(str(evo_check["verify"].get("summary") or "工程灯数不一致（QuantityMismatch）"))

    report_out = None
    estimate = None
    actual = None
    if pdf_src is not None:
        if pdf_src.resolve().parent == art_dir.resolve():
            pdf_dest = pdf_src
        else:
            pdf_dest = art_dir / "report_ingested.pdf"
            shutil.copy2(pdf_src, pdf_dest)
        assets["pdf"] = {
            "path": str(pdf_dest),
            "bytes": pdf_dest.stat().st_size,
            "sha256": _sha256_file(pdf_dest),
            "source_name": pdf_src.name,
        }
        artifacts_reg.append({
            "key": "ingested_pdf", "path": str(pdf_dest),
            "source": "dialux_report", "step": "handoff_ingest",
        })
        out_html = art_dir / "report.html"
        out_json = art_dir / "report.json"
        rep = core.extract_report(str(pdf_dest), out_html, out_json)
        if rep.get("ok"):
            values = rep.get("values") or {}
            estimate, actual = _report_split(values, manifest)
            report_out = {
                "ok": True,
                "values": values,
                "estimate": estimate,
                "actual": actual,
                "html": str(out_html),
                "json": str(out_json),
            }
            if out_json.is_file():
                assets["report_json"] = {
                    "path": str(out_json),
                    "bytes": out_json.stat().st_size,
                    "sha256": _sha256_file(out_json),
                }
                artifacts_reg.append({
                    "key": "report_json", "path": str(out_json),
                    "source": "report", "step": "handoff_ingest",
                })
            if out_html.is_file():
                assets["report_html"] = {
                    "path": str(out_html),
                    "bytes": out_html.stat().st_size,
                    "sha256": _sha256_file(out_html),
                }
        else:
            warnings.append(str(rep.get("message") or rep.get("error") or "PDF 抽数失败"))
            report_out = {"ok": False, "code": rep.get("code"), "error": rep.get("message") or rep.get("error")}

    manifest_sha_path = art_dir / "manifest_sha256.json"
    manifest_sha_payload = {
        "kind": "ingest_manifest_sha256",
        "run_id": run_id,
        "ingested_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": str(b.get("note") or ""),
        "quantity_mismatch": quantity_mismatch,
        "warnings": warnings,
        "assets": assets,
    }
    manifest_sha_path.write_text(
        json.dumps(manifest_sha_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    artifacts_reg.append({
        "key": "manifest_sha256", "path": str(manifest_sha_path),
        "source": "other", "step": "handoff_ingest",
    })

    real_details: dict = {
        "source": "handoff_ingest",
        **({"metrics": actual.get("metrics") or {}, "values": (report_out or {}).get("values") or {}} if actual else {}),
        **({"evo_check": evo_check} if evo_check is not None else {}),
        "quantity_mismatch": quantity_mismatch,
    }
    stage_target = "real_results" if (not quantity_mismatch and (actual is not None or evo_check is not None)) else None
    rev, revisions = _record_revision(
        manifest,
        source="handoff_ingest",
        summary=("外部成果入库 QuantityMismatch" if quantity_mismatch else "外部成果验收入库"),
        assets={k: v.get("sha256") for k, v in assets.items() if isinstance(v, dict) and v.get("sha256")},
    )
    try:
        _note_action(
            run_id,
            stage=stage_target,
            artifacts=artifacts_reg,
            details={
                "handoff_ingest": {
                    "assets": assets,
                    "quantity_mismatch": quantity_mismatch,
                    "warnings": warnings,
                    "manifest_sha256": str(manifest_sha_path),
                    "revision": rev,
                },
                "real_results": real_details,
                "revision": rev,
                "revisions": revisions,
            },
            receipt={
                "action": "handoff_ingest",
                "ok": not quantity_mismatch,
                "detail": (f"{rev} · QuantityMismatch" if quantity_mismatch else f"{rev} · 外部成果验收入库完成"),
            },
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[handoff/ingest] manifest update failed: {exc}", flush=True)

    return 200, {
        "ok": True,
        "run_id": run_id,
        "revision": rev,
        "assets": assets,
        "evo_check": evo_check,
        "quantity_mismatch": quantity_mismatch,
        "report": report_out,
        "manifest_sha256_path": str(manifest_sha_path),
        "manifest_sha256": manifest_sha_payload,
        "warnings": warnings,
    }


def _interior_merge(b: dict) -> tuple[int, dict]:
    """Task 2.4：把 interior.json（门窗/分区挂高 Z/表面反射比）合并进本次 run 的 ir.json。"""
    raw_interior = b.get("interior")
    if not raw_interior:
        return 400, _fail("missing_interior", "缺少 interior 参数（JSON 对象或 interior.json 文件路径）")

    if isinstance(raw_interior, dict):
        interior_data = raw_interior
    else:
        p = Path(str(raw_interior)).expanduser()
        if not p.is_file():
            return 400, _fail("missing_interior", f"找不到 interior 文件：{raw_interior}")
        try:
            interior_data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return 400, _fail("invalid_interior", f"interior.json 解析失败：{exc}")
        if not isinstance(interior_data, dict):
            return 400, _fail("invalid_interior", "interior.json 必须是 JSON 对象")

    rid = str(b.get("run_id") or "").strip()
    ir_raw = str(b.get("ir") or b.get("ir_path") or "").strip()
    if not ir_raw and rid:
        cand_ir = _run_artifact_file(rid, "ir.json")
        if cand_ir.is_file():
            ir_raw = str(cand_ir)
    if not ir_raw or not Path(ir_raw).expanduser().is_file():
        return 400, _fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）")

    run_id = _ensure_run(b, kind="interior")
    art_dir = _run_artifact_dir(run_id)
    ir_src = Path(ir_raw).expanduser()
    ir_dest = art_dir / "ir.json"
    base_bak = art_dir / "ir_base.json"
    if not base_bak.is_file():
        shutil.copy2(ir_src, base_bak)

    interior_dest = art_dir / "interior.json"
    interior_dest.write_text(json.dumps(interior_data, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        merged_res = core.merge_interior(ir_src, interior_data, out_ir_path=ir_dest)
    except ValueError as exc:
        return 400, _fail("invalid_interior", str(exc), run_id=run_id)

    summary = merged_res["summary"]
    snap = _note_action(
        run_id,
        artifacts=[
            {"key": "interior_json", "path": str(interior_dest),
             "source": "input", "step": "interior"},
            {"key": "ir", "path": str(ir_dest),
             "source": "input", "step": "interior"},
        ],
        details={"interior": summary},
        receipt={
            "action": "interior_merge",
            "ok": True,
            "detail": (f"门窗 {summary['openings']} / 分区 {summary['ceiling_zones']} / "
                       f"挂高 {summary['z_levels']}"),
        },
    )
    return 200, {
        "ok": True,
        "run_id": run_id,
        "manifest_stage": snap["stage"],
        "interior_path": str(interior_dest),
        "ir_path": str(ir_dest),
        "summary": summary,
    }


def _resolve_ir_and_plan(b: dict, *, kind: str) -> tuple[str | None, Path | None, dict | str | Path | None, dict | None]:
    """按参数 / run_id / lamp_plan 三级回退定位 IR 与灯具方案（只读）。"""
    rid = str(b.get("run_id") or "").strip()
    lp_val = b.get("lamp_plan") or b.get("lamp_plan_path")
    if lp_val is None and rid:
        cand_lp = _run_artifact_file(rid, "lamp_plan.json")
        if cand_lp.is_file():
            lp_val = cand_lp

    lp_dict = lp_val if isinstance(lp_val, dict) else None
    if lp_dict is None and isinstance(lp_val, (str, Path)):
        lp_p = Path(str(lp_val)).expanduser()
        if lp_p.is_file():
            lp_dict = _read_json_opt(lp_p)
            lp_val = lp_p

    ir_raw = str(b.get("ir") or b.get("ir_path") or "").strip()
    if not ir_raw and rid:
        cand_ir = _run_artifact_file(rid, "ir.json")
        if cand_ir.is_file():
            ir_raw = str(cand_ir)
    if not ir_raw and isinstance(lp_dict, dict) and lp_dict.get("ir"):
        cand_ir2 = Path(str(lp_dict["ir"])).expanduser()
        if cand_ir2.is_file():
            ir_raw = str(cand_ir2)

    if not ir_raw or not Path(ir_raw).expanduser().is_file():
        return None, None, None, _fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）")

    run_id = _ensure_run(b, kind=kind)
    return run_id, Path(ir_raw).expanduser(), lp_val, None


def _photometry_evaluate(b: dict) -> tuple[int, dict]:
    """Task 6.1：A1 进程内 IES 水平直接照度评估 + 等照度/C0 矢量图落盘。"""
    run_id, ir_path, lp_val, err = _resolve_ir_and_plan(b, kind="photometry")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _fail("missing_ir", "缺少 ir 路径"))

    art_dir = _run_artifact_dir(run_id)
    res = core.evaluate_photometry_from_run(
        ir_path,
        lamp_plan=lp_val,
        out_dir=art_dir,
        workplane_m=float(b.get("workplane_m") or 0.75),
        spacing=float(b.get("spacing") or 0.5),
        margin=float(b.get("margin") or 0.5),
        maintenance_factor=float(b.get("maintenance_factor") or 0.80),
        target_lx=float(b.get("target_lx") or 300.0),
        u0_min=float(b.get("u0_min") or 0.60),
        occlusion=bool(b.get("occlusion", True)),
    )
    files = res.get("files") or {}
    art_refs = []
    urls: dict[str, str] = {}
    for key, fname, fkey in (
        ("photometry_preview", "photometry_preview.json", "photometry_preview_json"),
        ("isolux_predicted_svg", "isolux_predicted.svg", "isolux_predicted_svg"),
        ("c0_orientation_svg", "c0_orientation.svg", "c0_orientation_svg"),
    ):
        fpath = files.get(fkey)
        if fpath and Path(fpath).is_file():
            art_refs.append({"key": key, "path": str(fpath), "source": "estimated", "step": "photometry_eval"})
            urls[key] = f"/file/runs/{run_id}/artifacts/{fname}"

    _note_action(
        run_id,
        artifacts=art_refs,
        details={"photometry_preview": {
            "predicted_avg_lx": res.get("predicted_avg_lx"),
            "predicted_u0": res.get("predicted_u0"),
            "predicted_lpd_w_m2": res.get("predicted_lpd_w_m2"),
            "calibration_status": res.get("calibration_status"),
        }},
        receipt={
            "action": "photometry_evaluate",
            "ok": True,
            "detail": (
                f"预估 {res.get('predicted_avg_lx')} lx · "
                f"U0={res.get('predicted_u0')} · {res.get('elapsed_ms')} ms"
            ),
        },
    )
    return 200, {**res, "run_id": run_id, "urls": urls}


def _photometry_dimming(b: dict) -> tuple[int, dict]:
    """Task 6.1B：基于 A1 响应矩阵的 DALI 调光线性优化 + 调光图落盘。"""
    run_id, ir_path, lp_val, err = _resolve_ir_and_plan(b, kind="dimming")
    if err is not None or run_id is None or ir_path is None:
        return 400, (err or _fail("missing_ir", "缺少 ir 路径"))

    art_dir = _run_artifact_dir(run_id)
    res = core.optimize_dimming_from_run(
        ir_path,
        lamp_plan=lp_val,
        out_dir=art_dir,
        workplane_m=float(b.get("workplane_m") or 0.75),
        spacing=float(b.get("spacing") or 0.5),
        margin=float(b.get("margin") or 0.5),
        maintenance_factor=float(b.get("maintenance_factor") or 0.80),
        target_lx=float(b.get("target_lx") or 500.0),
        target_u0=float(b.get("target_u0") or 0.60),
        w_min=float(b.get("w_min") or 0.10),
        w_max=float(b.get("w_max") or 1.00),
        group_by_model=bool(b.get("group_by_model", False)),
        objective=str(b.get("objective") or "balanced"),
        occlusion=bool(b.get("occlusion", True)),
    )
    files = res.get("files") or {}
    art_refs = []
    urls: dict[str, str] = {}
    for key, fname, fkey in (
        ("dimming_plan", "dimming_plan.json", "dimming_plan_json"),
        ("isolux_dimmed_svg", "isolux_dimmed.svg", "isolux_dimmed_svg"),
        ("c0_orientation_dimmed_svg", "c0_orientation_dimmed.svg", "c0_orientation_dimmed_svg"),
    ):
        fpath = files.get(fkey)
        if fpath and Path(fpath).is_file():
            art_refs.append({"key": key, "path": str(fpath), "source": "estimated", "step": "photometry_dimming"})
            urls[key] = f"/file/runs/{run_id}/artifacts/{fname}"

    dlt = res.get("delta") or {}
    aft = res.get("after") or {}
    _note_action(
        run_id,
        artifacts=art_refs,
        details={"dimming_plan": {
            "achievable": res.get("achievable"),
            "solve_ms": res.get("solve_ms"),
            "after_avg_lx": aft.get("predicted_avg_lx"),
            "after_u0": aft.get("predicted_u0"),
            "after_lpd_w_m2": aft.get("dimmed_lpd_w_m2"),
            "power_saving_pct": dlt.get("power_saving_pct"),
            "calibration_status": res.get("calibration_status"),
        }},
        receipt={
            "action": "photometry_dimming",
            "ok": True,
            "detail": (
                f"节能 {dlt.get('power_saving_pct')}% · "
                f"调光后 {aft.get('predicted_avg_lx')} lx · {res.get('solve_ms')} ms"
            ),
        },
    )
    return 200, {**res, "run_id": run_id, "urls": urls}


def _variant_from_run_id(rid: str) -> dict | None:
    """从 run 产物中提取对比视图记录（优先实测 report.json，其次 dimming/photometry 预估）。"""
    rep = _read_json_opt(_run_artifact_file(rid, "report.json"))
    if isinstance(rep, dict) and rep.get("avg_lx") is not None:
        return {
            "label": f"{rid} (实测)",
            "source_track": "measured",
            "avg_lx": rep.get("avg_lx"),
            "u0": rep.get("u0"),
            "ugr_max": rep.get("ugr_max") if rep.get("ugr_max") is not None else rep.get("ugr"),
            "installed_lpd_w_m2": rep.get("lpd_w_m2"),
            "installed_power_w": rep.get("power_total_w"),
            "luminaire_count": rep.get("lamp_count"),
        }
    dim = _read_json_opt(_run_artifact_file(rid, "dimming_plan.json"))
    if isinstance(dim, dict) and isinstance(dim.get("after"), dict):
        bef = dim.get("before") or {}
        aft = dim.get("after") or {}
        return {
            "label": f"{rid} (调光预估)",
            "source_track": "predicted",
            "avg_lx": aft.get("predicted_avg_lx"),
            "u0": aft.get("predicted_u0"),
            "installed_lpd_w_m2": bef.get("installed_lpd_w_m2"),
            "dimmed_lpd_w_m2": aft.get("dimmed_lpd_w_m2"),
            "installed_power_w": bef.get("installed_power_w"),
            "dimmed_power_w": aft.get("dimmed_power_w"),
            "luminaire_count": dim.get("luminaire_count"),
            "ies_sha256s": dim.get("ies_sha256s") or [],
        }
    pho = _read_json_opt(_run_artifact_file(rid, "photometry_preview.json"))
    if isinstance(pho, dict) and pho.get("predicted_avg_lx") is not None:
        return {
            "label": f"{rid} (直接照度预估)",
            "source_track": "predicted",
            "avg_lx": pho.get("predicted_avg_lx"),
            "u0": pho.get("predicted_u0"),
            "installed_lpd_w_m2": pho.get("predicted_lpd_w_m2"),
            "dimmed_lpd_w_m2": pho.get("predicted_dimmed_lpd_w_m2"),
            "installed_power_w": pho.get("predicted_installed_power_w"),
            "dimmed_power_w": pho.get("predicted_dimmed_power_w"),
            "luminaire_count": pho.get("luminaire_count"),
            "ies_sha256s": pho.get("ies_sha256s") or [],
        }
    return None


def _compare_variants_http(b: dict) -> tuple[int, dict]:
    """Task 6.3：多方案并排指标对比（支持直接传 variants 或传 run_ids）。"""
    variants = b.get("variants")
    if variants is None and isinstance(b.get("run_ids"), list):
        variants = []
        for raw_rid in b["run_ids"]:
            v = _variant_from_run_id(str(raw_rid).strip())
            if v is not None:
                variants.append(v)

    if not isinstance(variants, list) or len(variants) < 2:
        return 400, _fail("need_two_variants", "至少需要 2 个有效方案（传 variants 或有效 run_ids）")

    rid = str(b.get("run_id") or "").strip()
    out_html = (_run_artifact_dir(rid) / "compare.html") if rid else None
    comp = core.compare_run_variants(variants, out_html_path=out_html)
    if rid and out_html is not None:
        comp["url"] = f"/file/runs/{rid}/artifacts/compare.html"
    return 200, comp


_RESUME_EXECUTOR = None


def _default_resume_executor(step_id: str, ctx: dict) -> dict:
    """Task 3.1 A2 续跑默认步骤调度器（离线步走 core，真机步走注册表）。"""
    run_id = str(ctx["run_id"])
    art_dir = Path(ctx["artifact_dir"])
    manifest = ctx.get("manifest") or {}
    if step_id == "parse_inputs":
        ir_p = art_dir / "ir.json"
        if not ir_p.is_file():
            inp = manifest.get("input") or {}
            dxf = str(inp.get("path") or "").strip()
            if not dxf:
                raise RuntimeError("缺少 ir.json 与上游 dxf 路径，无法恢复 parse_inputs")
            parsed = core.parse(dxf, None, core.DEFAULT_CEIL_H, art_dir / "ir.json")
            if not parsed.get("ok"):
                raise RuntimeError(str(parsed.get("error") or "DXF 解析失败"))
            ir_p = Path(parsed["ir_path"])
        out = core.make_inputs(str(ir_p), art_dir)
        return {"detail": f"生成 STF + {out.get('models', 0)} 个模型"}

    if step_id == "import_stf":
        stf_p = art_dir / "room.stf"
        evo_p = art_dir / "room.evo"
        _registry_call("dialux.real.import_stf", {"stf": str(stf_p), "out": str(evo_p)})
        return {"detail": "已洁净重导 STF 到 room.evo"}

    if step_id == "replace_from_plan":
        evo_p = art_dir / "room.evo"
        res = _replace_from_plan({"run_id": run_id, "evo": str(evo_p)})
        return {"detail": f"已按方案整批换型（{res.get('total_count', 0)} 盏）"}

    if step_id == "calc_objects":
        ep_p = art_dir / "eval_plan.json"
        if not ep_p.is_file():
            return {"detail": "无 eval_plan.json，跳过放置计算对象"}
        ep = json.loads(ep_p.read_text(encoding="utf-8"))
        evo_p = art_dir / "room.evo"
        surfaces = ep.get("surfaces") or []
        points = ep.get("points") or []
        if surfaces:
            _registry_call("dialux.real.calc_surfaces", {"evo": str(evo_p), "surfaces": surfaces})
        if points:
            _registry_call("dialux.real.calc_points", {"evo": str(evo_p), "points": points, "dedupe": False})
        return {"detail": f"放置工作面 {len(surfaces)} / 计算点 {len(points)}"}

    if step_id == "calculate_report":
        pdf_p = art_dir / "report.pdf"
        vals = _readout_once(str(pdf_p), run_id)
        return {"detail": f"重算导出完成（{len(vals)} 项）"}

    raise RuntimeError(f"未知续跑步骤：{step_id}")


def _resume_workflow(run_id: str, b: dict) -> tuple[int, dict]:
    wf = _workflow()
    dry_run = bool(b.get("dry_run", False))
    allow_failed = bool(b.get("allow_failed", False))
    try:
        if dry_run:
            plan = wf.plan_resume(run_id)
            return 200, {"ok": True, "dry_run": True, **plan}
        exec_fn = _RESUME_EXECUTOR if _RESUME_EXECUTOR is not None else _default_resume_executor
        out = wf.resume(run_id, exec_fn, dry_run=False, allow_failed=allow_failed)
        return 200, out
    except KeyError as exc:
        return 404, _fail("not_found", str(exc))
    except ValueError as exc:
        return 409, _fail("resume_rejected", str(exc))


class Handler(BaseHTTPRequestHandler):
    server_version = "guangshu/0.1"
    def log_message(self, fmt, *args):     # 安静点
        pass

    def _authorized(self) -> bool:
        """token 校验：壳传了 --token 就必须带凭据。
        先看 header（页面里 fetch 包装自动带），再看 query ?t=（人工直接粘地址调试用）。
        根白名单：路由本身已经是 if 白名单链，未命中一律 404，不提供服务端目录遍历的可能。"""
        if not TOKEN:
            return True
        if (self.headers.get("authorization") or "") == f"Bearer {TOKEN}":
            return True
        tail = self.path.split("?", 1)
        if len(tail) == 2:
            for kv in tail[1].split("&"):
                k, _, v = kv.partition("=")
                if k == "t" and v == TOKEN:
                    return True
        return False

    def _deny(self):
        self._json(_fail("unauthorized", "缺少或错误的访问凭据（token）"), 401)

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
        LAST_HIT = time.time()                             # 心跳：任何请求都刷新存活时间
        if not self._authorized():                         # 没有凭据：一律 401，连页面都不给
            return self._deny()
        if self.path.split("?", 1)[0] != "/api/ping":                       # 心跳不记，其余都记（出事时能看出浏览器到底来没来）
            print(f"[req] GET {self.path}", flush=True)
        if self.path == "/api/ping":                       # 探针：给“是否已有实例在跑”用
            return self._json({"ok": True, "app": APP_ID, "version": APP_VERSION})
        if self.path == "/api/debug/dialux_tree":          # 只读诊断：dump DIALux 控件树
            pids = _dialux_pids()
            if not pids:
                return self._json({"ok": False, "error": "DIALux 没在运行"})
            return self._json(_dialux_tree_dump(pids[0]))
        if self.path.startswith("/api/debug/dialux_invoke"):  # 诊断：点/切指定控件
            pids = _dialux_pids()
            if not pids:
                return self._json({"ok": False, "error": "DIALux 没在运行"})
            aid = _q(self.path, "aid", "")
            toggle = _q(self.path, "toggle", "") in ("1", "true", "yes")
            if not aid:
                return self._json({"ok": False, "error": "缺 aid"})
            try:
                ps1 = Path(getattr(core, "REPO", "") or "") / "src/executor/uia/invoke_dialux_control.ps1"
                cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                       "-File", str(ps1), "-TargetPid", str(pids[0]), "-AutomationId", aid]
                if toggle:
                    cmd += ["-Toggle"]
                r = subprocess.run(cmd, capture_output=True, timeout=30, text=True,
                                   encoding="utf-8", errors="replace", **core.NO_WINDOW)
                return self._json({"ok": r.returncode == 0,
                                   "out": (r.stdout or "").strip(),
                                   "err": (r.stderr or "")[-400:]})
            except (OSError, subprocess.SubprocessError) as e:
                return self._json({"ok": False, "error": str(e)})
        if self.path == "/api/samples":                    # 示例图纸（随包携带，到别人机器上也存在）
            return self._json(core.sample_paths())
        if self.path.startswith("/api/lamps"):             # 灯库清单（只读）：GET 用查询串筛选
            return self._json(_lamp_catalog({
                "lib_path": _q(self.path, "lib_path", ""),
                "q": _q(self.path, "q", ""),
                "kind": _q(self.path, "kind", ""),
                "cct_k": _q(self.path, "cct_k", ""),
                "max_power": _q(self.path, "max_power", ""),
                "min_flux": _q(self.path, "min_flux", ""),
                "limit": _q(self.path, "limit", ""),
                "ies_only": _q(self.path, "ies_only", "") in ("1", "true", "yes"),
            }))
        if self.path.startswith("/api/pick"):              # 文件选择器：起子进程弹原生对话框
            kind = _q(self.path, "kind", "dxf")
            if kind not in ("dxf", "dxf_lum", "pdf", "ies", "evo"):
                return self._json(_fail("bad_request", f"不认识的 kind：{kind}"), 400)
            try:
                r = core.run_pick(kind, timeout=600)
            except Exception as exc:  # noqa: BLE001
                return self._json(_fail("pick_failed", str(exc)[-300:]))
            if not r.get("ok"):
                return self._json(_fail("pick_failed", r.get("err", "选择失败")))
            return self._json({"ok": True, "path": r["path"], "cancelled": r.get("cancelled", False)})
        if self.path == "/api/group":                      # 行动表（只读；事实依赖路径，走 POST preflight）
            import group as G
            return self._json({
                "ok": True,
                "actions": [{"id": a.id, "label": a.label, "need": list(a.need),
                             "produces": a.produces, "hint": a.hint} for a in G.ACTIONS],
            })
        if self.path == "/api/criteria":                   # 当前生效国标判据（内置复核表＋本机覆盖）
            return self._json(_criteria_payload())
        if self.path == "/api/real/status":                # 只读：六步轨道第 4 格先有东西可画
            pids = _dialux_pids()
            last = _last_real_result()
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
            snap = _real_job_snapshot(rid)
            if snap is None:
                return self._json(_fail("not_found", f"未知真机任务 {rid}"), 404)
            return self._json({"ok": True, **snap})
        if self.path.split("?", 1)[0] in ("/", "/index.html"):   # 带 ?t=token 调试时也算首页
            page = (HERE / "ui.html").read_bytes()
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
                return self._json({"ok": True, "runs": _workflow().list_runs(project_id)})
            except Exception as e:
                return self._json(_fail("internal_error", str(e)), 500)
        if self.path.startswith("/api/workflows/"):       # 运行状态与产物（解析阶段/流水线阶段合一）
            raw = self.path.split("?", 1)[0]
            parts = [p for p in raw.split("/") if p]
            if len(parts) == 3:
                try:
                    return self._json({"ok": True, **_run_snapshot(parts[2])})
                except KeyError as e:
                    return self._json(_fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_fail("bad_request", str(e)), 400)
            if len(parts) == 4 and parts[3] == "resume":
                try:
                    return self._json({"ok": True, **_workflow().plan_resume(parts[2])})
                except KeyError as e:
                    return self._json(_fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_fail("bad_request", str(e)), 400)
            if len(parts) == 5 and parts[3] == "artifacts":
                try:
                    path = _workflow().artifact_path(parts[2], parts[4])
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
                    return self._json(_fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_fail("bad_request", str(e)), 400)
            return self._json(_fail("not_found", "没有这个路径"), 404)
        if self.path.startswith("/api/job/"):              # 任务进度（界面进度区/流水区就靠它）
            job_id = self.path[len("/api/job/"):].split("?")[0]
            if job_id.startswith("run-"):                  # 兼容旧界面：/api/job 也认 run_id
                try:
                    return self._json({"ok": True, **_run_snapshot(job_id)})
                except KeyError as e:
                    return self._json(_fail("not_found", str(e)), 404)
            try:
                return self._json({"ok": True, **_platform().status(job_id)})
            except KeyError as e:
                return self._json(_fail("not_found", str(e)), 404)
        if self.path.startswith("/file/"):                 # 预览产物（SVG / HTML）
            rel = self.path[len("/file/"):].split("?")[0]
            # 两处落脚：work/ 是旧口径；runs/<run_id>/artifacts/ 是 12-09 起的按 run 隔离。
            # 只认这两棵树，别把 BASE 下任意文件都放出去。
            target = (WORK / rel).resolve()
            root = WORK.resolve()
            if rel.startswith("runs/"):
                target = (BASE / rel).resolve()
                root = BASE.resolve()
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
        LAST_HIT = time.time()
        if not self._authorized():
            return self._deny()
        print(f"[req] POST {self.path}", flush=True)
        b = self._body()
        try:
            if self.path == "/api/criteria":               # 保存判据覆盖（只影响达标显示）
                values = b.get("values")
                if not isinstance(values, dict):
                    return self._json(_fail("bad_request", "values 必须是对象"), 400)
                criteria_mod.save_overrides(values, WORK)
                return self._json(_criteria_payload())

            if self.path == "/api/criteria/reset":         # 恢复默认（覆盖表写空，不删文件）
                criteria_mod.reset_overrides(WORK)
                return self._json(_criteria_payload())

            if self.path == "/api/criteria/ingest":        # 导入国标 PDF：切条文入库 → 抽数值候选（人审）
                pdf = str(b.get("pdf") or "").strip()
                if not pdf:
                    return self._json(_fail("missing_pdf", "先选国标 PDF 路径"), 400)
                import criteria_lib
                lib_dir = WORK / "criteria_lib"
                r = criteria_lib.ingest_pdf(pdf, str(lib_dir))
                if not r.get("ok"):
                    return self._json(_fail("ingest_failed", r.get("error") or "国标入库失败"))
                cands = criteria_lib.extract_values(str(lib_dir))
                return self._json({"ok": True, "clauses": r.get("clauses") or 0,
                                   "candidates": cands, "note": r.get("note"),
                                   "lib_dir": str(lib_dir)})

            if self.path == "/api/parse":
                ceil_h = _resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_fail("missing_ceiling_height", MISSING_CEIL_ERROR), 400)
                try:
                    p = _parse_cached(b.get("dxf", ""), b.get("dxf_lum"), ceil_h)
                except Exception as e:
                    return self._json(_fail("bad_request", str(e)[-500:]))
                s = dict(p["summary"])                       # 摘要平铺回顶层（ui 读法不变），回执随行
                s["ir_path"] = p["ir_path"]
                s["state"] = p["state"]
                s["evidence"] = {**p["evidence"], "artifacts": {"ir": p["ir_path"]}}
                run_id = _ensure_run(b)
                snap = _note_action(
                    run_id,
                    stage="parsed",
                    artifacts=[{"key": "ir", "path": p["ir_path"],
                                "source": "input", "step": "parse"}],
                    details={"parse": _parse_details(p["summary"])},
                    receipt={"action": "parse", "ok": True,
                             "detail": f"{p['summary'].get('room', {}).get('points', 0)} 点 / "
                                       f"{p['summary'].get('luminaires', {}).get('total', 0)} 灯"})
                s["run_id"] = run_id
                s["manifest_stage"] = snap["stage"]
                return self._json(s)

            if self.path == "/api/overlay":
                ceil_h = _resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_fail("missing_ceiling_height", MISSING_CEIL_ERROR), 400)
                try:
                    ir_path = str(b.get("ir_path") or "").strip()
                    if not ir_path or not Path(ir_path).is_file():
                        ir_path = _parse_cached(
                            b.get("dxf", ""), b.get("dxf_lum"), ceil_h)["ir_path"]
                except Exception as e:
                    return self._json(_fail("bad_request", str(e)[-500:]))
                run_id = _ensure_run(b)
                ov = core.make_overlay(b.get("dxf", ""), ir_path,
                                       _run_artifact_dir(run_id) / "overlay.svg", b.get("dxf_lum"))
                if ov.get("ok"):                              # 表无同形动作（要 SVG+stats，表里是 PNG）：回执在端点层补
                    st = ov.get("stats") or {}
                    ov["state"] = {"svg_chars": len(ov.get("svg") or ""),
                                   "lines": st.get("lines"), "furniture": st.get("furniture"),
                                   "lamps": st.get("lamps"), "lines_clipped": st.get("lines_clipped")}
                    ov["evidence"] = {"inputs": {"dxf": b.get("dxf", ""), "dxf_lum": b.get("dxf_lum")},
                                      "artifacts": {"svg": ov.get("path"), "ir": ir_path}}
                snap = _note_action(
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
                    return self._json(_fail("missing_run_id", "缺少 run_id"), 400)
                try:
                    payload = b.get("selection")
                    if not payload:
                        ir_path = _workflow().artifact_path(run_id, "ir")
                        payload = _selection_from_ir(str(ir_path), b.get("prototypes"))
                    out = _workflow().select(run_id, payload,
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
                    return self._json(_fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_fail("select_rejected", str(e)), 409)

            if self.path == "/api/inputs":
                ceil_h = _resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_fail("missing_ceiling_height", MISSING_CEIL_ERROR), 400)
                run_id = _ensure_run(b)
                art_dir = _run_artifact_dir(run_id)
                if b.get("interior"):
                    raw_int = b.get("interior")
                    if isinstance(raw_int, dict):
                        (art_dir / "interior.json").write_text(
                            json.dumps(raw_int, ensure_ascii=False, indent=2), encoding="utf-8")
                    else:
                        int_p = Path(str(raw_int)).expanduser()
                        if not int_p.is_file():
                            return self._json(_fail("missing_interior", f"找不到 interior 文件：{raw_int}"), 400)
                        shutil.copy2(int_p, art_dir / "interior.json")
                plan_copy = _ensure_lamp_plan_for_inputs(b, art_dir)
                try:
                    ir_path = str(b.get("ir_path") or "").strip()
                    if not ir_path or not Path(ir_path).is_file():
                        ir_path = _parse_cached(
                            b.get("dxf", ""), b.get("dxf_lum"), ceil_h)["ir_path"]
                    r = _registry_call("dialux.inputs", {"ir": ir_path, "out_dir": str(art_dir)})
                except Exception as e:
                    return self._json(_fail("bad_request", str(e)[-500:]))
                artifacts = [{"key": "stf", "path": r["stf"],
                              "source": "input", "step": "inputs"}] if r.get("stf") else []
                snap = _note_action(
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
                return self._json(_lamp_catalog(b))

            if self.path == "/api/lamps/map":                # 图纸灯位 ↔ 型号：能定就给方案，歧义就 ask
                return self._json(_lamp_mapping(b))

            if self.path == "/api/lamps/verify":             # 身份闸：核对记录里那份 IES 还在不在、是不是同一份
                return self._json(app_lampgate.verify(b, _verify_ies_fingerprint))

            if self.path == "/api/lamps/select":             # 多选 → 候选清单（不是选灯快照）
                return self._json(_lamp_candidates(b))

            if self.path == "/api/report":
                if not b.get("pdf"):
                    return self._json(_fail("missing_pdf", "缺少 pdf 路径"), 400)
                run_id = _ensure_run(b, kind="report")
                rpt_dir = _run_artifact_dir(run_id)
                rep = core.extract_report(b["pdf"], rpt_dir / "report.html", rpt_dir / "report.json")
                if rep.get("ok"):                             # 表无同形动作（抽数 ≠ 组装报告）：回执在端点层补
                    rep["state"] = {"fields": len(rep.get("values") or {})}
                    rep["evidence"] = {"inputs": {"pdf": b["pdf"]},
                                       "artifacts": {"html": rep.get("html"),
                                                     "json": str(rpt_dir / "report.json")}}
                    try:
                        manifest = _workflow().status(run_id)
                    except (KeyError, ValueError):
                        manifest = None
                    rep["estimate"], rep["actual"] = _report_split(
                        rep.get("values") or {}, manifest)
                    rep["criteria"] = _criteria_payload()["criteria"]
                    # values 原样保留：旧界面直接读 avg_lx，不许因为分轨就把它搬走
                artifacts = []
                report_json = rpt_dir / "report.json"
                if rep.get("ok") and report_json.is_file():
                    artifacts.append({"key": "report_json", "path": str(report_json),
                                      "source": "report", "step": "report"})
                snap = _note_action(
                    run_id,
                    artifacts=artifacts,
                    details={"report": {"fields": len(rep.get("values") or {})}},
                    receipt={"action": "report", "ok": bool(rep.get("ok")),
                             "detail": f"{len(rep.get('values') or {})} 个字段"})
                rep["run_id"] = run_id
                rep["manifest_stage"] = snap["stage"]
                if not rep.get("ok"):
                    # 失败也要是结构化回执：code 给脚本断言，message 给人看。
                    return self._json(_fail(str(rep.get("code") or "report.failed"),
                                            str(rep.get("message") or rep.get("error") or "抽数失败"),
                                            run_id=run_id), 400)
                return self._json(rep)

            if self.path == "/api/deliver":                    # 交付包：一个 zip + 缺件清单
                try:
                    return self._json(_build_delivery(
                        str(b.get("run_id") or ""), b.get("evo"), b.get("pdf"),
                        str(b.get("note") or "")))
                except Exception as e:  # noqa: BLE001 - 打包失败要落到回执，不甩堆栈给界面
                    return self._json(_fail("bad_request", f"打包失败：{e}"[-300:]), 500)

            if self.path == "/api/evo/inspect":               # D2-A .evo 容器 STEP 毫秒级快检
                evo_path = str(b.get("evo") or "").strip()
                rid = str(b.get("run_id") or "").strip()
                if not evo_path and rid:
                    cand_evo = _run_artifact_file(rid, "room.evo")
                    if cand_evo.is_file():
                        evo_path = str(cand_evo)
                if not evo_path:
                    return self._json(_fail("missing_evo", "缺少 evo 工程路径"), 400)
                exp_count = b.get("expected_count")
                exp_stf = None
                if rid:
                    try:
                        man = _workflow().status(rid)
                    except (KeyError, ValueError):
                        man = None
                    if exp_count is None and man:
                        sel = man.get("selection") or {}
                        exp_count = sel.get("total_count")
                        if exp_count is None and sel.get("items"):
                            exp_count = sum(int(i.get("count") or 0) for i in sel["items"])
                    stf_cand = _run_artifact_file(rid, "room.stf")
                    if stf_cand.is_file():
                        exp_stf = stf_cand
                res = core.inspect_evo_fast(
                    evo_path,
                    expected_count=int(exp_count) if exp_count is not None else None,
                    expected_stf_path=exp_stf,
                    require_real_products=bool(b.get("require_real_products", False)),
                )
                return self._json(res, 200 if res.get("ok") else 400)

            if self.path == "/api/eval_plan":                 # Task 2.1：评估口径三态路由 + UGR 坐席点 + 全室网格
                rid = str(b.get("run_id") or "").strip()
                ir_path = str(b.get("ir") or "").strip()
                if not ir_path and rid:
                    cand_ir = _run_artifact_file(rid, "ir.json")
                    if cand_ir.is_file():
                        ir_path = str(cand_ir)
                if not ir_path:
                    return self._json(_fail("missing_ir", "缺少 ir 路径（先解析图纸或传 run_id）"), 400)
                if not Path(ir_path).expanduser().is_file():
                    return self._json(_fail("missing_ir", f"找不到 IR 文件：{ir_path}"), 400)
                run_id = _ensure_run(b, kind="eval_plan")
                out_path = _run_artifact_dir(run_id) / "eval_plan.json"
                res = core.build_eval_plan(
                    ir_path,
                    out_path,
                    answers=b.get("answers") if isinstance(b.get("answers"), dict) else None,
                    resolve_unanswered=b.get("resolve_unanswered"),
                    room_type=b.get("room_type"),
                )
                if not res.get("ok"):
                    return self._json(_fail(str(res.get("code") or "eval_plan_failed"),
                                            str(res.get("error") or "评估计划生成失败"), run_id=run_id), 400)
                snap = _note_action(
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
                    code, payload = _handoff_export(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_fail("handoff_export_failed", f"交接包导出失败：{exc}"[-300:]), 500)

            if self.path == "/api/handoff/ingest":            # Task 3.3：外部复算 .evo/.pdf 拖回验收入库
                try:
                    code, payload = _handoff_ingest(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_fail("handoff_ingest_failed", f"外部成果入库失败：{exc}"[-300:]), 500)

            if self.path == "/api/interior/merge":            # Task 2.4：补充室内构件与分区挂高 Z 合并
                try:
                    code, payload = _interior_merge(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_fail("interior_merge_failed", f"室内语境合并失败：{exc}"[-300:]), 500)

            if self.path == "/api/photometry/evaluate":      # Task 6.1：A1 进程内 IES 评估与等照度图
                try:
                    code, payload = _photometry_evaluate(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_fail("photometry_eval_failed", f"光度预估失败：{exc}"[-300:]), 500)

            if self.path == "/api/photometry/dimming":       # Task 6.1B：DALI 调光线性优化
                try:
                    code, payload = _photometry_dimming(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_fail("photometry_dimming_failed", f"DALI 调光优化失败：{exc}"[-300:]), 500)

            if self.path == "/api/compare":                  # Task 6.3：多方案并排指标对比
                try:
                    code, payload = _compare_variants_http(b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_fail("compare_failed", f"方案对比失败：{exc}"[-300:]), 500)

            if self.path == "/api/group/preflight":           # 按当前填的路径体检每一步（只读、不起任务）
                import group as G
                facts, details = _group_facts(b)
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
                    run_id = _start_group_job(b)
                except KeyError as e:
                    return self._json(_fail("unknown_entry", str(e).strip("'\"")), 400)
                except RuntimeError as e:
                    return self._json(_fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_fail("missing_param", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path == "/api/real/readout":              # 算完读数：计算 → 导出 PDF → 抽数
                try:
                    run_id = _start_readout_job(b)
                except RuntimeError as e:
                    return self._json(_fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_fail("missing_param", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path == "/api/real/replace_from_plan":   # 按方案换型：一次型号一次
                try:
                    run_id = _start_plan_job(b)
                except RuntimeError as e:
                    return self._json(_fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_fail("missing_plan", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path.startswith("/api/real/"):            # 真机动作：异步起，轮询 /api/job/<run_id>
                raw = self.path.split("?", 1)[0]
                name = raw[len("/api/real/"):]
                if not name or "/" in name:
                    self.send_error(404)
                    return
                try:
                    run_id = _start_real_job(name, b)
                except KeyError as e:
                    return self._json(_fail("unknown_action", str(e).strip("'\"")), 404)
                except _IdentityError as e:
                    # 身份链拒绝：与「缺参数」不是一回事，单独给 code 便于脚本断言。
                    return self._json(_fail("fingerprint_rejected", str(e)), 409)
                except RuntimeError as e:
                    return self._json(_fail("busy", str(e)), 409)
                except ValueError as e:
                    return self._json(_fail("missing_param", str(e)), 400)
                return self._json({"ok": True, "run_id": run_id, "job_id": run_id,
                                   "status": "running"})

            if self.path == "/api/all":
                if not b.get("dxf"):
                    return self._json(_fail("missing_dxf", "缺少 dxf 路径"), 400)
                ceil_h = _resolve_ceil(b)
                if ceil_h is None:
                    return self._json(_fail("missing_ceiling_height", MISSING_CEIL_ERROR), 400)
                # 和分步动作走同一条链：解析走缓存（同一张图不解析第二遍），
                # 产物落清单，回执带 run_id / manifest_stage。以前这里是第四条并行链。
                steps = _registry_steps()
                seen: dict = {}

                def _parse_for_all(*, dxf, dxf_lum, out, ceil_h):  # noqa: ARG001
                    got = _parse_cached(str(dxf), dxf_lum, ceil_h)
                    seen["ir"] = got.get("ir_path")
                    return got

                steps["parse"] = _parse_for_all
                run_id = _ensure_run(b, kind="all")
                out_dir = _run_artifact_dir(run_id)
                res = core.run_all(b["dxf"], b.get("dxf_lum"), b.get("pdf"), out_dir,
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
                    snap = _note_action(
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
                    return self._json(_fail("missing_dxf", "缺少 dxf 路径"), 400)
                dxf_lum = str(b.get("dxf_lum") or "").strip() or None
                try:
                    ceil_h = _resolve_ceil(b)
                    if ceil_h is None:
                        return self._json(_fail("missing_ceiling_height", MISSING_CEIL_ERROR), 400)
                    cfg = _run_parse_config(ceil_h)
                    if dxf_lum:
                        # 有灯具图就不能走 start_parse：那条链只吃一张图，run 的解析
                        # 会少掉「识别到家具/灯位」两项，同一张图两个分母。
                        # 这里只建运行，解析交给下面那个线程（走 IR 缓存）。
                        run_id = _ensure_run(b, kind="dxf")
                    else:
                        run_id = _workflow().start_parse("default", b["dxf"], config=cfg)
                except Exception as e:                      # 入口校验失败当场说清楚
                    return self._json(_fail("bad_request", str(e)[-400:]))
                room_type = str(b.get("room_type") or "") or _sample_room_type(b["dxf"])
                threading.Thread(
                    target=_run_pipeline_after_parse, args=(run_id,),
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
                    return self._json(_fail("bad_request", "confirmations 必须是对象"), 400)
                try:
                    payload = {**payload, "confirmation_mode": "manual"}
                    snap = _workflow().confirm(run_id, payload)
                    return self._json({"ok": True, **snap})
                except KeyError as e:
                    return self._json(_fail("not_found", str(e)), 404)
                except ValueError as e:
                    return self._json(_fail("conflict", str(e)), 409)

            if self.path.startswith("/api/workflows/") and self.path.endswith("/cancel"):
                run_id = [p for p in self.path.split("/") if p][2]
                try:
                    snap = _workflow().status(run_id)
                    job_id = (snap.get("details") or {}).get("job_id")
                    _workflow().cancel(run_id)
                    if job_id:
                        try:
                            _platform().cancel(str(job_id))
                        except KeyError:
                            pass
                    return self._json({"ok": True, **_run_snapshot(run_id)})
                except KeyError as e:
                    return self._json(_fail("not_found", str(e)), 404)

            if self.path.startswith("/api/workflows/") and self.path.endswith("/resume"):
                run_id = [p for p in self.path.split("/") if p][2]
                try:
                    code, payload = _resume_workflow(run_id, b)
                    return self._json(payload, code)
                except Exception as exc:  # noqa: BLE001
                    return self._json(_fail("resume_failed", f"断点续跑失败：{exc}"[-300:]), 500)

            if self.path == "/api/job/cancel":                 # 停止按钮走这里
                job_id = str(b.get("job_id") or "")
                real = _REAL_JOBS.get(job_id)
                if real is not None and real.get("status") == "running":
                    import app_real
                    with _REAL_LOCK:
                        real["cancel_requested"] = True
                        real["message"] = "取消中：已请求，等当前步骤收尾"
                    app_real.cancel_active()
                    return self._json({"ok": True, **_real_job_snapshot(job_id)})
                if job_id.startswith("run-"):
                    try:
                        snap = _workflow().status(job_id)
                        child = (snap.get("details") or {}).get("job_id")
                        _workflow().cancel(job_id)
                        if child:
                            try:
                                _platform().cancel(str(child))
                            except KeyError:
                                pass
                        return self._json({"ok": True, **_run_snapshot(job_id)})
                    except KeyError as e:
                        return self._json(_fail("not_found", str(e)), 404)
                try:
                    return self._json({"ok": True, **_platform().cancel(job_id)})
                except KeyError as e:
                    return self._json(_fail("not_found", str(e)), 404)

            self.send_error(404)
        except Exception as e:                                  # 任何异常都回 JSON，不给裸 500
            self._json(_fail("internal_error", f"{type(e).__name__}: {e}"), 500)


class Srv(ThreadingHTTPServer):
    """Windows 上 HTTPServer 默认 allow_reuse_address=1，会让第二个实例也能绑同一端口（静默抢占用）。
    关掉它，重复绑定就会抛错，我们才能发现“已经有一个在跑”。"""
    allow_reuse_address = False


def existing_instance(port: int) -> bool:
    """探一下这个端口上是不是已经有一个「光枢」在跑（绕开本机代理）。
    timeout 给得短：本机连未监听端口不会立即 RST，会抱满超时（实测 1.5s → 1515ms），
    六个端口逐个探就是 9 秒白白拖在启动上。"""
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/ping")
        with op.open(req, timeout=0.35) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == APP_ID
    except Exception:
        return False


def _tee_to(path: str) -> None:
    """把 stdout/stderr 同时写一份到文件。窗口版（无控制台）排障全靠它。"""
    try:
        fh = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return

    class _T:
        def __init__(self, orig):
            self.orig = orig

        def write(self, s):
            try:
                fh.write(s)
            except Exception:
                pass
            if self.orig is not None:
                try:
                    self.orig.write(s)
                except Exception:
                    pass
            return len(s)

        def flush(self):
            try:
                fh.flush()
            except Exception:
                pass
            if self.orig is not None:
                try:
                    self.orig.flush()
                except Exception:
                    pass

    sys.stdout = _T(sys.stdout)
    sys.stderr = _T(sys.stderr)


WIN_TITLE = "光枢"                                   # 仅用于日志；窗口存活改由页面心跳判定
LAST_HIT = time.time()                               # 最近一次收到页面请求的时间（心跳基准）


def _find_browser() -> str | None:
    """找系统自带的 Edge（Win10/11 必有），没有再退 Chrome。
    用它的「应用模式」当窗口外壳：无地址栏、无标签页，看起来就是个独立软件。"""
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    cands = [Path(pf86) / r"Microsoft\Edge\Application\msedge.exe",
             Path(pf) / r"Microsoft\Edge\Application\msedge.exe",
             Path(pf) / r"Google\Chrome\Application\chrome.exe",
             Path(pf86) / r"Google\Chrome\Application\chrome.exe"]
    for c in cands:
        if c.exists():
            return str(c)
    return None


def _wait_until_idle(min_alive_s: float = 30.0, idle_s: float = 90.0) -> None:
    """用页面心跳判断窗口是否还开着：页在，就每 5 秒会来一次请求。

    为什么不用“看进程 / 看窗口标题”：实测踩过——页面没加载成功时标题会退成裸主机名，
    判定当场就错，服务被提前停掉，页面变白。心跳只依赖我们自己的页面，不猜。"""
    t0 = time.time()
    while True:
        time.sleep(5)
        if time.time() - t0 < min_alive_s:
            continue
        idle = time.time() - LAST_HIT
        if idle > idle_s:
            print(f"页面已 {int(idle)} 秒无请求，视为窗口已关闭，退出。", flush=True)
            return


def _run_tk() -> int:
    """窗口模式：走原生窗口壳（app_tk.py）。

    为什么不用网页壳：pywebview 靠 pythonnet/.NET，打包后初始化失败；Edge 应用模式
    在这台机器上表现为“页面能取走但脚本不执行”。原生窗口把本地 HTTP、端口、浏览器、
    代理、进程生命周期这五个别人机器上的不可控变量全部消掉，失败面只剩冻结产物自身。
    代价是界面从网页控件重写为 tk 控件（核对图改用 PNG，几何计算仍复用 overlay.py）。"""
    try:
        import app_tk
    except Exception:
        print(traceback.format_exc(), flush=True)
        return 1
    # app_tk 有自己的 argparse，把本文件的 --window/--serve/--port 当成未知参数直接
    # 退出（实测 exit 2，壳的回落路径就死在这里）。传空 argv 给它：repo/python/
    # optiflow 已经由 _prescan_env 写进环境变量，app_tk 自己会读。
    return app_tk.main([])


def _run_window() -> int:
    """窗口模式：端口由系统分配（0），用 Edge 应用模式开窗口。

    为什么不用 pywebview：它靠 pythonnet/.NET 桥，打包后初始化失败
    （Failed to resolve Python.Runtime.Loader.Initialize），整套依赖不可靠；
    Edge 应用模式零额外依赖，而且 Win10/11 必定自带。"""
    try:
        srv = Srv(("127.0.0.1", 0), Handler)              # 0 = 让系统给一个空闲端口
    except OSError as e:
        print(f"[错误] 起不了本地服务：{e}", flush=True)
        return 1
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"窗口模式：{url}", flush=True)
    try:
        browser = _find_browser()
        if browser is None:                               # 退路：默认浏览器（靠心跳维持生命周期）
            print("没找到 Edge/Chrome，用默认浏览器打开。", flush=True)
            webbrowser.open(url)
            _wait_until_idle()
        else:
            prof = WORK / "browser_profile"               # 独立配置目录：不干扰用户日常浏览器
            for _ in range(3):                            # 先清掉旧的配置目录（残留状态会让 Edge 开空窗口）
                if not prof.exists():
                    break
                try:
                    shutil.rmtree(prof)
                except OSError:
                    time.sleep(0.5)
            prof.mkdir(parents=True, exist_ok=True)
            launch = [browser, f"--app={url}", f"--user-data-dir={prof}",
                      "--no-proxy-server",                     # 本机代理会把 127.0.0.1 吞掉，直接绕过
                      "--window-size=1280,880", "--no-first-run", "--no-default-browser-check"]
            print("启动浏览器：" + " ".join(launch), flush=True)   # 留证据：出了事看得出到底传了什么
            t0 = time.time()                                  # 先记时点，再启动：启动后到的任何请求都算
            subprocess.Popen(launch, creationflags=0x08000000 if os.name == "nt" else 0)

            # 15 秒内没收到任何请求 = 应用模式窗口没把页面加载起来 →
            # 用系统默认浏览器兜底（这条路在你机器上实测是通的），至少保证能看到界面。
            while time.time() - t0 < 15 and LAST_HIT <= t0:
                time.sleep(1)
            if LAST_HIT <= t0:
                print("应用模式窗口 15 秒未加载页面，改用默认浏览器兜底。", flush=True)
                try:
                    webbrowser.open(url)
                except Exception as exc:
                    print(f"默认浏览器也开不了：{exc}", flush=True)
            _wait_until_idle()
    finally:
        srv.shutdown()
    return 0


def main() -> int:
    global TOKEN
    _trace("main_enter")
    if len(sys.argv) > 1 and sys.argv[1] == "--tool":     # 打包版子任务分发（exe 自己调自己）
        import runpy
        rel = sys.argv[2]
        target = core.BUNDLE / rel
        if not target.exists():
            print(f"[错误] 包内找不到 {rel}", flush=True)
            return 2
        sys.argv = [str(target)] + sys.argv[3:]
        sys.path.insert(0, str(target.parent))        # runpy 不会自动加脚本目录，而同目录导入要用
        runpy.run_path(str(target), run_name="__main__")
        return 0

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--cli", action="store_true")
    ap.add_argument("--dxf")
    ap.add_argument("--dxf-lum")
    ap.add_argument("--pdf")
    ap.add_argument("--out", default=str(WORK))
    ap.add_argument("--ceil-h", type=float, default=core.DEFAULT_CEIL_H)
    ap.add_argument("--window", action="store_true", help="原生窗口模式（exe 默认）")
    ap.add_argument("--serve", action="store_true", help="只起本地服务，不开窗口（自动化/排障用）")
    ap.add_argument("--log", help="把运行输出另写一份到这个文件（窗口版排障用）")
    ap.add_argument("--repo", help="dialux-compiler 仓库路径（也可用环境变量 GUANGSHU_REPO）")
    ap.add_argument("--python", help="跑解析器用的 Python（也可用环境变量 GUANGSHU_PY）")
    ap.add_argument("--optiflow", help="optiflow 平台仓根（也可用环境变量 GUANGSHU_OPTIFLOW）")
    ap.add_argument("--token", help="访问令牌（壳生成）；给了就要求所有请求带 Bearer，不给则开发态不校验")
    ap.add_argument("--boot-trace", help="把启动各阶段时间戳追加到这个文件（排障用）")
    ap.add_argument("--no-probe", action="store_true",
                    help="跳过「已有实例」探测（端口由调用方分配好时用，避免本机端口超时拖慢启动）")
    ap.add_argument("--allow-multi-instance", action="store_true",
                    help="允许绕过 .server.lock 多实例启动（仅排障/隔离测试使用）")
    a = ap.parse_args()
    _trace("args_parsed")             # 值已由 _prescan_env 取走，这里只为让参数被接受

    if a.token:
        TOKEN = a.token
        print(f"[token] 已启用鉴权（{len(a.token)} 字符）", flush=True)

    # 再写一次（_prescan_env 已保证 import 前生效；这里箭 argparse 的默认/别名路径也覆盖上）
    if a.repo:
        os.environ["GUANGSHU_REPO"] = a.repo
        core.REPO = Path(a.repo)
    if a.python:
        os.environ["GUANGSHU_PY"] = a.python
        core.PY = a.python

    if a.cli:                                                   # 纯命令行：不碰界面
        if not a.dxf:
            print("--cli 需要 --dxf")
            return 2
        r = core.run_all(a.dxf, a.dxf_lum, a.pdf, Path(a.out), a.ceil_h, steps=_registry_steps())
        print(json.dumps(r, ensure_ascii=False, indent=2))
        if r.get("ok") and r.get("summary"):
            print("\n" + core.summary_line({**r["summary"], "ok": True}))
        return 0 if r.get("ok") else 1

    WORK.mkdir(parents=True, exist_ok=True)

    # 窗口模式：exe 双击（无参数）或显式 --window 都走这条；--serve / --cli 不开窗口
    if a.window or (core.FROZEN and not a.cli and not a.serve):
        return _run_tk()

    # ① 已经有一个在跑？那就用它，自己不重复起（避免两个实例抢同一端口）
    #    --port 0 = 由系统分配，没有"固定端口上的旧实例"可找，跳过探测
    #    --no-probe = 壳模式：端口是壳刚分配的，确定没有旧实例，不必花时间探
    for p in ([] if (a.port == 0 or a.no_probe) else range(a.port, a.port + 6)):
        if existing_instance(p):
            u = f"http://127.0.0.1:{p}/"
            print(f"已有「光枢」在 {u} 运行——直接用它，这个窗口可以关掉。", flush=True)
            try:
                webbrowser.open(u)
            except Exception:
                print(f"浏览器没自动打开的话，手动访问：{u}", flush=True)
            return 0

    # ①-b 单实例锁预检：同 BASE/runs 下已有存活后端时直接退出，防止第二个进程启动后误杀在途 run
    runs_dir = BASE / "runs"
    if not a.allow_multi_instance:
        holder = inspect_server_lock(runs_dir)
        if holder is not None and holder["pid"] != os.getpid():
            port_hint = f"，端口 {holder['port']}" if holder.get("port") else ""
            print(
                f"已有「光枢」后端实例运行中（PID={holder['pid']}{port_hint}），"
                "拒绝重复启动，以免误标在途运行为中断。",
                flush=True,
            )
            return 0

    # ② 没有的话：绑定（端口被别的程序占就往下试；--port 0 交给系统挑，永不撞）
    srv, port, last_err = None, None, None
    ports = [0] if a.port == 0 else range(a.port, a.port + 6)
    for p in ports:
        try:
            srv = Srv(("127.0.0.1", p), Handler)
            port = srv.server_address[1]                  # 绑 0 时回读系统真正给的端口
            break
        except OSError as e:
            last_err = e
            print(f"  端口 {p} 被占用，试下一个……", flush=True)
    if srv is None:
        print(f"\n[错误] {a.port}~{a.port + 5} 都被占用，起不来：{last_err}", flush=True)
        print("       请关掉其它实例，或用 --port 指定别的端口。", flush=True)
        return 1

    if not a.allow_multi_instance:
        ok_lock, lock_info = acquire_server_lock(runs_dir, port=port)
        if not ok_lock:
            srv.server_close()
            print(
                f"已有「光枢」后端实例抢先获锁（PID={lock_info.get('pid')}），本实例退出。",
                flush=True,
            )
            return 0
        atexit.register(release_server_lock, runs_dir)

    url = f"http://127.0.0.1:{port}/"
    _trace("bound")                    # 端口已绑：从这里往后就对壳可见了
    print("-" * 46, flush=True)
    print(f"  光枢 · 独立版已启动：{url}", flush=True)          # flush：非终端下不被缓冲
    print(f"  产物目录：{WORK}", flush=True)
    print("  ⚠ 这个窗口不要关——关掉就是停止服务。", flush=True)
    print("  浏览器若未自动打开，把上面那行地址复制到浏览器即可。", flush=True)
    print("-" * 46, flush=True)
    if not a.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    _trace("serving")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        if not a.allow_multi_instance:
            release_server_lock(runs_dir)
    return 0


if __name__ == "__main__":
    # 日志要尽早挂上：窗口版（无控制台）一旦启动就崩，外面只能看到一句
    # "Unhandled exception in script" 的英文弹框，什么线索都没有。
    _argv = sys.argv[1:]
    _log = None
    for _i, _a in enumerate(_argv):
        if _a == "--log" and _i + 1 < len(_argv):
            _log = _argv[_i + 1]
    if not _log and getattr(sys, "frozen", False):
        _log = str(BASE / "guangshu.log")            # BASE 已经过了可写校验，不会挑到写不进的目录
    if _log:
        try:
            _tee_to(_log)
            print(f"\n===== 启动 {time.strftime('%Y-%m-%d %H:%M:%S')}  argv={_argv}", flush=True)
        except Exception:
            pass
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        import traceback
        _tb = traceback.format_exc()
        try:
            print(_tb, flush=True)
        except Exception:
            pass
        if getattr(sys, "frozen", False):                  # 窗口版：至少告诉用户去哪看日志
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    None,
                    f"光枢启动失败。\n\n{_tb[-700:]}\n\n日志文件：\n{_log}",
                    "光枢 · 出错", 0x10)
            except Exception:
                pass
        raise SystemExit(1)
