import { defineApp } from "./sdk/app-contract/server-client.js";
import path from "node:path";
import { parsePlan, summaryLine } from "./tools/plan.mjs";

export const name = "optiflow-plan-import";

export default defineApp(async (sdk) => {
  await sdk.logger.info("optiflow-plan-import loaded");

  /* ① 给 AI 调的工具 */
  await sdk.tools.register({
    name: "plan_parse",
    description:
      "解析一张照明平面 DXF，返回摘要（房间轮廓点数 / 面积 / 家具数 / 灯位数）与完整性检查结果。" +
      "用于「导入 CAD 并确认导入是否正确」这一步。v0.1 只支持 DXF。",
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
        const r = await parsePlan({ dxfPath: args.dxf, dxfLumPath: args.dxf_lum,
                                    outDir: path.join(sdk.dataDir, "ir"), ceilH: args.ceil_h });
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
      const body = await c.req.json().catch(() => ({}));
      return c.json(await parsePlan({ dxfPath: body?.dxf, dxfLumPath: body?.dxf_lum,
                                      outDir: path.join(sdk.dataDir, "ir"), ceilH: body?.ceil_h }));
    });
  });
});
