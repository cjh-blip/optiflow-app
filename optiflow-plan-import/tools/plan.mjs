/* 核心逻辑（纯模块，不依赖 SDK）—— 便于自动化测试与复用。
   index.js 与 tests/ 都从这里取。 */
import { execFile } from "node:child_process";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { readdirSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const APP_ROOT = path.resolve(HERE, "..");
/* 路径参数化（Mac 点名的打包前置）：**环境变量 > 内置默认**。
   App 里无法传 CLI 参数，所以走环境变量；打包时改这里或注入环境即可。 */
export const REPO = process.env.GUANGSHU_REPO || "D:\\dev\\dialux-compiler";
export const PY = process.env.GUANGSHU_PY || "D:\\dev\\anaconda3\\python.exe";
export const CONFIG = path.join(HERE, "parse_config.json");
export const DEFAULT_CEIL_H = 4.0;
export const PROXY_KEYS = ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"];
/* 宿主（Electron 类）常自带一个 Python 并把 PYTHONHOME/PYTHONPATH 传下去；
   子进程继承到这些就会找不到自己的 site-packages（真机实测：ezdxf 报 ModuleNotFoundError）。
   对策：**不靠继承，显式构造**——剥掉污染项，把解释器自己的搜索路径直接写进去。 */
export const POISON_KEYS = ["PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONNOUSERSITE"];

export function childEnv(extra = {}) {
  const env = { ...process.env };
  for (const k of [...PROXY_KEYS, ...POISON_KEYS]) delete env[k];
  // 打包版跳过路径注入（包内不需要改 PYTHONPATH）
  if (process.env.GUANGSHU_NO_ENV_INJECT === "1") {
    return { ...env, ...extra };
  }
  const prefix = path.dirname(PY);                                  // 例：D:\dev\anaconda3

  /* 关键：ezdxf 装在 **user-site**（%APPDATA%\Python\Python311\site-packages），
     而宿主隔离 Python 时会把它挡掉。所以显式写进去；
     但宿主的 APPDATA 本身可能不对 —— 所以两条候选都扫，存在才收。 */
  const userSites = [];
  for (const base of [env.APPDATA, path.join(os.homedir(), "AppData", "Roaming")]) {
    if (!base) continue;
    const pyDir = path.join(base, "Python");
    try {
      for (const d of readdirSync(pyDir)) {
        if (/^Python\d+$/.test(d)) userSites.push(path.join(pyDir, d, "site-packages"));
      }
    } catch { /* 没有这个目录就算了 */ }
  }

  env.PYTHONPATH = [path.join(prefix, "Lib", "site-packages"), ...userSites, REPO, path.join(REPO, "src")]
    .filter(Boolean).join(";");
  env.PATH = [prefix, path.join(prefix, "Library", "bin"), path.join(prefix, "Scripts"),
              "C:\\Windows\\System32", "C:\\Windows", env.PATH || ""].filter(Boolean).join(";");
  env.PYTHONIOENCODING = "utf-8";
  env.PYTHONUTF8 = "1";
  env.SystemRoot = env.SystemRoot || "C:\\Windows";
  return { ...env, ...extra };
}

/** 便于自检：把构造出的 PYTHONPATH 报出来 */
export function describeChildPath() {
  return childEnv().PYTHONPATH;
}

/* 范围裁剪：本链「只做桌子 + 白板」，排除 9 件柜/架/靠墙件。
   证据来源：208 布局图的 MTEXT 标注（「后门柜」）+ 逐件轮廓几何，2026-10-10 人工逐件读过；
   id 见 `03_同源链打通/家具映射候选_20261010.md`。解析器不负责分类，这里只是把已定的口径显式化。 */
export const EXCLUDED_LINEARC = ["001", "002", "003", "006", "012", "014", "016", "018", "021"];

export function execFileP(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    execFile(cmd, args, { ...opts, maxBuffer: 32 * 1024 * 1024 }, (error, stdout, stderr) => {
      resolve({ code: error?.code ?? 0, error: error ? String(error.message || error) : null,
                stdout: String(stdout || ""), stderr: String(stderr || "") });
    });
  });
}

export function polygonArea(poly) {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i];
    const [x2, y2] = poly[(i + 1) % poly.length];
    a += x1 * y2 - x2 * y1;
  }
  return Math.abs(a) / 2;
}

/** IR → 摘要 + 完整性检查（纯函数，好测） */
export function summarize(ir) {
  const storey = ir?.storeys?.[0] ?? null;
  const spaces = storey?.spaces ?? [];
  const furniture = spaces.filter((s) => String(s?.name || "").startsWith("家具_"));
  let room = spaces.find((s) => (s?.luminaires || []).length > 0) ?? null;
  if (!room && spaces.length) {
    room = spaces.slice().sort((a, b) => (b?.polygon?.length || 0) - (a?.polygon?.length || 0))[0];
  }

  const poly = (room?.polygon ?? []).map((p) => [Number(p[0] || 0), Number(p[1] || 0)]);
  const lamps = room?.luminaires ?? [];
  const linear = lamps.filter((l) => l?.kind === "linear").length;
  const point = lamps.filter((l) => l?.kind === "point").length;
  const ceil = Number(lamps?.[0]?.z ?? 0) || null;
  const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]);
  const bbox = poly.length ? [Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)] : null;
  const closed = poly.length > 2 &&
    Math.abs(poly[0][0] - poly[poly.length - 1][0]) < 1e-6 &&
    Math.abs(poly[0][1] - poly[poly.length - 1][1]) < 1e-6;

  const checks = [
    { name: "有楼层与空间", pass: !!storey && spaces.length > 0, detail: `storeys=${ir?.storeys?.length ?? 0}, spaces=${spaces.length}` },
    { name: "房间轮廓点 ≥ 3", pass: poly.length >= 3, detail: `${poly.length} 点` },
    { name: "轮廓闭合（首尾重合）", pass: closed, detail: closed ? "是" : "否" },
    { name: "面积 > 0", pass: polygonArea(poly) > 0, detail: `${polygonArea(poly).toFixed(3)} m²` },
    { name: "识别到家具", pass: furniture.length > 0, detail: `${furniture.length} 件候选` },
    { name: "识别到灯位", pass: lamps.length > 0, detail: `${lamps.length} 个（线形 ${linear} + 点 ${point}）` },
  ];

  /* 范围裁剪（口径显式化）：候选 → 采用。柜/架不属本题范围，但**两边都报**，不藏数。 */
  const shortId = (name) => (String(name || "").match(/LINEARC_(\d+)/) || [, ""])[1];
  const excluded = furniture.filter((s) => EXCLUDED_LINEARC.includes(shortId(s.name)));
  const adopted = furniture.length - excluded.length;

  return {
    ok: checks.every((c) => c.pass),
    room: {
      name: room?.name ?? null,
      points: poly.length,
      area_m2: Number(polygonArea(poly).toFixed(3)),
      bbox_m: bbox ? bbox.map((v) => Number(v.toFixed(3))) : null,
      ceiling_h_m: ceil,
    },
    furniture: {
      count: furniture.length,                       // 解析器识别的候选
      adopted,                                       // 本链采用（排除柜/架后）
      excluded: excluded.length,
      excluded_ids: excluded.map((s) => shortId(s.name)),
      names: furniture.map((s) => String(s.name)),
    },
    luminaires: { total: lamps.length, linear, point },
    checks,
  };
}

/** 跑解析器并出摘要。outDir 由调用方给（App 里是 sdk.dataDir，测试里是临时目录） */
export async function parsePlan({ dxfPath, dxfLumPath = null, outDir, ceilH = DEFAULT_CEIL_H, timeoutMs = 180000, outName = null }) {
  if (!dxfPath || typeof dxfPath !== "string") throw new Error("缺少 dxf 路径");
  await mkdir(outDir, { recursive: true });
  const stamp = Date.now();
  const outJson = path.join(outDir, outName ? `${outName}.json` : `ir_${stamp}.json`);
  const cfgPath = path.join(outDir, outName ? `${outName}_cfg.json` : `cfg_${stamp}.json`);

  const cfg = JSON.parse(await readFile(CONFIG, "utf8"));
  cfg.default_ceil_h = Number(ceilH) > 0 ? Number(ceilH) : DEFAULT_CEIL_H;
  await writeFile(cfgPath, JSON.stringify(cfg, null, 2), "utf8");

  const env = childEnv();

  const args = [path.join(REPO, "src", "main.py"), "--dwg", dxfPath];
  if (dxfLumPath) args.push("--dwg-lighting", dxfLumPath);   // 灯位来自第二张图
  args.push("--config", cfgPath, "--out", outJson, "--format", "ir");

  const started = Date.now();
  const res = await execFileP(PY, args, { cwd: REPO, env, timeout: timeoutMs });
  const elapsed_ms = Date.now() - started;

  let ir = null, readErr = null;
  try { ir = JSON.parse(await readFile(outJson, "utf8")); } catch (e) { readErr = String(e.message || e); }

  if (!ir) {
    return { ok: false, elapsed_ms, dxf: dxfPath, cmd_code: res.code,
             error: readErr ? `IR 读取失败：${readErr}` : "解析器未产出 IR",
             stderr_tail: res.stderr.slice(-800), stdout_tail: res.stdout.slice(-800) };
  }
  return { ok: true, elapsed_ms, dxf: dxfPath, ir_path: outJson, ...summarize(ir) };
}

/** 从 IR 取「房间」（与 overlay.py 保持同一条规则：先取带灯的空间，否则取轮廓点最多的） */
export function roomOf(ir) {
  const spaces = ir?.storeys?.[0]?.spaces ?? [];
  let room = spaces.find((s) => (s?.luminaires || []).length > 0);
  if (!room && spaces.length) {
    room = spaces.slice().sort((a, b) => (b?.polygon?.length || 0) - (a?.polygon?.length || 0))[0];
  }
  return room ?? null;
}

/** 由一份 IR 组装 STF 文本 —— 路由与测试**共用这一条路**，避免“测试绕过产品路径”。 */
export async function buildStfFromIrPath(irPath, { ceilH = DEFAULT_CEIL_H, projectName = "optiflow_plan" } = {}) {
  const { buildStf } = await import("./stf.mjs");
  const ir = JSON.parse(await readFile(irPath, "utf8"));
  const room = roomOf(ir);
  if (!room) throw new Error("IR 里没有可用的房间");
  const text = buildStf({
    roomName: room.name,
    polygon: (room.polygon || []).map((q) => [Number(q[0]), Number(q[1])]),
    ceilH: Number(ceilH) > 0 ? Number(ceilH) : DEFAULT_CEIL_H,
    luminaires: (room.luminaires || []).map((l) => ({ kind: l.kind, x: l.x, y: l.y, z: l.z })),
    projectName,
  });
  return { text, room, nr_points: (room.polygon || []).length, nr_lums: (room.luminaires || []).length };
}

/** 一行摘要文本（给 AI 工具返回用） */
export function summaryLine(r) {
  if (!r?.ok) return `解析失败：${r?.error || "未知原因"}${r?.stderr_tail ? `\nstderr: ${r.stderr_tail}` : ""}`;
  const passed = r.checks.filter((c) => c.pass).length;
  return `房间 ${r.room.points} 点 / ${r.room.area_m2} m² / 高 ${r.room.ceiling_h_m ?? "?"} m｜` +
         `家具候选 ${r.furniture.count} 件（采用 ${r.furniture.adopted}：排除 ${r.furniture.excluded} 件柜/架）｜` +
         `灯位 ${r.luminaires.total} 个（线形 ${r.luminaires.linear} + 点 ${r.luminaires.point}）｜` +
         `完整性检查 ${passed}/${r.checks.length} 通过｜耗时 ${r.elapsed_ms} ms`;
}
