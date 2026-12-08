# -*- coding: utf-8 -*-
"""光枢 · 照明工作台（原生窗口）

一个窗口四个页签（ttk.Notebook）：

    指标  六项国标对标 —— report.metrics（平台口径，与 JS 侧逐格断言过）
    图纸  原单页整体并入 —— 解析 / 叠加核对 / 生成 DIALux 输入 / 一条龙 / 抽数出报告 ＋ 核对画布
    报告  七块 Markdown —— report.assemble（结果包）；PDF 抽数出的报告也落这页
    真机  DIALux UIA 五动作（建壳导入/布灯/家具/UGR/报表 PDF）—— dialux.real.*（仅 Windows 真跑）

视图层只认动作注册表 `optiflow.commands.call(...)`：

- 真机链四步由 `app_commands` 在壳侧登记（dialux.parse / overlay / inputs / one_shot），
  真机 UIA 五动作由 `app_real` 登记（dialux.real.*，进度走 set_step_sink 侧信道，契约不动），
  依赖方向 app → 平台 ✓；
- 「抽数出报告」用平台已有的 `report.assemble_from_pdf`，不重复登记；
- 指标 / 报告用 `report.metrics` / `report.assemble`。
  **解析配置不是动作参数**：`core.run_parser` 内部读 `tools/parse_config.json`。

过渡期口径如实标注：图纸页＝真机链 src/parser 的口径；已与平台 plan.summary 同图对照、逐字相同。

用法（开发态）：

    GUANGSHU_REPO=<dialux-compiler> GUANGSHU_OPTIFLOW=<optiflow 仓根> \\
      python3 app_tk.py [--repo R] [--python PY] [--optiflow P]

    python3 app_tk.py --smoke PKG CRIT DXF DXFLUM    # 无头三段自检（DXFLUM 可给空串）
    python3 app_tk.py --self-check                   # 只验依赖与动作表
    python3 app_tk.py --run-real import_stf --params-json '{"stf": "room.stf"}'
                                    # 真机动作直跑：STEP 打 stderr，stdout 回执 JSON

**验证状态**：self-check 动作全登记；smoke 三段全绿。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))            # 壳自己的 core / app_commands 必须排最前
                                         #（optiflow/src 里也有个 core：平台搬去的同名闭包，会撞）
RECENT_FILE = "recent.json"


def _prescan_env() -> None:
    """在 import core / app_commands **之前**把 --repo/--python/--optiflow 写进环境变量
    （core 在 import 时解析路径；optiflow 平台仓路径要在 ensure 前就位）。"""
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--repo" and i + 1 < len(argv):
            os.environ["GUANGSHU_REPO"] = argv[i + 1]
        elif a == "--python" and i + 1 < len(argv):
            os.environ["GUANGSHU_PY"] = argv[i + 1]
        elif a == "--optiflow" and i + 1 < len(argv):
            os.environ["GUANGSHU_OPTIFLOW"] = argv[i + 1]
        elif a.startswith("--repo="):
            os.environ["GUANGSHU_REPO"] = a.split("=", 1)[1]
        elif a.startswith("--python="):
            os.environ["GUANGSHU_PY"] = a.split("=", 1)[1]
        elif a.startswith("--optiflow="):
            os.environ["GUANGSHU_OPTIFLOW"] = a.split("=", 1)[1]


def ensure_optiflow() -> None:
    """让 optiflow 平台可 import：环境变量 → 同级候选目录 → 报错说清楚。

    打包版（后续 M5）把平台仓快照放包内时，同级候选天然命中。"""
    import importlib.util

    try:
        if importlib.util.find_spec("optiflow") is not None:
            return
    except (ModuleNotFoundError, ValueError):
        pass
    cands = [
        os.environ.get("GUANGSHU_OPTIFLOW"),
        str(HERE / "optiflow_repo"),       # 打包快照（与 Mac 件同名约定）
        str(HERE.parent / "optiflow"),
    ]
    for c in cands:
        if c and (Path(c) / "src" / "optiflow").is_dir():
            # append 而非 insert(0)：只为了让 optiflow 可 import，不抢同名模块（src/core）
            sys.path.append(str(Path(c) / "src"))
            return
    raise RuntimeError(
        "找不到 optiflow 平台仓（缺它就没有动作注册表与指标/报告口径）。"
        "设 GUANGSHU_OPTIFLOW 或传 --optiflow 指向仓根（含 src/optiflow 的目录）")


_prescan_env()
ensure_optiflow()

import core  # noqa: E402
import app_commands  # noqa: E401,E402,F401  触发真机链四步登记（dialux.*）
import app_real  # noqa: E401,E402,F401  触发真机 UIA 五动作登记（dialux.real.*）
from optiflow.commands import call as registry_call  # noqa: E402

WORK = core.WORK
# ── design.md §1 颜色 token（tkinter 命名空间，两壳一套数值 · 2026-11-02 琥珀暖轴）──
BG = "#f9f9f9"                    # background
FG = "#2d2d2d"                    # text
MUTED = "#666666"                 # text-muted
ACCENT = "#e8923c"                # primary（主按钮底、选中态）
ACCENT_DEEP = "#c9741f"           # primary-deep（浅底上的琥珀线条/图形、主按钮描边、聚焦环）
TINT = "#fff5eb"                  # primary-tint（摘要格底、选中底）
SURFACE = "#ffffff"               # surface（卡片、输入框底）
BORDER = "#e8e4de"                # border（卡片描边、分隔）
BORDER_STRONG = "#cfc8be"         # border-strong（可交互控件轮廓：按钮、输入框、图纸底图）
BTN_SECONDARY = "#f0ede7"         # btn-secondary（次级按钮底）
OK = "#2f7a4f"                    # ok（成功状态）
WARN = "#b4552d"                  # warn（警告状态）
ERROR = "#b4453a"                 # error（错误状态、必填星号）
FONT = ("Microsoft YaHei UI", 10)
FONT_S = ("Microsoft YaHei UI", 9)
FONT_H = ("Microsoft YaHei UI", 11, "bold")
FONT_T = ("Microsoft YaHei UI", 14, "bold")   # 页标题（比 FONT_H 高一级，否则头部无层级）


def _call(command_id: str, params: Dict[str, Any]) -> Any:
    """查表派发。视图层只认命令 id，不认 core 函数名。"""
    return registry_call(command_id, params)


def _enable_dpi_awareness() -> None:
    """高分屏感知（design.md §7）：必须在首个 tk.Tk() 之前调。
    不设感知＝Windows 对窗口做位图拉伸，高分屏文字发虚。
    SetProcessDpiAwareness 返回 HRESULT，失败时 Python 不抛异常，得判返回值。
    1 = PROCESS_SYSTEM_DPI_AWARE（全进程统一缩放，单窗口够用）；2 才是 Per-Monitor。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        if ctypes.windll.shcore.SetProcessDpiAwareness(1) == 0:   # S_OK
            return
    except (AttributeError, OSError):
        pass
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()                 # 旧系统 / 调用失败回退
    except (AttributeError, OSError):
        pass


def _ui_scale(root: tk.Tk) -> float:
    """Tk 按系统 DPI 缩放字号（winfo_fpixels('1i')/72），但 geometry 是设备像素。
    窗口尺寸、固定列宽、wraplength 必须乘同一系数，否则 150% 上「框没大、字大一圈」。"""
    try:
        return max(1.0, round(root.winfo_fpixels("1i") / 96.0, 2))
    except tk.TclError:
        return 1.0


def _recent_path() -> Path:
    return WORK / RECENT_FILE


def _load_recent() -> Dict[str, str]:
    try:
        return json.loads(_recent_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_recent(recent: Dict[str, str]) -> None:
    try:
        _recent_path().write_text(json.dumps(recent, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    except Exception:
        pass  # 存不下只是少了便利，不影响本次结果


class App:
    """一个窗口三页：指标 / 图纸（原单页）/ 报告。"""

    COLUMNS = ("指标", "实测值", "判据阈值", "判定", "出处")

    def __init__(self, root: tk.Tk):
        self.root = root
        self.busy = False
        self.png_ref = None                     # 必须留引用，否则 Tk 会把图片回收
        self.recent = _load_recent()
        self.paths: Dict[str, tk.StringVar] = {}
        for key in ("package", "criteria"):
            self.paths[key] = tk.StringVar(value=self._restore_path(key))
        self._report_markdown = ""
        self._report_note = ""
        self.ui_scale = _ui_scale(root)          # 100%=1.0，150%=1.5；geometry 不跟 DPI 走，得自己乘
        WORK.mkdir(parents=True, exist_ok=True)
        self._build()

    def _restore_path(self, key: str) -> str:
        """回填上次记住的路径——**只回填磁盘上还在的那个**。

        历史残留（如调试时期留下的 D:\tmp\nope.json）指向的文件早没了，盲信 recent.json
        会让「判据表」一开机就顶着一个死路径。回填不了就留空，并把死条目从内存里的
        recent 摘掉（下次 _save_recent 落盘时也就不再写回）。"""
        value = str(self.recent.get(key) or "").strip()
        if not value:
            return ""
        try:
            if Path(value).exists():
                return value
        except OSError:                     # 非法路径字符等：按“不存在”处理
            pass
        self.recent.pop(key, None)
        return ""

    # ── 骨架 ──────────────────────────────────────────────
    def _build(self):
        r = self.root
        r.title("光枢 · 照明工作台")
        r.configure(bg=BG)
        s = self.ui_scale
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        w = min(int(round(1180 * s)), max(960, sw - 48))
        h = min(int(round(860 * s)), max(700, sh - 96))
        r.geometry(f"{w}x{h}")
        r.minsize(min(int(round(960 * s)), w), min(int(round(700 * s)), h))

        pad = {"padx": 12, "pady": 8}
        head = tk.Frame(r, bg=BG)
        head.pack(fill="x", **pad)
        tk.Label(head, text="光枢 · 照明工作台", font=FONT_T,
                 bg=BG, fg=FG).pack(side="left")
        tk.Label(head, text="指标 · 图纸 · 报告 · 真机 —— 一个窗口走完",
                 font=FONT_S, bg=BG, fg=MUTED).pack(side="left", padx=12)

        self.status = tk.Label(r, text="就绪", font=FONT_S, bg=BG, fg=MUTED, anchor="w")
        self.status.pack(fill="x", padx=16, pady=(0, 4))

        self.nb = ttk.Notebook(r)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.real_busy = False
        self.real_cancelled = False
        self._build_metrics_tab()
        self._build_plan_tab()
        self._build_report_tab()
        self._build_real_tab()
        self.nb.select(self.tab_plan)          # 首屏就是「导入图纸」，不是指标页

    # ── 通用小件（指标/报告页的粘贴路径行）─────────────────
    def _path_row(self, parent, key: str, label: str, required: bool) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=label, width=10).pack(side="left")
        entry = ttk.Entry(row, textvariable=self.paths[key])
        entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        entry.bind("<Return>", lambda _e: self._remember(key))
        ttk.Button(row, text="粘贴", width=6,
                   command=lambda: self._paste(key)).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="选…", width=6,
                   command=lambda: self._pick(key)).pack(side="left")
        ttk.Label(row, text="必填" if required else "可空", width=6,
                  foreground=ERROR if required else MUTED).pack(side="left", padx=(6, 0))

    def _paste(self, key: str) -> None:
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            self.status.configure(text=f"{key}：剪贴板里没有文本（远程会话可直接在输入框里粘）")
            return
        self.paths[key].set(text.strip().strip('"'))

    # ── 内置国标判据下拉（队列 C 2026-10-17）──────────────
    def _build_criteria_template_row(self, parent) -> None:
        """判据槽旁的下拉：选中后仍以“判据表路径”进链，下游（读指标/出报告）零改动。
        模板随包在 `<BUNDLE>/criteria/*.json`；目录不存在（旧安装）就不建这行，不挡路。
        """
        import json as _json
        tpl_dir = core.BUNDLE / "criteria"
        self.criteria_templates: List[Tuple[str, str]] = []   # [(label, path)]
        try:
            for f in sorted(tpl_dir.glob("*.json")):
                try:
                    doc = _json.loads(f.read_text(encoding="utf-8"))
                    first = next(iter((doc.get("scenes") or {}).values()), {}) or {}
                    self.criteria_templates.append((first.get("label") or f.name, str(f)))
                except Exception:
                    continue        # 单个坏文件不挡整个清单
        except OSError:
            return
        if not self.criteria_templates:
            return
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="内置标准", width=10).pack(side="left")
        self.criteria_tpl_var = tk.StringVar(value="")
        box = ttk.Combobox(row, textvariable=self.criteria_tpl_var, state="readonly",
                           values=[lbl for lbl, _ in self.criteria_templates])
        box.pack(side="left", fill="x", expand=True, padx=(0, 6))
        box.bind("<<ComboboxSelected>>", self._apply_criteria_template)
        # 两入口不打架：手动改路径时下拉回到占位
        self.paths["criteria"].trace_add(
            "write", lambda *_: self._sync_criteria_template_box())

    def _apply_criteria_template(self, _event=None) -> None:
        idx = self.criteria_tpl_var.get()
        for label, path in self.criteria_templates:
            if label == idx:
                self.paths["criteria"].set(path)
                self.say(f"判据表：已选内置标准「{label}」（报告页也用它）", "ok")
                return

    def _sync_criteria_template_box(self) -> None:
        cur = self.paths["criteria"].get().strip()
        sel = self.criteria_tpl_var.get()
        # 只在「有选中且路径已不匹配」时复位（含手清空字段）；复位会再触发本 trace，
        # 此时 sel 已空、条件不再命中，天然收敛。
        if sel and cur != dict(self.criteria_templates).get(sel, ""):
            self.criteria_tpl_var.set("")
        self._remember("criteria")

    def _pick(self, key: str) -> None:
        exts = [("JSON", "*.json"), ("DXF", "*.dxf"), ("全部", "*.*")]
        chosen = filedialog.askopenfilename(filetypes=exts)
        if chosen:
            self.paths[key].set(chosen)
            self._remember(key)

    def _remember(self, key: str) -> None:
        value = self.paths[key].get().strip()
        if value:
            self.recent[key] = value
            _save_recent(self.recent)

    def say(self, msg, kind="info"):
        color = {"ok": OK, "warn": WARN}.get(kind, MUTED)
        # 状态栏只给两行：长错误回去看日志与产物区，不能把窗口挤成报错墙
        text = " / ".join(str(msg).splitlines()[:2])
        if len(text) > 160:
            text = text[:157] + "…"
        self.status.configure(text=text, fg=color)
        print(msg, flush=True)

    # ── 指标页（report.metrics）──────────────────────────
    def _build_metrics_tab(self):
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text=" 指标 ")
        self._path_row(tab, "package", "结果包", True)
        self._path_row(tab, "criteria", "判据表", False)
        self._build_criteria_template_row(tab)
        mrow = ttk.Frame(tab)
        mrow.pack(anchor="w", pady=6)
        ttk.Button(mrow, text="读六项指标", command=self.run_metrics).pack(side="left")
        ttk.Button(mrow, text="国标入库…", command=self.do_criteria_ingest).pack(
            side="left", padx=(10, 0))

        self.metrics_tree = ttk.Treeview(tab, columns=self.COLUMNS, show="headings", height=8)
        for col, width in zip(self.COLUMNS, (150, 110, 130, 90, 210)):
            self.metrics_tree.heading(col, text=col)
            self.metrics_tree.column(col, width=width, anchor="w")
        self.metrics_tree.pack(fill="both", expand=True)
        self.metrics_note = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.metrics_note, foreground=MUTED).pack(anchor="w",
                                                                               pady=(4, 0))

        # 选灯反推小块（2026-10-16 入口①：面积＋目标照度 → plan.light_backcalc 查表派发）
        bc = ttk.Frame(tab)
        bc.pack(fill="x", pady=(10, 0))
        ttk.Label(bc, text="选灯反推").pack(side="left")
        self.bc_vars: Dict[str, tk.StringVar] = {}
        for key, label, width in (("area", "面积 ㎡", 7), ("lux", "目标照度 lx", 7),
                                  ("lpd", "LPD 上限", 7), ("count", "灯数", 5)):
            ttk.Label(bc, text=label).pack(side="left", padx=(8, 2))
            var = tk.StringVar()
            ttk.Entry(bc, textvariable=var, width=width).pack(side="left")
            self.bc_vars[key] = var
        ttk.Button(bc, text="反推", command=self.run_backcalc).pack(side="left", padx=8)
        self.bc_note = tk.StringVar(value="不排灯位、不推荐型号；LPD 上限与灯数可空")
        ttk.Label(tab, textvariable=self.bc_note, foreground=MUTED, wraplength=560).pack(
            anchor="w", pady=(4, 0))

    def run_metrics(self) -> Dict[str, Any]:
        pkg = self.paths["package"].get().strip()
        crit = self.paths["criteria"].get().strip() or None
        if not pkg:
            self.say("结果包是必填的：粘一条路径再运行", "warn")
            return {}
        try:
            result = _call("report.metrics", {"package": pkg, "criteria": crit})
        except Exception as exc:
            self.metrics_tree.delete(*self.metrics_tree.get_children())
            self.metrics_note.set("")
            self.say(f"读指标失败：{exc}", "warn")
            return {}
        self.metrics_tree.delete(*self.metrics_tree.get_children())
        for row in result["rows"]:
            self.metrics_tree.insert("", "end",
                                     values=(row["label"], row["valueText"], row["threshold"],
                                             row["verdict"], row["source"] or "—"))
        self._remember("package")
        if crit:
            self._remember("criteria")
        unverified = [r["label"] for r in result["rows"] if r["value"] is None]
        self.metrics_note.set(f"{result['count']} 项已读出" +
                              (f"；未取证：{'、'.join(unverified)}" if unverified else ""))
        self.say("指标已读出（数值只从结果包取，缺的写「未取证」）", "ok")
        return result

    def run_backcalc(self) -> None:
        """选灯反推：查表派发 plan.light_backcalc（与面板、CLI、AI 调用同一条路）。"""
        try:
            area = float(self.bc_vars["area"].get().strip())
            lux = float(self.bc_vars["lux"].get().strip())
        except ValueError:
            self.say("选灯反推：面积与目标照度要填数字", "warn")
            return
        params: Dict[str, Any] = {"area_m2": area, "target_lux": lux}
        for key, name in (("lpd", "lpd_cap"), ("count", "count")):
            raw = self.bc_vars[key].get().strip()
            if not raw:
                continue
            try:
                params[name] = int(raw) if name == "count" else float(raw)
            except ValueError:
                self.say(f"选灯反推：{name} 不是数字（{raw}）", "warn")
                return
        try:
            r = _call("plan.light_backcalc", params)
        except Exception as exc:
            self.bc_note.set("")
            self.say(f"选灯反推失败：{exc}", "warn")
            return
        used = r.get("params_used") or {}
        bits = [f"需 Φ {r.get('total_flux_lm')} lm（CU {used.get('cu')} × MF {used.get('mf')}）"]
        budget = r.get("power_budget_w")
        bits.append(f"功率天花板 {budget} W" if budget is not None else "功率天花板：未给 LPD 上限")
        pl = r.get("per_lamp")
        if pl and pl.get("flux_lm") is not None:
            bits.append(f"单灯 ≥{pl['flux_lm']} lm" +
                        (f"／≤ {pl['power_w']} W" if pl.get("power_w") is not None else ""))
        self.bc_note.set(" ｜ ".join(bits))
        self.say("选灯反推完成（口径 plan.light_backcalc；不排灯位、不推荐型号）", "ok")

    # ── 图纸页（＝他们的原单页整体并入；基准页＝首页三步卡片区）──────
    def _build_plan_tab(self):
        tab = tk.Frame(self.nb, bg=BG)
        self.nb.add(tab, text=" 图纸 ")
        self.tab_plan = tab

        pad = {"padx": 12, "pady": 4}
        box = tk.LabelFrame(tab, text=" 图纸与参数 ", font=FONT_S, bg=SURFACE, fg=MUTED,
                            bd=0, relief="flat", highlightthickness=1,
                            highlightbackground=BORDER, highlightcolor=BORDER)
        box.pack(fill="x", **pad)

        self.v_dxf = tk.StringVar()
        self.v_lum = tk.StringVar()
        self.v_pdf = tk.StringVar()
        self.v_h = tk.StringVar(value=str(core.DEFAULT_CEIL_H))

        self._row(box, "房间布局", self.v_dxf, 0)
        self._row(box, "灯具布置", self.v_lum, 1)
        self._row(box, "DIALux 报告 PDF", self.v_pdf, 2)

        row = tk.Frame(box, bg=SURFACE)
        row.grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(3, 8))
        tk.Label(row, text="净高（m）", font=FONT_S, bg=SURFACE, fg=MUTED).pack(side="left")
        tk.Entry(row, textvariable=self.v_h, width=7, font=FONT, bg=SURFACE, fg=FG,
                 bd=0, relief="flat", highlightthickness=1,
                 highlightbackground=BORDER_STRONG,
                 highlightcolor=ACCENT_DEEP).pack(side="left", padx=(8, 16))
        tk.Button(row, text="填入示例路径", font=FONT_S, bd=0, relief="flat",
                  bg=BTN_SECONDARY, fg=FG, highlightthickness=1,
                  highlightbackground=BORDER_STRONG, highlightcolor=ACCENT_DEEP,
                  command=self.fill_demo).pack(side="left")

        # 解析器仓库：GUI 里直接换仓，改完立刻生效（走 core.set_repo 重绑 REPO，不用重启、
        # 也不用先设环境变量）。预填＝当前解析出来的那个路径，下面一行就地显示结果或人话错误。
        self.v_repo = tk.StringVar(value=str(core.REPO))
        rrow = tk.Frame(box, bg=SURFACE)
        rrow.grid(row=4, column=0, columnspan=4, sticky="we", padx=12, pady=(0, 2))
        tk.Label(rrow, text="解析器仓库", font=FONT_S, bg=SURFACE, fg=MUTED, width=8,
                 anchor="w").pack(side="left")
        repo_entry = tk.Entry(rrow, textvariable=self.v_repo, font=FONT, bg=SURFACE, fg=FG,
                              bd=0, relief="flat", highlightthickness=1,
                              highlightbackground=BORDER_STRONG, highlightcolor=ACCENT_DEEP)
        repo_entry.pack(side="left", fill="x", expand=True)
        repo_entry.bind("<Return>", self._apply_repo)       # 回车即生效
        repo_entry.bind("<FocusOut>", self._apply_repo)     # 改完点别处也算数
        tk.Button(rrow, text="浏览…", font=FONT_S, bd=0, relief="flat", bg=BTN_SECONDARY,
                  fg=FG, highlightthickness=1, highlightbackground=BORDER_STRONG,
                  highlightcolor=ACCENT_DEEP, command=self._pick_repo).pack(side="left", padx=(8, 0))

        self.repo_note = tk.Label(box, font=FONT_S, bg=SURFACE, anchor="w",
                                  justify="left", wraplength=int(round(760 * self.ui_scale)))
        self.repo_note.grid(row=5, column=0, columnspan=4, sticky="we", padx=12, pady=(0, 8))
        self._repo_note_refresh()

        act = tk.Frame(tab, bg=BG)
        act.pack(fill="x", **pad)
        # macOS 的 aqua 主题会忽略 tk.Button 的 bg：白字落在白底上等于隐形。按窗口系统分支配色。
        aqua = self.root.tk.call("tk", "windowingsystem") == "aqua"
        accent = ({"bg": BG, "fg": ACCENT_DEEP} if aqua else {"bg": ACCENT, "fg": FG})
        self.btn_all = tk.Button(act, text="一条龙（解析 + 核对 + 输入）", font=FONT_H,
                                 activebackground=ACCENT_DEEP, relief="flat", padx=16, pady=8,
                                 command=self.do_all, **accent)
        self.btn_all.pack(side="left", padx=(0, 16))
        for text, cmd in (("解析", self.do_parse), ("叠加核对", self.do_overlay),
                          ("生成 DIALux 输入", self.do_inputs)):
            tk.Button(act, text=text, font=FONT, bd=0, relief="flat", bg=BTN_SECONDARY,
                      fg=FG, highlightthickness=1, highlightbackground=BORDER_STRONG,
                      highlightcolor=ACCENT_DEEP, padx=12, pady=10,
                      command=cmd).pack(side="left", padx=(0, 8))
        for text, cmd in (("抽数出报告", self.do_report),
                          ("一键选灯", self.do_lamp_pick),
                          ("打交付包", self.do_delivery)):
            tk.Button(act, text=text, font=FONT, bd=0, relief="flat", bg=BTN_SECONDARY,
                      fg=FG, highlightthickness=1, highlightbackground=BORDER_STRONG,
                      highlightcolor=ACCENT_DEEP, padx=12, pady=10,
                      command=cmd).pack(side="left", padx=(0, 8))

        # 过渡期口径如实标注
        tk.Label(tab, text="本页口径＝真机链 src/parser；已与平台 plan.summary 同图对照逐字相同",
                 font=FONT_S, bg=BG, fg=MUTED, anchor="w").pack(fill="x", padx=12)

        # 结果区：左摘要 / 右核对图
        body = tk.Frame(tab, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=4)

        left = tk.Frame(body, bg=BG, width=int(round(380 * self.ui_scale)))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.sum = tk.LabelFrame(left, text=" 摘要 ", font=FONT_S, bg=SURFACE, fg=MUTED,
                                 bd=0, relief="flat", highlightthickness=1,
                                 highlightbackground=BORDER, highlightcolor=BORDER)
        self.sum.pack(fill="x")
        self.sum_body = tk.Label(self.sum, text="（点「一条龙」或「解析」）", font=FONT,
                                 bg=SURFACE, fg=MUTED, justify="left", anchor="w")
        self.sum_body.pack(fill="x", padx=12, pady=8)

        self.chk = tk.LabelFrame(left, text=" 完整性检查 ", font=FONT_S, bg=SURFACE, fg=MUTED,
                                 bd=0, relief="flat", highlightthickness=1,
                                 highlightbackground=BORDER, highlightcolor=BORDER)
        self.chk.pack(fill="x", pady=(8, 0))
        self.chk_body = tk.Label(self.chk, text="—", font=FONT_S, bg=SURFACE, fg=MUTED,
                                 justify="left", anchor="w")
        self.chk_body.pack(fill="x", padx=12, pady=8)

        self.out = tk.LabelFrame(left, text=" 产物 ", font=FONT_S, bg=SURFACE, fg=MUTED,
                                 bd=0, relief="flat", highlightthickness=1,
                                 highlightbackground=BORDER, highlightcolor=BORDER)
        self.out.pack(fill="x", pady=(8, 0))
        self.out_body = tk.Label(self.out, text="—", font=FONT_S, bg=SURFACE, fg=MUTED,
                                 justify="left", anchor="w",
                                 wraplength=int(round(340 * self.ui_scale)))
        self.out_body.pack(fill="x", padx=12, pady=8)

        right = tk.LabelFrame(body, text=" 叠加核对 ", font=FONT_S, bg=SURFACE, fg=MUTED,
                              bd=0, relief="flat", highlightthickness=1,
                              highlightbackground=BORDER, highlightcolor=BORDER)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.canvas = tk.Canvas(right, bg=SURFACE, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        self.canvas.create_text(20, 20, anchor="nw", fill=MUTED, font=FONT_S,
                                text="核对图还没生成\n点上方「叠加核对」后这里显示叠加图")
        tk.Label(right, text="蓝＝房间 ／ 橙＝家具，压在图纸线条上，重合即对",
                 font=FONT_S, bg=SURFACE, fg=MUTED, anchor="w").pack(
                     fill="x", padx=8, pady=(0, 8))
        self.canvas.bind("<Configure>", lambda e: self._redraw_png())
        self.png_path: Optional[str] = None

    def _row(self, parent, label, var, r):
        tk.Label(parent, text=label, font=FONT_S, bg=SURFACE, fg=MUTED, width=8, anchor="w") \
            .grid(row=r, column=0, sticky="w", padx=12, pady=4)
        tk.Entry(parent, textvariable=var, font=FONT, bg=SURFACE, fg=FG, bd=0, relief="flat",
                 highlightthickness=1, highlightbackground=BORDER_STRONG,
                 highlightcolor=ACCENT_DEEP).grid(row=r, column=1, sticky="we", pady=4)
        tk.Button(parent, text="粘贴", font=FONT_S, bd=0, relief="flat", bg=BTN_SECONDARY,
                  fg=FG, highlightthickness=1, highlightbackground=BORDER_STRONG,
                  highlightcolor=ACCENT_DEEP,
                  command=lambda v=var: self._paste_row(v)).grid(row=r, column=2, padx=(8, 4))
        tk.Button(parent, text="浏览…", font=FONT_S, bd=0, relief="flat", bg=BTN_SECONDARY,
                  fg=FG, highlightthickness=1, highlightbackground=BORDER_STRONG,
                  highlightcolor=ACCENT_DEEP,
                  command=lambda v=var: self._pick_row(v)).grid(row=r, column=3, padx=(0, 8))
        parent.columnconfigure(1, weight=1)

    def _paste_row(self, var):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            return self.say("剪贴板里没有文本", "warn")
        var.set(text.strip().strip('"'))

    def _pick_row(self, var):
        p = filedialog.askopenfilename(
            filetypes=[("DXF / PDF", "*.dxf *.DXF *.pdf"), ("全部", "*.*")])
        if p:
            var.set(p)

    # ── 解析器仓库（D4：GUI 里换仓，改完立刻生效）─────────────
    def _pick_repo(self):
        opts = {"title": "选解析器仓库根（含 src/main.py 的 dialux-compiler 检出）"}
        if Path(core.REPO).is_dir():
            opts["initialdir"] = str(core.REPO)
        chosen = filedialog.askdirectory(**opts)
        if chosen:
            self.v_repo.set(chosen)
            self._apply_repo()

    def _apply_repo(self, _event=None) -> bool:
        """把输入框里的路径交给 core.set_repo 重绑 REPO；成功/失败都在这行里说清楚。"""
        raw = self.v_repo.get().strip()
        try:
            same = os.path.normcase(os.path.abspath(raw)) == \
                   os.path.normcase(os.path.abspath(str(core.REPO)))
        except (OSError, ValueError):
            same = False
        if same and (core.REPO / "src" / "main.py").is_file():
            return True                                   # 没改就别刷屏（FocusOut 会反复触发）
        try:
            resolved = core.set_repo(raw)
        except ValueError as exc:
            self._repo_note_refresh(f"解析器仓库没改：{exc}", "warn")
            self.say(f"解析器仓库不可用：{exc}", "warn")
            return False
        self.v_repo.set(str(resolved))
        self._repo_note_refresh(f"解析器仓库已切换：{resolved}（立即生效，无需重启）", "ok")
        self.say(f"解析器仓库已切换：{resolved}", "ok")
        return True

    def _repo_note_refresh(self, msg: str = "", kind: str = "info") -> None:
        if msg:
            self.repo_note.configure(text=msg, fg={"ok": OK, "warn": ERROR}.get(kind, MUTED))
        elif (core.REPO / "src" / "main.py").is_file():
            self.repo_note.configure(text=f"当前解析器：{core.REPO}", fg=MUTED)
        else:
            self.repo_note.configure(
                text=f"当前解析器：{core.REPO}（缺 src/main.py —— 解析会失败；"
                     f"在上面填仓库根，或设 GUANGSHU_REPO / 传 --repo）",
                fg=ERROR)

    # ── 图纸页动作（一律查表派发 dialux.*）─────────────────
    def fill_demo(self):
        s = core.sample_paths()
        if not s.get("ok"):
            return self.say("找不到示例图纸", "warn")
        self.v_dxf.set(s["dxf"])
        self.v_lum.set(s["dxf_lum"] or "")
        self.say("已填入示例路径")

    def do_parse(self):
        self._work("解析中…", lambda: self._parse_steps())

    def do_overlay(self):
        self._work("解析并核对中…", lambda: self._parse_steps(with_png=True))

    def do_inputs(self):
        self._work("解析并生成输入中…", lambda: self._parse_steps(with_inputs=True))

    def do_all(self):
        self._work("一条龙进行中（解析 → 核对 → 生成输入）…",
                   lambda: self._parse_steps(with_png=True, with_inputs=True))

    def do_report(self):
        pdf = self.v_pdf.get().strip()
        if not pdf:
            return self.say("先填 DIALux 报告 PDF 路径", "warn")
        self._work("抽数中（大报告要等一两分钟）…", lambda: self._pdf_report(pdf))

    def do_lamp_pick(self):
        ir = getattr(self, "last_ir", None)
        if not ir or not Path(ir).exists():
            return self.say("先点「解析」生成 IR，再选灯", "warn")
        self._work("选灯中…", lambda: self._lamp_pick(ir))

    def _lamp_pick(self, ir: str) -> None:
        import lamp_pick

        r = lamp_pick.pick(ir_path=ir, criteria={"E_avg": 300})
        if not r.get("ok"):
            raise RuntimeError(r.get("error") or "选灯失败")
        out = WORK / "lamp_pick.json"
        out.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        first = r["luminaires"][0]
        self.root.after(0, lambda: self.say(
            f"选灯：{first['name']} × {first['count']}（{first['room_area_m2']} m² × "
            f"{first['target_lux']} lx）→ {out}", "ok"))

    def do_delivery(self):
        job = filedialog.askdirectory(title="选这次设计的产物目录")
        if not job:
            return
        self._work("打包中…", lambda: self._delivery(job))

    def _delivery(self, job: str) -> None:
        import delivery

        out = WORK / f"交付_{Path(job).name}.zip"
        r = delivery.make_delivery(job_dir=job, out_zip=str(out))
        if not r.get("ok"):
            raise RuntimeError(r.get("error") or "打包失败")
        self.root.after(0, lambda: self.say(
            f"交付包：{r['zip_path']}（{len(r['entries'])} 项）", "ok"))

    def do_criteria_ingest(self):
        pdf = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf"), ("全部", "*.*")])
        if not pdf:
            return
        self._work("国标入库中…", lambda: self._criteria_ingest(pdf))

    def _criteria_ingest(self, pdf: str) -> None:
        import criteria_lib

        lib_dir = WORK / "criteria_lib"
        r = criteria_lib.ingest_pdf(pdf, str(lib_dir))
        if not r.get("ok"):
            raise RuntimeError(r.get("error") or "国标入库失败")
        self.root.after(0, lambda: self.say(
            f"国标入库 {r['clauses']} 条（库共 {r['total']} 条）→ {lib_dir}", "ok"))

    def _work(self, msg, fn):
        if self.busy:
            return
        self.busy = True
        self.say(msg)
        self.btn_all.configure(state="disabled")

        def run():
            try:
                fn()
            except Exception:
                err = traceback.format_exc()
                self.root.after(0, lambda: self.say("出错：" + err.strip().splitlines()[-1], "warn"))
                print(err, flush=True)
            finally:
                self.busy = False
                self.root.after(0, lambda: self.btn_all.configure(state="normal"))

        threading.Thread(target=run, daemon=True).start()

    def _parse_steps(self, with_png: bool = False, with_inputs: bool = False) -> Dict[str, Any]:
        """解析（＋可选核对图 / DIALux 输入）。视图只拼参数，活全在注册表里。"""
        dxf = self.v_dxf.get().strip()
        if not dxf:
            self.say("先填布局图路径", "warn")
            return {}
        lum = self.v_lum.get().strip() or None
        ceil_h: Any = self.v_h.get().strip() or None

        res = _call("dialux.parse", {"dxf": dxf, "dxf_lum": lum,
                                     "out": str(WORK / "ir.json"), "ceil_h": ceil_h})
        self.last_ir = res["ir_path"]
        s = res["summary"]
        self.root.after(0, lambda: self._show_summary(s))

        if with_png:
            ov = _call("dialux.overlay", {"dxf": dxf, "ir": res["ir_path"],
                                          "out": str(WORK / "overlay.png"), "dxf_lum": lum})
            self.root.after(0, lambda: self._show_png(ov["path"]))

        if with_inputs:
            ins = _call("dialux.inputs", {"ir": res["ir_path"], "out_dir": str(WORK)})
            self.root.after(0, lambda: self._show_inputs(ins))

        st = res.get("state", {})
        line = (f"房间 {st.get('room_points')} 点 / {st.get('area_m2')} m² / "
                f"家具 {st.get('furniture')} / 灯位 {st.get('luminaires')} / "
                f"检查 {st.get('checks_passed')}/{st.get('checks_total')}")
        self.root.after(0, lambda: self.say("完成 · " + line, "ok"))
        return res

    def _pdf_report(self, pdf: str) -> None:
        """抽数出报告：走平台 report.assemble_from_pdf，结果落到「报告」页；
        顺手把结果包落盘 package.json 并填入指标页（缺陷 1 修复：打通 PDF ↔ json 两页）。"""
        res = _call("report.assemble_from_pdf", {"report_pdf": pdf})
        md = res.get("markdown") or ""
        if not md.strip():
            raise RuntimeError("抽数结果为空（markdown 无内容）")
        # 层高来源只有壳知道（IR 的 `_meta.ceil_h_source`）：平台那条 PDF 通道不该知道
        # 解析器状态，所以在这一处把它补进结果包的 meta，报告才印得出「层高未提供」那句。
        # IR 里没有这枚键就**不补**——报告层「无旗标不印假设」的规矩靠这个不补成立。
        pkg = res.get("package")
        if isinstance(pkg, dict):
            ir_path = getattr(self, "last_ir", None)
            ir_meta = {}
            if ir_path:
                try:
                    ir_meta = (json.loads(Path(ir_path).read_text(encoding="utf-8"))
                               .get("_meta") or {})
                except (OSError, ValueError, AttributeError):
                    ir_meta = {}
            source = ir_meta.get("ceil_h_source") if isinstance(ir_meta, dict) else None
            if isinstance(source, str) and source:
                meta = pkg.get("meta")
                if not isinstance(meta, dict):
                    meta = {}
                    pkg["meta"] = meta
                meta["ceil_h_source"] = source
        pkg_path = ""
        if isinstance(res.get("package"), dict):
            try:
                WORK.mkdir(parents=True, exist_ok=True)
                pkg_path = str(WORK / "package.json")
                Path(pkg_path).write_text(
                    json.dumps(res["package"], ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8")
                self.paths["package"].set(pkg_path)
                self._remember("package")
            except OSError as exc:
                err = str(exc)
                pkg_path = ""
                self.root.after(0, lambda err=err: self.say(f"结果包落盘失败：{err}", "warn"))
        missing = res.get("package_missing") or []
        note = (f"来源：DIALux 报表抽数 · {pdf}"
                + (f"（未取到：{'、'.join(missing)}）" if missing else ""))
        self.root.after(0, lambda: self.show_report_markdown(md, note))
        suffix = f" · 结果包已存 {pkg_path}" if pkg_path else ""
        self.root.after(0, lambda: self.say(f"抽数出报告完成 · {len(md)} 字符{suffix}", "ok"))

    # ── 报告页（report.assemble；PDF 抽数结果也落这页）──────
    def _build_report_tab(self):
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text=" 报告 ")
        ttk.Label(tab, text="复用「指标」页的结果包与判据表；图纸页「抽数出报告」的结果也显示在这里").pack(
            anchor="w")
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=6)
        ttk.Button(row, text="生成七块报告", command=self.run_report).pack(side="left")
        ttk.Button(row, text="保存到产出目录", command=self.save_report).pack(side="left", padx=8)
        ttk.Button(row, text="打包交付", command=self.pack_delivery).pack(side="left", padx=8)
        self.report_note = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.report_note, foreground=MUTED).pack(anchor="w")
        self.report_text = tk.Text(tab, wrap="word", height=22)
        self.report_text.pack(fill="both", expand=True, pady=(4, 0))

    def run_report(self) -> str:
        pkg = self.paths["package"].get().strip()
        crit = self.paths["criteria"].get().strip() or None
        if not pkg:
            self.say("先给结果包路径（在「指标」页粘也行）", "warn")
            return ""
        try:
            result = _call("report.assemble", {"package": pkg, "criteria": crit})
        except Exception as exc:
            self._report_markdown = ""
            self.report_text.delete("1.0", "end")
            self.say(f"生成失败：{exc}", "warn")
            return ""
        blocks = self._count_blocks(result["markdown"])
        self.show_report_markdown(result["markdown"],
                                  f"来源：结果包组报告 · {blocks} 块 · {result['chars']} 字符")
        self._remember("package")
        if crit:
            self._remember("criteria")
        self.say(f"报告已生成（{result['chars']} 字符，{blocks} 块）", "ok")
        return self._report_markdown

    def show_report_markdown(self, md: str, note: str) -> None:
        self._report_markdown = md
        self._report_note = note
        self.report_note.set(note)
        self.report_text.delete("1.0", "end")
        self.report_text.insert("end", md)
        self.nb.select(2)                        # 报告页（指标=0 / 图纸=1 / 报告=2）

    @staticmethod
    def _count_blocks(md: str) -> int:
        return md.count("\n## ") + (1 if md.startswith("## ") else 0)

    def save_report(self) -> str:
        if not self._report_markdown:
            self.say("还没有报告可存：先点「生成七块报告」或图纸页「抽数出报告」", "warn")
            return ""
        out = WORK / "照明设计报告.md"
        out.write_text(self._report_markdown, encoding="utf-8")
        self.say(f"已保存：{out}", "ok")
        return str(out)

    def pack_delivery(self) -> None:
        """打包交付：报告 md + 结果包 json + 交接摘要 → zip；可选附 DIALux 工程与报表 PDF。
        对标测评「报告生成」完整方案压缩包（工程 + 仿真 PDF + 设计说明 + 交接摘要）。"""
        import zipfile
        import datetime
        md = self._report_markdown
        if not md:
            self.say("还没有报告可存：先点「生成七块报告」或图纸页「抽数出报告」", "warn")
            return
        pkg = None
        raw = self.paths["package"].get().strip()
        if raw:
            p = Path(raw)
            if p.exists():
                try:
                    pkg = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    pkg = None
        evo = filedialog.askopenfilename(
            title="选 DIALux 工程文件（可取消）",
            filetypes=[("DIALux 工程", "*.evo *.dialux"), ("所有文件", "*.*")])
        pdf = filedialog.askopenfilename(
            title="选 DIALux 仿真报告 PDF（可取消）",
            filetypes=[("PDF", "*.pdf"), ("所有文件", "*.*")])
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        out_zip = WORK / f"交付包_{stamp}.zip"
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("照明设计说明.md", md)
            z.writestr("交接摘要.md", self._handoff_summary(pkg))
            if pkg:
                z.writestr("结果包.json", json.dumps(pkg, ensure_ascii=False, indent=2))
            if evo:
                z.write(evo, "DIALux工程" + Path(evo).suffix)
            if pdf:
                z.write(pdf, "DIALux仿真报告.pdf")
        self.say(f"交付包已生成：{out_zip}", "ok")

    def _handoff_summary(self, pkg) -> str:
        """交接摘要：关键指标（判据对照）＋ 灯具清单 ＋ 交接说明。"""
        import datetime
        lines = ["# 交接摘要", "", f"- 生成时间：{datetime.datetime.now():%Y-%m-%d %H:%M}", ""]
        if pkg is not None:
            try:
                rows = _call("report.metrics", {"package": pkg})["rows"]
                lines += ["## 关键指标", ""]
                for r in rows:
                    lines.append(
                        f"- {r['label']}：{r['valueText']}（判据 {r['threshold'] or '未设'}，{r['verdict'] or '—'}）")
                lines.append("")
            except Exception as exc:
                lines += ["## 关键指标", "", f"读取失败：{exc}", ""]
            lums = pkg.get("luminaires") or []
            if lums:
                lines += ["## 灯具清单", ""]
                for lu in lums:
                    name = lu.get("manufacturer") or ""
                    if lu.get("sku"):
                        name = f"{name} {lu['sku']}".strip()
                    elif lu.get("model"):
                        name = f"{name} {lu['model']}".strip()
                    lines.append(f"- {name or '未知型号'} × {lu.get('count') or '?'}（{lu.get('power_w') or '?'} W）")
                lines.append("")
        lines += ["## 交接说明", "",
                  "- DIALux 工程文件：双击可在 DIALux evo 打开，几何、灯具、计算点均已就位。",
                  "- 仿真报告 PDF：DIALux 导出的原始报告，数值以包内「照明设计说明.md」抽数为准。",
                  "- 结果包.json：抽数原始数据，「指标」页可再读六项。",
                  "- 达标结论见「照明设计说明.md」判定列；未取证项已在指标页标注。", ""]
        return "\n".join(lines)

    # ── 图纸页显示 ────────────────────────────────────────
    # 这两条检查天生可以是 0（图纸上就没有家具 / 灯具），0 不等于画错。
    # 只在**显示层**把 ✗ 换成中性 ○ 并补一句提示；plan_summary 里的 pass/fail 语义不动。
    OPTIONAL_CHECKS = {
        "识别到家具": "本图无家具，正常",
        "识别到灯位": "本图无灯具图，正常",
    }

    def _check_line(self, c) -> str:
        """一条检查 → 一行文字。可选检查计数为 0 时用 ○（中性），其余照旧 ✓/✗。"""
        name = c["name"]
        detail = str(c.get("detail", ""))
        hint = self.OPTIONAL_CHECKS.get(name)
        if hint and not c["pass"] and self._check_count_is_zero(detail):
            return f"○ {name}  {detail}（{hint}）"
        return ("✓ " if c["pass"] else "✗ ") + name + "  " + detail

    @staticmethod
    def _check_count_is_zero(detail: str) -> bool:
        """检查详情里的计数是不是 0：'候选 0 件' / '0 盏'。取不到数就当非 0（不误报中性）。"""
        nums = re.findall(r"\d+", detail)
        return bool(nums) and all(float(n) == 0 for n in nums[:1])

    def _show_summary(self, s):
        room, fur, lum = s["room"], s["furniture"], s["luminaires"]
        # 房间总数与合计面积来自 core.summarize 的 room_count / area_total_m2
        # （＝plan_summary 的 rooms，与右侧检查同一数据源），界面不在这里算几何。
        n_rooms = s.get("room_count")
        area_total = s.get("area_total_m2")
        total_line = ("房间数      ?（合计 ? m²）" if n_rooms is None or area_total is None
                      else f"房间数      {n_rooms} 间（合计 {area_total} m²）")
        self.sum_body.configure(
            fg=FG,
            text=(f"{total_line}\n"
                  f"房间轮廓    {room['points']} 点\n"
                  f"净面积      {room['area_m2']} m²（主房）\n"
                  f"外包尺寸    {' × '.join(str(v) for v in room.get('bbox_m') or [])} m\n"
                  f"净高        {room.get('ceiling_h_m') or '?'} m\n"
                  f"家具候选    {fur['count']} 件（采用 {fur['adopted']}，排除 {fur['excluded']} 件柜/架）\n"
                  f"灯位        {lum['total']} 个（线形 {lum['linear']} + 点 {lum['point']}）"))
        ok = sum(1 for c in s["checks"] if c["pass"])
        self.chk_body.configure(
            fg=(OK if s["ok"] else WARN),
            text=f"{ok}/{len(s['checks'])} 通过\n" +
                 "\n".join(self._check_line(c) for c in s["checks"]))

    def _show_inputs(self, ins):
        self.out_body.configure(text=(f"DIALux 输入（STF）：\n{ins.get('stf')}\n\n"
                                      f"家具模型：{ins.get('models')} 件\n"
                                      f"目录：{ins.get('furniture_dir')}"))

    def _show_png(self, path):
        self.png_path = path
        self._redraw_png()

    def _redraw_png(self):
        if not self.png_path or not Path(self.png_path).exists():
            return
        try:
            self.png_ref = tk.PhotoImage(file=str(self.png_path))
        except Exception:
            return
        c = self.canvas
        c.delete("all")
        cw, ch = max(c.winfo_width(), 200), max(c.winfo_height(), 200)
        iw, ih = self.png_ref.width(), self.png_ref.height()
        k = min(cw / iw, ch / ih)
        if k < 1:                                # 只缩不放，保证清晰
            self.png_ref = self.png_ref.subsample(max(1, int(1 / k)), max(1, int(1 / k)))
        c.create_image(cw // 2, ch // 2, image=self.png_ref)


    # ── 真机页（dialux.real.* 五动作，仅 Windows 真跑）──────
    def _build_real_tab(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text=" 真机 ")

        self.real_vars: Dict[str, tk.StringVar] = {}
        for key, label, hint in (
            ("stf", "STF 路径", "建壳必填"),
            ("ies", "IES 路径", "布灯必填"),
            ("grid", "网格", "如 4×4，空=自动"),
            ("ugr", "UGR 点", "x,y,z，空=复用"),
            ("pdf", "报表 PDF", "导出目标"),
            ("furniture", "家具 JSON", "IR 记录"),
        ):
            row = ttk.Frame(tab)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=10).pack(side="left")
            var = tk.StringVar()
            self.real_vars[key] = var
            ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True, padx=(0, 6))
            ttk.Button(row, text="粘贴", width=6,
                       command=lambda v=var: self._paste_row(v)).pack(side="left", padx=(0, 4))
            ttk.Label(row, text=hint, width=15, foreground=MUTED).pack(side="left")

        # ── 选灯 → 送灯（v0.5）：面积/照度/灯数 → 候选 → 送进 DIALux ──
        sel = ttk.LabelFrame(tab, text="选灯 → 送灯（按面积与目标照度挑灯具，再送进 DIALux）",
                             padding=6)
        sel.pack(fill="x", pady=(6, 4))
        srow = ttk.Frame(sel)
        srow.pack(fill="x", pady=2)
        self.sel_vars: Dict[str, tk.StringVar] = {}
        for key, label, width in (("area", "面积 ㎡", 10), ("lux", "目标 lx", 10),
                                  ("cct", "色温 K", 10), ("count", "灯数", 10)):
            ttk.Label(srow, text=label).pack(side="left")
            var = tk.StringVar()
            self.sel_vars[key] = var
            ttk.Entry(srow, textvariable=var, width=width).pack(side="left", padx=(4, 16))
        ttk.Button(srow, text="选灯", command=self._do_select_luminaire).pack(side="left")
        self.btn_send = ttk.Button(srow, text="送灯", command=self._do_send_luminaire,
                                   state="disabled")
        self.btn_send.pack(side="left", padx=(6, 0))

        self.lst_candidates = tk.Listbox(sel, height=5, font=("Menlo", 9),
                                         exportselection=False)
        self.lst_candidates.pack(fill="x", pady=(4, 2))
        self.lst_candidates.bind("<<ListboxSelect>>", lambda e: self._on_candidate_pick())
        self.sel_candidates: List[Dict[str, Any]] = []
        self.sel_state: Dict[str, Any] = {}
        self.sel_note = tk.StringVar(value="先填面积/目标照度/灯数，再点「选灯」。色温可空。")
        ttk.Label(sel, textvariable=self.sel_note, foreground=MUTED,
                  wraplength=640).pack(anchor="w")

        btns = ttk.Frame(tab)
        btns.pack(fill="x", pady=(8, 4))
        self.real_btns: List[ttk.Button] = []
        for text, action in (("建壳导入", "import_stf"), ("布灯", "place_luminaires"),
                             ("放家具", "place_furniture"), ("UGR", "ugr"),
                             ("报表 PDF", "export_report")):
            b = ttk.Button(btns, text=text, command=lambda a=action: self.real_action(a))
            b.pack(side="left", padx=(0, 6))
            self.real_btns.append(b)
        # 送灯也是真机动作：繁忙锁与禁用/恢复跟着同一批按钮走
        self.real_btns.append(self.btn_send)
        self.real_cancel_btn = ttk.Button(btns, text="取消", command=self.real_cancel,
                                          state="disabled")
        self.real_cancel_btn.pack(side="left", padx=(12, 0))

        self.real_progress = ttk.Progressbar(tab, maximum=100)
        self.real_progress.pack(fill="x", pady=(4, 4))
        self.real_log = tk.Text(tab, height=10, state="disabled",
                                font=("Menlo", 9), bg=FG, fg=BG)
        self.real_log.pack(fill="both", expand=True)
        self.real_note = tk.StringVar(
            value="仅 Windows 真跑 DIALux（UIA）；非 Windows 点按钮拿人话说明，离线链不受影响。"
                  "取消＝杀驱动进程树，DIALux 内是半成品（如实代价，不回滚）。")
        ttk.Label(tab, textvariable=self.real_note, foreground=MUTED,
                  wraplength=640).pack(anchor="w", pady=(4, 0))

    def _real_log_line(self, text: str) -> None:
        self.real_log.configure(state="normal")
        self.real_log.insert("end", text + "\n")
        self.real_log.see("end")
        self.real_log.configure(state="disabled")

    def _do_select_luminaire(self) -> None:
        """面积＋目标照度＋灯数 → plan.select_luminaire → 候选列表。"""
        area = self.sel_vars["area"].get().strip()
        lux = self.sel_vars["lux"].get().strip()
        count = self.sel_vars["count"].get().strip()
        cct = self.sel_vars["cct"].get().strip()
        if not (area and lux and count):
            return self.say("选灯需要面积、目标照度、灯数三项", "warn")
        params: Dict[str, Any] = {"area_m2": float(area), "target_lux": float(lux),
                                  "count": int(count)}
        if cct:
            params["cct_k"] = int(cct)
        self.say("选灯中…")
        try:
            res = _call("plan.select_luminaire", params)
        except Exception as exc:  # noqa: BLE001 - 壳负责把人话给用户
            self.lst_candidates.delete(0, "end")
            self.sel_candidates = []
            self.btn_send.configure(state="disabled")
            self.sel_note.set(f"选灯失败：{exc}")
            return self.say(f"选灯失败：{exc}", "warn")

        self.sel_candidates = list(res.get("candidates") or [])
        self.sel_state = dict(res.get("state") or {})
        self.lst_candidates.delete(0, "end")
        for c in self.sel_candidates:
            gap = "—" if c.get("gap") is None else "%.0f" % float(c["gap"])
            self.lst_candidates.insert(
                "end", "%-44s %5sW %6sK 差%s lm" % (
                    str(c.get("file") or "")[:44],
                    c.get("power_w") if c.get("power_w") is not None else "?",
                    c.get("cct_k") if c.get("cct_k") is not None else "?",
                    gap))
        self.btn_send.configure(state="normal" if self.sel_candidates else "disabled")
        note = "候选 %d 款（索引 %s 条，单灯目标 %s lm）" % (
            len(self.sel_candidates), self.sel_state.get("index_size"),
            self.sel_state.get("per_lamp_flux_lm"))
        if self.sel_candidates and self.sel_candidates[0].get("note"):
            note += "｜" + str(self.sel_candidates[0]["note"])
        self.sel_note.set(note)
        self.say("选灯完成：%d 款候选" % len(self.sel_candidates), "ok")

    def _on_candidate_pick(self) -> None:
        picked = bool(self.lst_candidates.curselection())
        self.btn_send.configure(state="normal" if picked else "disabled")

    def _do_send_luminaire(self) -> None:
        """选中候选 → dialux.real.send_luminaire（真机动作，走同一把繁忙锁）。"""
        picked = self.lst_candidates.curselection()
        if not picked:
            return self.say("先在候选列表里选一款", "warn")
        if self.real_busy or self.busy:
            return self.say("有任务在跑（先等它结束或点取消）", "warn")
        # 陈旧检查：界面面积与候选来源不一致 → 候选作废，要求重选（Review Focus ⑤）
        cur_area = self.sel_vars["area"].get().strip()
        src_area = self.sel_state.get("area_m2")
        try:
            stale = (bool(cur_area) and src_area is not None
                     and abs(float(cur_area) - float(src_area)) > 1e-6)
        except ValueError:
            stale = False
        if stale:
            self.btn_send.configure(state="disabled")
            self.lst_candidates.delete(0, "end")
            self.sel_candidates = []
            self.say("面积已改，候选作废：请重新点「选灯」", "warn")
            return

        cand = self.sel_candidates[picked[0]]
        self.real_busy = True
        self.real_cancelled = False
        for b in self.real_btns:
            b.configure(state="disabled")
        self.real_cancel_btn.configure(state="normal")
        self._real_log_line("▶ dialux.real.send_luminaire  %s" % (cand.get("file"),))
        self.say("送灯进行中…")

        def run() -> None:
            try:
                res = _call("dialux.real.send_luminaire", {"luminaire": cand})
                self.root.after(0, self._on_real_ok, "send_luminaire", res)
            except Exception as exc:  # noqa: BLE001
                print(traceback.format_exc(), flush=True)
                self.root.after(0, self._on_real_fail, "send_luminaire", str(exc))

        threading.Thread(target=run, daemon=True).start()

    def _real_params(self, action: str) -> Tuple[Dict[str, Any], str]:
        """参数行 → 动作参数；空/格式错给修复口径，不发车。"""
        v = {k: var.get().strip() for k, var in self.real_vars.items()}
        if action == "import_stf":
            if not v["stf"]:
                return {}, "先填 STF 路径（图纸页「生成 DIALux 输入」的产物）"
            return {"stf": v["stf"]}, ""
        if action == "place_luminaires":
            if not v["ies"]:
                return {}, "先填 IES 路径（需合规会员厂商文件，paywall 挡板会报）"
            params: Dict[str, Any] = {"ies": v["ies"]}
            grid = v["grid"].lower().replace("×", "x")
            if grid:
                parts = grid.split("x")
                try:
                    params["count_x"], params["count_y"] = int(parts[0]), int(parts[1])
                except (ValueError, IndexError):
                    return {}, "网格格式应如 4×4（或留空＝DIALux 按空间自动）"
            return params, ""
        if action == "place_furniture":
            if not v["furniture"]:
                return {}, "先填家具记录 JSON（IR：含 id/bbox/height_m）"
            try:
                furniture = json.loads(v["furniture"])
            except ValueError as exc:
                return {}, f"家具 JSON 不合法：{exc}"
            if not isinstance(furniture, dict):
                return {}, "家具 JSON 必须是对象（含 id/bbox/height_m）"
            return {"furniture": furniture}, ""
        if action == "ugr":
            if not v["ugr"]:
                return {}, ""                      # 空＝复用工程计算点
            try:
                point = [float(x) for x in v["ugr"].replace("，", ",").split(",")]
            except ValueError:
                return {}, "UGR 点格式应如 4.785,5.5,1.2（或留空＝复用计算点）"
            if len(point) != 3:
                return {}, "UGR 点要三个数：x,y,z"
            return {"point": point}, ""
        if action == "export_report":
            if not v["pdf"]:
                return {}, "先填报表 PDF 输出路径（绝对路径）"
            return {"pdf": v["pdf"]}, ""
        return {}, f"未知真机动作：{action}"

    def real_action(self, action: str) -> None:
        if self.real_busy or self.busy:
            return self.say("有任务在跑（先等它结束或点取消）", "warn")
        params, err = self._real_params(action)
        if err:
            return self.say(err, "warn")
        self.real_busy = True
        self.real_cancelled = False
        for b in self.real_btns:
            b.configure(state="disabled")
        self.real_cancel_btn.configure(state="normal")
        self.real_progress.configure(value=0)
        self._real_log_line("▶ dialux.real.%s  %s" %
                            (action, json.dumps(params, ensure_ascii=False)[:160]))
        self.say(f"真机动作 {action} 进行中…")

        # STEP 侧信道：handler 里的 core.run_real 回调 → 主线程（Tk 只在主线程动）
        app_real.set_step_sink(lambda ev: self.root.after(0, self._on_real_step, ev))

        def run():
            try:
                res = _call(f"dialux.real.{action}", params)
                self.root.after(0, self._on_real_ok, action, res)
            except Exception as exc:
                print(traceback.format_exc(), flush=True)   # 全栈留控制台排障
                self.root.after(0, self._on_real_fail, action, str(exc))

        threading.Thread(target=run, daemon=True).start()

    def _on_real_step(self, ev: Dict[str, Any]) -> None:
        try:
            self.real_progress.configure(value=float(ev.get("progress") or 0))
        except (TypeError, tk.TclError):
            pass
        mark = "OK" if ev.get("ok") else "✗"
        detail = f"（{ev.get('detail')}）" if ev.get("detail") else ""
        self._real_log_line(f"  {float(ev.get('progress') or 0):5.1f}%  "
                            f"{ev.get('title') or ev.get('name')} {mark}{detail}")

    def _real_finish(self) -> None:
        app_real.set_step_sink(None)
        self.real_busy = False
        for b in self.real_btns:
            b.configure(state="normal")
        self.real_cancel_btn.configure(state="disabled")

    def _on_real_ok(self, action: str, res: Dict[str, Any]) -> None:
        self._real_finish()
        state = json.dumps(res.get("state") or {}, ensure_ascii=False)
        self._real_log_line(f"✓ {action} 完成  state={state}")
        self.say(f"真机动作 {action} 完成", "ok")

    def _on_real_fail(self, action: str, err: str) -> None:
        self._real_finish()
        if self.real_cancelled:
            self._real_log_line(f"✗ 已停止（点过取消）：{err}")
            self.say("已停止：DIALux 内是半成品（取消的如实代价，不回滚）", "warn")
        else:
            self._real_log_line(f"✗ {action} 失败：{err}")
            self.say(f"{action} 失败：{(err.splitlines() or ['?'])[-1][:160]}", "warn")

    def real_cancel(self) -> None:
        if not self.real_busy:
            return
        if app_real.cancel_active():
            self.real_cancelled = True
            self.say("已请求停止（杀驱动进程树）…", "warn")
        else:
            self.say("没有正在跑的真机进程可停", "warn")


# ------------------------------------------------------------------ 无头自检
def smoke(pkg: str, criteria: Optional[str], dxf: str, dxf_lum: Optional[str]) -> int:
    """不开可见窗口，把三段各跑一遍（指标 / 图纸[parse＋overlay] / 报告）。"""
    root = tk.Tk()
    root.withdraw()
    app = App(root)
    app.paths["package"].set(pkg)
    app.paths["criteria"].set(criteria or "")
    app.v_dxf.set(dxf)
    app.v_lum.set(dxf_lum or "")

    errors: List[str] = []
    metrics: Dict[str, Any] = {}
    plan: Dict[str, Any] = {}
    markdown = ""
    try:
        metrics = app.run_metrics()
    except Exception as exc:
        errors.append(f"metrics: {exc}")
    try:
        plan = app._parse_steps(with_png=True)
    except Exception as exc:
        errors.append(f"plan: {exc}")
    try:
        markdown = app.run_report()
    except Exception as exc:
        errors.append(f"report: {exc}")
    root.destroy()

    rows = metrics.get("rows", []) if metrics else []
    st = (plan.get("state") or {}) if plan else {}
    png = WORK / "overlay.png"
    payload = {
        "ok": (len(rows) == 6 and bool(plan) and len(markdown) > 200 and not errors),
        "metrics_rows": len(rows),
        "metrics_first": (rows[0]["valueText"] if rows else None),
        "plan": {k: st.get(k) for k in ("room_points", "area_m2", "furniture",
                                        "luminaires", "checks_passed", "checks_total")},
        "overlay_png": png.exists(),
        "report_chars": len(markdown),
        "errors": errors,
        "work": str(WORK),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["ok"] else 1


def self_check() -> int:
    from optiflow.commands import list_commands

    ids = [c["id"] for c in list_commands()]
    need = ["report.metrics", "report.assemble", "report.assemble_from_pdf",
            "dialux.parse", "dialux.overlay", "dialux.inputs", "dialux.one_shot",
            "dialux.real.import_stf", "dialux.real.place_luminaires",
            "dialux.real.place_furniture", "dialux.real.ugr", "dialux.real.export_report"]
    missing = [i for i in need if i not in ids]
    payload = {"ok": not missing, "missing": missing, "count": len(ids),
               "python": sys.version.split()[0],
               "frozen": bool(getattr(sys, "frozen", False))}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["ok"] else 1


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python app_tk.py",
                                 description="光枢 · 照明工作台")
    ap.add_argument("--repo", help="dialux-compiler 仓路径（同 GUANGSHU_REPO）")
    ap.add_argument("--python", help="子进程解释器（同 GUANGSHU_PY）")
    ap.add_argument("--optiflow", help="optiflow 平台仓根（同 GUANGSHU_OPTIFLOW）")
    ap.add_argument("--smoke", nargs=4, metavar=("PKG", "CRIT", "DXF", "DXFLUM"),
                    help="无头三段自检（CRIT/DXFLUM 可给空串）")
    ap.add_argument("--self-check", action="store_true", help="只验依赖与动作表")
    ap.add_argument("--run-real", metavar="ACTION",
                    help="真机动作直跑（短名：import_stf / place_luminaires / place_furniture / "
                         "ugr / export_report）：STEP 打 stderr，stdout 回执 JSON")
    ap.add_argument("--params-json", default="{}", help="与 --run-real 配套的参数（JSON 对象）")
    args = ap.parse_args(argv)

    if args.self_check:
        return self_check()
    if args.run_real:
        try:
            params = json.loads(args.params_json or "{}")
            if not isinstance(params, dict):
                raise ValueError("参数必须是 JSON 对象")
        except ValueError as exc:
            print(json.dumps({"ok": False, "action": args.run_real,
                              "err": f"--params-json 不是合法 JSON 对象：{exc}"},
                             ensure_ascii=False))
            return 1
        app_real.set_step_sink(
            lambda ev: print("STEP " + json.dumps(ev, ensure_ascii=False),
                             file=sys.stderr, flush=True))
        try:
            res = _call(f"dialux.real.{args.run_real}", params)
        except Exception as exc:
            print(json.dumps({"ok": False, "action": args.run_real, "err": str(exc)},
                             ensure_ascii=False))
            return 1
        print(json.dumps({"ok": True, "action": args.run_real, "result": res},
                         ensure_ascii=False))
        return 0
    if args.smoke:
        pkg, crit, dxf, dxf_lum = args.smoke
        return smoke(pkg, crit or None, dxf, dxf_lum or None)

    _enable_dpi_awareness()
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
