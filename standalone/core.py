"""光枢核心（Hana 无关）：解析 → 校验 → 生成输入 → 抽数出报告。

只有这一份逻辑，两种壳都调它：
- Hana App（开发/自用形态）
- 独立版（交付形态，standalone/app.py）

依赖：本机 Python 3.11+、ezdxf（解析器要）、PyMuPDF 或 pypdf（读报告）。
路径规矩：解析器仓库可用环境变量 GUANGSHU_REPO 覆盖，默认下面这个。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE / "tools"                     # 本包自带的工具副本（与 App 那份同源）

# ── 路径参数化（Mac 点名的打包前置）─────────────────────────────────
# 解析优先级：**CLI 参数 > 环境变量 > 内置默认**。
# CLI 入口（app.py）在 import 本模块**之前**把参数写进环境变量，所以这里读到的是最终值。
# 打包版（PyInstaller）下 sys.executable 是 exe 本体，不能当解释器用 → 先找同目录的 python.exe，
# 再退到 PATH 上的 python；若集成了解析器，把 GUANGSHU_REPO 指向包内目录即可。
DEFAULT_REPO = r"D:\dev\dialux-compiler"


def _resolve_repo() -> Path:
    return Path(os.environ.get("GUANGSHU_REPO") or DEFAULT_REPO)


def _resolve_python() -> str:
    env = os.environ.get("GUANGSHU_PY")
    if env:
        return env
    if getattr(sys, "frozen", False):
        for cand in (Path(sys.executable).with_name("python.exe"),
                     Path(sys.executable).parent / "runtime" / "python.exe"):
            if cand.exists():
                return str(cand)
        return "python"                      # 交给 PATH
    return sys.executable                    # 开发态：就用自己这个解释器


REPO = _resolve_repo()
PY = _resolve_python()
CONFIG = TOOLS / "parse_config.json"
DEFAULT_CEIL_H = 4.0
PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
POISON_KEYS = ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONNOUSERSITE")

# 范围裁剪：本链「只做桌子 + 白板」，排除 9 件柜/架（依据见 App 侧 plan.mjs 注释）
EXCLUDED_LINEARC = {"001", "002", "003", "006", "012", "014", "016", "018", "021"}


def child_env() -> dict:
    """显式构造子进程环境：剥掉代理与 PYTHON* 污染，写入解释器自己的搜索路径。
    （真机实测：宿主做了 Python 隔离时，ezdxf 会报 ModuleNotFoundError）
    打包版可用 GUANGSHU_NO_ENV_INJECT=1 跳过路径注入（包内不需要改 PYTHONPATH）。"""
    env = {k: v for k, v in os.environ.items() if k not in PROXY_KEYS + POISON_KEYS}
    if os.environ.get("GUANGSHU_NO_ENV_INJECT") == "1":
        return env
    prefix = Path(PY).parent if getattr(sys, "frozen", False) else Path(sys.executable).parent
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


def _run(args, timeout=900) -> dict:
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=child_env(), timeout=timeout)
    return {"code": p.returncode, "out": p.stdout or "", "err": p.stderr or ""}


# ── ① 识别：跑解析器 ──────────────────────────────────────────────
def run_parser(dxf: str, dxf_lum: str | None, out_json: Path, ceil_h: float = DEFAULT_CEIL_H) -> dict:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    cfg["default_ceil_h"] = float(ceil_h or DEFAULT_CEIL_H)
    cfg_path = out_json.with_name(out_json.stem + "_cfg.json")
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    main_py = REPO / "src" / "main.py"
    if not main_py.exists():
        return {"ok": False,
                "error": f"找不到解析器入口：{main_py}。\n"
                         f"请用 --repo 或环境变量 GUANGSHU_REPO 指向 dialux-compiler 仓库"}
    args = [PY, str(main_py), "--dwg", dxf]
    if dxf_lum:
        args += ["--dwg-lighting", dxf_lum]
    args += ["--config", str(cfg_path), "--out", str(out_json), "--format", "ir"]
    r = _run(args)
    if not out_json.exists():
        return {"ok": False, "error": (r["err"] or "解析器未产出 IR").strip()[-500:]}
    return {"ok": True, "ir_path": str(out_json)}


# ── ② 校验：摘要 + 六项检查 ────────────────────────────────────────
def polygon_area(poly) -> float:
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i][0], poly[i][1]
        x2, y2 = poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def room_of(ir: dict) -> dict | None:
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    for s in spaces:
        if s.get("luminaires"):
            return s
    return max(spaces, key=lambda s: len(s.get("polygon") or []), default=None)


def summarize(ir: dict) -> dict:
    spaces = (ir.get("storeys") or [{}])[0].get("spaces") or []
    furniture = [s for s in spaces if str(s.get("name", "")).startswith("家具_")]
    room = room_of(ir) or {}
    poly = [(float(p[0] or 0), float(p[1] or 0)) for p in (room.get("polygon") or [])]
    lamps = room.get("luminaires") or []
    linear = sum(1 for x in lamps if x.get("kind") == "linear")
    point = sum(1 for x in lamps if x.get("kind") == "point")
    area = polygon_area(poly) if len(poly) >= 3 else 0.0
    xs = [p[0] for p in poly] or [0.0]
    ys = [p[1] for p in poly] or [0.0]
    closed = len(poly) > 2 and abs(poly[0][0] - poly[-1][0]) < 1e-6 and abs(poly[0][1] - poly[-1][1]) < 1e-6

    def short(n):
        m = re.search(r"LINEARC_(\d+)", str(n or ""))
        return m.group(1) if m else ""

    excluded = [s for s in furniture if short(s.get("name")) in EXCLUDED_LINEARC]
    checks = [
        {"name": "有楼层与空间", "pass": bool(ir.get("storeys")) and bool(spaces),
         "detail": f"storeys={len(ir.get('storeys') or [])}, spaces={len(spaces)}"},
        {"name": "房间轮廓点 ≥ 3", "pass": len(poly) >= 3, "detail": f"{len(poly)} 点"},
        {"name": "轮廓闭合（首尾重合）", "pass": closed, "detail": "是" if closed else "否"},
        {"name": "面积 > 0", "pass": area > 0, "detail": f"{area:.3f} m²"},
        {"name": "识别到家具", "pass": len(furniture) > 0, "detail": f"{len(furniture)} 件候选"},
        {"name": "识别到灯位", "pass": len(lamps) > 0, "detail": f"{len(lamps)} 个（线形 {linear} + 点 {point}）"},
    ]
    return {
        "ok": all(c["pass"] for c in checks),
        "room": {"name": room.get("name"), "points": len(poly), "area_m2": round(area, 3),
                 "bbox_m": [round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)],
                 "ceiling_h_m": (lamps[0].get("z") if lamps else None)},
        "furniture": {"count": len(furniture), "adopted": len(furniture) - len(excluded),
                      "excluded": len(excluded), "excluded_ids": sorted(short(s.get("name")) for s in excluded),
                      "names": [str(s.get("name")) for s in furniture]},
        "luminaires": {"total": len(lamps), "linear": linear, "point": point},
        "checks": checks,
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
        linear = r.get("kind") == "linear"
        shape = (f"RECT-{RECT_W_MM:.1f}x{RECT_H_MM:.1f}-{i}" if linear else f"CIRCLE-r{CIRCLE_R_CM}-{i}")
        L += [f"Lum{i+1}={shape}",
              f"Lum{i+1}.Pos={_f3(r['x'])} {_f3(r['y'])} {_f3(r.get('z') or ceil_h)}",
              f"Lum{i+1}.Rot=0 0 0"]
    L += ["NrStruct=0", f"NrLums={len(lamps)}", "NrFurns=0"]
    return "\n".join(L) + "\n"


def make_inputs(ir_path: str, out_dir: Path) -> dict:
    """出 STF + 家具模型 + 合并网格 + 落位计划（复用已验证的两个生成器）"""
    out_dir.mkdir(parents=True, exist_ok=True)
    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    room = room_of(ir) or {}
    stf = build_stf(room.get("name"), [(p[0], p[1]) for p in room.get("polygon") or []],
                    (room.get("luminaires") or [{}])[0].get("z") or DEFAULT_CEIL_H,
                    [{"kind": l.get("kind"), "x": l.get("x"), "y": l.get("y"), "z": l.get("z")}
                     for l in room.get("luminaires") or []])
    stf_path = out_dir / "room.stf"
    stf_path.write_text(stf, encoding="utf-8")

    furn_dir = out_dir / "furniture"
    furn_dir.mkdir(parents=True, exist_ok=True)
    r1 = _run([PY, str(TOOLS / "make_all_furniture.py"), ir_path, str(furn_dir)])
    r2 = _run([PY, str(TOOLS / "make_combined_mesh.py"), ir_path, str(furn_dir / "combined.3ds")])
    manifest = None
    mp = furn_dir / "cad_items_manifest.json"
    if mp.exists():
        manifest = json.loads(mp.read_text(encoding="utf-8"))
    return {"ok": r1["code"] == 0 and r2["code"] == 0, "stf": str(stf_path),
            "models": len(manifest.get("items", [])) if manifest else 0,
            "furniture_dir": str(furn_dir), "placement": str(mp) if mp.exists() else None,
            "error": (r1["err"] or r2["err"]).strip()[-300:] if (r1["code"] or r2["code"]) else None}


def make_overlay(dxf: str, ir_path: str, out_svg: Path, dxf_lum: str | None = None) -> dict:
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    args = [PY, str(TOOLS / "overlay.py"), "--dxf", dxf, "--ir", ir_path, "--out", str(out_svg)]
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
def extract_report(pdf: str, out_html: Path, out_json: Path) -> dict:
    out_html.parent.mkdir(parents=True, exist_ok=True)
    r = _run([PY, str(TOOLS / "report.py"), "--pdf", pdf,
              "--out-html", str(out_html), "--out-json", str(out_json)])
    if not out_json.exists():
        return {"ok": False, "error": (r["err"] or r["out"] or "抽数失败").strip()[-400:]}
    return {"ok": True, "html": str(out_html), "values": json.loads(out_json.read_text(encoding="utf-8"))}


# ── 一条龙（不碰界面的部分全自动）────────────────────────────────
def run_all(dxf: str, dxf_lum: str | None, pdf: str | None, work: Path, ceil_h: float = DEFAULT_CEIL_H) -> dict:
    work.mkdir(parents=True, exist_ok=True)
    p = run_parser(dxf, dxf_lum, work / "ir.json", ceil_h)
    if not p["ok"]:
        return {"ok": False, "step": "解析", **p}
    ir = json.loads(Path(p["ir_path"]).read_text(encoding="utf-8"))
    res = {"ok": True, "summary": summarize(ir)}
    ov = make_overlay(dxf, p["ir_path"], work / "overlay.svg", dxf_lum)
    res["overlay"] = {"ok": ov["ok"], "path": ov.get("path"), "stats": ov.get("stats")}
    ins = make_inputs(p["ir_path"], work)
    res["inputs"] = ins
    if pdf:
        rep = extract_report(pdf, work / "report.html", work / "report.json")
        res["report"] = {"ok": rep["ok"], "html": rep.get("html"), "values": rep.get("values")}
    res["ok"] = all(res[k].get("ok", False) for k in ("overlay", "inputs") if k in res) and \
                (res.get("report", {}).get("ok", True))
    return res


if __name__ == "__main__":
    print(json.dumps({"core": "guangshu", "repo": str(REPO), "tools": str(TOOLS),
                      "python": sys.executable}, ensure_ascii=False))
