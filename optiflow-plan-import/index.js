import { defineApp } from "./sdk/app-contract/server-client.js";
import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { parsePlan, summaryLine, HERE, PY, PROXY_KEYS } from "./tools/plan.mjs";
import { buildStf } from "./tools/stf.mjs";

export const name = "optiflow-plan-import";

function cleanEnv() {
  const env = { ...process.env };
  for (const k of PROXY_KEYS) delete env[k];
  return env;
}

function run(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    execFile(cmd, args, { ...opts, maxBuffer: 32 * 1024 * 1024 }, (e, stdout, stderr) =>
      resolve({ code: e?.code ?? 0, error: e ? String(e.message || e) : null,
                stdout: String(stdout || ""), stderr: String(stderr || "") }));
  });
}

/* 从 IR 里取「房间」与它的灯（房间 = 带灯的那个空间；没有就取点最多的） */
function roomOf(ir) {
  const spaces = ir?.storeys?.[0]?.spaces ?? [];
  let room = spaces.find((s) => (s?.luminaires || []).length > 0);
  if (!room && spaces.length) {
    room = spaces.slice().sort((a, b) => (b?.polygon?.length || 0) - (a?.polygon?.length || 0))[0];
  }
  return room ?? null;
}

export default defineApp(async (sdk) => {
  await sdk.logger.info("optiflow-plan-import loaded");
  const irDir = () => path.join(sdk.dataDir, "ir");

  /* ① 给 AI 调的工具 */
  await sdk.tools.register({
    name: "plan_parse",
    description:
      "解析照明平面 DXF（房间布局 + 灯具布置），返回摘要（房间轮廓点数 / 面积 / 家具候选数 / 灯位数）" +
      "与完整性检查结果。用于「导入 CAD 并确认导入是否正确」这一步。v0.1 只支持 DXF。",
    parameters: {
      type: "object",
      properties: {
        dxf: { type: "string", description: "房间布局 DXF 的绝对路径" },
        dxf_lum: { type: "string", description: "灯具布置 DXF 的绝对路径（不给则从布局图里找灯）" },
        ceil_h: { type: "number", description: "房间净高（米），默认 4.0" },
      },
      required: ["dxf"],
    },
    execute: async (args) => {
      try {
        const r = await parsePlan({ dxfPath: args.dxf, dxfLumPath: args.dxf_lum, outDir: irDir(), ceilH: args.ceil_h });
        return { content: [{ type: "text", text: summaryLine(r) }], structuredContent: r };
      } catch (e) {
        return { content: [{ type: "text", text: `解析异常：${String(e.message || e)}` }] };
      }
    },
  });

  /* ② 给卡片调的路由 */
  sdk.routes.register((app) => {
    app.get("/ping", (c) => c.json({ ok: true, app: name, version: "0.1.0" }));

    app.post("/parse", async (c) => {
      const b = await c.req.json().catch(() => ({}));
      return c.json(await parsePlan({ dxfPath: b?.dxf, dxfLumPath: b?.dxf_lum, outDir: irDir(), ceilH: b?.ceil_h }));
    });

    app.post("/overlay", async (c) => {
      const b = await c.req.json().catch(() => ({}));
      const p = await parsePlan({ dxfPath: b?.dxf, dxfLumPath: b?.dxf_lum, outDir: irDir(), ceilH: b?.ceil_h });
      if (!p.ok) return c.json({ ok: false, error: p.error || "解析失败" });
      const outDir = path.join(sdk.dataDir, "overlay");
      await mkdir(outDir, { recursive: true });
      const svgPath = path.join(outDir, `overlay_${Date.now()}.svg`);
      const args = [path.join(HERE, "overlay.py"), "--dxf", String(b.dxf), "--ir", p.ir_path, "--out", svgPath];
      if (b.dxf_lum) args.push("--lum", String(b.dxf_lum));
      const r = await run(PY, args, { env: cleanEnv(), timeout: 120000 });
      if (r.code !== 0 || !existsSync(svgPath)) {
        return c.json({ ok: false, error: (r.stderr || r.error || "overlay 生成失败").slice(-400) });
      }
      let stats = {};
      try { stats = JSON.parse(r.stdout.trim().split(/\r?\n/).pop() || "{}"); } catch { /* 忽略 */ }
      return c.json({ ok: true, svg: await readFile(svgPath, "utf8"), stats, path: svgPath });
    });

    app.post("/stf", async (c) => {
      const b = await c.req.json().catch(() => ({}));
      const p = await parsePlan({ dxfPath: b?.dxf, dxfLumPath: b?.dxf_lum, outDir: irDir(), ceilH: b?.ceil_h });
      if (!p.ok) return c.json({ ok: false, error: p.error || "解析失败" });
      const ir = JSON.parse(await readFile(p.ir_path, "utf8"));
      const room = roomOf(ir);
      if (!room) return c.json({ ok: false, error: "IR 里没有可用的房间" });
      const text = buildStf({
        roomName: room.name,
        polygon: (room.polygon || []).map((q) => [Number(q[0]), Number(q[1])]),
        ceilH: Number(b?.ceil_h) > 0 ? Number(b.ceil_h) : 4.0,
        luminaires: (room.luminaires || []).map((l) => ({ kind: l.kind, x: l.x, y: l.y, z: l.z })),
        projectName: "optiflow_plan",
      });
      const outDir = path.join(sdk.dataDir, "stf");
      await mkdir(outDir, { recursive: true });
      const outPath = path.join(outDir, `room_${Date.now()}.stf`);
      await writeFile(outPath, text, "utf8");
      return c.json({ ok: true, path: outPath, bytes: Buffer.byteLength(text, "utf8"),
                      nr_points: (room.polygon || []).length, nr_lums: (room.luminaires || []).length });
    });
  });
});
