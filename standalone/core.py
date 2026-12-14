"""光枢核心（Hana 无关）：解析 → 校验 → 生成输入 → 抽数出报告。

只有这一份逻辑，两种壳都调它：
- Hana App（开发/自用形态）
- 独立版（交付形态，standalone/app.py）

依赖：本机 Python 3.11+、ezdxf（解析器要）、PyMuPDF 或 pypdf（读报告）。
路径规矩：解析器仓库位置按三级回退找（环境变量 → 打包内 `parser/` → 可执行文件同级 / 当前目录），**不写死盘符**。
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

#: 控制台子进程统一不弹窗：GUI 版（PyInstaller --noconsole）每起一个
#: cmd/powershell/tasklist 就会闪一个黑框——2026-12-08 用户实测「黑框一闪一闪」。
#: 所有控制台子进程一律带 ``**NO_WINDOW``；DIALux 这类真窗口程序不加。
CREATE_NO_WINDOW = 0x0800_0000
NO_WINDOW: dict = {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}

HERE = Path(__file__).resolve().parent
FROZEN = bool(getattr(sys, "frozen", False))                        # PyInstaller 打包后为 True
BUNDLE = Path(getattr(sys, "_MEIPASS", HERE)) if FROZEN else HERE   # 打包后资源解包目录
TOOLS = BUNDLE / "tools"                     # 本包自带的工具副本（与 App 那份同源）

SAMPLES = BUNDLE / "samples"               # 示例图纸（随包携带，界面“填入示例路径”用它）


def _writable_base(name: str = "Guangshu") -> Path:
    """挑一个「真的能写」的目录当工作根。

    为什么不能写死 %LOCALAPPDATA%：真机实测踩到过——那个目录一旦被别的身份
    创建过（带着别人的 ACL），正常用户反而写不进去，程序第一步建目录就崩。
    所以逐个候选试写。

    2026-11-30 补一条真事：某些受限身份下 ``tempfile.gettempdir()`` 自己就会抛
    ``FileNotFoundError``（所有候选都写不进去）。以前它被放在候选列表**构造**里，
    等于在挑目录之前就崩了——冻结包 import 阶段直接死，连一句人话都没有。
    现在候选逐个 try，谁抛就跳过；全都不行也要返回一个路径，让程序能起来再报错。
    """
    if not FROZEN:
        return HERE                                   # 开发态：维持原样，产物落本目录/work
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
    except Exception:                                 # noqa: BLE001 - 取不到临时目录不是致命错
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
WORK = BASE / "work"                              # 两种壳（网页版 / 原生窗口版）共用同一个产物目录

if FROZEN:
    # 执行器（dialux-compiler）在包里的布局是 parser/src，而它自己的 resource_path()
    # 默认按 _MEIPASS/src 拼。这里把根显式告诉它——不告诉就会报
    # 「脚本缺失：_internal\src\executor\uia\luminaire.ps1」，文件其实在 parser/src 下。
    os.environ.setdefault("DIALUX_RESOURCE_ROOT", str(BUNDLE / "parser"))


#: 随包示例。顺序即默认：第一个是首屏「填入示例路径」填的那套。
#: 2026-12-08 用户定：默认不能是空房间（0 家具 0 灯像解析失败），也不放 208
#: （太复杂、净高有历史包袱）——新造「示例_小会议室」：规则房间 + 9 件家具 + 12 盏灯。
SAMPLE_PRESETS = (
    ("demo_small_meeting", "示例_小会议室"),
    ("meeting_regular_300", "会议室_规则8x6_300lx"),
    ("meeting_208_real_regression", "208_真实工程回归"),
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
    return {
        "id": str(meta.get("id") or preset_id),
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
    }


def sample_paths() -> dict:
    """示例图纸路径：随包的优先；开发态若没有，退到本机解析器仓库里那两张。

    默认样例是「会议室规则 8×6、300 lx」，目标是 standards.py 的标准值；
    208 单列为真实工程回归样本，不再当首屏默认。
    """
    samples = [s for s in (_one_sample(i, d) for i, d in SAMPLE_PRESETS) if s]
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
            "samples": samples,
        }
    # 兼容旧包：只有顶层两张 DXF 时，退回旧行为（目标 500，明确标成旧样本）
    a, b = SAMPLES / "布局图.dxf", SAMPLES / "灯具图.dxf"
    if not a.exists():
        dev = REPO / "build" / "_cache" / "dwg_converted"        # 从解析器仓库推，不再写死本机路径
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


# ── 路径参数化（Mac 点名的打包前置）─────────────────────────────────

def _resolve_repo() -> Path:
    """按三级回退找解析器仓库：环境变量 → 打包内 `parser/` → 可执行文件同级 / 当前目录。

    **不写死盘符**：写死本机路径在别人机器上只会误导。dev 请用 `--repo` 或 `GUANGSHU_REPO`。
    判据统一：该目录下能找到 `src/main.py`。
    """
    env = os.environ.get("GUANGSHU_REPO")
    if env:
        return Path(env)
    cands: list = []
    if FROZEN:
        cands.append(BUNDLE / "parser")                     # 包内自带（打包版首选）
    exe_dir = Path(sys.executable).resolve().parent
    cands += [exe_dir / "parser", exe_dir, Path.cwd() / "parser", Path.cwd()]
    for c in cands:
        try:
            if (c / "src" / "main.py").exists():
                return c
        except OSError:
            continue
    return cands[0]


# ── 子进程解释器（派单 B：python 环境探测器）─────────────────────────
# 冻结 exe 不探测（运行时自带，--tool 自派发）；源码/开发态才探测。
# 顺序：显式（GUANGSHU_PY / --python）→ 项目根 .python-env → 当前解释器
#       （sys.executable：规格链外补的一档，保住“用哪个起的就用哪个”的旧行为——
#        Windows 开发机的 conda 在 D:\dev，不在规格链前三档里）
#       → 同机 conda envs → PATH 上 python3 → Windows py -3.12。
# 验证：版本 ≥3.10 且 ezdxf / shapely / fitz 逐个 import（缺哪个报哪个，防“装了解释器缺包”的假绿）；
#       全挂给修复指令、不甩栈；结果进程内缓存（修好环境要重启才生效）。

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
    """项目根 .python-env 声明（公约：沿目录树向上找第一个非空声明）。"""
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
    """按探测顺序产出候选：(标签, argv)；argv=None 表示该档没找到（标签即原因）。"""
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
    """探测用子进程环境：剥代理与 PYTHON* 污染（不注入 PYTHONPATH——
    探针要回答“这个解释器自己有没有包”，注入会把别的环境的包带进来造成假绿）；
    只把候选解释器自己的目录提到 PATH 头（等价 conda activate 后的状态）。"""
    env = {k: v for k, v in os.environ.items() if k not in PROXY_KEYS + POISON_KEYS}
    env["PYTHONIOENCODING"] = "utf-8"
    if os.sep in argv0 or (os.altsep and os.altsep in argv0):   # 绝对/带目录的路径才提 PATH 头
        prefix = Path(argv0).parent
        parts = [str(prefix)]
        if os.name == "nt":
            parts.append(str(prefix / "Library" / "bin"))       # conda：python.exe 与 Library\\bin 同级树
        env["PATH"] = os.pathsep.join(parts + [env.get("PATH", "")])
    return env


def _probe_python(argv: list[str]) -> tuple[dict | None, str]:
    """探测一个候选：返回 (probe JSON, 失败原因)，二选一。"""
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
    """可用性判据：返回不可用原因；可用返回 None。"""
    ver = data.get("ver") or [0, 0]
    if ver[0] < 3 or (ver[0] == 3 and ver[1] < 10):
        return f"版本 {ver[0]}.{ver[1]} 低于 3.10"
    miss = [str(m) for m in (data.get("missing") or [])]
    if miss:
        return "缺包 " + "、".join(miss)
    return None


PY: str | None = None        # 子进程解释器（绝对路径）；首次真要跑子进程前才探测（探测会 spawn，别拖 import）
_PY_ERROR: str = ""           # 探测全挂时的人话（含修复指令）；非空 = 不可用
_PY_RESOLVED = False


def ensure_python() -> None:
    """惰性解析子进程解释器（派单 B 探测链）。失败写 _PY_ERROR，不抛异常、不甩栈。"""
    global PY, _PY_ERROR, _PY_RESOLVED
    if _PY_RESOLVED:
        return
    _PY_RESOLVED = True
    if FROZEN:
        PY = sys.executable                       # 冻结 exe：不探测——运行时自带，--tool 自派发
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
    """运行期改解析器仓库：写 GUANGSHU_REPO → 重跑三级回退 → 重绑模块级 REPO。

    **为什么要有它**：`REPO` 在 import 时就定死了，壳在 import 之后才拿到用户填的路径
    （GUI 的「解析器仓库」一行），只改环境变量对已经绑好的全局名无效。这里把三件事
    一次做完，下游 `run_parser` / `run_real` / `child_env` 读的都是新值，**不必重启**。

    判据与 `_resolve_repo` 同一套（该目录下有 `src/main.py`）；不合格抛 ValueError，
    由壳侧就地显示人话（不甩栈、不把整个窗口拖下水）。返回重绑后的路径。
    """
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
#
# 为什么是 4.0 而不是 208 的 3.98（2026-11-26 查证）：
#   - 208 真实工程的记录值是 3.98 m（数据分析摘要_20260630 + ppt_info.json
#     「长11.9m×宽8.78m×高3.98m」，与正确的房间尺寸同源）；
#   - 但本常量服务的是**任意图纸**，把某间房的实测值当全局默认，会让
#     别的项目莫名带上 208 的特征。取整 4.0 更中性（与 3.98 差 0.5%，照度影响约 1%）。
#   - 208 的 3.98 由 `samples/208_真实工程回归/sample.json` 显式覆盖。
#
# 任何取用本值的地方都必须在结果里标明"按 X m 假设"，不许当实测往下传。
DEFAULT_CEIL_H = 4.0
PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
POISON_KEYS = ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONNOUSERSITE")

# 家具范围裁剪（只做桌子＋白板，排除 9 件柜/架；依据见 App 侧 plan.mjs 注释）的口径
# 已收进 `optiflow.plan_summary.EXCLUDED_LINEARC`——本文件不再持有第二份。


def child_env() -> dict:
    """显式构造子进程环境：剥掉代理与 PYTHON* 污染，写入解释器自己的搜索路径。
    （真机实测：宿主做了 Python 隔离时，ezdxf 会报 ModuleNotFoundError）
    打包版可用 GUANGSHU_NO_ENV_INJECT=1 跳过路径注入（包内不需要改 PYTHONPATH）。"""
    env = {k: v for k, v in os.environ.items() if k not in PROXY_KEYS + POISON_KEYS}
    if FROZEN or os.environ.get("GUANGSHU_NO_ENV_INJECT") == "1":
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        if FROZEN:
            # 子进程的「家目录」指到我们自己的可写目录。
            # 原因：ezdxf 会把字体缓存写到 Path.home()/.cache/ezdxf/，而那个位置
            # 可能被别的账号/别的身份占过（带着别人的 ACL），正常用户反而 stat 不了，
            # import 当场就崩（真机实测：PermissionError: .cache\ezdxf\font_manager_cache.json）。
            # 换掉 USERPROFILE/HOME，ezdxf 就写到我们自己的目录里，不再碰别人的残留。
            env["USERPROFILE"] = str(BASE)
            env["HOME"] = str(BASE)
            try:
                (BASE / ".cache").mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        return env
    prefix = Path(PY or sys.executable).parent        # 跟实际子进程解释器走（PY 可能与起本进程的解释器不同）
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
    """脚本调用：打包版统一走 exe 自己的 --tool 分发（不依赖外部 Python）；开发态直接跑 .py。
    rel 是相对包目录的路径，如 'tools/overlay.py'、'parser/src/main.py'；绝对路径也接。"""
    ensure_python()                                # 惰性探测；失败时 PY=None，由 _run 拦成错误 dict（不甩栈）
    if FROZEN:
        return [PY, "--tool", str(rel), *args]
    return [PY, str(BUNDLE / rel), *args]


def _run(args, timeout=900) -> dict:
    ensure_python()
    if _PY_ERROR:                                  # 解释器探测失败：把修复指令当 err 返回，走既有错误通道
        return {"code": -1, "out": "", "err": _PY_ERROR}
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=child_env(), timeout=timeout, **NO_WINDOW)
    return {"code": p.returncode, "out": p.stdout or "", "err": p.stderr or ""}


def run_pick(kind: str, timeout: int = 600) -> dict:
    """起子进程弹原生文件选择器（tkinter），返回所选路径。

    对话框必须放独立进程：HTTP handler 是工作线程，线程里建 Tk 有主线程坑；
    打包版子进程走 exe 自己的 --tool 分发（tools/pick_file.py）。
    """
    if os.name != "nt":
        return {"ok": False, "err": "文件选择器只在 Windows 上可用"}
    r = _run(_script_cmd("tools/pick_file.py", ["--kind", kind]), timeout=timeout)
    if r["code"] != 0:
        return {"ok": False, "err": (r["err"] or f"选择器退出码 {r['code']}").strip()[-300:]}
    lines = [ln.strip() for ln in (r["out"] or "").splitlines() if ln.strip()]
    path = lines[-1] if lines else ""
    return {"ok": True, "path": path, "cancelled": not path}


# ── 真机动作：子进程跑 dc 的 real_action runner，流式回传 STEP ──
def kill_tree(proc: subprocess.Popen) -> None:
    """杀 runner 及其子进程树（Windows 下 powershell 还挂着 UIA 步骤，单杀父进程会留孤儿）。"""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=15, **NO_WINDOW)
        else:
            proc.terminate()
    except Exception:
        pass                                        # 杀不掉也要把原结果走完，不抛


def real_cmd(action: str, params: dict | None = None) -> list:
    """真机 runner 的启动命令。

    开发态：``python <dc>/scripts/real_action.py …``。
    打包态：runner 跟着包走（``--add-data parser/src;parser/scripts``），用 exe 自己的
    ``--tool`` 自派发，不再依赖机器上有第二个 Python，也不依赖 DIALux 仓库检出。
    """
    args = [action, "--params-json", json.dumps(params or {}, ensure_ascii=False)]
    if FROZEN:
        return [PY, "--tool", "parser/scripts/real_action.py", *args]
    return [PY, str(REPO / "scripts" / "real_action.py"), *args]


def run_real(action: str, params=None, on_step=None, timeout: int = 600, proc_cb=None) -> dict:
    """真机动作执行通道（dialux.real.* 的壳侧底座）：子进程跑 dialux-compiler 的
    ``scripts/real_action.py``，stdout 按 runner 契约逐行 JSON——
    ``{"type":"step"}`` 回调给 ``on_step``（壳侧做进度条），``{"type":"receipt"}`` 是终局回执。

    返回 ``{"ok": True, "receipt": …}`` 或 ``{"ok": False, "err": 人话}``；
    任何失败都收成 err 人话不甩栈（注册表纪律：壳负责呈现）。
    ``proc_cb(proc)`` 把子进程句柄交回调用方（Tk 取消按钮用 kill_tree）。
    """
    ensure_python()
    if _PY_ERROR:
        return {"ok": False, "err": _PY_ERROR}
    if not FROZEN:
        # 开发态仍要仓库检出：runner 在仓库里，找不到就明说去哪配。
        # 打包态不查这个路径——包里自带，机器上没有 D:\dev\dialux-compiler 是正常的。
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
            strays.append(line)                    # runner 不该输出非 JSON，但不静默吞
            continue
        if obj.get("type") == "step":
            if on_step is not None:
                try:
                    on_step(obj)
                except Exception:
                    pass                            # 壳侧进度回调出错不拖垮执行
        elif obj.get("type") == "receipt":
            receipt = obj
    try:
        proc.wait(timeout=30)                       # 看门狗超时时 stdout 已断，这里只是收尾
    except subprocess.TimeoutExpired:
        kill_tree(proc)
    stderr = ""
    try:
        if proc.stderr is not None:
            stderr = proc.stderr.read() or ""
    except Exception:
        pass
    if timed_out:
        # 超时回执必须带上 stderr 尾巴：runner 的真实中止原因（含「落灯超预算 N s」）
        # 只写在 stderr 里，此前这个分支直接 return，事后一个字都查不到。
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


# ── ① 识别：跑解析器 ──────────────────────────────────────────────
def run_parser(dxf: str, dxf_lum: str | None, out_json: Path, ceil_h: float = DEFAULT_CEIL_H) -> dict:
    out_json = Path(out_json)
    if out_json.suffix.lower() != ".json":                 # 入口校验：目录风格路径会被解析器当成目录，产出 <out>/<out名> 这种错位文件
        return {"ok": False,
                "error": f"out 要给 .json 文件路径（不是目录）：{out_json}，例如 D:\\work\\ir.json"}
    if not dxf:
        return {"ok": False, "error": "缺少房间布局图路径：dxf 是必填的"}
    if not Path(dxf).is_file():
        return {"ok": False, "error": f"图纸不存在或不是文件：{dxf}"}
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.unlink(missing_ok=True)                        # 先清旧件：否则解析失败会静默返回上一轮的结果
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    cfg["default_ceil_h"] = float(ceil_h or DEFAULT_CEIL_H)
    cfg_path = out_json.with_name(out_json.stem + "_cfg.json")
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    main_py = REPO / "src" / "main.py"
    if not main_py.exists():
        return {"ok": False,
                "error": f"找不到解析器入口：{main_py}。\n"
                         f"请用 --repo 或环境变量 GUANGSHU_REPO 指向 dialux-compiler 仓库"}
    try:
        rel = str(Path(main_py).relative_to(BUNDLE))
    except ValueError:
        rel = str(main_py)
    args = _script_cmd(rel, ["--dwg", dxf])
    if dxf_lum:
        args += ["--dwg-lighting", dxf_lum]
    args += ["--config", str(cfg_path), "--out", str(out_json), "--format", "ir"]
    r = _run(args)
    if r["code"] != 0 or not out_json.exists():             # 判据要看退出码：只看文件在不在会把上一轮的结果当成本次成功
        tail = (r["err"] or f"解析器退出码 {r['code']}，未产出 IR").strip()[-500:]
        return {"ok": False, "error": tail}
    return {"ok": True, "ir_path": str(out_json)}


# ── ② 校验：摘要（薄壳，口径在平台 plan_summary） ────────────────────────────────────────
# 几何口径已收进 `optiflow.plan_summary`（polygon_area 不再留第二份）


def _is_furniture_space(s: dict) -> bool:
    """家具伪空间：环来的家具 name 前缀「家具_」，块引用来的 id 前缀 INSERT_/furniture_。
    主房不能选它们（与平台 `plan_summary._is_furniture_space` 一字不改地一致）。"""
    name = str(s.get("name") or "")
    sid = str(s.get("id") or "")
    return name.startswith("家具_") or sid.startswith(("INSERT_", "furniture_"))


def room_of(ir: dict) -> dict | None:
    """单主房：先挑有灯位的 space；没有则先排除家具伪空间、再按面积最大选（面积同则比顶点数）。

    2026-10-28 变更（原口径「顶点最多」）：半圆两室一厅的主房会被选成 6.24 m² 的半圆房
    （18 个采样点压过 16.00 m² 的矩形房），界面看着像另一间房丢了；无灯位时还会挑中
    22 点的家具伪空间。与平台 `plan_summary._main_room` 同口径。
    几何口径延迟导入平台，不复制第二份；平台不可用时退回顶点数（不挡在一龙头）。"""
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    for s in spaces:
        if s.get("luminaires"):
            return s
    if not spaces:
        return None
    # 没有灯位时：先排除家具伪空间，再按面积最大选主房。
    # 旧口径是「全部 space 里顶点最多」——弧形房（一圈采样点）会压过面积更大的矩形房。
    # 几何口径的唯一实现在 `optiflow.geometry`；**不要**从 `optiflow.plan_summary` 导
    # `polygon_area`，它只是在函数内局部导入，模块顶层并不导出（2026-10-28 实测 ImportError，
    # 那样会静默退回顶点数，主房判据看起来改了实际没生效）。
    try:
        _ensure_optiflow_summary()
        from optiflow.geometry import polygon_area
    except Exception:  # noqa: BLE001 - 只兜导入失败：平台不可用时退回顶点数，不挡在一龙头上
        return max(spaces, key=lambda s: len(s.get("polygon") or []), default=None)
    real = [s for s in spaces if not _is_furniture_space(s)]
    pool = real or spaces
    return max(pool, key=lambda s: (polygon_area(s.get("polygon") or []),
                                    len(s.get("polygon") or [])),
               default=None)


def _platform_candidates() -> list:
    """平台仓候选：env → 包内快照 → 同级仓 → 兄弟目录里的一层。

    最后那一层是 Mac 拆分仓的现实：平台仓在 `projects/<收编目录>/optiflow`，
    比壳仓低一层，旧的「只试 HERE.parent/optiflow」在那边永远找不到，
    结果是主房判据静默退回顶点数（2026-10-28 实测：测试单跑红、全量跑绿，
    绿是别的测试先把包塞进 sys.path 碰上的）。这里按名字扫一层，不写死目录名。
    """
    out = []
    env = os.environ.get("GUANGSHU_OPTIFLOW")
    if env:
        out.append(Path(env))
    out.append(HERE / "optiflow_repo")          # 打包快照（M5，与两壳同名约定）
    out.append(HERE.parent / "optiflow")        # 仓库同级（单仓/并列克隆）
    try:
        out.extend(sorted(HERE.parent.glob("*/optiflow")))   # 兄弟目录一层（Mac 拆分仓）
    except OSError:
        pass
    return out


def _ensure_optiflow_summary() -> None:
    """让 `optiflow.plan_summary` 可 import（候选见 `_platform_candidates`）。

    摘要口径收进平台后，平台不可用要给**人话**而不是裸栈；但也不能因为找不到
    就默默退化——`room_of` 的调用方会把退化误当成「口径改了」。
    """
    import importlib.util

    try:
        if importlib.util.find_spec("optiflow.plan_summary") is not None:
            return
    except (ModuleNotFoundError, ValueError):
        pass
    for c in _platform_candidates():
        if c and (c / "src" / "optiflow").is_dir():
            sys.path.append(str(c / "src"))
            return
    raise RuntimeError(
        "找不到 optiflow 平台仓（摘要与七项检查的唯一口径在 plan_summary.summarize_ir）。"
        "设 GUANGSHU_OPTIFLOW 或把平台快照放进 standalone/optiflow_repo")


def summarize(ir: dict) -> dict:
    """薄壳：IR → 摘要，**只转调** `optiflow.plan_summary.summarize_ir`。

    字段映射保持本壳既有形状（读取方一个不改）：平台 `passed` → 这边 `pass`；
    平台 `main_room` → 这边 `room` ＋ `luminaires`（两边都是主房口径）；`furniture` 五键同源。
    检查项＝平台七项（原六项并集＋“房间轮廓点 ≥ 3”）。
    """
    _ensure_optiflow_summary()
    from optiflow.plan_summary import summarize_ir

    s = summarize_ir(ir)
    m = s["main_room"]
    f = s["furniture"]
    return {
        "ok": all(c["passed"] for c in s["checks"]),
        # 全体房间与合计面积：与「读到房间 / 面积为正」两条检查同一数据源（平台 rooms/room_count），
        # 界面摘要第一行直接读这里——**不在壳里再算一遍几何**。
        "room_count": s["room_count"],
        "rooms": [{"name": r["name"], "vertices": r["vertices"], "area_m2": r["area_m2"]}
                  for r in s["rooms"]],
        "area_total_m2": s["area_total_m2"],
        "room": {"name": m["name"], "points": m["points"], "area_m2": m["area_m2"],
                 "bbox_m": m["bbox_m"], "ceiling_h_m": m["ceiling_h_m"]},
        "furniture": {k: f[k] for k in ("count", "adopted", "excluded", "excluded_ids", "names")},
        "luminaires": dict(m["luminaires"]),
        "checks": [{"name": c["name"], "pass": bool(c["passed"]), "detail": c["detail"]}
                   for c in s["checks"]],
    }


def summary_line(r: dict) -> str:
    if not r.get("ok"):
        return f"解析失败：{r.get('error', '未知原因')}"
    f = r["furniture"]
    return (f"房间 {r['room']['points']} 点 / {r['room']['area_m2']} m² / 高 {r['room']['ceiling_h_m'] or '?'} m｜"
            f"家具候选 {f['count']} 件（采用 {f['adopted']}：排除 {f['excluded']} 件柜/架）｜"
            f"灯位 {r['luminaires']['total']} 个（线形 {r['luminaires']['linear']} + 点 {r['luminaires']['point']}）｜"
            f"完整性检查 {sum(1 for c in r['checks'] if c['pass'])}/{len(r['checks'])} 通过")


# ── ③ 生成输入：STF / 家具模型 / 落位计划 ─────────────────────────
CIRCLE_R_CM = 7.6
RECT_W_MM, RECT_H_MM = 1555.0, 300.0


def _f3(v) -> str:
    return f"{round(float(v), 3):g}"


def _f_lum(v) -> str:
    """灯位坐标保留 0.1 mm：落灯的判据是「与图纸逐位一致」（<1 mm），
    房间顶点那套 3 位（mm）够用，灯位不再复用它的精度。"""
    text = f"{round(float(v), 4):.4f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


#: 图纸符号末尾的逐盏序号：``CIRCLE-r7.6-7`` 与 ``-8`` 是同一类灯。
_LUM_SEQ_SUFFIX = re.compile(r"-\d+$")
#: STF 的 ``LumN=名字`` 是纯文本键，冒号/空格/括号在 DIALux 侧会被吃掉或截断。
_LUM_NAME_BAD = re.compile(r"[^0-9A-Za-z._\-\u4e00-\u9fff]+")


def lum_symbol_base(symbol) -> str:
    """去掉图纸符号末尾的序号。**分组规则只此一份**（app 的落灯方案也调它）。"""
    return _LUM_SEQ_SUFFIX.sub("", str(symbol or "")).strip()


def lum_name_for(lum: dict, index: int = 1) -> str:
    """STF 占位灯名：按型号归并，但**不跟目标型号同名**。

    DIALux 按 ``LumN=`` 的**名字**归并灯具原型：逐盏唯一的名字导入后是
    「28 盏 / 28 原型」，「更换该类型的所有灯具」一次只换 1 盏——批量能力
    在源头就不成立。同型号共用同一个名字后，原型数 == 型号数，一次换型收工。
    但 2026-12-10 真机证明：占位原型若直接叫目标型号名，导入 IES 后目录当前项
    会变成目标型号，`aid_StartChangePrototypeAll` 变灰。加固定前缀 GS_SRC_ 后，
    源/目标在目录里是两个不同的原型，按钮才有意义。
    原符号与逐盏坐标另存 ``stf_luminaires.json``（回溯键），不靠名字找回来。
    """
    raw = str(lum.get("model") or "").strip()
    if not raw:
        raw = lum_symbol_base(lum.get("symbol"))
    if not raw:
        raw = (f"RECT-{RECT_W_MM:.1f}x{RECT_H_MM:.1f}" if lum.get("kind") == "linear"
               else f"CIRCLE-r{CIRCLE_R_CM}")
    token = _LUM_NAME_BAD.sub("_", raw).strip("_")
    src = f"GS_SRC_{token or f'Lum{index}'}"
    # STF 名字和原型名都别太长；48 够区分型号，同时留得下前缀。
    return src[:48]


def build_stf(room_name, polygon, ceil_h, lamps, project_name="optiflow_plan", date_str=None) -> str:
    import datetime
    L = ["[VERSION]", "STFF=1.0", "Progname=optiflow-core", "Progvers=0.1", "",
         "[PROJECT]", f"Name={project_name}",
         f"Date={date_str or datetime.date.today().isoformat()}",
         "Planer=optiflow-core", "Description=", "NrRooms=1", "Room1=ROOM.R1", "",
         "[ROOM.R1]", f"Name={room_name or 'ROOM'}", f"Description={room_name or 'ROOM'}",
         f"Height={_f3(ceil_h)}", f"NrPoints={len(polygon)}"]
    for i, p in enumerate(polygon):
        L.append(f"Point{i+1}={_f3(p[0])} {_f3(p[1])} 0")
    for i, r in enumerate(lamps):
        lines_name = lum_name_for(r, i + 1)
        L += [f"Lum{i+1}={lines_name}",
              f"Lum{i+1}.Pos={_f_lum(r['x'])} {_f_lum(r['y'])} {_f_lum(r.get('z') or ceil_h)}",
              f"Lum{i+1}.Rot=0 0 0"]
    L += ["NrStruct=0", f"NrLums={len(lamps)}", "NrFurns=0"]
    return "\n".join(L) + "\n"


def build_stf_rooms(rooms, project_name="optiflow_plan", date_str=None, trace=None) -> str:
    """多房间 STF：`NrRooms` 按实际房间数写，每房一段 `[ROOM.Rn]`。

    rooms: `[{name, polygon(米制点), ceil_h, lamps}]`。调用方负责先排除家具伪空间。
    2026-10-29 修正：之前 make_inputs 只取主房（room_of），半圆两室一厅的第二个房间
    根本没进 DIALux（实测 room.stf 里 NrRooms=1）。STF 格式本身支持多房，是生成端丢了。

    ``trace``：给了就往里追加「一盏灯一行」的回溯表（名字 / 原符号 / 型号 / 坐标）。
    灯名从此只表达型号，名字不再是逐盏唯一的；要找回某一盏对应的 DXF 符号，
    读这份表，别去猜名字里的序号。
    """
    import datetime

    n = len(rooms)
    if n == 0:
        raise ValueError("STF 至少要有一个房间")
    L = ["[VERSION]", "STFF=1.0", "Progname=optiflow-core", "Progvers=0.1", "",
         "[PROJECT]", f"Name={project_name}",
         f"Date={date_str or datetime.date.today().isoformat()}",
         "Planer=optiflow-core", "Description=", f"NrRooms={n}"]
    L += [f"Room{i + 1}=ROOM.R{i + 1}" for i in range(n)]
    L.append("")
    for idx, room in enumerate(rooms, start=1):
        name = room.get("name") or f"ROOM{idx}"
        poly = room.get("polygon") or []
        lamps = room.get("lamps") or []
        ceil_h = room.get("ceil_h") or DEFAULT_CEIL_H
        L += [f"[ROOM.R{idx}]", f"Name={name}", f"Description={name}",
              f"Height={_f3(ceil_h)}"]
        refl = room.get("reflectances") or {}
        for r_key, stf_key in (("ceiling", "R_Ceiling"), ("wall", "R_Wall"), ("floor", "R_Floor")):
            if r_key in refl and refl[r_key] is not None:
                L.append(f"{stf_key}={_f3(refl[r_key])}")
        L.append(f"NrPoints={len(poly)}")
        L += [f"Point{i + 1}={_f3(p[0])} {_f3(p[1])} 0" for i, p in enumerate(poly)]
        for i, r in enumerate(lamps):
            lum_name = lum_name_for(r, i + 1)
            z = r.get("z") or ceil_h
            rot = r.get("rotation") or (0.0, 0.0, 0.0)
            if isinstance(rot, (int, float)):
                rot = (0.0, 0.0, float(rot))
            rot_t = tuple(float(v) for v in rot)
            if len(rot_t) != 3:
                rot_t = (0.0, 0.0, 0.0)
            L += [f"Lum{i + 1}={lum_name}",
                  f"Lum{i + 1}.Pos={_f_lum(r['x'])} {_f_lum(r['y'])} {_f_lum(z)}",
                  f"Lum{i + 1}.Rot={_f3(rot_t[0])} {_f3(rot_t[1])} {_f3(rot_t[2])}"]
            if trace is not None:
                trace.append({"room": str(name), "index": i + 1, "name": lum_name,
                              "symbol": str(r.get("symbol") or ""),
                              "kind": str(r.get("kind") or ""),
                              "model": str(r.get("model") or ""),
                              "x": float(r["x"]), "y": float(r["y"]), "z": float(z)})
        L += ["NrStruct=0", f"NrLums={len(lamps)}", "NrFurns=0", ""]
    return "\n".join(L)


def _lamp_plan_models_from(plan: dict) -> dict:
    """方案（已解析的 dict）→ ``{(空间 id 或名, 去序号符号, 类型): 型号}``。

    方案里的 `symbol` **已经是去序号后的组名**（`_drawing_groups` 的产物），
    这里不能再套一次 `lum_symbol_base`：``RECT-1555`` 会被当成「第 1555 盏」
    削成 ``RECT``，于是线性灯永远配不上型号（2026-12-10 单测抓到的真 bug）。
    """
    out: dict = {}
    for g in plan.get("groups") or []:
        model = str(g.get("model") or g.get("sku") or "").strip()
        space = str(g.get("space") or "").strip()
        if not model or not space:
            continue
        out[(space, str(g.get("symbol") or "").strip(),
             str(g.get("kind") or "").lower())] = model
    return out


def _lamp_plan_models(out_dir: Path) -> dict:
    """落灯方案 → ``{(空间 id 或名, 去序号符号, 类型): 型号}``。

    方案缺失（还没选灯）时返回空表——STF 仍按「图纸符号去序号」归并，
    原型数会等于符号种类数，而不是灯数；不会退回逐盏唯一名字。
    """
    path = Path(out_dir) / "lamp_plan.json"
    if not path.is_file():
        return {}
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return _lamp_plan_models_from(plan)


def _lamp_model_of(lum: dict, space: dict, plan_models: dict) -> str:
    """一盏灯配哪个型号：方案里按「空间 + 去序号符号 + 类型」查。

    查不到就留空——空型号的灯仍按图纸符号命名，不编一个型号出来。
    """
    base = lum_symbol_base(lum.get("symbol"))
    kind = str(lum.get("kind") or "").lower()
    return (plan_models.get((str(space.get("id") or ""), base, kind))
            or plan_models.get((str(space.get("name") or ""), base, kind))
            or "")


def stf_rooms_from_ir(ir: dict, plan_models: dict | None = None) -> list[dict]:
    """IR → build_stf_rooms 的入参（全量房间，排除家具伪空间）。

    单独抽出来是为了能不起子进程就把「灯名」验一遍：家具模型那两步是
    subprocess，测试里不跑它们，但 STF 语义必须能单测。
    """
    _ensure_optiflow_summary()
    from optiflow.interior_context import extract_room_reflectances, resolve_luminaire_z

    plan_models = plan_models or {}
    # 全量房间（排除家具伪空间）：STF 要装下所有房间，不只主房
    rooms_raw = [s for s in (ir.get("storeys") or [{}])[0].get("spaces") or []
                 if not _is_furniture_space(s) and len(s.get("polygon") or []) >= 3]
    if not rooms_raw:
        rooms_raw = [room_of(ir) or {}]
    out = []
    for s in rooms_raw:
        ceil_h = s.get("ceil_h") or (s.get("luminaires") or [{}])[0].get("z") or DEFAULT_CEIL_H
        zones = s.get("ceiling_zones") or []
        lamps_out = []
        for lum in s.get("luminaires") or []:
            z_val = resolve_luminaire_z(lum, s, float(ceil_h))[0] if zones else lum.get("z")
            item = {
                "kind": lum.get("kind"),
                "x": lum.get("x"),
                "y": lum.get("y"),
                "z": z_val,
                "symbol": lum.get("symbol"),
                "model": _lamp_model_of(lum, s, plan_models),
            }
            if lum.get("rotation") is not None:
                item["rotation"] = lum.get("rotation")
            lamps_out.append(item)
        room_entry: dict = {
            "name": s.get("name"),
            "polygon": [(p[0], p[1]) for p in s.get("polygon") or []],
            "ceil_h": ceil_h,
            "lamps": lamps_out,
        }
        refl = extract_room_reflectances(s)
        if refl:
            room_entry["reflectances"] = refl
        out.append(room_entry)
    return out


def merge_interior(
    ir_path: str | Path,
    interior_source: str | Path | dict,
    out_ir_path: str | Path | None = None,
) -> dict:
    """把 interior.json（门窗/分区吊顶挂高 Z/表面反射比）合并进 IR 并可选落盘。"""
    _ensure_optiflow_summary()
    from optiflow.interior_context import extract_room_reflectances, merge_interior_context

    ir_p = Path(ir_path).expanduser()
    ir = json.loads(ir_p.read_text(encoding="utf-8"))
    if isinstance(interior_source, dict):
        interior = interior_source
    else:
        interior = json.loads(Path(interior_source).expanduser().read_text(encoding="utf-8"))
    merged = merge_interior_context(ir, interior)
    if out_ir_path is not None:
        out_p = Path(out_ir_path).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    spaces = [
        sp for st in (merged.get("storeys") or [])
        for sp in (st.get("spaces") or [])
        if not _is_furniture_space(sp)
    ]
    sp0 = spaces[0] if spaces else {}
    z_levels = sorted({
        round(float(lum["z"]), 3)
        for sp in spaces
        for lum in (sp.get("luminaires") or [])
        if lum.get("z") is not None
    })
    return {
        "ok": True,
        "ir": merged,
        "summary": {
            "openings": len(sp0.get("openings") or []),
            "ceiling_zones": len(sp0.get("ceiling_zones") or []),
            "reflectances": extract_room_reflectances(sp0),
            "z_levels": z_levels,
        },
    }


def make_inputs(ir_path: str, out_dir: Path, *, interior_path: str | Path | None = None) -> dict:
    """出 STF + 家具模型 + 合并网格 + 落位计划（复用已验证的两个生成器）"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    interior_applied = False
    cand_interior = Path(interior_path).expanduser() if interior_path else (out_dir / "interior.json")
    if cand_interior.is_file():
        _ensure_optiflow_summary()
        from optiflow.interior_context import merge_interior_context

        interior_data = json.loads(cand_interior.read_text(encoding="utf-8"))
        ir = merge_interior_context(ir, interior_data)
        interior_applied = True
    plan_models = _lamp_plan_models(out_dir)

    trace: list[dict] = []
    stf = build_stf_rooms(stf_rooms_from_ir(ir, plan_models), trace=trace)
    stf_path = out_dir / "room.stf"
    stf_path.write_text(stf, encoding="utf-8")

    # 回溯表：灯名只表达型号，名字不再是逐盏唯一的。原符号 ↔ 坐标 ↔ 型号
    # 必须落一份，否则改名就等于失去「按名字对回原 DXF 符号」的能力。
    names = sorted({t["name"] for t in trace})
    trace_path = stf_path.with_name("stf_luminaires.json")
    trace_path.write_text(json.dumps({
        "kind": "stf_luminaires",
        "note": ("灯名只表达型号（同型号共用同名，DIALux 才会归并成一个原型）；"
                 "这一页是「名字 ↔ 原 DXF 符号 ↔ 坐标」的回溯表。"),
        "stf": stf_path.name,
        "names": names,
        "models": sorted({t["model"] for t in trace if t["model"]}),
        "model_missing": sum(1 for t in trace if not t["model"]),
        "lamps": trace,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    furn_dir = out_dir / "furniture"
    furn_dir.mkdir(parents=True, exist_ok=True)
    r1 = _run(_script_cmd("tools/make_all_furniture.py", [ir_path, str(furn_dir)]))
    r2 = _run(_script_cmd("tools/make_combined_mesh.py", [ir_path, str(furn_dir / "combined.3ds")]))
    manifest = None
    mp = furn_dir / "cad_items_manifest.json"
    if mp.exists():
        manifest = json.loads(mp.read_text(encoding="utf-8"))
    return {"ok": r1["code"] == 0 and r2["code"] == 0, "stf": str(stf_path),
            # 原型数 = STF 里不同灯名的个数。等于型号数才是能批量换型的形状；
            # 等于灯数就是退化成逐盏唯一了（D1 的判据，见 stf_luminaires.json）。
            "prototypes": len(names), "lamp_names": names,
            "stf_trace": str(trace_path),
            "models": len(manifest.get("items", [])) if manifest else 0,
            "interior_applied": interior_applied,
            "furniture_dir": str(furn_dir), "placement": str(mp) if mp.exists() else None,
            "error": (r1["err"] or r2["err"]).strip()[-300:] if (r1["code"] or r2["code"]) else None}


def make_overlay_png(dxf: str, ir_path: str, out_png: Path, dxf_lum: str | None = None) -> dict:
    """核对图的 PNG 版（原生窗口用；网页版仍走 make_overlay 出 SVG）。几何计算复用 overlay.py。"""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    args = _script_cmd("tools/overlay_png.py",
                       ["--dxf", dxf, "--ir", ir_path, "--out", str(out_png)])
    if dxf_lum:
        args += ["--lum", dxf_lum]
    r = _run(args)
    if not out_png.exists():
        return {"ok": False, "error": (r["err"] or r["out"] or "overlay_png 生成失败").strip()[-300:]}
    return {"ok": True, "path": str(out_png)}


def make_overlay(dxf: str, ir_path: str, out_svg: Path, dxf_lum: str | None = None) -> dict:
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    args = _script_cmd("tools/overlay.py", ["--dxf", dxf, "--ir", ir_path, "--out", str(out_svg)])
    if dxf_lum:
        args += ["--lum", dxf_lum]
    r = _run(args)
    if not out_svg.exists():
        return {"ok": False, "error": (r["err"] or "overlay 生成失败").strip()[-300:]}
    stats = {}
    try:
        stats = json.loads(r["out"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        pass
    return {"ok": True, "svg": out_svg.read_text(encoding="utf-8"), "path": str(out_svg), "stats": stats}


# ── ⑤ 抽数与报告 ─────────────────────────────────────────────────
_METRIC_KEYS = ("E_avg", "U0", "UGR", "Ra", "CCT", "LPD")


def _ugr_max(ugr) -> float | None:
    """UGR 在结果包里是点记录列表（未勾眩光则为 None）→ 取最不利值。"""
    if isinstance(ugr, dict):
        value = ugr.get("ugr_max")
        return float(value) if value is not None else None
    if isinstance(ugr, list):
        vals = [r.get("ugr_max") for r in ugr
                if isinstance(r, dict) and r.get("ugr_max") is not None]
        return float(max(vals)) if vals else None
    return None


def _metrics_of(pkg: dict) -> dict:
    """结果包 → 六项指标。键名与交付摘要、判据表一致；抽不到的字段留 None。"""
    wp = pkg.get("workplane") or {}
    il = wp.get("illuminance") or {}
    extra = pkg.get("metrics_extra") or {}
    return {
        "E_avg": il.get("avg_lx"),
        "U0": il.get("uniformity_u0"),
        "UGR": _ugr_max(wp.get("ugr")),
        "Ra": extra.get("ra"),
        "CCT": extra.get("cct_k"),
        "LPD": extra.get("lpd_w_m2"),
    }


def _cross_check_lum(lum_drawing: str | None, pkg: dict) -> dict:
    """灯具布局图可选：给了就核灯位数，没给就如实说「单路」，不假装双路。"""
    if not lum_drawing:
        return {"status": "单路", "note": "未提供灯具布局图，指标只来自报表 PDF 文本层"}
    try:
        _ensure_optiflow_summary()
        import ezdxf

        from optiflow.adapters.dialux.dxf import ParseConfig, extract_luminaires

        lumis = extract_luminaires(ezdxf.readfile(lum_drawing), ParseConfig())
    except Exception as e:  # noqa: BLE001 - 对照失败不能把主报告带下水
        return {"status": "未对照", "note": f"灯具图读不了：{str(e)[-160:]}"}
    report_count = (pkg.get("luminaires") or {}).get("count")
    if report_count is None:
        return {"status": "未对照",
                "drawing": len(lumis), "report": None,
                "note": f"灯具图 {len(lumis)} 个灯位；报表无灯具表可对"}
    same = len(lumis) == int(report_count)
    return {
        "status": "一致" if same else "不一致",
        "drawing": len(lumis), "report": int(report_count),
        "note": "" if same else "灯位数不一致，先核对图纸与报表是否同一版",
    }


def run_report(pdf: str, lum_drawing: str | None, out_dir: str) -> dict:
    """报表 PDF → 六项指标 ＋ 取证结论；灯具布局图可选。

    为什么缺灯具图也要能出：说明书承诺「灯具布置可以留空」，用户手里也更常只有报表。
    单路抽数走平台 `report.extract`（只读文本层，不猜），抽不到的字段留 None 并在
    verdict 标「未取证」；同时落一份 metrics.json，交付打包按固定文件名认它。
    """
    if not str(pdf or "").strip():
        return {"ok": False, "error": "缺少 pdf 路径（报表 PDF 必填）"}
    src = Path(pdf)
    if not src.exists():
        return {"ok": False, "error": f"报表 PDF 不存在：{src}"}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        _ensure_optiflow_summary()
        from optiflow.adapters.dialux.report import extract

        pkg = extract(src)
    except Exception as e:  # noqa: BLE001 - 壳层给人话，不甩裸栈
        return {"ok": False, "error": f"抽数失败：{str(e)[-300:]}"}
    metrics = _metrics_of(pkg)
    verdict = {k: ("取证" if v is not None else "未取证") for k, v in metrics.items()}
    cross = _cross_check_lum(lum_drawing, pkg)
    payload = {
        **metrics,
        "verdict": verdict,
        "source_pdf": str(src),
        "package_missing": pkg.get("_missing") or [],
        "cross_check": cross,
    }
    metrics_json = out / "metrics.json"
    metrics_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "metrics": metrics,
        "verdict": verdict,
        "metrics_json": str(metrics_json),
        "package_missing": payload["package_missing"],
        "cross_check": cross,
    }


def extract_report(pdf: str, out_html: Path, out_json: Path, *, not_before: float | None = None) -> dict:
    out_html.parent.mkdir(parents=True, exist_ok=True)
    # 先按人话挡一刀：把 .dxf 填进「报告 PDF」时，之前会抛
    # `pymupdf.FileDataError: Failed to open file ... as type dxf` 甩给用户。
    src = Path(pdf).expanduser()
    if not src.is_file():
        return {"ok": False, "code": "report.not_found",
                "message": f"文件不存在：{pdf}", "error": f"文件不存在：{pdf}"}
    if src.suffix.lower() != ".pdf":
        msg = f"这不是 PDF：{src.name}（这里要 DIALux 导出的报告 PDF）"
        return {"ok": False, "code": "report.not_pdf", "message": msg, "error": msg}
    # 旧产物必须先清掉。2026-12-01 走查实测：把 .dxf 填进「报告 PDF」再点抽数，
    # 界面报「抽数完成」并端出上一轮的 Ē 899 lx——因为判据是「out_json 存在」，
    # 而它上一轮就在那儿。清掉之后，"存在"才等于"这次跑出来的"。
    for stale in (out_json, out_html):
        try:
            stale.unlink()
        except FileNotFoundError:
            pass
    try:
        args = ["--pdf", pdf, "--out-html", str(out_html), "--out-json", str(out_json),
                "--criteria-dir", str(out_json.parent)]
        if not_before is not None:
            args.extend(["--not-before", str(not_before)])
        r = _run(_script_cmd("tools/report.py", args))
    except Exception as exc:  # noqa: BLE001 - 起不来也要落成 ok=False，不甩栈
        msg = f"抽数脚本起不来：{exc}"
        return {"ok": False, "code": "report.runner_failed", "message": msg, "error": msg}
    if r.get("code") != 0 or not out_json.exists():
        # 脚本（如 tools/report.py）会把结构化错误 {"ok":false,"code":…,"message":…} 打到 stdout；
        # 若 stderr 混有依赖库的 FutureWarning / UserWarning，不能只看 err 的最后一行而吞掉真错误码。
        code, message = "report.failed", ""
        parsed_err = False
        for stream in (r.get("out") or "", r.get("err") or ""):
            for ln in reversed(stream.splitlines()):
                s = ln.strip()
                if not s.startswith("{"):
                    continue
                try:
                    payload = json.loads(s)
                except ValueError:
                    continue
                if isinstance(payload, dict) and payload.get("ok") is False:
                    code = str(payload.get("code") or code)
                    message = str(payload.get("message") or payload.get("error") or s)
                    parsed_err = True
                    break
            if parsed_err:
                break
        if not parsed_err:
            raw = (r.get("err") or r.get("out") or "").strip()
            tail = [ln for ln in raw.splitlines() if ln.strip()]
            message = (tail[-1] if tail else "抽数失败")[-400:]
        return {"ok": False, "code": code, "message": message, "error": message}
    return {"ok": True, "html": str(out_html), "values": json.loads(out_json.read_text(encoding="utf-8"))}


def inspect_evo_fast(
    evo_path: str | Path,
    *,
    expected_count: int | None = None,
    expected_stf_path: str | Path | None = None,
    require_real_products: bool = False,
) -> dict:
    """D2-A `.evo` 容器 STEP 毫秒级快检，返回结构化容器摘要与比对校验。"""
    import hashlib

    _ensure_optiflow_summary()
    from optiflow.adapters.dialux.evo_container import (
        inspect_evo_container,
        verify_evo_against_plan,
    )

    info = inspect_evo_container(evo_path)
    stf_sha256: str | None = None
    if expected_stf_path is not None:
        sp = Path(expected_stf_path)
        if sp.is_file():
            stf_sha256 = hashlib.sha256(sp.read_bytes()).hexdigest()

    verify = verify_evo_against_plan(
        info,
        expected_count=expected_count,
        expected_stf_sha256=stf_sha256,
        require_real_products=require_real_products,
    )
    return {
        **info,
        "verify": verify,
    }


def plan_furniture_from_ir(
    ir_path: str | Path | dict,
    *,
    out_json: Path | None = None,
    catalog_path: str | Path | None = None,
) -> dict:
    """结合外置 DIALux 家具库清单（494 条实测包围盒）匹配家具类别与高度。"""
    if isinstance(ir_path, dict):
        ir = ir_path
    else:
        src = Path(ir_path).expanduser()
        if not src.is_file():
            return {"ok": False, "code": "missing_ir", "error": f"找不到 IR 文件：{ir_path}"}
        try:
            ir = json.loads(src.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return {"ok": False, "code": "invalid_ir", "error": f"IR 读不了：{exc}"}

    _ensure_optiflow_summary()
    from optiflow.furniture_catalog import plan_furniture_from_ir as _plan

    res = _plan(ir, catalog_path=catalog_path)
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        res = {**res, "path": str(out_json)}
    return res


def build_eval_plan(
    ir_path: str | Path,
    out_json: Path | None = None,
    *,
    answers: dict | None = None,
    resolve_unanswered: str | None = None,
    room_type: str | None = None,
) -> dict:
    """Task 2.1：按 `evaluation_mode` + UGR 坐席点 + 全室标准网格生成 `eval_plan.json`。"""
    src = Path(ir_path).expanduser()
    if not src.is_file():
        return {"ok": False, "code": "missing_ir", "error": f"找不到 IR 文件：{ir_path}"}
    try:
        ir = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "code": "invalid_ir", "error": f"IR 读不了：{exc}"}

    _ensure_optiflow_summary()
    from optiflow.eval_plan import build_eval_plan as _build

    plan = _build(
        ir,
        answers=answers,
        resolve_unanswered=resolve_unanswered,
        room_type=room_type,
    )
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "path": str(out_json) if out_json is not None else None,
        "plan": plan,
    }


# ── 一条龙（不碰界面的部分全自动）────────────────────────────────
def run_all(dxf: str, dxf_lum: str | None, pdf: str | None, work: Path,
            ceil_h: float = DEFAULT_CEIL_H, steps: dict | None = None) -> dict:
    """一条龙（不碰界面的部分全自动）。

    steps 可注入两步的查表实现（壳的注册表，app → 平台方向），缺省走本文件同名函数：
      {"parse": fn(dxf, dxf_lum, out, ceil_h) -> {ir_path, summary},
       "inputs": fn(ir, out_dir) -> {stf, models, ...}}
    注入实现成功返回数据 dict、失败抛异常；壳负责翻成人话。表外两步（SVG 核对图、
    报表抽数）没有同形动作，永远由 core 直调 —— 分界如实。
    """
    work.mkdir(parents=True, exist_ok=True)
    steps = steps or {}
    if steps.get("parse"):
        try:
            pr = steps["parse"](dxf=dxf, dxf_lum=dxf_lum, out=work / "ir.json", ceil_h=ceil_h)
            p, summary = {"ok": True, "ir_path": pr["ir_path"]}, pr.get("summary")
        except Exception as e:
            return {"ok": False, "step": "解析", "error": str(e)[-400:]}
    else:
        p = run_parser(dxf, dxf_lum, work / "ir.json", ceil_h)
        if not p["ok"]:
            return {"ok": False, "step": "解析", **p}
        summary = None
    ir = json.loads(Path(p["ir_path"]).read_text(encoding="utf-8"))
    res = {"ok": True, "summary": summary or summarize(ir)}
    ov = make_overlay(dxf, p["ir_path"], work / "overlay.svg", dxf_lum)
    res["overlay"] = {"ok": ov["ok"], "path": ov.get("path"), "stats": ov.get("stats")}
    if steps.get("inputs"):
        try:
            res["inputs"] = {"ok": True, **steps["inputs"](ir=p["ir_path"], out_dir=work)}
        except Exception as e:
            res["inputs"] = {"ok": False, "error": str(e)[-400:]}
    else:
        res["inputs"] = make_inputs(p["ir_path"], work)
    if pdf:
        rep = extract_report(pdf, work / "report.html", work / "report.json")
        res["report"] = {"ok": rep["ok"], "html": rep.get("html"), "values": rep.get("values")}
    res["ok"] = all(res[k].get("ok", False) for k in ("overlay", "inputs") if k in res) and \
                (res.get("report", {}).get("ok", True))
    # 回执（契约 docs/action-contract.md §回执约定）：state=关键中间量，evidence=输入与产物
    s = res["summary"]
    res["state"] = {
        "room_points": s["room"]["points"], "area_m2": s["room"]["area_m2"],
        "furniture": s["furniture"]["count"], "luminaires": s["luminaires"]["total"],
        "checks_passed": sum(1 for c in s["checks"] if c["pass"]), "checks_total": len(s["checks"]),
        "overlay_lines": (ov.get("stats") or {}).get("lines"),
        "models": res["inputs"].get("models"),
        **({"report_fields": len(res.get("report", {}).get("values") or {})} if pdf else {}),
    }
    res["evidence"] = {
        "inputs": {"dxf": dxf, "dxf_lum": dxf_lum, "pdf": pdf, "ceil_h": ceil_h},
        "artifacts": {"ir": p["ir_path"], "overlay": res["overlay"].get("path"),
                      "stf": res["inputs"].get("stf"),
                      **({"report_html": res.get("report", {}).get("html")} if pdf else {})},
    }
    return res


def _resolve_ies_candidate(raw_path: str) -> Path | None:
    """在本地路径、平台仓与打包快照中定位 IES 文件，找不到返回 None。"""
    raw = str(raw_path or "").strip()
    if not raw:
        return None
    p = Path(raw).expanduser()
    if p.is_file():
        return p
    name = p.name
    for cand in (*_platform_candidates(), HERE / "optiflow_repo", BUNDLE):
        if not cand:
            continue
        for sub in (cand / "assets" / "ies" / name, cand / "ies" / name):
            if sub.is_file():
                return sub
    return None


def _strip_luminaire_suffix(symbol: str) -> str:
    return re.sub(r"-\d+$", "", str(symbol or "").strip())


def _load_ir_photometry_scene(
    ir_path: str | Path | dict,
    lamp_plan: str | Path | dict | None = None,
    *,
    workplane_m: float = 0.75,
    default_lumens: float = 3000.0,
    default_power_w: float = 30.0,
) -> dict:
    """加载 IR 房间轮廓、过滤后桌面与灯具 IES 光度分布（净高 = 安装 Z - 工作面高度）。"""
    _ensure_optiflow_summary()
    from optiflow.algo import IesDistribution, Lambertian, PhotoFixture
    from optiflow.eval_plan import _extract_spaces_and_main, build_eval_plan
    from optiflow.lamp_library import parse_ies_cached

    if isinstance(ir_path, dict):
        ir = ir_path
    else:
        ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))

    plan_dict: dict | None = None
    if isinstance(lamp_plan, dict):
        plan_dict = lamp_plan
    elif lamp_plan:
        lp_p = Path(lamp_plan).expanduser()
        if lp_p.is_file():
            plan_dict = json.loads(lp_p.read_text(encoding="utf-8"))

    by_space_sym_kind: dict[tuple[str, str, str], dict] = {}
    by_sym_kind: dict[tuple[str, str], dict] = {}
    by_sym: dict[str, dict] = {}
    by_kind: dict[str, dict] = {}
    for g in (plan_dict or {}).get("groups") or []:
        if not isinstance(g, dict):
            continue
        sp = str(g.get("space") or "")
        sy = str(g.get("symbol") or "")
        kd = str(g.get("kind") or "")
        if sy:
            by_space_sym_kind[(sp, sy, kd)] = g
            by_sym_kind.setdefault((sy, kd), g)
            by_sym.setdefault(sy, g)
        if kd:
            by_kind.setdefault(kd, g)

    _, main = _extract_spaces_and_main(ir)
    room_poly = list(main.get("polygon") or [])
    if len(room_poly) < 3:
        raise ValueError("IR 中缺少有效主房间轮廓 polygon（顶点数 < 3）")
    space_id = str(main.get("id") or main.get("name") or "")
    area_m2 = float(main.get("area_m2") or 0.0)
    room_z = float(main.get("height") or main.get("ceiling_height_m") or 3.0)

    ev = build_eval_plan(ir)
    desks = [
        {
            "id": str(s.get("id") or s.get("name") or f"desk-{i + 1}"),
            "x": float(s["x"]),
            "y": float(s["y"]),
            "sx": float(s["sx"]),
            "sy": float(s["sy"]),
            "height_m": float(s.get("z") or workplane_m),
        }
        for i, s in enumerate(ev.get("surfaces") or [])
    ]
    calc_points = list(ev.get("points") or [])

    fixtures: list[PhotoFixture] = []
    lum_meta: list[dict] = []
    ies_sha256s: set[str] = set()
    used_fallback = False

    for lum in main.get("luminaires") or []:
        if not isinstance(lum, dict):
            continue
        raw_sym = str(lum.get("symbol") or "")
        sym_base = _strip_luminaire_suffix(raw_sym)
        kind = str(lum.get("kind") or "")
        grp = (
            by_space_sym_kind.get((space_id, sym_base, kind))
            or by_sym_kind.get((sym_base, kind))
            or by_sym.get(sym_base)
            or by_kind.get(kind)
        )
        ies_p = _resolve_ies_candidate((grp or {}).get("ies_path") or lum.get("ies_path") or "")
        if ies_p is not None:
            phot = parse_ies_cached(ies_p)
            dist = IesDistribution(phot)
            pw = float(phot.input_watts or (grp or {}).get("power_w") or lum.get("power_w") or default_power_w)
            model_name = str((grp or {}).get("model") or (grp or {}).get("sku") or sym_base or ies_p.stem)
            if (grp or {}).get("ies_sha256"):
                ies_sha256s.add(str(grp["ies_sha256"]))
        else:
            dist = Lambertian(flux=float(lum.get("flux") or lum.get("lumens") or default_lumens))
            pw = float((grp or {}).get("power_w") or lum.get("power_w") or default_power_w)
            model_name = str((grp or {}).get("model") or (grp or {}).get("sku") or sym_base or "lambertian-fallback")
            used_fallback = True

        gid = str((grp or {}).get("id") or model_name)
        z_mount = float(
            lum["z_override"]
            if lum.get("z_override") is not None
            else (lum["z"] if lum.get("z") is not None else room_z)
        )
        net_h = max(0.2, z_mount - float(workplane_m))
        rot = lum.get("rotation")
        if isinstance(rot, (list, tuple)) and len(rot) >= 3:
            c0_deg = float(rot[2])
        else:
            c0_deg = float(lum.get("c0_deg") or 0.0)
        dim = float(lum.get("dimming") if lum.get("dimming") is not None else 1.0)
        lx, ly = float(lum["x"]), float(lum["y"])

        fixtures.append(
            PhotoFixture(
                x=lx,
                y=ly,
                height=net_h,
                distribution=dist,
                c0_deg=c0_deg,
                dimming=dim,
                power_w=pw,
                group_id=gid,
                label=model_name,
            )
        )
        lum_meta.append(
            {
                "x": lx,
                "y": ly,
                "z": z_mount,
                "c0_deg": c0_deg,
                "model": model_name,
                "group_id": gid,
                "dimming": dim,
                "symbol": raw_sym,
            }
        )

    return {
        "room_id": space_id,
        "room_polygon": room_poly,
        "area_m2": area_m2,
        "desks": desks,
        "calc_points": calc_points,
        "fixtures": fixtures,
        "lum_meta": lum_meta,
        "ies_sha256s": sorted(ies_sha256s),
        "used_fallback_lambertian": used_fallback,
    }


def evaluate_photometry_from_run(
    ir_path: str | Path | dict,
    *,
    lamp_plan: str | Path | dict | None = None,
    out_dir: str | Path | None = None,
    workplane_m: float = 0.75,
    spacing: float = 0.5,
    margin: float = 0.5,
    maintenance_factor: float = 0.80,
    target_lx: float = 300.0,
    u0_min: float = 0.60,
    occlusion: bool = True,
) -> dict:
    """Task 6.1 进程内 IES 直接照度快速评估 + 预估轨等照度/C0 SVG 渲染。"""
    scene = _load_ir_photometry_scene(ir_path, lamp_plan, workplane_m=workplane_m)
    from optiflow.algo import evaluate_ies_field
    from optiflow.viz import render_c0_orientation_svg, render_isolux_svg

    res = evaluate_ies_field(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=scene["desks"] or None,
        target_lx=target_lx,
        u0_min=u0_min,
        occlusion=occlusion,
        return_grid=True,
    )
    grid = res.pop("grid", None)
    isolux_svg = (
        render_isolux_svg(
            scene["room_polygon"],
            grid["xs"],
            grid["ys"],
            grid["values"],
            desks=scene["desks"],
            luminaires=scene["lum_meta"],
            source_track="predicted",
            title="预估工作面等照度分布（仅直接照度）",
        )
        if grid
        else ""
    )
    c0_svg = render_c0_orientation_svg(
        scene["room_polygon"],
        scene["lum_meta"],
        desks=scene["desks"],
        calc_points=scene["calc_points"],
    )

    payload = {
        "ok": True,
        "room_id": scene["room_id"],
        "ies_sha256s": scene["ies_sha256s"],
        "used_fallback_lambertian": scene["used_fallback_lambertian"],
        **res,
    }
    files: dict[str, str] = {}
    if out_dir is not None:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        p_json = od / "photometry_preview.json"
        p_iso = od / "isolux_predicted.svg"
        p_c0 = od / "c0_orientation.svg"
        p_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if isolux_svg:
            p_iso.write_text(isolux_svg, encoding="utf-8")
            files["isolux_predicted_svg"] = str(p_iso)
        p_c0.write_text(c0_svg, encoding="utf-8")
        files["photometry_preview_json"] = str(p_json)
        files["c0_orientation_svg"] = str(p_c0)

    return {**payload, "files": files}


def optimize_dimming_from_run(
    ir_path: str | Path | dict,
    *,
    lamp_plan: str | Path | dict | None = None,
    out_dir: str | Path | None = None,
    workplane_m: float = 0.75,
    spacing: float = 0.5,
    margin: float = 0.5,
    maintenance_factor: float = 0.80,
    target_lx: float = 500.0,
    target_u0: float = 0.60,
    w_min: float = 0.10,
    w_max: float = 1.00,
    group_by_model: bool = False,
    objective: str = "balanced",
    occlusion: bool = True,
) -> dict:
    """Task 6.1B 基于 A1 响应矩阵的 DALI 调光线性优化 + 调光后热力/C0 图渲染。"""
    scene = _load_ir_photometry_scene(ir_path, lamp_plan, workplane_m=workplane_m)
    from optiflow.algo import PhotoFixture, evaluate_ies_field, optimize_room_dimming
    from optiflow.viz import render_c0_orientation_svg, render_isolux_svg

    field_before = evaluate_ies_field(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=None,
        target_lx=target_lx,
        u0_min=target_u0,
        occlusion=occlusion,
        return_grid=True,
    )
    before_grid = (field_before.get("grid") or {}).get("values") or []
    before_vals = [float(v) for row in before_grid for v in row if v is not None]
    scale_vmin = min(before_vals) if before_vals else None
    scale_vmax = max(before_vals) if before_vals else None

    res = optimize_room_dimming(
        scene["room_polygon"],
        scene["fixtures"],
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=scene["desks"] or None,
        target_lx=target_lx,
        target_u0=target_u0,
        w_min=w_min,
        w_max=w_max,
        group_by_model=group_by_model,
        objective=objective,
        occlusion=occlusion,
    )
    weights = res.get("weights") or []
    dim_fixtures = [
        PhotoFixture(
            x=f.x,
            y=f.y,
            height=f.height,
            distribution=f.distribution,
            c0_deg=f.c0_deg,
            dimming=float(weights[idx]) if idx < len(weights) else f.dimming,
            power_w=f.power_w,
            group_id=f.group_id,
            label=f.label,
        )
        for idx, f in enumerate(scene["fixtures"])
    ]
    dim_meta = [
        {**m, "dimming": float(weights[idx]) if idx < len(weights) else m.get("dimming", 1.0)}
        for idx, m in enumerate(scene["lum_meta"])
    ]
    field_after = evaluate_ies_field(
        scene["room_polygon"],
        dim_fixtures,
        area_m2=scene["area_m2"] or None,
        workplane_m=workplane_m,
        spacing=spacing,
        margin=margin,
        maintenance_factor=maintenance_factor,
        desks=None,
        target_lx=target_lx,
        u0_min=target_u0,
        occlusion=occlusion,
        return_grid=True,
    )
    grid = field_after.get("grid")
    saving_pct = float((res.get("delta") or {}).get("power_saving_pct") or 0.0)
    dim_title = (
        f"DALI 调光后等照度分布（同色标 · 节能 {saving_pct:.1f}%）"
        if saving_pct > 0.05
        else "DALI 调光后等照度分布（满功率 100% · 无下调空间）"
    )
    isolux_dimmed_svg = (
        render_isolux_svg(
            scene["room_polygon"],
            grid["xs"],
            grid["ys"],
            grid["values"],
            desks=scene["desks"],
            luminaires=dim_meta,
            source_track="predicted",
            title=dim_title,
            vmin=scale_vmin,
            vmax=scale_vmax,
        )
        if grid
        else ""
    )
    c0_dimmed_svg = render_c0_orientation_svg(
        scene["room_polygon"],
        dim_meta,
        desks=scene["desks"],
        calc_points=scene["calc_points"],
        title="DALI 调光占比与 C0 朝向分布",
    )

    payload = {
        "room_id": scene["room_id"],
        "area_m2": round(float(scene["area_m2"]), 2) if scene["area_m2"] else None,
        "luminaire_count": len(scene["fixtures"]),
        "ies_sha256s": scene["ies_sha256s"],
        "used_fallback_lambertian": scene["used_fallback_lambertian"],
        **res,
    }
    files: dict[str, str] = {}
    if out_dir is not None:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        p_json = od / "dimming_plan.json"
        p_iso = od / "isolux_dimmed.svg"
        p_c0 = od / "c0_orientation_dimmed.svg"
        p_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if isolux_dimmed_svg:
            p_iso.write_text(isolux_dimmed_svg, encoding="utf-8")
            files["isolux_dimmed_svg"] = str(p_iso)
        p_c0.write_text(c0_dimmed_svg, encoding="utf-8")
        files["dimming_plan_json"] = str(p_json)
        files["c0_orientation_dimmed_svg"] = str(p_c0)

    return {**payload, "files": files}


def compare_run_variants(
    variants: list[dict],
    *,
    out_html_path: str | Path | None = None,
) -> dict:
    """Task 6.3 多方案并排指标对比与自包含 HTML 片段生成。"""
    _ensure_optiflow_summary()
    from optiflow.viz import compare_variants, render_comparison_html

    comp = compare_variants(variants)
    html_snippet = render_comparison_html(comp)
    out: dict = {**comp, "html": html_snippet}
    if out_html_path is not None:
        hp = Path(out_html_path)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(html_snippet, encoding="utf-8")
        out["html_path"] = str(hp)
    return out


if __name__ == "__main__":
    print(json.dumps({"core": "guangshu", "repo": str(REPO), "tools": str(TOOLS),
                      "python": sys.executable}, ensure_ascii=False))
