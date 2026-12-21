/**
 * 2D 墙体防穿墙约束、旋转包围盒（OBB）碰撞检测与贴墙吸附。
 * 全部计算在 IR Z-up XY 平面（米）进行。
 */
import { DEG2RAD, ensureCCW, normalizeDeg, polygonBounds, RAD2DEG } from './coords.js';

/** 返回家具 OBB 的 4 个世界坐标角点 [x, y]（逆时针） */
export function obbCorners2D(cx, cy, sx, sy, rotZDeg = 0) {
  const rad = Number(rotZDeg || 0) * DEG2RAD;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const hx = Number(sx) / 2;
  const hy = Number(sy) / 2;
  const local = [
    [-hx, -hy],
    [hx, -hy],
    [hx, hy],
    [-hx, hy],
  ];
  return local.map(([lx, ly]) => [cx + lx * c - ly * s, cy + lx * s + ly * c]);
}

/** 计算 OBB 对应的世界坐标 AABB: [minX, minY, maxX, maxY] */
export function obbToAabb(cx, cy, sx, sy, rotZDeg = 0) {
  const corners = obbCorners2D(cx, cy, sx, sy, rotZDeg);
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const [x, y] of corners) {
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
  }
  return [minX, minY, maxX, maxY];
}

/** 点到线段最近点及距离 */
export function projectPointToSegment(px, py, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const lenSq = dx * dx + dy * dy;
  if (lenSq < 1e-12) {
    return { x: ax, y: ay, t: 0, dist: Math.hypot(px - ax, py - ay) };
  }
  let t = ((px - ax) * dx + (py - ay) * dy) / lenSq;
  t = Math.max(0, Math.min(1, t));
  const qx = ax + t * dx;
  const qy = ay + t * dy;
  return { x: qx, y: qy, t, dist: Math.hypot(px - qx, py - qy) };
}

/** 判断点是否在多边形内部或边界上（射线法 + 边容差） */
export function pointInPolygon(px, py, poly, eps = 1e-6) {
  if (!Array.isArray(poly) || poly.length < 3) return false;
  const n = poly.length;
  for (let i = 0; i < n; i++) {
    const [ax, ay] = poly[i];
    const [bx, by] = poly[(i + 1) % n];
    if (projectPointToSegment(px, py, ax, ay, bx, by).dist <= eps) return true;
  }
  let inside = false;
  for (let i = 0, j = n - 1; i < n; j = i++) {
    const xi = Number(poly[i][0]);
    const yi = Number(poly[i][1]);
    const xj = Number(poly[j][0]);
    const yj = Number(poly[j][1]);
    const intersect = (yi > py) !== (yj > py) && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

/** 构造 CCW 多边形的墙段列表（含朝室内的单位法向 nx, ny） */
export function buildWallSegments(roomPolygon) {
  const ccw = ensureCCW(roomPolygon);
  const segs = [];
  const n = ccw.length;
  for (let i = 0; i < n; i++) {
    const [ax, ay] = ccw[i];
    const [bx, by] = ccw[(i + 1) % n];
    const dx = bx - ax;
    const dy = by - ay;
    const len = Math.hypot(dx, dy);
    if (len < 1e-9) continue;
    // CCW 边向量 (dx, dy) 左侧即为朝室内的单位法向 (-dy/len, dx/len)
    segs.push({
      segIndex: i,
      ax,
      ay,
      bx,
      by,
      len,
      tx: dx / len,
      ty: dy / len,
      nx: -dy / len,
      ny: dx / len,
      wallAngleDeg: normalizeDeg(Math.atan2(dy, dx) * RAD2DEG),
    });
  }
  return segs;
}

/** 找到距离 (px, py) 最近的墙段 */
export function nearestWallSegment(px, py, roomPolygon) {
  const segs = buildWallSegments(roomPolygon);
  let best = null;
  for (const s of segs) {
    const proj = projectPointToSegment(px, py, s.ax, s.ay, s.bx, s.by);
    if (!best || proj.dist < best.dist) {
      best = {
        ...s,
        projX: proj.x,
        projY: proj.y,
        t: proj.t,
        dist: proj.dist,
      };
    }
  }
  return best;
}

/** 计算旋转 OBB 在单位方向向量 (nx, ny) 上的投影半宽 */
export function obbHalfExtentAlong(sx, sy, rotZDeg, nx, ny) {
  const rad = Number(rotZDeg || 0) * DEG2RAD;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const hx = Number(sx) / 2;
  const hy = Number(sy) / 2;
  return Math.abs(nx * c + ny * s) * hx + Math.abs(-nx * s + ny * c) * hy;
}

/** 判断家具全部 4 个角点（以及中心）是否都在房间内 */
export function isFurnitureInsideRoom(x, y, sx, sy, rotZDeg, roomPolygon, clearance = 0) {
  if (!pointInPolygon(x, y, roomPolygon, 1e-4)) return false;
  const corners = obbCorners2D(x, y, sx + clearance * 2, sy + clearance * 2, rotZDeg);
  for (const [cx, cy] of corners) {
    if (!pointInPolygon(cx, cy, roomPolygon, 1e-4)) return false;
  }
  return true;
}

/**
 * 将点约束在房间多边形内部（灯具拖拽等点对象使用）
 */
export function clampPointToRoom(x, y, roomPolygon, margin = 0.05) {
  const segs = buildWallSegments(roomPolygon);
  if (segs.length === 0) return { x, y };
  let px = Number(x);
  let py = Number(y);
  if (!pointInPolygon(px, py, roomPolygon, 1e-5)) {
    const best = nearestWallSegment(px, py, roomPolygon);
    if (best) {
      px = best.projX + best.nx * margin;
      py = best.projY + best.ny * margin;
    }
  }
  // 留出最小安全边际
  for (let iter = 0; iter < 4; iter++) {
    let moved = false;
    for (const s of segs) {
      const proj = projectPointToSegment(px, py, s.ax, s.ay, s.bx, s.by);
      if (proj.dist < margin) {
        const signed = (px - s.ax) * s.nx + (py - s.ay) * s.ny;
        if (signed < margin) {
          const push = margin - signed;
          px += s.nx * push;
          py += s.ny * push;
          moved = true;
        }
      }
    }
    if (!moved) break;
  }
  if (!pointInPolygon(px, py, roomPolygon, 1e-5)) {
    const b = polygonBounds(roomPolygon);
    return { x: b.cx, y: b.cy };
  }
  return { x: px, y: py };
}

/**
 * 家具防穿墙约束：
 * 确保中心与 4 个 OBB 角点均位于房间多边形内部（支持凹 L 型房间）。
 * 若超出则沿最近墙体朝内法向迭代推回；仍无法容纳时回退到 lastValid。
 */
export function clampFurnitureToRoom(item, roomPolygon, opts = {}) {
  const margin = Number(opts.margin ?? 0.005);
  const sx = Number(item.dims_m[0]);
  const sy = Number(item.dims_m[1]);
  const rotZ = Number(item.rotation || 0);
  const segs = buildWallSegments(roomPolygon);
  if (segs.length === 0) return { x: item.x, y: item.y, clamped: false };

  let x = Number(item.x);
  let y = Number(item.y);
  if (isFurnitureInsideRoom(x, y, sx, sy, rotZ, roomPolygon, margin)) {
    return { x, y, clamped: false };
  }

  let clamped = true;
  // 若中心本身已跑出房间，先拉回最近墙内侧
  if (!pointInPolygon(x, y, roomPolygon, 1e-5)) {
    const w = nearestWallSegment(x, y, roomPolygon);
    if (w) {
      const halfExt = obbHalfExtentAlong(sx, sy, rotZ, w.nx, w.ny);
      x = w.projX + w.nx * (halfExt + margin);
      y = w.projY + w.ny * (halfExt + margin);
    }
  }

  // 最多 6 轮按越界角点向内推回
  for (let iter = 0; iter < 6; iter++) {
    const corners = obbCorners2D(x, y, sx, sy, rotZ);
    let anyOutside = false;
    let pushX = 0;
    let pushY = 0;

    for (const [cx, cy] of corners) {
      if (!pointInPolygon(cx, cy, roomPolygon, 1e-4)) {
        anyOutside = true;
        const w = nearestWallSegment(cx, cy, roomPolygon);
        if (!w) continue;
        // 计算该角点相对墙面的有符号距离（负值为穿透到墙外）
        const signed = (cx - w.ax) * w.nx + (cy - w.ay) * w.ny;
        const delta = Math.max(margin - signed, w.dist + margin);
        if (Math.abs(delta * w.nx) > Math.abs(pushX)) pushX = delta * w.nx;
        if (Math.abs(delta * w.ny) > Math.abs(pushY)) pushY = delta * w.ny;
      } else if (margin > 0) {
        for (const s of segs) {
          const proj = projectPointToSegment(cx, cy, s.ax, s.ay, s.bx, s.by);
          if (proj.dist < margin) {
            const signed = (cx - s.ax) * s.nx + (cy - s.ay) * s.ny;
            if (signed < margin && signed >= -0.05) {
              const p = margin - signed;
              pushX += s.nx * p;
              pushY += s.ny * p;
            }
          }
        }
      }
    }

    if (!anyOutside && Math.hypot(pushX, pushY) < 1e-6) break;
    x += pushX;
    y += pushY;
    if (isFurnitureInsideRoom(x, y, sx, sy, rotZ, roomPolygon, 0)) break;
  }

  if (!isFurnitureInsideRoom(x, y, sx, sy, rotZ, roomPolygon, 0)) {
    // 凹角/过窄走廊兜底：回到上一合法位置，否则尝试房间中心
    if (
      opts.lastValid &&
      isFurnitureInsideRoom(opts.lastValid.x, opts.lastValid.y, sx, sy, rotZ, roomPolygon, 0)
    ) {
      return { x: opts.lastValid.x, y: opts.lastValid.y, clamped: true };
    }
    const b = polygonBounds(roomPolygon);
    if (isFurnitureInsideRoom(b.cx, b.cy, sx, sy, rotZ, roomPolygon, 0)) {
      return { x: b.cx, y: b.cy, clamped: true };
    }
    // 极端情况下退回到中心钳制，保证至少中心在房间内
    const cp = clampPointToRoom(x, y, roomPolygon, 0.05);
    return { x: cp.x, y: cp.y, clamped: true };
  }
  return { x, y, clamped };
}

/**
 * 贴墙吸附（Snap to Wall）：
 * 当家具某侧距离最近墙体 <= snapThresholdM 时，精确贴合墙内侧并做防穿墙校验。
 */
export function snapFurnitureToWall(item, roomPolygon, snapThresholdM = 0.25, wallGapM = 0.01) {
  const segs = buildWallSegments(roomPolygon);
  const sx = Number(item.dims_m[0]);
  const sy = Number(item.dims_m[1]);
  const rotZ = Number(item.rotation || 0);
  let x = Number(item.x);
  let y = Number(item.y);
  let snappedWallIndex = -1;
  let wallNormal = null;

  let bestGap = snapThresholdM;
  let bestShift = null;

  for (const s of segs) {
    const proj = projectPointToSegment(x, y, s.ax, s.ay, s.bx, s.by);
    // 投影必须在墙段有效范围附近（允许轻微靠近角落）
    const signed = (x - s.ax) * s.nx + (y - s.ay) * s.ny;
    if (signed < 0) continue;
    if (proj.t < 0.0 || proj.t > 1.0) continue;
    // 确保水平投影确实落在这条墙的跨度内
    const txDist = Math.abs((x - proj.x) * s.tx + (y - proj.y) * s.ty);
    if (txDist > 0.05) continue;

    const halfExt = obbHalfExtentAlong(sx, sy, rotZ, s.nx, s.ny);
    const gap = signed - halfExt;
    if (gap >= -0.08 && gap <= bestGap) {
      const candX = x + s.nx * (wallGapM - gap);
      const candY = y + s.ny * (wallGapM - gap);
      if (isFurnitureInsideRoom(candX, candY, sx, sy, rotZ, roomPolygon, 0)) {
        bestGap = gap;
        bestShift = { x: candX, y: candY, idx: s.segIndex, normal: [s.nx, s.ny] };
      }
    }
  }

  if (bestShift) {
    x = bestShift.x;
    y = bestShift.y;
    snappedWallIndex = bestShift.idx;
    wallNormal = bestShift.normal;
  }

  return { x, y, snappedWallIndex, wallNormal };
}

/** 检测两多边形 OBB 是否重叠（SAT 分离轴定理） */
function obbsOverlap(a, b) {
  const polyA = obbCorners2D(a.x, a.y, a.dims_m[0], a.dims_m[1], a.rotation || 0);
  const polyB = obbCorners2D(b.x, b.y, b.dims_m[0], b.dims_m[1], b.rotation || 0);
  const polys = [polyA, polyB];
  for (const poly of polys) {
    for (let i = 0; i < 4; i++) {
      const p1 = poly[i];
      const p2 = poly[(i + 1) % 4];
      const ax = -(p2[1] - p1[1]);
      const ay = p2[0] - p1[0];
      let minA = Infinity;
      let maxA = -Infinity;
      for (const p of polyA) {
        const proj = ax * p[0] + ay * p[1];
        if (proj < minA) minA = proj;
        if (proj > maxA) maxA = proj;
      }
      let minB = Infinity;
      let maxB = -Infinity;
      for (const p of polyB) {
        const proj = ax * p[0] + ay * p[1];
        if (proj < minB) minB = proj;
        if (proj > maxB) maxB = proj;
      }
      // 允许 1cm 容差避免贴靠时误报
      const tol = Math.hypot(ax, ay) * 0.01;
      if (maxA <= minB + tol || maxB <= minA + tol) return false;
    }
  }
  return true;
}

/** 返回存在水平面投影重叠的家具 ID 集合 */
export function detectFurnitureOverlaps(items) {
  const colliding = new Set();
  if (!Array.isArray(items)) return colliding;
  for (let i = 0; i < items.length; i++) {
    const a = items[i];
    // 挂壁/桌面小物允许垂直错层，不做地面重叠警告
    if ((a.min_z_m || 0) > 0.6) continue;
    for (let j = i + 1; j < items.length; j++) {
      const b = items[j];
      if ((b.min_z_m || 0) > 0.6) continue;
      if (a.ir_kind === 'equipment' || b.ir_kind === 'equipment') continue;
      if (obbsOverlap(a, b)) {
        colliding.add(a.id);
        colliding.add(b.id);
      }
    }
  }
  return colliding;
}
