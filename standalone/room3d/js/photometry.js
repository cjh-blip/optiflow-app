/**
 * 快速工作面照度预估（仅作 3D 实时预览热力图，绝非 DIALux 终审合规判定）。
 * 模型：朗伯余弦配光直射照度（含灯具倾角/C0方向）× 维护系数 + 简化空腔互反射近似。
 */
import { DEG2RAD, polygonArea, polygonBounds } from './coords.js';
import { pointInPolygon } from './collision.js';

/** 伪彩色映射（蓝 -> 青 -> 绿 -> 黄 -> 橙红） */
export function heatColorRGB(val, vmin, vmax) {
  const span = Math.max(1e-6, vmax - vmin);
  const t = Math.max(0, Math.min(1, (val - vmin) / span));
  let r, g, b;
  if (t < 0.25) {
    const k = t / 0.25;
    r = 35;
    g = Math.round(90 + 115 * k);
    b = Math.round(215 + 25 * k);
  } else if (t < 0.5) {
    const k = (t - 0.25) / 0.25;
    r = Math.round(35 + 45 * k);
    g = Math.round(205 + 15 * k);
    b = Math.round(240 - 130 * k);
  } else if (t < 0.75) {
    const k = (t - 0.5) / 0.25;
    r = Math.round(80 + 165 * k);
    g = Math.round(220 - 15 * k);
    b = Math.round(110 - 70 * k);
  } else {
    const k = (t - 0.75) / 0.25;
    r = Math.round(245 - 5 * k);
    g = Math.round(205 - 125 * k);
    b = Math.round(40 - 10 * k);
  }
  return [r, g, b];
}

/** 估算简化互反射平均附加照度（基于房间室形指数与表面反射率） */
function estimateInterreflectionLux(totalEffectiveFlux, areaM2, roomH, refl) {
  if (areaM2 <= 0.1 || totalEffectiveFlux <= 0) return 0;
  const rc = Number(refl.ceiling ?? 0.7);
  const rw = Number(refl.wall ?? 0.5);
  const rf = Number(refl.floor ?? 0.2);
  // 简化等效平均反射系数近似二次以上反射贡献
  const rhoEff = Math.min(0.65, 0.28 * rc + 0.50 * rw + 0.22 * rf);
  const hFactor = Math.max(0.55, Math.min(1.0, 1.0 / (1.0 + 0.18 * (roomH / Math.sqrt(areaM2)))));
  const indirectFactor = (rhoEff / (1 - rhoEff)) * 0.28 * hFactor;
  return (totalEffectiveFlux / areaM2) * indirectFactor;
}

/**
 * 计算工作面照度网格与统计指标。
 */
export function estimateWorkplaneGrid(state, spacing = 0.35) {
  const room = state.room;
  const poly = room.polygon;
  const bounds = polygonBounds(poly);
  const areaM2 = polygonArea(poly);
  const wpH = Number(room.workplane_m ?? 0.75);
  const ceilH = Number(room.ceil_h ?? 3.0);
  const mf = Number(room.maintenance_factor ?? 0.8);
  const refl = room.reflectances || { ceiling: 0.7, wall: 0.5, floor: 0.2 };
  const lums = Array.isArray(state.luminaires) ? state.luminaires : [];

  const nx = Math.max(4, Math.min(48, Math.ceil(bounds.width / spacing)));
  const ny = Math.max(4, Math.min(48, Math.ceil(bounds.depth / spacing)));
  const dx = bounds.width / nx;
  const dy = bounds.depth / ny;

  const xs = [];
  const ys = [];
  for (let i = 0; i < nx; i++) xs.push(bounds.minX + (i + 0.5) * dx);
  for (let j = 0; j < ny; j++) ys.push(bounds.minY + (j + 0.5) * dy);

  const totalW = lums.reduce((acc, l) => acc + Number(l.power_w || 0) * Number(l.dimming ?? 1), 0);
  const totalEffFlux = lums.reduce(
    (acc, l) => acc + Number(l.flux_lm || 0) * Number(l.dimming ?? 1) * mf,
    0,
  );
  const indirectLux = estimateInterreflectionLux(totalEffFlux, areaM2, Math.max(0.5, ceilH - wpH), refl);

  // 预计算灯具光轴方向向量与中心光强
  const preLums = lums
    .filter((l) => Number(l.dimming ?? 1) > 0.005 && Number(l.flux_lm || 0) > 0)
    .map((l) => {
      const tilt = Number(l.tilt_deg || 0) * DEG2RAD;
      const c0 = Number(l.c0_deg || 0) * DEG2RAD;
      const dim = Number(l.dimming ?? 1);
      // 下照灯默认光轴 (0, 0, -1)，倾斜后按 tilt/c0 偏转
      const ax = Math.sin(tilt) * Math.cos(c0);
      const ay = Math.sin(tilt) * Math.sin(c0);
      const az = -Math.cos(tilt);
      const i0 = (Number(l.flux_lm) * dim * mf) / Math.PI; // 朗伯体 I0 = Φ / π
      return {
        x: Number(l.x),
        y: Number(l.y),
        z: Number(l.z ?? ceilH),
        ax,
        ay,
        az,
        i0,
      };
    });

  const values = [];
  let sum = 0;
  let count = 0;
  let minLx = Infinity;
  let maxLx = 0;

  for (let j = 0; j < ny; j++) {
    const py = ys[j];
    const row = [];
    for (let i = 0; i < nx; i++) {
      const px = xs[i];
      if (!pointInPolygon(px, py, poly, 1e-4)) {
        row.push(null);
        continue;
      }
      let e = indirectLux;
      for (const l of preLums) {
        const vx = px - l.x;
        const vy = py - l.y;
        const vz = wpH - l.z;
        if (vz >= -0.05) continue;
        const d2 = vx * vx + vy * vy + vz * vz;
        const d = Math.sqrt(d2);
        const ux = vx / d;
        const uy = vy / d;
        const uz = vz / d;
        // 相对灯具光轴的发射角余弦
        const cosEmit = ux * l.ax + uy * l.ay + uz * l.az;
        if (cosEmit <= 0) continue;
        // 水平工作面入射角余弦
        const cosInc = -uz;
        e += (l.i0 * cosEmit * cosInc) / Math.max(0.08, d2);
      }
      row.push(e);
      sum += e;
      count += 1;
      if (e < minLx) minLx = e;
      if (e > maxLx) maxLx = e;
    }
    values.push(row);
  }

  const avgLx = count > 0 ? sum / count : 0;
  const finalMin = count > 0 && Number.isFinite(minLx) ? minLx : 0;
  const u0 = avgLx > 1e-6 ? finalMin / avgLx : 0;
  const lpd = areaM2 > 1e-6 ? totalW / areaM2 : 0;

  return {
    xs,
    ys,
    values,
    bounds,
    nx,
    ny,
    avg_lx: avgLx,
    min_lx: finalMin,
    max_lx: maxLx,
    u0,
    lpd,
    total_w: totalW,
    area_m2: areaM2,
    source_track: 'preview_estimate_only',
  };
}

/** 将照度网格绘制到离屏 Canvas，供 Three.js 工作面贴图使用 */
export function drawHeatmapCanvas(grid, canvas) {
  const ctx = canvas.getContext('2d');
  if (!ctx || !grid || !grid.nx || !grid.ny) return;
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const img = ctx.createImageData(grid.nx, grid.ny);
  const data = img.data;
  const vmin = Math.max(0, grid.min_lx * 0.9);
  const vmax = Math.max(vmin + 20, grid.max_lx * 1.02);

  // Canvas 纹理 UV 的 Y=0 在图像顶部（对应 Three.js -Z / IR +Y 最大值）
  for (let j = 0; j < grid.ny; j++) {
    const srcRow = grid.values[grid.ny - 1 - j];
    for (let i = 0; i < grid.nx; i++) {
      const val = srcRow[i];
      const idx = (j * grid.nx + i) * 4;
      if (val == null) {
        data[idx + 3] = 0;
      } else {
        const [r, g, b] = heatColorRGB(val, vmin, vmax);
        data[idx] = r;
        data[idx + 1] = g;
        data[idx + 2] = b;
        data[idx + 3] = 185;
      }
    }
  }

  // 先写到临时小画布再双线性放大，呈现平滑等照度渐变
  const tmp = document.createElement('canvas');
  tmp.width = grid.nx;
  tmp.height = grid.ny;
  tmp.getContext('2d').putImageData(img, 0, 0);

  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(tmp, 0, 0, w, h);

  // 叠加淡网格线增强空间尺度感
  ctx.strokeStyle = 'rgba(255,255,255,0.16)';
  ctx.lineWidth = 1;
  const stepX = w / Math.max(1, Math.round(grid.bounds.width));
  const stepY = h / Math.max(1, Math.round(grid.bounds.depth));
  for (let gx = 0; gx <= w; gx += stepX) {
    ctx.beginPath();
    ctx.moveTo(gx, 0);
    ctx.lineTo(gx, h);
    ctx.stroke();
  }
  for (let gy = 0; gy <= h; gy += stepY) {
    ctx.beginPath();
    ctx.moveTo(0, gy);
    ctx.lineTo(w, gy);
    ctx.stroke();
  }
}
