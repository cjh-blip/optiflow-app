/* 小检验（自动化）：把 208 布局图跑一遍，核对四项基准值。
   基准（我们这条链已知的权威值）：房间 17 点 / 97.665 m² / 家具 13 件 / 灯位 28（12 线形 + 16 点）。
   跑法：node tests/parse_test.mjs
   注意：测试文件放仓库根 tests/，不放 App 目录（打包器不支持排除规则）。 */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { access } from "node:fs/promises";
import { parsePlan, summarize } from "../optiflow-plan-import/tools/plan.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(HERE, "..", ".test-out");

const CANDIDATES = [
  { dxf: "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\布局图.dxf",
    dxf_lum: "D:\\dev\\dialux-compiler\\build\\_cache\\dwg_converted\\灯具图.dxf" },
];

/* 基准（本链权威值）：房间 17 点 / 97.66 m²；家具 22 件【候选】（本项目最终采用 13 件，其余为柜/架）；
   灯位 28（12 线形 + 16 点灯）—— 灯位必须两张图都给。 */
const EXPECT = { points: 17, area_m2: 97.66, furniture: 22, lamps: 28, linear: 12, point: 16 };
const TOL = { area_m2: 0.05 };

function ok(name, got, want, tol = 0) {
  const pass = Math.abs(Number(got) - Number(want)) <= tol;
  console.log(`  ${pass ? "✓" : "✗"} ${name}: 实际 ${got} / 期望 ${want}${tol ? ` (±${tol})` : ""}`);
  return pass;
}

const pair = (await Promise.all(CANDIDATES.map(async (p) => {
  try { await access(p.dxf); return p; } catch { return null; }
}))).find(Boolean);

if (!pair) {
  console.log("跳过：找不到可用的 DXF（本机没有已转好的布局图）。");
  process.exit(0);
}
console.log(`输入：${pair.dxf}${pair.dxf_lum ? `\n      + ${pair.dxf_lum}` : ""}`);

/* 单元层：summarize 是纯函数，先用手造的 IR 反证它真的会判错 */
const badIr = { storeys: [{ spaces: [{ name: "家具_x", polygon: [[0, 0], [1, 0], [1, 1]] }] }] };
const bad = summarize(badIr);
const badOk = bad.checks.some((c) => !c.pass) && bad.ok === false;
console.log(`  ${badOk ? "✓" : "✗"} 反证：残缺 IR 被判为 not ok（ok=${bad.ok}）`);

const r = await parsePlan({ dxfPath: pair.dxf, dxfLumPath: pair.dxf_lum, outDir: OUT, ceilH: 4.0, timeoutMs: 300000 });
if (!r.ok) {
  console.log(`✗ 解析失败：${r.error || ""}`);
  console.log(r.stderr_tail || "");
  process.exit(2);
}
console.log(`  ✓ 解析完成，耗时 ${r.elapsed_ms} ms`);
const results = [
  ok("房间轮廓点数", r.room.points, EXPECT.points),
  ok("房间面积 m²", r.room.area_m2, EXPECT.area_m2, TOL.area_m2),
  ok("家具候选件数", r.furniture.count, EXPECT.furniture),
  ok("灯位总数", r.luminaires.total, EXPECT.lamps),
  ok("线形灯", r.luminaires.linear, EXPECT.linear),
  ok("点灯", r.luminaires.point, EXPECT.point),
  ok("净高 m", r.room.ceiling_h_m, 4.0),
];
const all = badOk && results.every(Boolean);
console.log(`\n${all ? "PASS" : "FAIL"}：${results.filter(Boolean).length}/${results.length} 项符合基准`);
process.exit(all ? 0 : 1);
