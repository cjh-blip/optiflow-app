"""光枢 · 图纸导入（原生窗口版）

为什么是这个形态：网页壳（pywebview / Edge 应用模式）在打包后接连失败——
pythonnet 初始化不了、页面取走了但脚本不执行。原生窗口把问题**从根上移掉**：
没有本地 HTTP、没有端口、没有浏览器、没有代理、没有 `--app` 策略，
一个进程、一个窗口、一套逻辑，逻辑仍然全部复用 core.py。

用法：
  python app_tk.py                                  # 开发态（需 --repo 指向解析器仓库）
  python app_tk.py --repo <dialux-compiler> --python <python.exe>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, ttk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _prescan_env():
    """在 import core **之前**把 --repo/--python 写进环境变量（core 在 import 时解析路径）。"""
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--repo" and i + 1 < len(argv):
            os.environ["GUANGSHU_REPO"] = argv[i + 1]
        elif a == "--python" and i + 1 < len(argv):
            os.environ["GUANGSHU_PY"] = argv[i + 1]
        elif a.startswith("--repo="):
            os.environ["GUANGSHU_REPO"] = a.split("=", 1)[1]
        elif a.startswith("--python="):
            os.environ["GUANGSHU_PY"] = a.split("=", 1)[1]


_prescan_env()
import core  # noqa: E402

WORK = core.WORK
BG = "#f7f8fa"
FG = "#0f172a"
MUTED = "#5b6472"
FONT = ("Microsoft YaHei UI", 10)
FONT_S = ("Microsoft YaHei UI", 9)
FONT_H = ("Microsoft YaHei UI", 11, "bold")


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.busy = False
        self.png_ref = None                     # 必须留引用，否则 Tk 会把图片回收
        WORK.mkdir(parents=True, exist_ok=True)
        self._build()

    # ── 界面 ──────────────────────────────────────────────
    def _build(self):
        r = self.root
        r.title("光枢 · 图纸导入")
        r.configure(bg=BG)
        r.geometry("1180x840")
        r.minsize(960, 700)

        pad = {"padx": 14, "pady": 6}
        head = tk.Frame(r, bg=BG)
        head.pack(fill="x", **pad)
        tk.Label(head, text="光枢 · 图纸导入", font=("Microsoft YaHei UI", 15, "bold"), bg=BG, fg=FG).pack(side="left")
        tk.Label(head, text="读两张 DXF，核对轮廓，出 DIALux 输入", font=FONT_S, bg=BG, fg=MUTED).pack(side="left", padx=12)

        # 输入区
        box = tk.LabelFrame(r, text=" 图纸与参数 ", font=FONT_S, bg=BG, fg=MUTED, bd=1, relief="solid")
        box.pack(fill="x", **pad)

        self.v_dxf = tk.StringVar()
        self.v_lum = tk.StringVar()
        self.v_pdf = tk.StringVar()
        self.v_h = tk.StringVar(value=str(core.DEFAULT_CEIL_H))

        self._row(box, "房间布局", self.v_dxf, 0)
        self._row(box, "灯具布置", self.v_lum, 1)
        self._row(box, "报告 PDF", self.v_pdf, 2)

        row = tk.Frame(box, bg=BG)
        row.grid(row=3, column=0, columnspan=3, sticky="w", padx=10, pady=(2, 10))
        tk.Label(row, text="净高（m）", font=FONT_S, bg=BG, fg=MUTED).pack(side="left")
        tk.Entry(row, textvariable=self.v_h, width=7, font=FONT).pack(side="left", padx=(6, 18))
        tk.Button(row, text="填入示例路径", font=FONT_S, command=self.fill_demo).pack(side="left")

        # 动作区
        act = tk.Frame(r, bg=BG)
        act.pack(fill="x", **pad)
        self.btn_all = tk.Button(act, text="一条龙（解析 + 核对 + 输入）", font=FONT_H,
                                 bg="#1d4ed8", fg="white", activebackground="#1e40af",
                                 relief="flat", padx=16, pady=8, command=self.do_all)
        self.btn_all.pack(side="left")
        for text, cmd in (("解析", self.do_parse), ("叠加核对", self.do_overlay), ("生成 DIALux 输入", self.do_inputs)):
            tk.Button(act, text=text, font=FONT, relief="flat", bg="#e7ebf0", padx=12, pady=8,
                      command=cmd).pack(side="left", padx=8)
        tk.Button(act, text="抽数出报告", font=FONT, relief="flat", bg="#e7ebf0", padx=12, pady=8,
                  command=self.do_report).pack(side="left", padx=8)

        self.status = tk.Label(r, text="就绪", font=FONT_S, bg=BG, fg=MUTED, anchor="w")
        self.status.pack(fill="x", padx=16)

        # 结果区：左摘要 / 右核对图
        body = tk.Frame(r, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=4)

        left = tk.Frame(body, bg=BG, width=380)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.sum = tk.LabelFrame(left, text=" 摘要 ", font=FONT_S, bg=BG, fg=MUTED, bd=1, relief="solid")
        self.sum.pack(fill="x")
        self.sum_body = tk.Label(self.sum, text="（点「一条龙」或「解析」）", font=FONT, bg=BG, fg=MUTED,
                                 justify="left", anchor="w")
        self.sum_body.pack(fill="x", padx=10, pady=8)

        self.chk = tk.LabelFrame(left, text=" 完整性检查 ", font=FONT_S, bg=BG, fg=MUTED, bd=1, relief="solid")
        self.chk.pack(fill="x", pady=(10, 0))
        self.chk_body = tk.Label(self.chk, text="—", font=FONT_S, bg=BG, fg=MUTED, justify="left", anchor="w")
        self.chk_body.pack(fill="x", padx=10, pady=8)

        self.out = tk.LabelFrame(left, text=" 产物 ", font=FONT_S, bg=BG, fg=MUTED, bd=1, relief="solid")
        self.out.pack(fill="x", pady=(10, 0))
        self.out_body = tk.Label(self.out, text="—", font=FONT_S, bg=BG, fg=MUTED, justify="left",
                                 anchor="w", wraplength=340)
        self.out_body.pack(fill="x", padx=10, pady=8)

        right = tk.LabelFrame(body, text=" 叠加核对（蓝=房间 / 橙=家具，压在图纸线条上，重合即对） ",
                              font=FONT_S, bg=BG, fg=MUTED, bd=1, relief="solid")
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.canvas = tk.Canvas(right, bg="white", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=6, pady=6)
        self.canvas.create_text(20, 20, anchor="nw", fill=MUTED, font=FONT_S,
                                text="核对图还没生成")
        self.canvas.bind("<Configure>", lambda e: self._redraw_png())

        self.png_path = None

    def _row(self, parent, label, var, r):
        tk.Label(parent, text=label, font=FONT_S, bg=BG, fg=MUTED, width=8, anchor="w") \
            .grid(row=r, column=0, sticky="w", padx=10, pady=5)
        tk.Entry(parent, textvariable=var, font=FONT).grid(row=r, column=1, sticky="we", pady=5)
        tk.Button(parent, text="浏览…", font=FONT_S, relief="flat", bg="#e7ebf0",
                  command=lambda v=var: self._pick(v)).grid(row=r, column=2, padx=10)
        parent.columnconfigure(1, weight=1)

    def _pick(self, var):
        p = filedialog.askopenfilename(filetypes=[("DXF / PDF", "*.dxf *.DXF *.pdf"), ("全部", "*.*")])
        if p:
            var.set(p)

    # ── 动作 ──────────────────────────────────────────────
    def fill_demo(self):
        s = core.sample_paths()
        if not s.get("ok"):
            return self.say("找不到示例图纸", "warn")
        self.v_dxf.set(s["dxf"])
        self.v_lum.set(s["dxf_lum"] or "")
        self.say("已填入示例路径")

    def do_parse(self):
        self._work("解析中…", lambda: self._parse_only())

    def do_overlay(self):
        self._work("解析并核对中…", lambda: self._parse_only(with_png=True))

    def do_inputs(self):
        self._work("解析并生成输入中…", lambda: self._parse_only(with_inputs=True))

    def do_all(self):
        self._work("一条龙进行中（解析 → 核对 → 生成输入）…", lambda: self._parse_only(with_png=True, with_inputs=True))

    def do_report(self):
        pdf = self.v_pdf.get().strip()
        if not pdf:
            return self.say("先填报告 PDF 路径", "warn")
        self._work("抽数中（大报告要等一两分钟）…", lambda: self._report(pdf))

    # ── 干活（一律在后台线程，界面不卡）────────────────────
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

    def _parse_only(self, with_png=False, with_inputs=False):
        dxf = self.v_dxf.get().strip()
        if not dxf:
            return self.say("先填布局图路径", "warn")
        lum = self.v_lum.get().strip() or None
        try:
            ceil_h = float(self.v_h.get().strip() or core.DEFAULT_CEIL_H)
        except ValueError:
            ceil_h = core.DEFAULT_CEIL_H

        p = core.run_parser(dxf, lum, WORK / "ir.json", ceil_h)
        if not p["ok"]:
            return self.say("解析失败：" + str(p.get("error"))[-200:], "warn")
        ir = json.loads(Path(p["ir_path"]).read_text(encoding="utf-8"))
        s = core.summarize(ir)
        self.root.after(0, lambda: self._show_summary(s))

        if with_png:
            png = core.make_overlay_png(dxf, p["ir_path"], WORK / "overlay.png", lum)
            if png.get("ok"):
                self.root.after(0, lambda: self._show_png(png["path"]))
            else:
                self.root.after(0, lambda: self.say("核对图生成失败：" + str(png.get("error"))[-160:], "warn"))

        if with_inputs:
            ins = core.make_inputs(p["ir_path"], WORK)
            self.root.after(0, lambda: self._show_inputs(ins))

        self.root.after(0, lambda: self.say("完成 · " + core.summary_line({**s, "ok": True}), "ok"))

    def _report(self, pdf):
        r = core.extract_report(pdf, WORK / "report.html", WORK / "report.json")
        if not r.get("ok"):
            return self.say("抽数失败：" + str(r.get("error"))[-200:], "warn")
        v = r.get("values") or {}
        line = (f"Ē {v.get('avg_lx', '—')} lx ／ U₀ {v.get('u0', '—')} ／ "
                f"LPD {v.get('lpd_w_m2', '—')} W/m² ／ 能耗 {v.get('energy_kwh_a', '—')} kWh/a ／ "
                f"灯具 {v.get('luminaire_count', '—')} 件")
        self.root.after(0, lambda: self.out_body.configure(
            text=line + "\n\n报告页：" + str(r.get("html"))))
        self.root.after(0, lambda: self.say("抽数完成 · " + line, "ok"))
        try:
            os.startfile(r["html"])                 # noqa: S606  顺手把报告页打开
        except Exception:
            pass

    # ── 显示 ──────────────────────────────────────────────
    def _show_summary(self, s):
        room, fur, lum = s["room"], s["furniture"], s["luminaires"]
        self.sum_body.configure(
            fg=FG,
            text=(f"房间轮廓    {room['points']} 点\n"
                  f"净面积      {room['area_m2']} m²\n"
                  f"外包尺寸    {' × '.join(str(v) for v in room.get('bbox_m') or [])} m\n"
                  f"净高        {room.get('ceiling_h_m') or '?'} m\n"
                  f"家具候选    {fur['count']} 件（采用 {fur['adopted']}，排除 {fur['excluded']} 件柜/架）\n"
                  f"灯位        {lum['total']} 个（线形 {lum['linear']} + 点 {lum['point']}）"))
        ok = sum(1 for c in s["checks"] if c["pass"])
        self.chk_body.configure(
            fg=("#15803d" if s["ok"] else "#b45309"),
            text=f"{ok}/{len(s['checks'])} 通过\n" + "\n".join(
                ("✓ " if c["pass"] else "✗ ") + c["name"] + "  " + str(c.get("detail", "")) for c in s["checks"]))

    def _show_inputs(self, ins):
        self.out_body.configure(text=(f"DIALux 输入（STF）：\n{ins.get('stf')}\n\n"
                                      f"家具模型：{ins.get('models')} 件\n目录：{ins.get('furniture_dir')}"))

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
        if k < 1:                                    # 只缩不放，保证清晰
            self.png_ref = self.png_ref.subsample(max(1, int(1 / k)), max(1, int(1 / k)))
        c.create_image(cw // 2, ch // 2, image=self.png_ref)

    def say(self, msg, kind="info"):
        color = {"ok": "#15803d", "warn": "#b45309"}.get(kind, MUTED)
        self.status.configure(text=msg, fg=color)
        print(msg, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo")
    ap.add_argument("--python")
    a, _ = ap.parse_known_args()
    if a.repo:
        core.REPO = Path(a.repo)
    if a.python:
        core.PY = a.python
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
