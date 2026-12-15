"""光枢核心（Hana 无关）：路径/环境底座 + 子进程与真机 runner + 各领域薄壳导出。

领域模块已拆为：
- `core_pipeline.py`：解析、摘要与一条龙
- `core_stf.py`：STF 生成、室内语境与核对图
- `core_report.py`：报告抽数、`.evo` 快检、家具匹配与评估计划
- `core_photometry.py`：进程内 IES 光度评估、DALI 调光与方案对比

本文件保持 100% 向后兼容导出符号与 monkeypatch 接缝。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

_CORE_MODULE_MARKER = True
if __name__ in sys.modules:
    sys.modules.setdefault("core", sys.modules[__name__])

#: 控制台子进程统一不弹窗：所有控制台子进程一律带 ``**NO_WINDOW``。
CREATE_NO_WINDOW = 0x0800_0000
NO_WINDOW: dict = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}

HERE = Path(__file__).resolve().parent
FROZEN = bool(getattr(sys, "frozen", False))                        # PyInstaller 打包后为 True
BUNDLE = Path(getattr(sys, "_MEIPASS", HERE)) if FROZEN else HERE   # 打包后资源解包目录
TOOLS = BUNDLE / "tools"
SAMPLES = BUNDLE / "samples"


def _writable_base(name: str = "Guangshu") -> Path:
    """挑一个「真的能写」的目录当工作根。"""
    if not FROZEN:
        return HERE
    cands: list[Path] = []
    for key in ("LOCALAPPDATA", "APPDATA"):
        value = os.environ.get(key)
        if value:
            cands.append(Path(value))
    try:
        cands.append(Path.home())
    except (OSError, RuntimeError):
        pass
    try:
        import tempfile
        cands.append(Path(tempfile.gettempdir()))
    except Exception:                                 # noqa: BLE001
        pass
    try:
        cands.append(Path.cwd())
    except OSError:
        pass
    cands.append(HERE)

    for base in cands:
        d = base / name
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".write_probe"
            probe.write_text("x", encoding="utf-8")
            probe.unlink()
            return d
        except OSError:
            continue
    print("[光枢] 警告：找不到可写目录，产物将写到程序目录；请检查 TEMP / LOCALAPPDATA 权限",
          file=sys.stderr, flush=True)
    return HERE / name


BASE = _writable_base()
WORK = BASE / "work"

if FROZEN:
    os.environ.setdefault("DIALUX_RESOURCE_ROOT", str(BUNDLE / "parser"))


SAMPLE_PRESETS = (
    ("demo_small_meeting", "示例_小会议室"),
    ("meeting_regular_300", "会议室_规则8x6_300lx"),
    ("meeting_208_real_regression", "208_真实工程回归"),
)

_FURNITURE_PRESET_IDS = frozenset({
    "demo_small_meeting",
    "meeting_208_real_regression",
    "case_c_circle_furniture",
})

SINGLE_FILE_SAMPLES = (
    {
        "id": "case_c_circle_furniture",
        "filename": "用例C_圆形含家具.dxf",
        "name": "用例 C · 圆形含家具（5m 圆房）",
        "target_lux": 300.0,
        "flux": 3000.0,
        "room_type": "会议室",
        "ceiling_height": 3.0,
        "ceiling_height_verified": False,
        "ceiling_height_source": "合成示例：直径 5 m 圆形房间含 CHAIR×2、TABLE×1，3.0 m 为假设层高",
        "ceiling_height_note": "含家具异形（圆形）示例，适合演示 3D 家具装填与建房",
        "expect": "1 间 5m 圆形房间 + 3 件家具（CHAIR×2、TABLE×1），用于演示含家具建房与 3D 匹配",
        "note": "单图 DXF 示例（含 3 件家具块）",
        "has_furniture": True,
    },
)


def _one_sample(preset_id: str, dirname: str) -> dict | None:
    base = SAMPLES / dirname
    meta_path = base / "sample.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    except (OSError, ValueError):
        meta = {}
    dxf = base / str(meta.get("dxf") or "布局图.dxf")
    lum = base / str(meta.get("dxf_lum") or "灯具图.dxf")
    if not dxf.exists():
        return None
    sid = str(meta.get("id") or preset_id)
    return {
        "id": sid,
        "name": str(meta.get("name") or dirname),
        "dxf": str(dxf),
        "dxf_lum": str(lum) if lum.exists() else None,
        "target_lux": float(meta.get("target_lux") or 300.0),
        "flux": float(meta.get("flux") or 3000.0),
        "room_type": str(meta.get("room_type") or "会议室"),
        "ceiling_height": float(meta.get("ceiling_height") or 0.0) or None,
        "ceiling_height_verified": bool(meta.get("ceiling_height_verified", False)),
        "ceiling_height_source": str(meta.get("ceiling_height_source") or ""),
        "ceiling_height_note": str(meta.get("ceiling_height_note") or ""),
        "expect": str(meta.get("expect") or ""),
        "note": str(meta.get("note") or ""),
        "has_furniture": bool(meta.get("has_furniture", sid in _FURNITURE_PRESET_IDS)),
    }


def _one_single_file_sample(spec: dict) -> dict | None:
    dxf = SAMPLES / str(spec["filename"])
    if not dxf.is_file():
        return None
    return {
        "id": str(spec["id"]),
        "name": str(spec["name"]),
        "dxf": str(dxf),
        "dxf_lum": None,
        "target_lux": float(spec.get("target_lux") or 300.0),
        "flux": float(spec.get("flux") or 3000.0),
        "room_type": str(spec.get("room_type") or "会议室"),
        "ceiling_height": float(spec.get("ceiling_height") or 0.0) or None,
        "ceiling_height_verified": bool(spec.get("ceiling_height_verified", False)),
        "ceiling_height_source": str(spec.get("ceiling_height_source") or ""),
        "ceiling_height_note": str(spec.get("ceiling_height_note") or ""),
        "expect": str(spec.get("expect") or ""),
        "note": str(spec.get("note") or ""),
        "has_furniture": bool(spec.get("has_furniture", True)),
    }


def sample_paths() -> dict:
    """示例图纸路径：随包的优先；开发态若没有，退到本机解析器仓库里那两张。"""
    samples = [s for s in (_one_sample(i, d) for i, d in SAMPLE_PRESETS) if s]
    samples.extend(s for s in (_one_single_file_sample(spec) for spec in SINGLE_FILE_SAMPLES) if s)
    if samples:
        default = samples[0]
        return {
            "ok": True,
            "id": default["id"],
            "name": default["name"],
            "dxf": default["dxf"],
            "dxf_lum": default["dxf_lum"],
            "target_lux": default["target_lux"],
            "flux": default["flux"],
            "room_type": default["room_type"],
            "ceiling_height": default["ceiling_height"],
            "ceiling_height_verified": default["ceiling_height_verified"],
            "ceiling_height_source": default["ceiling_height_source"],
            "ceiling_height_note": default["ceiling_height_note"],
            "has_furniture": default["has_furniture"],
            "samples": samples,
        }
    a, b = SAMPLES / "布局图.dxf", SAMPLES / "灯具图.dxf"
    if not a.exists():
        dev = REPO / "build" / "_cache" / "dwg_converted"
        a, b = dev / "布局图.dxf", dev / "灯具图.dxf"
    legacy = {
        "id": "legacy_208_500", "name": "旧版示例（500 lx，高要求）",
        "dxf": str(a), "dxf_lum": str(b) if b.exists() else None,
        "target_lux": 500.0, "flux": 3000.0, "room_type": "会议室",
        "ceiling_height": None,
        "ceiling_height_verified": False,
        "ceiling_height_source": "旧包没有层高元数据",
        "ceiling_height_note": "旧包没有层高元数据；4.0/2.8 都是假设",
        "expect": "旧包兼容样本；新包请用 300 lx 默认样例", "note": "",
    }
    return {"ok": a.exists(), **{k: legacy[k] for k in (
        "id", "name", "dxf", "dxf_lum", "target_lux", "flux", "room_type")},
        "samples": [legacy] if a.exists() else []}


def _resolve_repo() -> Path:
    """按三级回退找解析器仓库：环境变量 → 打包内 `parser/` → 可执行文件同级 / 当前目录。"""
    env = os.environ.get("GUANGSHU_REPO")
    if env:
        return Path(env)
    cands: list = []
    if FROZEN:
        cands.append(BUNDLE / "parser")
    exe_dir = Path(sys.executable).resolve().parent
    cands += [exe_dir / "parser", exe_dir, Path.cwd() / "parser", Path.cwd()]
    for c in cands:
        try:
            if (c / "src" / "main.py").exists():
                return c
        except OSError:
            continue
    return cands[0]


PROBE_CODE = (
    "import json,sys\n"
    "miss = []\n"
    "for m in ('ezdxf', 'shapely', 'fitz'):\n"
    "    try:\n"
    "        __import__(m)\n"
    "    except Exception:\n"
    "        miss.append(m)\n"
    "print(json.dumps({'exe': sys.executable, 'ver': list(sys.version_info[:2]), 'missing': miss}))\n"
)


def _python_env_name() -> str | None:
    d = HERE
    while True:
        try:
            f = d / ".python-env"
            if f.is_file():
                lines = [s.strip() for s in f.read_text(encoding="utf-8").splitlines()]
                name = next((s for s in lines if s), "")
                if name:
                    return name
        except OSError:
            pass
        if d.parent == d:
            return None
        d = d.parent


def _conda_home_roots() -> list[Path]:
    roots = [Path.home() / "anaconda3", Path("/opt/anaconda3")]
    up = os.environ.get("USERPROFILE")
    if up:
        roots.append(Path(up) / "anaconda3")
    return roots


def _env_python(env_dir: Path) -> Path:
    if os.name == "nt":
        return env_dir / "python.exe"
    return env_dir / "bin" / "python3"


def _candidates(explicit: str | None) -> list[tuple[str, list[str] | None]]:
    out: list[tuple[str, list[str] | None]] = []
    seen: set = set()

    def add(label: str, argv: list[str]) -> None:
        key = tuple(argv)
        if key not in seen:
            seen.add(key)
            out.append((label, argv))

    if explicit:
        out.append((f"显式指定 {explicit}（GUANGSHU_PY/--python）", [explicit]))
    name = _python_env_name()
    if name:
        hits = []
        for home in _conda_home_roots():
            target = home if name == "base" else home / "envs" / name
            py = _env_python(target)
            if py.exists():
                hits.append(py)
                add(f".python-env「{name}」→ {py}", [str(py)])
        if not hits:
            out.append((f".python-env「{name}」→ 未找到该 conda 环境", None))
    add(f"当前解释器 {sys.executable}（sys.executable）", [sys.executable])
    for home in _conda_home_roots():
        envs = home / "envs"
        try:
            for e in sorted(envs.iterdir()):
                if e.is_dir():
                    py = _env_python(e)
                    if py.exists():
                        add(f"conda 环境 {e.name} → {py}", [str(py)])
        except OSError:
            continue
    w = shutil.which("python3")
    if w:
        add(f"PATH 上的 python3 → {w}", [w])
    else:
        out.append(("PATH 上的 python3 → 未找到", None))
    if os.name == "nt":
        p = shutil.which("py")
        if p:
            add(f"py -3.12 → {p}", [p, "-3.12"])
        else:
            out.append(("py -3.12 → 未找到 py 启动器", None))
    return out


def _probe_env(argv0: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in PROXY_KEYS + POISON_KEYS}
    env["PYTHONIOENCODING"] = "utf-8"
    if os.sep in argv0 or (os.altsep and os.altsep in argv0):
        prefix = Path(argv0).parent
        parts = [str(prefix)]
        if os.name == "nt":
            parts.append(str(prefix / "Library" / "bin"))
        env["PATH"] = os.pathsep.join(parts + [env.get("PATH", "")])
    return env


def _probe_python(argv: list[str]) -> tuple[dict | None, str]:
    try:
        p = subprocess.run([*argv, "-c", PROBE_CODE], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=15,
                           env=_probe_env(argv[0]), **NO_WINDOW)
    except subprocess.TimeoutExpired:
        return None, "探测超时（15 秒）"
    except OSError as e:
        return None, f"无法执行：{e.strerror or e}"
    if p.returncode != 0:
        tail = (p.stderr or "").strip().splitlines()
        return None, f"退出码 {p.returncode}：{(tail[-1] if tail else '')[-160:]}"
    lines = [s for s in (p.stdout or "").strip().splitlines() if s.strip()]
    if not lines:
        return None, "探测无输出"
    try:
        return json.loads(lines[-1]), ""
    except ValueError:
        return None, f"探测输出无法解析：{lines[-1][:80]}"


def _probe_reason(data: dict) -> str | None:
    ver = data.get("ver") or [0, 0]
    if ver[0] < 3 or (ver[0] == 3 and ver[1] < 10):
        return f"版本 {ver[0]}.{ver[1]} 低于 3.10"
    miss = [str(m) for m in (data.get("missing") or [])]
    if miss:
        return "缺包 " + "、".join(miss)
    return None


PY: str | None = None
_PY_ERROR: str = ""
_PY_RESOLVED = False


def ensure_python() -> None:
    """惰性解析子进程解释器。失败写 _PY_ERROR，不抛异常、不甩栈。"""
    global PY, _PY_ERROR, _PY_RESOLVED
    if _PY_RESOLVED:
        return
    _PY_RESOLVED = True
    if FROZEN:
        PY = sys.executable
        return
    explicit = PY or os.environ.get("GUANGSHU_PY")
    attempts: list[str] = []
    explicit_why: str | None = None
    for i, (label, argv) in enumerate(_candidates(explicit)):
        if argv is None:
            attempts.append(f"- {label}")
            continue
        data, why = _probe_python(argv)
        reason = why if data is None else _probe_reason(data)
        if reason:
            attempts.append(f"- {label}：{reason}")
            if i == 0 and explicit:
                explicit_why = reason
            continue
        exe = data.get("exe") or argv[0]
        if explicit_why:
            print(f"[光枢] 指定的 Python 不可用（{explicit_why}），已改用自动探测：{exe}", file=sys.stderr)
        PY = exe
        _PY_ERROR = ""
        return
    PY = None
    _PY_ERROR = (
        "未找到可用的 Python 解释器（要求：≥3.10，且已装 ezdxf、shapely、fitz 三包）。\n"
        "已尝试：\n" + ("\n".join(attempts) or "- （无候选）") + "\n"
        "修复（任选其一）：\n"
        "1) 装齐依赖：pip install ezdxf shapely pymupdf\n"
        "2) 指定可用解释器：--python <路径>，或环境变量 GUANGSHU_PY=<路径>\n"
        "3) 项目根放一行 .python-env（内容为 conda 环境名，如 workshop）\n"
        "（修复后重启应用生效）"
    )


REPO = _resolve_repo()


def set_repo(path) -> Path:
    """运行期改解析器仓库：写 GUANGSHU_REPO → 重跑三级回退 → 重绑模块级 REPO。"""
    global REPO
    raw = str(path or "").strip().strip('"')
    if not raw:
        raise ValueError("解析器仓库路径为空（要指向含 src/main.py 的仓库根）")
    p = Path(raw).expanduser()
    if not p.is_dir():
        raise ValueError(f"目录不存在：{p}")
    if not (p / "src" / "main.py").is_file():
        raise ValueError(f"不像解析器仓库（缺 src/main.py）：{p}")
    os.environ["GUANGSHU_REPO"] = str(p)
    REPO = _resolve_repo()
    return REPO


CONFIG = TOOLS / "parse_config.json"
# 全应用兜底层高。**这是"假设"不是"实测"，语义必须一直带着。**
# 为什么是 4.0 而不是 208 的 3.98：把某间房的实测值当全局默认，会让别的项目莫名带上 208 的特征；
# 208 的 3.98 由 `samples/208_真实工程回归/sample.json` 显式覆盖。
DEFAULT_CEIL_H = 4.0
PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
POISON_KEYS = ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONNOUSERSITE")


def child_env() -> dict:
    """显式构造子进程环境：剥掉代理与 PYTHON* 污染，写入解释器自己的搜索路径。"""
    env = {k: v for k, v in os.environ.items() if k not in PROXY_KEYS + POISON_KEYS}
    if FROZEN or os.environ.get("GUANGSHU_NO_ENV_INJECT") == "1":
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        if FROZEN:
            # 保留真实 Windows 用户目录供 DIALux 日志发现（WMI 启动的 DIALux 仍写到真实 UserProfile）
            real_profile = (
                os.environ.get("GUANGSHU_REAL_USERPROFILE")
                or os.environ.get("USERPROFILE")
                or (os.environ.get("HOMEDRIVE", "") + os.environ.get("HOMEPATH", ""))
            ).strip()
            if real_profile:
                env["GUANGSHU_REAL_USERPROFILE"] = real_profile
                drive, tail = os.path.splitdrive(real_profile)
                if drive and tail:
                    env.setdefault("HOMEDRIVE", drive)
                    env.setdefault("HOMEPATH", tail)
            env["USERPROFILE"] = str(BASE)
            env["HOME"] = str(BASE)
            try:
                (BASE / ".cache").mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        return env
    prefix = Path(PY or sys.executable).parent
    sites = [str(prefix / "Lib" / "site-packages")]
    for base in (os.environ.get("APPDATA"), str(Path.home() / "AppData" / "Roaming")):
        if not base:
            continue
        py = Path(base) / "Python"
        try:
            for d in sorted(py.iterdir()):
                if re.fullmatch(r"Python\d+", d.name):
                    sites.append(str(d / "site-packages"))
        except OSError:
            pass
    env["PYTHONPATH"] = ";".join(sites + [str(REPO), str(REPO / "src")])
    env["PATH"] = ";".join([str(prefix), str(prefix / "Library" / "bin"), str(prefix / "Scripts"),
                            r"C:\Windows\System32", r"C:\Windows", env.get("PATH", "")])
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env.setdefault("SystemRoot", r"C:\Windows")
    return env


def _script_cmd(rel: str, args: list) -> list:
    ensure_python()
    if FROZEN:
        return [PY, "--tool", str(rel), *args]
    return [PY, str(BUNDLE / rel), *args]


def _run(args, timeout=900) -> dict:
    ensure_python()
    if _PY_ERROR:
        return {"code": -1, "out": "", "err": _PY_ERROR}
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=child_env(), timeout=timeout, **NO_WINDOW)
    return {"code": p.returncode, "out": p.stdout or "", "err": p.stderr or ""}


def run_pick(kind: str, timeout: int = 600) -> dict:
    """起子进程弹原生文件选择器（tkinter），返回所选路径。"""
    if os.name != "nt":
        return {"ok": False, "err": "文件选择器只在 Windows 上可用"}
    r = _run(_script_cmd("tools/pick_file.py", ["--kind", kind]), timeout=timeout)
    if r["code"] != 0:
        return {"ok": False, "err": (r["err"] or f"选择器退出码 {r['code']}").strip()[-300:]}
    lines = [ln.strip() for ln in (r["out"] or "").splitlines() if ln.strip()]
    path = ""
    found_json = False
    for ln in reversed(lines):
        if ln.startswith("{") and ln.endswith("}"):
            try:
                obj = json.loads(ln)
            except ValueError:
                continue
            if isinstance(obj, dict) and "path" in obj:
                path = str(obj.get("path") or "").strip()
                found_json = True
                break
    if not found_json:
        clean = [ln for ln in lines if not ln.startswith("=====")]
        path = clean[-1] if clean else ""
    return {"ok": True, "path": path, "cancelled": not path}


def kill_tree(proc: subprocess.Popen) -> None:
    """杀 runner 及其子进程树。"""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=15, **NO_WINDOW)
        else:
            proc.terminate()
    except Exception:
        pass


def real_cmd(action: str, params: dict | None = None) -> list:
    """真机 runner 的启动命令。"""
    args = [action, "--params-json", json.dumps(params or {}, ensure_ascii=False)]
    if FROZEN:
        return [PY, "--tool", "parser/scripts/real_action.py", *args]
    return [PY, str(REPO / "scripts" / "real_action.py"), *args]


def run_real(action: str, params=None, on_step=None, timeout: int = 600, proc_cb=None) -> dict:
    """真机动作执行通道（dialux.real.* 的壳侧底座）。"""
    ensure_python()
    if _PY_ERROR:
        return {"ok": False, "err": _PY_ERROR}
    if not FROZEN:
        runner = REPO / "scripts" / "real_action.py"
        if not runner.exists():
            return {"ok": False,
                    "err": f"找不到真机 runner：{runner}。\n"
                           "请用 --repo 或环境变量 GUANGSHU_REPO 指向 dialux-compiler 仓库根（含 scripts/）"}
    cmd = real_cmd(action, params)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace",
                                env=child_env(), bufsize=1, **NO_WINDOW)
    except OSError as exc:
        return {"ok": False, "err": f"起不了真机 runner：{exc}"}
    if proc_cb is not None:
        proc_cb(proc)

    timed_out: list = []

    def _watchdog() -> None:
        time.sleep(timeout)
        if proc.poll() is None:
            timed_out.append(1)
            kill_tree(proc)

    threading.Thread(target=_watchdog, daemon=True).start()

    receipt = None
    strays: list = []
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if not isinstance(obj, dict):
                raise ValueError("非对象")
        except ValueError:
            strays.append(line)
            continue
        if obj.get("type") == "step":
            if on_step is not None:
                try:
                    on_step(obj)
                except Exception:
                    pass
        elif obj.get("type") == "receipt":
            receipt = obj
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
    stderr = ""
    try:
        if proc.stderr is not None:
            stderr = proc.stderr.read() or ""
    except Exception:
        pass
    if timed_out:
        parts = [f"真机动作超时（{timeout} s）已终止；DIALux 内可能是半成品，重跑前先看现场"]
        if receipt is not None:
            seen = str(receipt.get("err") or "ok=" + str(receipt.get("ok")))[:200]
            parts.append(f"超时前已收到回执：{seen}")
        tail = [ln.strip() for ln in stderr.strip().splitlines() if ln.strip()][-3:]
        parts.append("stderr 尾：" + (" ｜ ".join(ln[-300:] for ln in tail) if tail else "（空）"))
        return {"ok": False, "err": "；".join(parts)}
    if receipt is None:
        tail = (stderr.strip().splitlines() or ["无输出"])[-1][-300:]
        extra = f"；旁路行：{strays[-1][:160]}" if strays else ""
        return {"ok": False, "err": f"runner 没给回执（退出码 {proc.returncode}）：{tail}{extra}"}
    if receipt.get("ok"):
        return {"ok": True, "receipt": receipt}
    return {"ok": False, "err": receipt.get("err") or "真机动作失败（runner 未给原因）"}


FURNITURE_PASSTHROUGH_KEYS = (
    "category",
    "subcategory",
    "tier",
    "placement_mode",
    "fallback_chain",
    "catalog_entry",
    "model_3ds_path",
    "center_m",
    "placement_pos_m",
    "pivot_frac_xy",
    "rotation_z_deg",
    "target_dims_m",
    "tier_reason",
    "matched_name",
    "matched_file",
)

_TIER_CANON = {"b": "B", "a": "A", "cuboid": "Cuboid"}
_TIER_MODE = {"B": "catalog", "A": "import_3ds", "Cuboid": "cuboid"}
_TIER_REASON = {"B": "内置库命中", "A": ".3ds 模型导入", "Cuboid": "Cuboid 几何兜底"}


def normalize_furniture_tier(val: object, default: str = "Cuboid") -> str:
    """将家具命中档位规范化为 B / A / Cuboid。"""
    key = str(val or "").strip().lower()
    return _TIER_CANON.get(key, default)


def normalize_furniture_plan(plan: dict) -> dict:
    """将 OF 家具方案统一为 3tier-v1 口径（兼容旧版 optiflow_repo 与新版 3tier-v1）。"""
    if not isinstance(plan, dict) or not plan.get("ok"):
        return plan
    by_tier = {"B": 0, "A": 0, "Cuboid": 0}
    norm_items: list[dict] = []
    for raw in plan.get("items") or []:
        if not isinstance(raw, dict):
            continue
        it = dict(raw)
        if it.get("tier"):
            tier = normalize_furniture_tier(it["tier"])
        else:
            score = it.get("match_score")
            has_cat = (
                bool(it.get("matched_name"))
                and str(it.get("match_source") or "") in ("csv", "builtin")
                and str(it.get("category") or "") != "whiteboard"
                and (score is None or float(score) <= 0.85)
            )
            if has_cat:
                tier = "B"
            elif it.get("model_3ds_path"):
                tier = "A"
            else:
                tier = "Cuboid"
        it["tier"] = tier
        it.setdefault("placement_mode", _TIER_MODE[tier])
        if not isinstance(it.get("fallback_chain"), list) or not it["fallback_chain"]:
            chain = [tier]
            if tier == "B" and it.get("model_3ds_path"):
                chain.append("A")
            if "Cuboid" not in chain:
                chain.append("Cuboid")
            it["fallback_chain"] = chain
        it.setdefault("model_3ds_path", None)
        if it.get("catalog_entry") is None and tier == "B" and it.get("matched_name"):
            it["catalog_entry"] = {
                "ui_category": str(it.get("subcategory") or it.get("category") or ""),
                "ui_name": str(it["matched_name"]),
                "search_query": str(it["matched_name"]),
                "file": str(it.get("matched_file") or ""),
                "dims_m": it.get("catalog_dims_m"),
            }
        else:
            it.setdefault("catalog_entry", None)
        bbox = it.get("bbox")
        if it.get("center_m") is None and isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            it["center_m"] = [
                round((float(bbox[0]) + float(bbox[2])) / 2.0, 4),
                round((float(bbox[1]) + float(bbox[3])) / 2.0, 4),
                0.0,
            ]
        it.setdefault("rotation_z_deg", 0.0)
        if it.get("target_dims_m") is None:
            w = float(it.get("width_m") or (abs(float(bbox[2]) - float(bbox[0])) if isinstance(bbox, (list, tuple)) and len(bbox) == 4 else 0.5))
            l = float(it.get("length_m") or (abs(float(bbox[3]) - float(bbox[1])) if isinstance(bbox, (list, tuple)) and len(bbox) == 4 else 0.5))
            h = float(it.get("height_m") or 0.75)
            it["target_dims_m"] = [round(w, 3), round(l, 3), round(h, 3)]
        it.setdefault("tier_reason", _TIER_REASON[tier])
        by_tier[tier] += 1
        norm_items.append(it)
    raw_bt = plan.get("by_tier")
    if isinstance(raw_bt, dict):
        for k in ("B", "A", "Cuboid"):
            if k in raw_bt and raw_bt[k] is not None and not norm_items:
                by_tier[k] = int(raw_bt[k])
    return {
        **plan,
        "schema_version": str(plan.get("schema_version") or "3tier-v1"),
        "by_tier": by_tier,
        "items": norm_items,
    }


# ── 各领域薄壳导出（保持历史 import core.X 100% 兼容） ────────────────
from core_photometry import (  # noqa: E402, F401
    _load_ir_photometry_scene,
    _resolve_ies_candidate,
    _strip_luminaire_suffix,
    compare_run_variants,
    evaluate_photometry_from_run,
    optimize_dimming_from_run,
)
from core_pipeline import (  # noqa: E402, F401
    _ensure_optiflow_summary,
    _is_furniture_space,
    _platform_candidates,
    room_of,
    run_all,
    run_parser,
    summarize,
    summary_line,
)
from core_report import (  # noqa: E402, F401
    _METRIC_KEYS,
    _cross_check_lum,
    _metrics_of,
    _ugr_max,
    build_eval_plan,
    extract_report,
    inspect_evo_fast,
    plan_furniture_from_ir,
    run_report,
)
from core_stf import (  # noqa: E402, F401
    CIRCLE_R_CM,
    RECT_H_MM,
    RECT_W_MM,
    _LUM_NAME_BAD,
    _LUM_SEQ_SUFFIX,
    _f3,
    _f_lum,
    _lamp_model_of,
    _lamp_plan_models,
    _lamp_plan_models_from,
    build_stf,
    build_stf_rooms,
    lum_name_for,
    lum_symbol_base,
    make_inputs,
    make_overlay,
    make_overlay_png,
    merge_interior,
    stf_rooms_from_ir,
)


if __name__ == "__main__":
    print(json.dumps({"core": "guangshu", "repo": str(REPO), "tools": str(TOOLS),
                      "python": sys.executable}, ensure_ascii=False))
