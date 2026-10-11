/* 小检验 2：产出物（叠加核对图 + STF）。
   跑法：node tests/outputs_test.mjs */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { access, readFile } from "node:fs/promises";
import { execFile } from "node:child_process";
import { parsePlan, PY, PROXY_KEYS } from "../optiflow-plan-import/tools/plan.mjs";
import { buildStf } from "../optiflow-plan-import/tools/stf.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(HERE, "..", ".test-out");
const DXF = "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\布局图.dxf";
const LUM = "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\灯具图.dxf";
const OVERLAY = path.join(HERE, "..", "optiflow-plan-import", "tools", "overlay.py");

const env = { ...process.env };
for (const k of PROXY_KEYS) delete env[k];

function ok(name, pass, detail = "") {
  console.log(`  ${pass ? "✓" : "✗"} ${name}${detail ? `：${detail}` : ""}`);
  return pass;
}

for (const p of [DXF, LUM]) {
  try { await access(p); } catch { console.log(`跳过：缺 ${p}`); process.exit(0); }
}

/* 反证：STF 生成器要真按输入走（换个净高，输出必须跟着变） */
const fake = buildStf({ roomName: "R", polygon: [[0, 0], [1, 0], [1, 1]], ceilH: 3.3, luminaires: [] });
const counterOk = fake.includes("Height=3.3") && fake.includes("NrPoints=3") && fake.includes("NrLums=0");
console.log(`  ${counterOk ? "✓" : "✗"} 反证：STF 随输入变化（Height=3.3 / NrPoints=3 / NrLums=0）`);

const p = await parsePlan({ dxfPath: DXF, dxfLumPath: LUM, outDir: OUT, ceilH: 4.0, timeoutMs: 300000 });
if (!p.ok) { console.log(`✗ 前置解析失败：${p.error || ""}`); process.exit(2); }

const results = [];

/* — 叠加核对图 — */
const svgPath = path.join(OUT, `overlay_${Date.now()}.svg`);
const r = await new Promise((res) => execFile(PY, [OVERLAY, "--dxf", DXF, "--lum", LUM, "--ir", p.ir_path, "--out", svgPath],
  { env, maxBuffer: 16 * 1024 * 1024 }, (e, so, se) => res({ e, so: String(so || ""), se: String(se || "") })));
let stats = {};
try { stats = JSON.parse(r.so.trim().split(/\r?\n/).pop() || "{}"); } catch { /* 忽略 */ }
const svg = r.e ? "" : await readFile(svgPath, "utf8").catch(() => "");
results.push(ok("叠加图生成", !r.e && svg.length > 0, r.e ? r.se.slice(-200) : `${svg.length} B`));
results.push(ok("叠加图里有家具轮廓", (stats.furniture || 0) > 0, `${stats.furniture || 0} 块`));
results.push(ok("叠加图里有图纸线条", (stats.lines || 0) > 100, `${stats.lines || 0} 条`));
results.push(ok("叠加图含房间轮廓", svg.includes("<polygon") && (stats.room_points || 0) >= 3, `${stats.room_points || 0} 点`));

/* — STF — */
const ir = JSON.parse(await readFile(p.ir_path, "utf8"));
const spaces = ir.storeys[0].spaces;
const room = spaces.find((s) => (s.luminaires || []).length) || spaces[0];
const stf = buildStf({
  roomName: room.name,
  polygon: room.polygon.map((q) => [q[0], q[1]]),
  ceilH: 4.0,
  luminaires: (room.luminaires || []).map((l) => ({ kind: l.kind, x: l.x, y: l.y, z: l.z })),
});
results.push(ok("STF 行点数", stf.includes("NrPoints=17"), `含 NrPoints=17：${stf.includes("NrPoints=17")}`));
results.push(ok("STF 净高", stf.includes("Height=4"), "含 Height=4"));
results.push(ok("STF 灯位", stf.includes("NrLums=28"), "含 NrLums=28"));
results.push(ok("STF 末行结构", stf.trimEnd().endsWith("NrFurns=0"), "以 NrFurns=0 收尾"));

const all = counterOk && results.every(Boolean);
console.log(`\n${all ? "PASS" : "FAIL"}：${results.filter(Boolean).length}/${results.length} 项`);
process.exit(all ? 0 : 1);
