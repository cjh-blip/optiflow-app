/* 小检验 3：第③段（家具模型 + 落位计划）与第⑤段（报告抽数）
   跑法：node tests/report_test.mjs
   缺样本显式 SKIP 并非 0 退出 —— 不许"什么都没跑也是绿"。 */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { access, readFile, mkdir } from "node:fs/promises";
import { execFile } from "node:child_process";
import { parsePlan, PY, childEnv, HERE } from "../optiflow-plan-import/tools/plan.mjs";

const HERE_T = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(HERE_T, "..", ".test-out");
const DXF = "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\布局图.dxf";
const LUM = "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\灯具图.dxf";
const PDF = "D:\\dev\\dialux-compiler\\build\\reports\\208_v33_report.pdf";

let fails = 0;
const ok = (n, p, d = "") => { console.log(`  ${p ? "✓" : "✗"} ${n}${d ? `：${d}` : ""}`); if (!p) fails++; return p; };
const run = (cmd, args) => new Promise((res) =>
  execFile(cmd, args, { env: childEnv(), maxBuffer: 32 * 1024 * 1024, timeout: 900000 },
           (e, so, se) => res({ code: e ? (e.code ?? -1) : 0, so: String(so || ""), se: String(se || "") })));

/* —— 第⑤段：报告抽数（含反证与旧账拦截）—— */
try { await access(PDF); } catch { console.log(`SKIP：缺报告样本 ${PDF}`); process.exit(3); }
await mkdir(OUT, { recursive: true });

const html = path.join(OUT, "report.html");
const jsn = path.join(OUT, "report.json");
const r = await run(PY, [path.join(HERE, "report.py"), "--pdf", PDF, "--out-html", html, "--out-json", jsn]);
let v = null;
try { v = JSON.parse(await readFile(jsn, "utf8")); } catch { /* 保留 */ }
ok("抽数成功（退出 0 + 写出 json）", r.code === 0 && !!v, r.code !== 0 ? r.se.slice(-160) : "");
if (v) {
  ok("报告页数 31", v.pages === 31, String(v.pages));
  ok("维持平均照度 825", Math.abs(v.avg_lx - 825) < 0.5, String(v.avg_lx));
  ok("最小 328 / 最大 1053", v.min_lx === 328 && v.max_lx === 1053, `${v.min_lx}/${v.max_lx}`);
  ok("均匀度 0.40 / g2 0.31", Math.abs(v.u0 - 0.4) < 0.005 && Math.abs(v.g2 - 0.31) < 0.005, `${v.u0}/${v.g2}`);
  ok("功率密度 13.53", Math.abs(v.lpd_w_m2 - 13.53) < 0.02, String(v.lpd_w_m2));
  ok("能耗 3271 / 上限 3450", Math.abs(v.energy_kwh_a - 3271) < 1 && Math.abs(v.energy_kwh_a_max - 3450) < 1,
     `${v.energy_kwh_a}/${v.energy_kwh_a_max}`);
  ok("灯具总数 28（去重后）", v.luminaire_count === 28, String(v.luminaire_count));
  ok("工作面 0.750 m", Math.abs(v.workplane_m - 0.75) < 0.001, String(v.workplane_m));
  ok("房间 11.9 × 8.78", Array.isArray(v.room_rect) && Math.abs(v.room_rect[0] - 11.9) < 0.01, JSON.stringify(v.room_rect));
}

/* 反证：把「旧账的数字」喂给抽数器，它必须也能读出来
   —— 能读出来才证明它不是“硬编码我们的答案”。 */
const stub = "825 lx (≥ 500 lx) 329 lx 1079 lx 0.38 (≥ 0.60) 0.31";
const py = "import sys, json; sys.path.insert(0, r'" + HERE.replace(/\\/g, "\\\\") + "'); " +
  "from report import parse_numbers; d = parse_numbers(" + JSON.stringify(stub) + "); " +
  "print(json.dumps([d['avg_lx'], d['min_lx'], d['max_lx'], d['u0']]))";
const bad = await run(PY, ["-c", py]);
ok("反证：抽数器对任意数字都读得出（含旧账 329/1079/0.38）",
   bad.code === 0 && bad.so.includes("329") && bad.so.includes("1079") && bad.so.includes("0.38"),
   bad.so.trim().slice(0, 90));

/* —— 第③段：家具模型 + 落位计划 —— */
try { await access(DXF); } catch { console.log(`SKIP：缺图纸样本 ${DXF}`); process.exit(3); }
const p = await parsePlan({ dxfPath: DXF, dxfLumPath: LUM, outDir: OUT, ceilH: 4.0, outName: "ir_latest" });
if (!p.ok) { console.log(`✗ 前置解析失败：${p.error || ""}`); process.exit(2); }

const furnDir = path.join(OUT, "furn");
const r1 = await run(PY, [path.join(HERE, "make_all_furniture.py"), p.ir_path, furnDir]);
const r2 = await run(PY, [path.join(HERE, "make_combined_mesh.py"), p.ir_path, path.join(furnDir, "combined.3ds")]);
ok("家具模型生成（退出 0）", r1.code === 0 && r2.code === 0, (r1.se || r2.se).slice(-140));
let manifest = null;
try { manifest = JSON.parse(await readFile(path.join(furnDir, "cad_items_manifest.json"), "utf8")); } catch { /* 保留 */ }
ok("模型件数 = 采用件数 13", manifest?.items?.length === 13, String(manifest?.items?.length));
ok("落位计划里每件都有中心", !!manifest?.items?.every((it) => Array.isArray(it.world_center) && it.world_center.length === 2),
   `${manifest?.items?.length ?? 0} 件`);
try {
  const c = await readFile(path.join(furnDir, "combined.3ds"));
  ok("合并网格已产出（>20 KB）", c.length > 20000, `${(c.length / 1024).toFixed(1)} KB`);
} catch { ok("合并网格已产出", false, "读不到"); }

console.log(`\n${fails === 0 ? "PASS" : "FAIL"}：${fails === 0 ? "全部通过" : `${fails} 项不过`}`);
process.exit(fails === 0 ? 0 : 1);
