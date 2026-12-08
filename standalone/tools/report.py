"""第⑤段：从 DIALux 报告 PDF 抽数 → 渲染成我们自己的报告（Mrite 式：数据先结构化，再套模板）。

纪律：
- **只抽数，不猜数**。抓不到就写 null 并在报告里显式标"未取到"。
- 抽出后与"旧账"对账：旧账的 856/329/1079/0.38 若出现，说明抽的是别人的报告，直接报错。
- 价格/节能：价格待选型表；节能与 LPD 报告里自带。

用法：python report.py --pdf <报告.pdf> [--out-html <out.html>] [--out-json <out.json>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # standalone/
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import criteria as criteria_mod  # noqa: E402

OLD_ACCOUNT = {"avg": 856, "min": 329, "max": 1079, "u0": 0.38}   # 09-10 那次，禁止当本轮


def extract_text(pdf: Path) -> str:
    try:
        import fitz                                     # PyMuPDF
        with fitz.open(str(pdf)) as doc:
            return "\n".join(page.get_text() for page in doc)
    except ImportError:
        pass
    try:
        import pypdf                                    # 退路
        r = pypdf.PdfReader(str(pdf))
        return "\n".join((p.extract_text() or "") for p in r.pages)
    except ImportError:
        raise SystemExit("需要 PyMuPDF 或 pypdf 来读 PDF 文本层")


def num(pat, text, cast=float):
    m = re.search(pat, text, re.I)
    if not m:
        return None
    try:
        return cast(m.group(1).replace(",", ""))
    except (ValueError, AttributeError):
        return None


def parse_numbers(text: str) -> dict:
    t = re.sub(r"[ \t\u00a0]+", " ", text)              # 压掉多余空白，抗换行/对齐差异
    t1 = re.sub(r"\s+", " ", text)                       # 再把换行也压平：表格里常把 “lm/\nW” 拆两行

    d = {
        "avg_lx": None, "min_lx": None, "max_lx": None, "u0": None, "g2": None,
        "workplane_m": None, "lpd_w_m2": None, "lpd_per100": None,
        "energy_kwh_a": None, "energy_kwh_a_max": None, "room_rect": None,
        "luminaire_count": None, "luminaire_types": [],
        "luminaire_model": None, "flux_total_lm": None, "power_total_w": None,
        "efficacy_lm_w": None, "cct_k": None, "cri": None, "pages": None,
    }

    # ① 工作面对：版式是「值在独立行」→ 按位置抽（avg / (≥目标) / min / max / u0 / (≥目标) / g2）
    m = re.search(r"([\d.]+)\s*lx\s*\(≥\s*[\d.]+\s*lx\)\s*([\d.]+)\s*lx\s*([\d.]+)\s*lx\s*"
                  r"([\d.]+)\s*\(≥\s*[\d.]+\s*\)\s*([\d.]+)", t)
    if m:
        d["avg_lx"], d["min_lx"], d["max_lx"], d["u0"], d["g2"] = (
            float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5)))
    else:                                                # 退路：单值抽
        # 2026-12-01 measured layout（208 报告）：值和目标是**两格**——
        # "856 lx" 换行 "≥ 500 lx"，不像旧模板那样括号包在一起。
        # 结果：PDF 明明印着 856，avg_lx 却是 None，界面显示「缺」。
        # 先按分格版式抓，抓不到再退回括号版式。
        d["avg_lx"] = (num(r"([\d.,]+)\s*lx\s+≥\s*[\d.,]+\s*lx", t)
                       or num(r"(\d[\d.,]*)\s*lx\s*\(≥", t))
        d["u0"] = num(r"Uo?\s*\(\s*g1\s*\)\s*([\d.]+)", t)

    # ② 灯具清单：报告里是「每型一行」→ 各型件数相加才是总数
    seen = set()
    for mm in re.finditer(r"([\d.]+) W ([\d]+) lm ([\d.]+) lm/ ?W (\d+) ([A-Za-z\u4e00-\u9fff][^ ]{0,24})", t1):
        key = (mm.group(5).strip(), int(mm.group(4)), float(mm.group(2)))
        if key in seen:          # 灯具列表在报告里每页都印一遗 → 同一行只算一次
            continue
        seen.add(key)
        d["luminaire_types"].append({"model": key[0], "count": key[1],
                                      "flux_lm": float(mm.group(2)), "watt": float(mm.group(1)),
                                      "efficacy": float(mm.group(3))})
    if d["luminaire_types"]:
        d["luminaire_count"] = sum(x["count"] for x in d["luminaire_types"])

    d["workplane_m"] = num(r"高度[:：]\s*([\d.,]+)\s*m", t)
    d["lpd_w_m2"] = num(r"([\d.,]+)\s*W/m²", t)
    d["lpd_per100"] = num(r"([\d.,]+)\s*W/m²/100\s*lx", t)
    d["energy_kwh_a"] = num(r"消耗量\s*([\d.,]+)\s*kWh/a", t) or num(r"([\d.,]+)\s*kWh/a", t)
    d["energy_kwh_a_max"] = num(r"最大\.?\s*([\d.,]+)\s*kWh/a", t)
    d["flux_total_lm"] = num(r"Φ总数\s*([\d.,]+)", t)
    d["power_total_w"] = num(r"P总数\s*([\d.,]+)", t)
    d["efficacy_lm_w"] = num(r"发光效率\s*([\d.,]+)\s*lm/W", t)
    d["cct_k"] = num(r"色温\s*(\d+)\s*K", t, int)
    d["cri"] = num(r"CRI\s*(\d+)", t, int)

    m = re.search(r"(\d+[.,]\d+)\s*m\s*x\s*(\d+[.,]\d+)\s*m", t)
    if m:
        d["room_rect"] = [float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))]
    m = re.search(r"(LEDPanel[A-Za-z0-9\-_]+)", t)
    if m:
        d["luminaire_model"] = m.group(1)
    return d


def judge(d: dict, rules: dict | None = None) -> list:
    """对标国标。rules 缺省用内置复核表；每行 (名称, 判据串, 实测串, 达标?)。

    判据不再写死：内置 GB/T 50034-2024 复核表 + 本机覆盖（criteria.py），
    覆盖来自用户在界面手改或「导入国标 PDF」识别确认。
    """
    if rules is None:
        rules, _src = criteria_mod.effective(HERE)
    rows = []
    checks = (
        ("illuminance_avg", "维持平均照度 Ē", d["avg_lx"], lambda v: f"{v:.0f} lx"),
        ("uniformity_u0", "照度均匀度 U₀", d["u0"], lambda v: f"{v:.2f}"),
        ("ugr", "统一眩光值 UGR", d.get("ugr"), lambda v: f"{v:.1f}"),
        ("ra", "显色指数 Ra", d["cri"], lambda v: f"{v}"),
        ("lpd_target", "照明功率密度 LPD", d["lpd_w_m2"], lambda v: f"{v:.2f} W/m²"),
    )
    for metric, label, val, fmt in checks:
        if val is None:
            rows.append((label, criteria_mod.clause_of(rules.get(metric)), "未取到", None))
            continue
        ok, clause = criteria_mod.judge(metric, val, rules)
        rows.append((label, clause, fmt(val), ok))
    if d["cct_k"] is not None:
        ok = 3300 <= d["cct_k"] <= 5300
        rows.append(("相关色温 CCT", "3300–5300 K", f"{d['cct_k']} K", ok))
    return rows


def render_html(d: dict, rows: list, src: Path, criteria_src: str = "") -> str:
    def cell(v, unit="", nd=0):
        return "未取到" if v is None else (f"{v:.{nd}f}{unit}" if isinstance(v, float) else f"{v}{unit}")

    def mark(pass_):
        if pass_ is None:
            return '<span class="na">待核</span>'
        return '<span class="ok">达标</span>' if pass_ else '<span class="bad">未达标</span>'

    trs = "\n".join(
        f"<tr><td>{n}</td><td class='t'>{th}</td><td class='v'>{got}</td><td>{mark(p)}</td></tr>"
        for n, th, got, p in rows)
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>照明设计报告 · 光枢</title><style>
body{{font:14px/1.7 "Segoe UI","Microsoft YaHei",system-ui;color:#1d1a16;background:#fdfaf6;margin:0;padding:40px}}
.wrap{{max-width:860px;margin:0 auto}}
h1{{font-size:24px;margin:0 0 4px}} .sub{{color:#6b625a;margin:0 0 26px}}
h2{{font-size:16px;margin:30px 0 10px;padding-bottom:6px;border-bottom:1px solid #e6dfd5}}
table{{width:100%;border-collapse:collapse;margin-top:6px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #eee6db;font-size:13.5px}}
th{{color:#6b625a;font-weight:500;font-size:12.5px}}
td.v{{font-variant-numeric:tabular-nums;font-weight:600}}
td.t{{color:#6b625a}}
.ok{{color:#2f7a4f;font-weight:600}} .bad{{color:#b4552d;font-weight:600}} .na{{color:#8a8177}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.card{{background:#f4efe8;border-radius:10px;padding:12px 14px}}
.card .k{{font-size:12px;color:#6b625a}} .card .v{{font-size:20px;font-weight:640;font-variant-numeric:tabular-nums}}
.note{{font-size:12.5px;color:#6b625a;margin-top:26px;border-top:1px solid #e6dfd5;padding-top:12px}}
</style></head><body><div class="wrap">
<h1>示例房间 · 照明设计报告</h1>
<p class="sub">光枢 · 抽数自动化 ｜ 生成日期 {date.today().isoformat()} ｜ 数据来源 {src.name}</p>

<h2>一、结果概览</h2>
<div class="two">
  <div class="card"><div class="k">维持平均照度 Ē</div><div class="v">{cell(d['avg_lx'],' lx')}</div></div>
  <div class="card"><div class="k">照度均匀度 U₀</div><div class="v">{cell(d['u0'],'',2)}</div></div>
  <div class="card"><div class="k">最小 / 最大照度</div><div class="v">{cell(d['min_lx'])} / {cell(d['max_lx'])} lx</div></div>
  <div class="card"><div class="k">功率密度</div><div class="v">{cell(d['lpd_w_m2'],' W/m²',2)}</div></div>
</div>

<h2>二、对标国标（判据：{criteria_src or '内置复核表'}）</h2>
<table><tr><th>项目</th><th>要求</th><th>实测</th><th>判定</th></tr>{trs}</table>

<h2>三、灯具与配置</h2>
<table>
<tr><th>项</th><th>值</th></tr>
<tr><td>灯具型号</td><td>{d['luminaire_model'] or '未取到'}</td></tr>
<tr><td>数量</td><td>{cell(d['luminaire_count'],' 件')}</td></tr>
<tr><td>总光通 / 总功率</td><td>{cell(d['flux_total_lm'])} lm ／ {cell(d['power_total_w'],' W',1)}</td></tr>
<tr><td>光效</td><td>{cell(d['efficacy_lm_w'],' lm/W',1)}</td></tr>
<tr><td>色温 / 显色</td><td>{cell(d['cct_k'],' K')} ／ Ra {cell(d['cri'])}</td></tr>
<tr><td>工作面高度</td><td>{cell(d['workplane_m'],' m',3)}</td></tr>
<tr><td>房间外包</td><td>{'×'.join(f'{v:.3f}' for v in d['room_rect'])+' m' if d['room_rect'] else '未取到'}</td></tr>
</table>

<h2>四、能耗与节能</h2>
<table><tr><th>项</th><th>值</th></tr>
<tr><td>能耗估算</td><td>{cell(d['energy_kwh_a'],' kWh/a',0)}（上限 {cell(d['energy_kwh_a_max'],' kWh/a',0)}）</td></tr>
<tr><td>功率密度指标</td><td>{cell(d['lpd_per100'],' W/m²/100 lx',2)}</td></tr>
</table>

<h2>五、价格</h2>
<p class="note">待选型表接入（口径归选型环节）。</p>

<p class="note">
<b>配置与口径声明</b>（数字必须连着配置读，否则不可比）：本页数据取自 {src.name}；
工作面对应高度 {cell(d['workplane_m'],' m',3)}；灯位与维护系数以该工程设置为准。
<b>与历史版本区分</b>：09-10 那版为 {OLD_ACCOUNT['avg']}/{OLD_ACCOUNT['min']}/{OLD_ACCOUNT['max']}/{OLD_ACCOUNT['u0']}，
本页若与之相同即为抽错报告。
</p>
</div></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out-html", default=None)
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--criteria-dir", default=None,
                    help="判据覆盖目录（criteria_overrides.json 所在）；缺省用内置复核表")
    a = ap.parse_args()
    src = Path(a.pdf)
    if not src.exists():
        raise SystemExit(f"找不到报告：{src}")

    text = extract_text(src)
    d = parse_numbers(text)
    try:
        import fitz
        with fitz.open(str(src)) as doc:
            d["pages"] = doc.page_count
    except Exception:
        pass

    # 对账：不许拿旧账当本轮
    if d["avg_lx"] is not None and abs(d["avg_lx"] - OLD_ACCOUNT["avg"]) < 0.5 \
       and d["u0"] is not None and abs(d["u0"] - OLD_ACCOUNT["u0"]) < 0.005:
        # code 给脚本和走查断言，message 给人看。别再拼成一句话塞进 error——
        # 界面只能原样打印 `{"ok": false, "error": "…"}`，还带花括号。
        print(json.dumps({
            "ok": False,
            "code": "report.old_account",
            "message": "这份报告是 09-10 的旧结果，不是本轮算的；先在 DIALux 里重算再导出",
            "error": "这份报告是 09-10 的旧结果，不是本轮算的；先在 DIALux 里重算再导出",
        }, ensure_ascii=False))
        return 2

    rules, criteria_src = criteria_mod.effective(a.criteria_dir or HERE)
    rows = judge(d, rules)
    if a.out_html:
        Path(a.out_html).write_text(render_html(d, rows, src, criteria_src), encoding="utf-8")
    if a.out_json:
        Path(a.out_json).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "pages": d.get("pages"), "values": d,
                      "judged": [{"name": n, "pass": p} for n, _, _, p in rows]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
