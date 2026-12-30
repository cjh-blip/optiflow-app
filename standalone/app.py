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
    """进程退出时把本人持有的锁标为 inactive，保留审计轨迹。"""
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
    """真机动作收尾统一释放按键。"""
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
    """按 home.resolve() 建平台服务；壳层不共用平台单例。"""
    global _PLATFORM
    if _PLATFORM is None:
        core._ensure_optiflow_summary()          # 把平台仓 src 放进 sys.path；否则 _platform 直接 ImportError
        from optiflow.home import resolve
        from optiflow.service import build_default_service

        _PLATFORM = build_default_service(output_root=resolve())
    return _PLATFORM


def _workflow():
    """平台工作流门面。"""
    return _platform().workflow


def _run_artifact_dir(run_id: str) -> Path:
    """本次运行的产物目录（runs/<run_id>/artifacts/），写入前确保存在。"""
    d = _workflow().store.artifact_dir(run_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _run_artifact_file(run_id: str | None, name: str) -> Path:
    """旧入口：本 run 优先，仍保留 ``WORK/name`` 兼容回退。"""
    if run_id:
        try:
            p = _workflow().store.artifact_dir(run_id) / name
        except Exception:  # noqa: BLE001 - 运行不存在时按旧路径试
            p = None
        if p is not None and p.is_file():
            return p
        if name == "ir.json":
            try:
                ir_p = Path(_workflow().artifact_path(run_id, "ir"))
                if ir_p.is_file():
                    return ir_p
            except Exception:  # noqa: BLE001
                pass
    return WORK / name


def _run_artifact_file_strict(run_id: str | None, name: str) -> Path | None:
    """只返回本 run 的产物；拒绝旧入口的 ``WORK/name`` 回退。"""
    if not run_id:
        return None
    p = _run_artifact_file(run_id, name)
    try:
        if p.resolve() == (WORK / name).resolve():
            return None
    except OSError:
        pass
    return p if p.is_file() else None


# ---- 全局可变状态（拆分后各 app_* 模块通过 app_ctx._ap 读写这些符号）----
MISSING_CEIL_ERROR = "缺少净高：该图纸没有样本元数据，请在界面填写净高后再跑"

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

_IR_CACHE: dict[tuple, dict] = {}

_IR_CACHE_LOCK = threading.Lock()

_REAL_JOBS: dict[str, dict] = {}

_REAL_LOCK = threading.Lock()

_REAL_ACTIVE: str | None = None

_REAL_ACTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "launch_dialux": ("dialux.real.launch_dialux", ()),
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

BLOCKING_PARSE_CHECKS = ("读到房间", "房间环闭合", "面积为正且在合理区间",
                         "单位识别", "房间轮廓点 ≥ 3")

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

_RESUME_EXECUTOR = None
_APP_MODULE_MARKER = True
if __name__ == "__main__":
    sys.modules.setdefault("app", sys.modules[__name__])


# ---- 领域子模块：静态导入并按原名再导出 ----
from app_lamps import (
    _selection_from_ir, _task_from_ir, _sha256_file_cached, _verify_ies_fingerprint, _IdentityError, _num_or_none, _lamp_catalog, _lamp_candidates, _lamp_mapping, _lamp_recommend, _drawing_groups, _sample_meta, _sample_room_type, _sample_ceiling_height, _q, _resolve_ceil,
)
from core_report import (
    _ies_basename, _lamp_identity_from_plan,
    _lamp_report_verify, _verify_lamp_plan_ies,
)
from app_scene import (
    _scene_routing_from_evo, _furniture_match, _setup_scene, _run_scene_job, _start_scene_job,
    _replace_in_evo, _run_evo_replace_job, _start_evo_replace_job, _meta_scene3d_get,
)
from app_pipeline import (
    _run_parse_config, _fail, _fail_from_exception, _file_stamp, _ir_cache_key, _parse_cached, _ensure_run, _note_action, _parse_check_passed, _parse_details, _run_pipeline_after_parse, _parse_summary, _luminaire_total, _scoreboard, _layout_note, _elapsed_seconds, _run_snapshot, _registry_call, _registry_steps,
)
from app_real_jobs import (
    _dialux_pids, _dialux_tree_dump, _last_real_result, _real_job_snapshot, _append_step, _job_done, _begin_activity, _end_activity, _job_failed, _run_real_job, _readout_once, _real_results_check, _run_readout_job, _reserve_real, _start_real_job, _start_readout_job,
)
from app_real_plan import (
    _count_evo_luminaires, _project_evo, _evo_counts, _plan_models, _replace_from_plan, _placements_requested, _placement_evidence, _run_plan_job, _find_latest_artifact, _plan_pair_ok, _latest_valid_plan_pair, _ensure_lamp_plan_for_inputs, _start_plan_job, _group_facts, _run_group_action, _run_group_job, _start_group_job, _default_resume_executor, _resume_workflow,
)
from app_deliver import (
    _criteria_payload, _report_split, _sha256_file, _delivery_note, _record_revision, _build_delivery,
)
from app_handoff import (
    _read_json_opt, _resolve_handoff_file, _handoff_export, _handoff_ingest,
)
from app_photometry import (
    _interior_merge, _resolve_ir_and_plan, _photometry_evaluate, _photometry_dimming, _photometry_ugr_svg, _variant_from_run_id, _compare_variants_http,
)
from app_tune import (
    _lamp_tune,
)
from app_ai import (
    _ai_chat, _ai_config_get, _ai_config_post, _ai_infer_purpose, _ai_intent, _ai_gb_search, _ai_deep_optimize,
    _ai_vision_review, _workspace_projects, _workspace_archive,
)
import app_routes_ext  # noqa: F401
from app_http import (
    Handler,
)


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
        if len(sys.argv) < 3:
            print("[错误] --tool 缺少脚本相对路径", flush=True)
            return 2
        rel = sys.argv[2]
        bundle_root = core.BUNDLE.resolve()
        target = (bundle_root / rel).resolve()
        if not target.is_relative_to(bundle_root):
            print(f"[错误] 非法的 --tool 路径：{rel}", flush=True)
            return 2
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
    print(f"  光枢已启动：{url}", flush=True)                  # flush：非终端下不被缓冲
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
    # 日志早挂；`--tool` 子任务不写横幅。
    _argv = sys.argv[1:]
    _is_tool = bool(_argv and _argv[0] == "--tool")
    if _is_tool:
        for _s in (sys.stdout, sys.stderr):
            try:
                if hasattr(_s, "reconfigure"):
                    _s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    _log = None
    if not _is_tool:
        for _i, _a in enumerate(_argv):
            if _a == "--log" and _i + 1 < len(_argv):
                _log = _argv[_i + 1]
        if not _log and getattr(sys, "frozen", False):
            _log = str(BASE / "guangshu.log")
        if _log:
            try:
                _tee_to(_log)
                print(f"\n===== 启动 {time.strftime('%Y-%m-%d %H:%M:%S')} argv={_argv}", flush=True)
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
            print(_tb, file=sys.stderr if _is_tool else sys.stdout, flush=True)
        except Exception:
            pass
        if getattr(sys, "frozen", False) and not _is_tool:  # 窗口版：至少告诉用户去哪看日志
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    None,
                    f"光枢启动失败。\n\n{_tb[-700:]}\n\n日志文件：\n{_log}",
                    "光枢 · 出错", 0x10)
            except Exception:
                pass
        raise SystemExit(1)
