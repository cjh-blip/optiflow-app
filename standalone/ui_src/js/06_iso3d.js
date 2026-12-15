// ── v1.9.0 纯前端零依赖 Canvas 2.5D/3D 空间轴测预览 ───────────────────────────
const ISO3D = {
  yaw: -0.64,
  pitch: 0.56,
  scene: null,
  layers: { cones: true, heat: true, walls: true },
};

function _heatColor(val, vmin, vmax) {
  const span = Math.max(1e-6, vmax - vmin);
  const t = Math.max(0, Math.min(1, (val - vmin) / span));
  const r = Math.round(t < 0.5 ? 50 + 380 * t : 240);
  const g = Math.round(t < 0.5 ? 130 + 180 * t : 220 - 150 * (t - 0.5) * 2);
  const b = Math.round(t < 0.5 ? 220 - 260 * t : 60);
  return `rgba(${r},${g},${b},0.62)`;
}

function _polyFromItem(item) {
  if (Array.isArray(item.polygon) && item.polygon.length >= 3) {
    return item.polygon.map((p) => Array.isArray(p) ? [Number(p[0]), Number(p[1])] : [Number(p.x), Number(p.y)]);
  }
  if (Array.isArray(item.bbox) && item.bbox.length === 4) {
    const [x0, y0, x1, y1] = item.bbox.map(Number);
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  }
  if (item.x != null && item.y != null) {
    const hx = Number(item.sx || item.width || 1.0) / 2;
    const hy = Number(item.sy || item.depth || 0.8) / 2;
    const cx = Number(item.x), cy = Number(item.y);
    return [[cx - hx, cy - hy], [cx + hx, cy - hy], [cx + hx, cy + hy], [cx - hx, cy + hy]];
  }
  return [];
}

function renderIso3dScene(scene) {
  const canvas = $('iso3d-canvas');
  const wrap = $('iso3d-wrap');
  if (!canvas || !wrap) return;
  ISO3D.scene = scene || null;

  const cs = getComputedStyle(document.documentElement);
  const cFg = cs.getPropertyValue('--fg').trim() || '#2d2d2d';
  const cDim = cs.getPropertyValue('--fg-dim').trim() || '#666';
  const cLine = cs.getPropertyValue('--line-strong').trim() || '#999';
  const cAccent = cs.getPropertyValue('--accent').trim() || '#e8923c';
  const cAccentDeep = cs.getPropertyValue('--accent-deep').trim() || '#c76c19';
  const cSurface = cs.getPropertyValue('--surface').trim() || '#ffffff';
  const isDark = currentTheme();

  const w = Math.max(320, wrap.clientWidth || 640);
  const h = Math.max(220, wrap.clientHeight || 300);
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  if (!scene || !Array.isArray(scene.room_polygon) || scene.room_polygon.length < 3) {
    ctx.fillStyle = cDim;
    ctx.font = '13px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('先在第 1 步「解析并核对」或传入运行数据，即可渲染 2.5D/3D 空间轴测预览', w / 2, h / 2);
    canvas.dataset.renderedStats = JSON.stringify({ walls: 0, zones: 0, openings: 0, furniture: 0, luminaires: 0, cones: 0, heatCells: 0, theme: isDark ? 'dark' : 'light' });
    return;
  }

  const ring = scene.room_polygon.map((p) => Array.isArray(p) ? [Number(p[0]), Number(p[1])] : [Number(p.x), Number(p.y)]);
  const xs = ring.map((p) => p[0]);
  const ys = ring.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const ceilH = Math.max(2.0, Number(scene.ceiling_height_m || 3.0));
  const wpH = Number(scene.workplane_m || 0.75);
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2, cz = ceilH * 0.45;
  const span = Math.max(2.0, maxX - minX, maxY - minY, ceilH * 1.4);
  const scale = Math.min(w, h) * 0.68 / span;
  const cyaw = Math.cos(ISO3D.yaw), syaw = Math.sin(ISO3D.yaw);
  const cpitch = Math.cos(ISO3D.pitch), spitch = Math.sin(ISO3D.pitch);

  function proj(x, y, z) {
    const rx = (x - cx) * cyaw - (y - cy) * syaw;
    const ry = (x - cx) * syaw + (y - cy) * cyaw;
    const dz = z - cz;
    return {
      sx: w * 0.5 + rx * scale,
      sy: h * 0.54 + (ry * spitch - dz * cpitch) * scale,
      depth: ry * cpitch + dz * spitch,
    };
  }

  function fillPoly(pts3d, fill, stroke, lineW = 1, dash = []) {
    const ps = pts3d.map((p) => proj(p[0], p[1], p[2]));
    ctx.save();
    if (dash.length) ctx.setLineDash(dash);
    ctx.beginPath();
    ps.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.sx, p.sy) : ctx.lineTo(p.sx, p.sy)));
    ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lineW; ctx.stroke(); }
    ctx.restore();
    return ps.reduce((acc, p) => acc + p.depth, 0) / Math.max(1, ps.length);
  }

  // 1) 地面轮廓
  fillPoly(ring.map(([x, y]) => [x, y, 0]), isDark ? 'rgba(255,255,255,0.03)' : 'rgba(0,0,0,0.03)', cLine, 1.4);

  // 2) 工作面热力网格投影
  let heatCells = 0;
  const hm = scene.heatmap;
  if (ISO3D.layers.heat && hm && Array.isArray(hm.xs) && Array.isArray(hm.ys) && Array.isArray(hm.values)) {
    const hxs = hm.xs, hys = hm.ys, vals = hm.values;
    const dx = hxs.length > 1 ? Math.abs(hxs[1] - hxs[0]) * 0.5 : 0.3;
    const dy = hys.length > 1 ? Math.abs(hys[1] - hys[0]) * 0.5 : 0.3;
    const vmin = Number(hm.vmin ?? 0), vmax = Number(hm.vmax ?? 500);
    for (let iy = 0; iy < hys.length; iy++) {
      const row = vals[iy] || [];
      for (let ix = 0; ix < hxs.length; ix++) {
        const v = row[ix];
        if (v == null) continue;
        const gx = Number(hxs[ix]), gy = Number(hys[iy]);
        fillPoly(
          [[gx - dx, gy - dy, wpH], [gx + dx, gy - dy, wpH], [gx + dx, gy + dy, wpH], [gx - dx, gy + dy, wpH]],
          _heatColor(Number(v), vmin, vmax),
          null,
        );
        heatCells++;
      }
    }
  }

  // 3) 画家队列：墙体 + 家具 + 门窗 + 吊顶分区 + 光锥
  const drawables = [];
  let wallCount = 0;
  if (ISO3D.layers.walls) {
    for (let i = 0; i < ring.length; i++) {
      const [x1, y1] = ring[i];
      const [x2, y2] = ring[(i + 1) % ring.length];
      const pts = [[x1, y1, 0], [x2, y2, 0], [x2, y2, ceilH], [x1, y1, ceilH]];
      const d = pts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / 4;
      drawables.push({
        depth: d,
        draw: () => fillPoly(pts, isDark ? 'rgba(255,255,255,0.04)' : 'rgba(60,70,90,0.06)', cLine, 1.1),
      });
      wallCount++;
    }
  }

  let openCount = 0;
  (scene.openings || []).forEach((op) => {
    const c = Array.isArray(op.center) ? op.center : [op.x, op.y];
    if (c[0] == null || c[1] == null) return;
    const ox = Number(c[0]), oy = Number(c[1]);
    const ow = Math.max(0.5, Number(op.width_m || op.width || 1.2)) * 0.5;
    const oh = Math.max(0.8, Number(op.height_m || op.height || (op.kind === 'door' ? 2.1 : 1.4)));
    const z0 = op.kind === 'door' ? 0.0 : Number(op.sill_m || 0.85);
    const onYWall = Math.min(Math.abs(ox - minX), Math.abs(ox - maxX)) < Math.min(Math.abs(oy - minY), Math.abs(oy - maxY));
    const pts = onYWall
      ? [[ox, oy - ow, z0], [ox, oy + ow, z0], [ox, oy + ow, z0 + oh], [ox, oy - ow, z0 + oh]]
      : [[ox - ow, oy, z0], [ox + ow, oy, z0], [ox + ow, oy, z0 + oh], [ox - ow, oy, z0 + oh]];
    const d = pts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / 4 + 0.05;
    const isWin = String(op.kind || '').toLowerCase() === 'window';
    drawables.push({
      depth: d,
      draw: () => fillPoly(pts, isWin ? 'rgba(90,180,245,0.28)' : 'rgba(210,145,75,0.32)', isWin ? '#58b4f5' : cAccentDeep, 1.5),
    });
    openCount++;
  });

  let furnCount = 0;
  (scene.furniture || []).forEach((f) => {
    const fPoly = _polyFromItem(f);
    if (fPoly.length < 3) return;
    const fh = Math.max(0.3, Number(f.height_m || 0.75));
    const topPts = fPoly.map(([x, y]) => [x, y, fh]);
    const topD = topPts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / topPts.length;
    drawables.push({
      depth: topD,
      draw: () => {
        for (let i = 0; i < fPoly.length; i++) {
          const [x1, y1] = fPoly[i], [x2, y2] = fPoly[(i + 1) % fPoly.length];
          fillPoly([[x1, y1, 0], [x2, y2, 0], [x2, y2, fh], [x1, y1, fh]], isDark ? 'rgba(232,146,60,0.16)' : 'rgba(232,146,60,0.20)', cAccentDeep, 1);
        }
        fillPoly(topPts, isDark ? 'rgba(232,146,60,0.28)' : 'rgba(232,146,60,0.34)', cAccentDeep, 1.2);
      },
    });
    furnCount++;
  });

  let zoneCount = 0;
  (scene.ceiling_zones || []).forEach((z, zi) => {
    const zPoly = _polyFromItem(z);
    if (zPoly.length < 3) return;
    const zh = Number(z.height_m || ceilH);
    const pts = zPoly.map(([x, y]) => [x, y, zh]);
    const d = pts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / pts.length;
    drawables.push({
      depth: d,
      draw: () => {
        fillPoly(pts, isDark ? 'rgba(130,180,255,0.10)' : 'rgba(70,130,210,0.10)', '#4b86d4', 1.4, [5, 3]);
        const lp = proj(pts[0][0], pts[0][1], zh);
        ctx.fillStyle = cFg;
        ctx.font = '11px sans-serif';
        ctx.fillText(`${z.name || '分区' + (zi + 1)} Z=${zh.toFixed(2)}m`, lp.sx + 4, lp.sy - 4);
      },
    });
    zoneCount++;
  });

  let lumCount = 0;
  let coneCount = 0;
  (scene.luminaires || []).forEach((lum) => {
    const lx = Number(lum.x), ly = Number(lum.y), lz = Number(lum.z || ceilH);
    const dim = Number(lum.dimming ?? 1.0);
    const tilt = Number(lum.tilt_deg || 0.0);
    const c0 = Number(lum.c0_deg || 0.0);
    const psi = (c0 * Math.PI) / 180;
    const beta = (tilt * Math.PI) / 180;
    const bx = Math.sin(beta) * Math.cos(psi);
    const by = Math.sin(beta) * Math.sin(psi);
    const bz = -Math.cos(beta);
    const dropH = Math.max(0.4, lz - wpH);
    const tHit = dropH / Math.max(0.2, -bz);
    const hx = lx + bx * tHit;
    const hy = ly + by * tHit;
    const lp = proj(lx, ly, lz);
    const hp = proj(hx, hy, wpH);

    drawables.push({
      depth: lp.depth + 0.1,
      draw: () => {
        if (ISO3D.layers.cones && dim > 0.02) {
          const rad = Math.max(0.35, Math.min(1.4, dropH * 0.34));
          const ringPts = [];
          for (let k = 0; k < 12; k++) {
            const ang = (k / 12) * Math.PI * 2;
            ringPts.push([hx + Math.cos(ang) * rad, hy + Math.sin(ang) * rad, wpH]);
          }
          const alpha = (0.08 + 0.14 * dim).toFixed(2);
          ctx.save();
          ctx.fillStyle = `rgba(232,146,60,${alpha})`;
          ctx.strokeStyle = `rgba(232,146,60,${(0.35 + 0.4 * dim).toFixed(2)})`;
          ctx.lineWidth = 1;
          for (let k = 0; k < 12; k += 2) {
            const pA = proj(...ringPts[k]), pB = proj(...ringPts[(k + 2) % 12]);
            ctx.beginPath();
            ctx.moveTo(lp.sx, lp.sy);
            ctx.lineTo(pA.sx, pA.sy);
            ctx.lineTo(pB.sx, pB.sy);
            ctx.closePath();
            ctx.fill();
          }
          ctx.beginPath();
          ctx.moveTo(lp.sx, lp.sy);
          ctx.lineTo(hp.sx, hp.sy);
          ctx.stroke();
          ctx.restore();
          coneCount++;
        }
        ctx.save();
        ctx.fillStyle = dim > 0.05 ? cAccent : cDim;
        ctx.strokeStyle = cSurface;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(lp.sx, lp.sy, 4.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        if (Math.abs(tilt) >= 0.5) {
          ctx.fillStyle = cFg;
          ctx.font = '10px sans-serif';
          ctx.fillText(`${tilt.toFixed(0)}°`, lp.sx + 6, lp.sy + 3);
        }
        ctx.restore();
      },
    });
    lumCount++;
  });

  drawables.sort((a, b) => a.depth - b.depth);
  drawables.forEach((d) => d.draw());

  ctx.save();
  ctx.fillStyle = cDim;
  ctx.font = '11px sans-serif';
  ctx.fillText(`层高 ${ceilH.toFixed(2)}m · 灯具 ${lumCount} · 分区 ${zoneCount} · 门窗 ${openCount} · 家具 ${furnCount}`, 10, h - 10);
  ctx.restore();

  canvas.dataset.renderedStats = JSON.stringify({
    walls: wallCount,
    zones: zoneCount,
    openings: openCount,
    furniture: furnCount,
    luminaires: lumCount,
    cones: coneCount,
    heatCells,
    theme: isDark ? 'dark' : 'light',
  });
}

window.__gsRenderIso3d = renderIso3dScene;

async function openIso3dView() {
  if (!LAST_RUN) {
    renderIso3dScene(ISO3D.scene);
    renderPhotoBanner('iso3d', null);
    return;
  }
  try {
    const r = await (await fetch(`/api/meta/scene3d?run_id=${encodeURIComponent(LAST_RUN)}`)).json();
    if (r && r.ok) {
      if (r.heatmap && r.heatmap.predicted_avg_lx != null) {
        if (PHOTO_VIZ.eval && PHOTO_VIZ.eval.run_id === LAST_RUN && PHOTO_VIZ.eval.predicted_avg_lx != null) {
          r.heatmap.predicted_avg_lx = PHOTO_VIZ.eval.predicted_avg_lx;
          if (PHOTO_VIZ.eval.predicted_u0 != null) r.heatmap.predicted_u0 = PHOTO_VIZ.eval.predicted_u0;
        } else {
          if (!RES.est || RES.est.source === 'photometry_eval' || RES.est.source === 'scene3d') {
            RES.est = {
              available: true,
              source: 'photometry_eval',
              e_avg: r.heatmap.predicted_avg_lx,
              e_min: r.heatmap.vmin,
              u0: r.heatmap.predicted_u0,
            };
            renderRes();
          }
          if (!PHOTO_VIZ.eval || PHOTO_VIZ.eval.run_id !== LAST_RUN) {
            PHOTO_VIZ.eval = {
              ok: true,
              run_id: LAST_RUN,
              predicted_avg_lx: r.heatmap.predicted_avg_lx,
              predicted_min_lx: r.heatmap.vmin,
              predicted_u0: r.heatmap.predicted_u0,
            };
          }
        }
      }
      if ((r.furniture_by_tier || (Array.isArray(r.furniture) && r.furniture.some((f) => f && f.tier)))
          && typeof renderFurnitureTierCard === 'function') {
        renderFurnitureTierCard({ by_tier: r.furniture_by_tier, items: r.furniture });
      }
      renderIso3dScene(r);
      renderPhotoBanner('iso3d', 'ok');
    } else {
      renderIso3dScene(null);
    }
  } catch {
    renderIso3dScene(ISO3D.scene);
  }
}

(function initIso3dControls() {
  const c = $('iso3d-canvas');
  let drag = null;
  if (c) {
    c.addEventListener('mousedown', (e) => {
      drag = { x: e.clientX, y: e.clientY, yaw: ISO3D.yaw, pitch: ISO3D.pitch };
      c.classList.add('grabbing');
    });
    window.addEventListener('mousemove', (e) => {
      if (!drag) return;
      ISO3D.yaw = drag.yaw + (e.clientX - drag.x) * 0.01;
      ISO3D.pitch = Math.max(0.15, Math.min(1.25, drag.pitch + (e.clientY - drag.y) * 0.008));
      renderIso3dScene(ISO3D.scene);
    });
    window.addEventListener('mouseup', () => {
      if (!drag) return;
      drag = null;
      c.classList.remove('grabbing');
    });
  }
  if ($('iso-rot-l')) $('iso-rot-l').onclick = () => { ISO3D.yaw -= 0.25; renderIso3dScene(ISO3D.scene); };
  if ($('iso-rot-r')) $('iso-rot-r').onclick = () => { ISO3D.yaw += 0.25; renderIso3dScene(ISO3D.scene); };
  if ($('iso-reset')) $('iso-reset').onclick = () => { ISO3D.yaw = -0.64; ISO3D.pitch = 0.56; renderIso3dScene(ISO3D.scene); };
  [['iso-layer-cones', 'cones'], ['iso-layer-heat', 'heat'], ['iso-layer-walls', 'walls']].forEach(([bid, key]) => {
    const btn = $(bid);
    if (!btn) return;
    btn.onclick = () => {
      ISO3D.layers[key] = !ISO3D.layers[key];
      btn.classList.toggle('on', ISO3D.layers[key]);
      renderIso3dScene(ISO3D.scene);
    };
  });
})();
