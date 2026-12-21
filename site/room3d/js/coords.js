/**
 * 光枢 / DIALux 右手系 Z-up（米）与 Three.js 右手系 Y-up 坐标转换边界。
 * 全站状态、碰撞检测与导出均使用 IR Z-up 米制坐标，仅在渲染层调用本模块。
 */

export const DEG2RAD = Math.PI / 180;
export const RAD2DEG = 180 / Math.PI;

/**
 * IR Z-up -> Three.js Y-up: (x, y, z) -> (x, z, -y)
 * 保持右手系（det = +1）：
 *   +X_ir -> +X_three（东）
 *   +Y_ir -> -Z_three（北）
 *   +Z_ir -> +Y_three（上）
 */
export function irToThree(x, y, z = 0) {
  return { x: Number(x), y: Number(z), z: -Number(y) };
}

/** Three.js Y-up -> IR Z-up: (tx, ty, tz) -> (tx, -tz, ty) */
export function threeToIr(tx, ty, tz) {
  return { x: Number(tx), y: -Number(tz), z: Number(ty) };
}

/**
 * IR 绕 +Z 逆时针旋转角（度）-> Three.js 绕 +Y 旋转角（弧度）。
 * 在映射 (x, y, z) -> (x, z, -y) 下，绕 +Z 逆时针转 90° 把 (1,0,0) 变为 (0,1,0)，
 * 映射后为 (1,0,0) -> (0,0,-1)，正好等于 Three.js 中绕 +Y 逆时针转 +90°。
 */
export function irRotZToThreeRotY(deg) {
  return (Number(deg || 0) * DEG2RAD);
}

/** 归一化角度到 [0, 360) */
export function normalizeDeg(deg) {
  let d = Number(deg || 0) % 360;
  if (d < 0) d += 360;
  return Math.abs(d) < 1e-9 || Math.abs(d - 360) < 1e-9 ? 0 : d;
}

/** 精确四舍五入 */
export function roundTo(val, digits = 4) {
  const f = 10 ** digits;
  const r = Math.round(Number(val) * f) / f;
  return Object.is(r, -0) ? 0 : r;
}

/**
 * 等价移植 OptiFlow src/optiflow/_m3d_geom.py::compute_placement_pos。
 * 将家具几何中心 centerM 转换为 DIALux 局部原点 CoordSys3D.origin，
 * 使旋转缩放后的世界包围盒中心精确对齐 centerM。
 */
export function computePlacementPos(centerM, rotZDeg, targetDimsM, pivotFx = 0, pivotFy = 0) {
  const rad = Number(rotZDeg || 0) * DEG2RAD;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const clx = Number(pivotFx || 0) * Number(targetDimsM[0]);
  const cly = Number(pivotFy || 0) * Number(targetDimsM[1]);
  const rx = clx * c - cly * s;
  const ry = clx * s + cly * c;
  return [
    roundTo(Number(centerM[0]) - rx, 4),
    roundTo(Number(centerM[1]) - ry, 4),
    roundTo(Number(centerM[2] ?? 0), 4),
  ];
}

/**
 * 等价移植 OptiFlow src/optiflow/_m3d_geom.py::wall_facing_rotation_z。
 * 对背板在局部 +Y（正面朝 -Y）的单面柜/架，依据最近墙体判定 0°/90°/180°/270° 朝内方向。
 */
export function wallFacingRotationZ(x0, y0, x1, y1, roomPolygon, defaultRotZ = 0) {
  if (!Array.isArray(roomPolygon) || roomPolygon.length < 3) return defaultRotZ;
  const w = x1 - x0;
  const len = y1 - y0;
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;
  const n = roomPolygon.length;
  const segs = [];
  for (let i = 0; i < n; i++) {
    const a = roomPolygon[i];
    const b = roomPolygon[(i + 1) % n];
    segs.push([Number(a[0]), Number(a[1]), Number(b[0]), Number(b[1])]);
  }
  if (w >= len) {
    let distN = Infinity;
    let distS = Infinity;
    for (const [ax, ay, bx, by] of segs) {
      if (Math.abs(ay - by) < 0.08 && Math.max(ax, bx) >= x0 - 0.15 && Math.min(ax, bx) <= x1 + 0.15) {
        const yw = (ay + by) / 2;
        if (yw >= cy - 0.05) distN = Math.min(distN, Math.abs(yw - y1));
        if (yw <= cy + 0.05) distS = Math.min(distS, Math.abs(y0 - yw));
      }
    }
    return distS < distN - 0.05 ? 180 : 0;
  }
  let distW = Infinity;
  let distE = Infinity;
  for (const [ax, ay, bx, by] of segs) {
    if (Math.abs(ax - bx) < 0.08 && Math.max(ay, by) >= y0 - 0.15 && Math.min(ay, by) <= y1 + 0.15) {
      const xw = (ax + bx) / 2;
      if (xw <= cx + 0.05) distW = Math.min(distW, Math.abs(x0 - xw));
      if (xw >= cx - 0.05) distE = Math.min(distE, Math.abs(xw - x1));
    }
  }
  return distE < distW - 0.05 ? 270 : 90;
}

/** 计算二维多边形有符号面积（CCW 为正） */
export function signedPolygonArea(poly) {
  if (!Array.isArray(poly) || poly.length < 3) return 0;
  let sum = 0;
  const n = poly.length;
  for (let i = 0; i < n; i++) {
    const [x1, y1] = poly[i];
    const [x2, y2] = poly[(i + 1) % n];
    sum += x1 * y2 - x2 * y1;
  }
  return 0.5 * sum;
}

/** 计算二维多边形面积（绝对值，m²） */
export function polygonArea(poly) {
  return Math.abs(signedPolygonArea(poly));
}

/** 返回逆时针（CCW）方向的多边形副本 */
export function ensureCCW(poly) {
  if (!Array.isArray(poly) || poly.length < 3) return poly;
  const copy = poly.map((p) => [Number(p[0]), Number(p[1])]);
  return signedPolygonArea(copy) < 0 ? copy.reverse() : copy;
}

/** 计算二维多边形轴对齐包围盒 */
export function polygonBounds(poly) {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const p of poly) {
    const x = Number(p[0]);
    const y = Number(p[1]);
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
  }
  return {
    minX,
    minY,
    maxX,
    maxY,
    width: maxX - minX,
    depth: maxY - minY,
    cx: (minX + maxX) / 2,
    cy: (minY + maxY) / 2,
  };
}
