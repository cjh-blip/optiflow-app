import { defineApp } from "./sdk/app-contract/server-client.js";
import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { parsePlan, summaryLine, buildStfFromIrPath, childEnv, HERE, PY } from "./tools/plan.mjs";

export const name = "optiflow-plan-import";

function cleanEnv() {
  return childEnv();      // 显式构造：剥掉代理与 PYTHON* 污染，写入解释器自己的搜索路径
}

function run(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    execFile(cmd, args, { ...opts, maxBuffer: 32 * 1024 * 1024 }, (e, stdout, stderr) =>
      resolve({ code: e?.code ?? null, error: e ? String(e.message || e) : null,
                stdout: String(stdout || ""), stderr: String(stderr || "") }));
  });
}

export default defineApp(async (sdk) => {
  await sdk.logger.info("optiflow-plan-import loaded");

  const irDir = () => path.join(sdk.dataDir, "ir");
  /* 产物固定文件名：只保最新一份，避免 dataDir 里堆时间戳文件 */
  const IR_LATEST = () => path.join(irDir(), "ir_latest.json");
  const OVERLAY_LATEST = () => path.join(sdk.dataDir, "overlay", "overlay_latest.svg");
  const STF_LATEST = () => path.join(sdk.dataDir, "stf", "room_latest.stf");

  async function parseTo({ dxf, dxf_lum, ceil_h }) {
    return parsePlan({ dxfPath: dxf, dxfLumPath: dxf_lum, outDir: irDir(), ceilH: ceil_h, outName: "ir_latest" });
  }

  /* ① 给 AI 调的工具 */
  await sdk.tools.register({
    name: "plan_parse",
    description:
      "解析照明平面 DXF（房间布局 + 灯具布置），返回摘要（房间轮廓点数 / 面积 / 家具候选与采用数 / 灯位数）" +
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
        const r = await parseTo(args);
        return { content: [{ type: "text", text: summaryLine(r) }], structuredContent: r };
      } catch (e) {
        return { content: [{ type: "text", text: `解析异常：${String(e.message || e)}` }] };
      }
    },
  });

  /* ② 给卡片调的路由（统一包一层 try/catch：出错回 {ok:false,error}，不给框架层抛 500） */
  const wrap = (fn) => async (c) => {
    try { return await fn(c); }
    catch (e) { return c.json({ ok: false, error: String(e?.message || e) }, 500); }
  };

  sdk.routes.register((app) => {
    app.get("/ping", (c) => c.json({ ok: true, app: name, version: "0.1.0" }));

    app.post("/parse", wrap(async (c) => {
      const b = await c.req.json().catch(() => ({}));
      if (!b?.dxf) return c.json({ ok: false, error: "缺少 dxf 路径" }, 400);
      return c.json(await parseTo(b));
    }));

    app.post("/overlay", wrap(async (c) => {
      const b = await c.req.json().catch(() => ({}));
      if (!b?.dxf) return c.json({ ok: false, error: "缺少 dxf 路径" }, 400);
      const p = await parseTo(b);
      if (!p.ok) return c.json({ ok: false, error: p.error || "解析失败" });
      const out = OVERLAY_LATEST();
      await mkdir(path.dirname(out), { recursive: true });
      const args = [path.join(HERE, "overlay.py"), "--dxf", String(b.dxf), "--ir", p.ir_path, "--out", out];
      if (b.dxf_lum) args.push("--lum", String(b.dxf_lum));
      const r = await run(PY, args, { env: cleanEnv(), timeout: 120000 });
      if (r.code !== 0 || !existsSync(out)) {
        return c.json({ ok: false, error: (r.stderr || r.error || "overlay 生成失败").slice(-400) });
      }
      let stats = null;
      try { stats = JSON.parse(r.stdout.trim().split(/\r?\n/).pop() || "null"); } catch { /* 保留下面的兜底 */ }
      const svg = await readFile(out, "utf8");
      return c.json({ ok: true, svg, path: out, stats: stats ?? { furniture: p.furniture.count, room_points: p.room.points } });
    }));

    app.post("/stf", wrap(async (c) => {
      const b = await c.req.json().catch(() => ({}));
      if (!b?.dxf) return c.json({ ok: false, error: "缺少 dxf 路径" }, 400);
      const p = await parseTo(b);
      if (!p.ok) return c.json({ ok: false, error: p.error || "解析失败" });
      const built = await buildStfFromIrPath(p.ir_path, { ceilH: b?.ceil_h });   // 与测试同一条路
      const out = STF_LATEST();
      await mkdir(path.dirname(out), { recursive: true });
      await writeFile(out, built.text, "utf8");
      return c.json({ ok: true, path: out, bytes: Buffer.byteLength(built.text, "utf8"),
                      nr_points: built.nr_points, nr_lums: built.nr_lums, room: built.room?.name ?? null });
    }));

    /* 第③段：从 IR 生成 DIALux 输入（家具模型 + 合并网格 + 落位计划）。
       用的就是本链已验证的那两个生成器，不重写。 */
    app.post("/inputs", wrap(async (c) => {
      const b = await c.req.json().catch(() => ({}));
      if (!b?.dxf) return c.json({ ok: false, error: "缺少 dxf 路径" }, 400);
      const p = await parseTo(b);
      if (!p.ok) return c.json({ ok: false, error: p.error || "解析失败" });
      const outDir = path.join(sdk.dataDir, "furniture");
      await mkdir(outDir, { recursive: true });
      const mk = path.join(HERE, "make_all_furniture.py");
      const cb = path.join(HERE, "make_combined_mesh.py");
      const combined = path.join(outDir, "combined.3ds");
      const r1 = await run(PY, [mk, p.ir_path, outDir], { env: cleanEnv(), timeout: 180000 });
      const r2 = await run(PY, [cb, p.ir_path, combined], { env: cleanEnv(), timeout: 180000 });
      if (r1.code !== 0 || r2.code !== 0) {
        return c.json({ ok: false, error: (r1.stderr || r2.stderr || "模型生成失败").slice(-400) });
      }
      const manifestPath = path.join(outDir, "cad_items_manifest.json");
      let manifest = null;
      try { manifest = JSON.parse(await readFile(manifestPath, "utf8")); } catch { /* 保留 null */ }
      const n = manifest?.items?.length ?? 0;
      return c.json({ ok: true, dir: outDir, models: n, combined,
                      placement: manifestPath, adopt_rule: `采用 ${b?.adopt ?? "本链规则"}` });
    }));
    /* 第⑤段：从 DIALux 报告 PDF 抽数 → 渲染我们的报告（Mrite 式：先结构化、再套模板） */
    app.post("/report", wrap(async (c) => {
      const b = await c.req.json().catch(() => ({}));
      if (!b?.pdf) return c.json({ ok: false, error: "缺少 pdf 路径" }, 400);
      const outDir = path.join(sdk.dataDir, "report");
      await mkdir(outDir, { recursive: true });
      const html = path.join(outDir, "report.html");
      const js = path.join(outDir, "report.json");
      const r = await run(PY, [path.join(HERE, "report.py"), "--pdf", String(b.pdf),
                               "--out-html", html, "--out-json", js],
                          { env: cleanEnv(), timeout: 900000 });
      if (r.code !== 0) {
        let why = (r.stderr || r.stdout || "抽数失败").slice(-400);
        try { const o = JSON.parse(r.stdout.trim().split(/\r?\n/).pop() || "null"); if (o?.error) why = o.error; } catch { /* 保留 */ }
        return c.json({ ok: false, error: why }, 500);
      }
      let values = null;
      try { values = JSON.parse(await readFile(js, "utf8")); } catch { /* 保留 null */ }
      return c.json({ ok: true, html, json: js, values, pages: values?.pages ?? null });
    }));
  });
});
