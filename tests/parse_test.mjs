/* 小检验 1：摘要与基准值（含边界项与反证）
   跑法：node tests/parse_test.mjs
   基准（本链权威值）：房间 17 点 / 97.66 m²；家具候选 22、其中本链采用 13（排除 9 件柜/架）；
   灯位 28（12 线形 + 16 点灯）—— 灯位必须两张图都给。
   缺样本时**显式 SKIP 并以非 0 退出**：自动化不许在“什么都没跑”的情况下显示绿灯。 */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { access } from "node:fs/promises";
import { parsePlan, summarize, summaryLine } from "../optiflow-plan-import/tools/plan.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(HERE, "..", ".test-out");
const DXF = "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\布局图.dxf";
const LUM = "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\灯具图.dxf";

const EXPECT = { points: 17, area_m2: 97.66, furniture: 22, adopted: 13, lamps: 28, linear: 12, point: 16 };
const TOL = { area_m2: 0.05 };

let fails = 0;
function ok(name, got, want, tol = 0) {
  const pass = Math.abs(Number(got) - Number(want)) <= tol;
  console.log(`  ${pass ? "✓" : "✗"} ${name}: 实际 ${got} / 期望 ${want}${tol ? ` (±${tol})` : ""}`);
  if (!pass) fails++;
  return pass;
}
function okBool(name, pass, detail = "") {
  console.log(`  ${pass ? "✓" : "✗"} ${name}${detail ? `：${detail}` : ""}`);
  if (!pass) fails++;
  return pass;
}

/* —— 不依赖样本的三项：反证 + 边界（这些在缺样本时也必须跑） —— */
const badIr = { storeys: [{ spaces: [{ name: "家具_x", polygon: [[0, 0], [1, 0], [1, 1]] }] }] };
okBool("反证：残缺 IR 被判 not ok", summarize(badIr).ok === false && summarize(badIr).checks.some((c) => !c.pass));

let threw = false;
try { await parsePlan({ dxfPath: "", outDir: OUT }); } catch { threw = true; }
okBool("边界：空路径直接抛错（不静默）", threw);

const badPath = await parsePlan({ dxfPath: "D:\\__不存在的图__.dxf", outDir: OUT, timeoutMs: 60000 });
okBool("边界：不存在的文件回 ok:false 且带错误信息", badPath.ok === false && !!badPath.error, String(badPath.error || "").slice(0, 60));

/* —— 依赖样本的部分 —— */
let have = true;
for (const p of [DXF, LUM]) { try { await access(p); } catch { have = false; } }
if (!have) {
  console.log(`\nSKIP：缺样本（需要 ${DXF} 与 ${LUM}）—— 以非 0 退出，避免被误当绿灯。`);
  process.exit(3);
}

const r = await parsePlan({ dxfPath: DXF, dxfLumPath: LUM, outDir: OUT, ceilH: 4.0, timeoutMs: 300000 });
if (!r.ok) { console.log(`✗ 解析失败：${r.error || ""}\n${r.stderr_tail || ""}`); process.exit(2); }
console.log(`  ✓ 解析完成，耗时 ${r.elapsed_ms} ms`);
ok("房间轮廓点数", r.room.points, EXPECT.points);
ok("房间面积 m²", r.room.area_m2, EXPECT.area_m2, TOL.area_m2);
ok("家具候选件数", r.furniture.count, EXPECT.furniture);
ok("家具采用件数（排除柜/架后）", r.furniture.adopted, EXPECT.adopted);
ok("排除件数", r.furniture.excluded, EXPECT.furniture - EXPECT.adopted);
ok("灯位总数", r.luminaires.total, EXPECT.lamps);
ok("线形灯", r.luminaires.linear, EXPECT.linear);
ok("点灯", r.luminaires.point, EXPECT.point);
ok("净高 m", r.room.ceiling_h_m, 4.0);
okBool("摘要行同时报出候选与采用", /候选\s*22/.test(summaryLine(r)) && /采用\s*13/.test(summaryLine(r)), summaryLine(r).slice(0, 80));

console.log(`\n${fails === 0 ? "PASS" : "FAIL"}：${fails === 0 ? "全部符合基准" : `${fails} 项不符`}`);
process.exit(fails === 0 ? 0 : 1);
