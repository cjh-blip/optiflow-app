/**
 * 光枢 Room3D 独立离线原型主入口。
 * 协调状态快照历史、171 条 DIALux .m3d 预设库、Three.js 视口与导出器。
 */
import {
  computePlacementPos,
  normalizeDeg,
  polygonArea,
  polygonBounds,
  roundTo,
  wallFacingRotationZ,
} from './coords.js';
import {
  clampFurnitureToRoom,
  clampPointToRoom,
  nearestWallSegment,
  obbToAabb,
  pointInPolygon,
} from './collision.js';
import { CommandHistory } from './history.js';
import { exportIR, exportSTF, importIR } from './exporters.js';
import { RoomSceneController } from './scene_controller.js';

const $ = (id) => document.getElementById(id);

const QP = new URLSearchParams(window.location.search);
const IS_EMBEDDED = QP.get('embedded') === '1';
const IS_STANDALONE = QP.get('standalone') === '1' || !IS_EMBEDDED;
const GS_TOKEN = QP.get('t')
  || (() => { try { return (window.parent && window.parent !== window) ? (window.parent.__GS_TOKEN || '') : ''; } catch { return ''; } })()
  || '';
{
  const _rawFetch = window.fetch.bind(window);
  window.fetch = (u, o) => {
    const urlStr = typeof u === 'string' ? u : (u && u.url ? u.url : '');
    if (urlStr.startsWith('/api/')) {
      if (IS_STANDALONE) {
        return Promise.resolve(new Response(JSON.stringify({ ok: false, error: 'standalone_offline_sandbox' }), {
          status: 403,
          headers: { 'content-type': 'application/json' },
        }));
      }
      if (GS_TOKEN) {
        const opts = Object.assign({}, o || {});
        opts.headers = Object.assign({}, opts.headers || {}, { authorization: 'Bearer ' + GS_TOKEN });
        return _rawFetch(u, opts);
      }
    }
    return _rawFetch(u, o);
  };
}

let PRESETS = [];
let activeGroup = '全部';
let nextSeq = 100;
const history = new CommandHistory(80);
let state = null;
let sceneCtrl = null;
let toastTimer = 0;
let currentRunId = QP.get('run_id') || '';

function showToast(msg, ms = 2200) {
  const el = $('toast-bar');
  if (!el) return;
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), ms);
}

function genId(prefix) {
  nextSeq += 1;
  return `${prefix}${nextSeq}`;
}

function findPreset(shortOrFile) {
  const q = String(shortOrFile || '').toLowerCase();
  return PRESETS.find((p) => p.file.toLowerCase() === q || p.short_name.toLowerCase() === q) || null;
}

function makeFurnFromPreset(preset, x, y, rotation = 0, customId = null) {
  return {
    id: customId || genId('F'),
    name: preset.name,
    short_name: preset.short_name,
    x: roundTo(x, 3),
    y: roundTo(y, 3),
    min_z_m: Number(preset.min_z_m || 0),
    dims_m: [...preset.dims_m],
    rotation: normalizeDeg(rotation),
    ir_kind: preset.ir_kind,
    mesh_kind: preset.mesh_kind,
    category: preset.category,
    subcategory: preset.subcategory,
    file: preset.file,
    pivot_frac_xy: [...preset.pivot_frac_xy],
    wall_facing: Boolean(preset.wall_facing),
  };
}

function buildFallbackPreset(shortName, dims, meshKind, irKind, pfx = 0, pfy = 0, wallFacing = false) {
  return {
    id: `fallback/${shortName}`,
    name: shortName,
    short_name: shortName,
    group: '其他',
    mesh_kind: meshKind,
    ir_kind: irKind,
    category: 'Moebel',
    subcategory: '',
    file: `${shortName}.m3d`,
    dims_m: dims,
    pivot_frac_xy: [pfx, pfy],
    min_z_m: 0,
    wall_facing: wallFacing,
  };
}

function makeLumGrid(poly, ceilH, nx, ny, kind = 'area', flux = 3200, power = 30) {
  const b = polygonBounds(poly);
  const marginX = Math.max(0.55, b.width / (nx * 2));
  const marginY = Math.max(0.55, b.depth / (ny * 2));
  const stepX = nx > 1 ? (b.width - marginX * 2) / (nx - 1) : 0;
  const stepY = ny > 1 ? (b.depth - marginY * 2) / (ny - 1) : 0;
  const sym = kind === 'area' ? 'PANEL600' : kind === 'linear' ? 'LINEAR1200' : 'DOWNLIGHT';
  const dims =
    kind === 'point'
      ? { radius_mm: 76 }
      : kind === 'linear'
        ? { w_mm: 1200, h_mm: 100 }
        : { w_mm: 600, h_mm: 600 };

  const out = [];
  let idx = 1;
  for (let j = 0; j < ny; j++) {
    const py = ny === 1 ? b.cy : b.minY + marginY + j * stepY;
    for (let i = 0; i < nx; i++) {
      const px = nx === 1 ? b.cx : b.minX + marginX + i * stepX;
      if (!pointInPolygon(px, py, poly, 0.05)) continue;
      out.push({
        id: `L${idx++}`,
        symbol: sym,
        kind,
        x: roundTo(px, 3),
        y: roundTo(py, 3),
        z: roundTo(ceilH, 3),
        mount: 'recessed',
        flux_lm: Number(flux),
        power_w: Number(power),
        tilt_deg: 0,
        c0_deg: 0,
        dimming: 1.0,
        dims: { ...dims },
        model: '',
      });
    }
  }
  return out;
}

function createPresetState(presetKey) {
  const pConf = findPreset('200x100_Konferenz.m3d') || buildFallbackPreset('200x100_Konferenz', [2.0, 1.0, 0.715], 'conference_table', 'table');
  const pChair = findPreset('Buerostuhl1.m3d') || buildFallbackPreset('Buerostuhl1', [0.6133, 0.5298, 0.888], 'chair', 'chair');
  const pCab = findPreset('120x200_2Tueren.m3d') || buildFallbackPreset('120x200_2Tueren', [1.2, 0.5, 2.0], 'cabinet', 'cabinet', 0.5, -0.5, true);
  const pBoard = findPreset('FlipChart.m3d') || buildFallbackPreset('FlipChart', [0.8, 0.8819, 1.7725], 'whiteboard', 'whiteboard', 0, 0.0524, false);
  const pDesk = findPreset('160x80_standard.m3d') || buildFallbackPreset('160x80_standard', [1.6, 0.8, 0.72], 'desk', 'table');
  const pSofa = findPreset('Sofa_breit.m3d') || buildFallbackPreset('Sofa_breit', [2.04, 0.8617, 0.8006], 'sofa', 'sofa');

  if (presetKey === 'office_l') {
    const poly = [
      [0, 0],
      [10, 0],
      [10, 4.5],
      [5.5, 4.5],
      [5.5, 8],
      [0, 8],
    ];
    return {
      projectName: 'L型办公室_10x8',
      room: {
        id: 'R1',
        name: 'L型办公室 10×8',
        preset: 'office_l',
        polygon: poly,
        ceil_h: 3.2,
        workplane_m: 0.75,
        reflectances: { ceiling: 0.7, wall: 0.5, floor: 0.2 },
        maintenance_factor: 0.8,
      },
      furniture: [
        makeFurnFromPreset(pDesk, 2.4, 2.0, 0, 'F1'),
        makeFurnFromPreset(pChair, 2.4, 1.15, 0, 'F2'),
        makeFurnFromPreset(pDesk, 7.6, 2.0, 0, 'F3'),
        makeFurnFromPreset(pChair, 7.6, 1.15, 0, 'F4'),
        makeFurnFromPreset(pSofa, 2.7, 6.9, 180, 'F5'),
        makeFurnFromPreset(pCab, 0.28, 5.2, 90, 'F6'),
      ],
      luminaires: makeLumGrid(poly, 3.2, 4, 3, 'area', 3400, 32),
      openings: [
        { id: 'OP1', name: '门-1', kind: 'door', x: 5.5, y: 6.2, width_m: 1.0, height_m: 2.1, sill_m: 0, wall_index: 3, rotation: 90 },
        { id: 'OP2', name: '窗-1', kind: 'window', x: 5.0, y: 0.0, width_m: 2.4, height_m: 1.6, sill_m: 0.9, wall_index: 0, rotation: 0 },
      ],
    };
  }

  if (presetKey === 'empty_6x5') {
    const poly = [[0, 0], [6, 0], [6, 5], [0, 5]];
    return {
      projectName: '空房间_6x5',
      room: {
        id: 'R1',
        name: '空房间 6×5',
        preset: 'empty_6x5',
        polygon: poly,
        ceil_h: 3.0,
        workplane_m: 0.75,
        reflectances: { ceiling: 0.7, wall: 0.5, floor: 0.2 },
        maintenance_factor: 0.8,
      },
      furniture: [],
      luminaires: makeLumGrid(poly, 3.0, 2, 2, 'point', 2600, 24),
      openings: [
        { id: 'OP1', name: '门-1', kind: 'door', x: 1.4, y: 0.0, width_m: 0.95, height_m: 2.1, sill_m: 0, wall_index: 0, rotation: 0 },
      ],
    };
  }

  // 默认：规则会议室 8×6（9 件 DIALux 实测家具 + 12 盏 4×3 灯阵）
  const poly = [[0, 0], [8, 0], [8, 6], [0, 6]];
  return {
    projectName: '规则会议室_8x6',
    room: {
      id: 'R1',
      name: '规则会议室 8×6',
      preset: 'meeting_8x6',
      polygon: poly,
      ceil_h: 3.4,
      workplane_m: 0.75,
      reflectances: { ceiling: 0.7, wall: 0.5, floor: 0.2 },
      maintenance_factor: 0.8,
    },
    furniture: [
      makeFurnFromPreset(pConf, 4.0, 3.0, 0, 'F1'),
      makeFurnFromPreset(pChair, 3.4, 2.05, 0, 'F2'),
      makeFurnFromPreset(pChair, 4.6, 2.05, 0, 'F3'),
      makeFurnFromPreset(pChair, 3.4, 3.95, 180, 'F4'),
      makeFurnFromPreset(pChair, 4.6, 3.95, 180, 'F5'),
      makeFurnFromPreset(pChair, 2.5, 3.0, 270, 'F6'),
      makeFurnFromPreset(pChair, 5.5, 3.0, 90, 'F7'),
      makeFurnFromPreset(pCab, 1.5, 5.73, 0, 'F8'),
      makeFurnFromPreset(pBoard, 6.85, 5.05, 315, 'F9'),
    ],
    luminaires: makeLumGrid(poly, 3.4, 4, 3, 'area', 3200, 30),
    openings: [
      { id: 'OP1', name: '门-1', kind: 'door', x: 1.5, y: 0.0, width_m: 1.0, height_m: 2.1, sill_m: 0, wall_index: 0, rotation: 0 },
      { id: 'OP2', name: '窗-1', kind: 'window', x: 8.0, y: 1.8, width_m: 1.8, height_m: 1.5, sill_m: 0.9, wall_index: 1, rotation: 90 },
      { id: 'OP3', name: '窗-2', kind: 'window', x: 8.0, y: 4.4, width_m: 1.8, height_m: 1.5, sill_m: 0.9, wall_index: 1, rotation: 90 },
    ],
  };
}

function isRectRoom(poly) {
  if (!Array.isArray(poly) || poly.length !== 4) return false;
  const xs = new Set(poly.map((p) => roundTo(p[0], 3)));
  const ys = new Set(poly.map((p) => roundTo(p[1], 3)));
  return xs.size === 2 && ys.size === 2;
}

function syncRoomForm() {
  const r = state.room;
  $('room-name').value = r.name || '';
  const b = polygonBounds(r.polygon);
  const rectWrap = $('rect-dim-fields');
  if (isRectRoom(r.polygon)) {
    rectWrap.classList.remove('hidden');
    $('room-w').value = roundTo(b.width, 2);
    $('room-d').value = roundTo(b.depth, 2);
  } else {
    rectWrap.classList.add('hidden');
  }
  $('room-h').value = roundTo(r.ceil_h, 2);
  $('room-wp').value = roundTo(r.workplane_m, 2);
  const rc = Math.round((r.reflectances?.ceiling ?? 0.7) * 100);
  const rw = Math.round((r.reflectances?.wall ?? 0.5) * 100);
  const rf = Math.round((r.reflectances?.floor ?? 0.2) * 100);
  $('refl-ceil').value = rc;
  $('refl-wall').value = rw;
  $('refl-floor').value = rf;
  $('refl-ceil-val').textContent = `${rc}%`;
  $('refl-wall-val').textContent = `${rw}%`;
  $('refl-floor-val').textContent = `${rf}%`;

  $('stat-area').textContent = polygonArea(r.polygon).toFixed(1);
  $('stat-furn').textContent = String((state.furniture || []).length);
  $('stat-lum').textContent = String((state.luminaires || []).length);
  $('btn-undo').disabled = !history.canUndo();
  $('btn-redo').disabled = !history.canRedo();
  $('btn-undo').title = history.canUndo() ? `撤销：${history.peekUndoLabel()} (Ctrl+Z)` : '撤销 (Ctrl+Z)';
  $('btn-redo').title = history.canRedo() ? `重做：${history.peekRedoLabel()} (Ctrl+Y)` : '重做 (Ctrl+Y)';
  updateMemoryHUD();
}

function updatePhotometryHUD(grid) {
  if (!grid) return;
  $('stat-eavg').textContent = grid.avg_lx.toFixed(0);
  $('stat-u0').textContent = grid.u0.toFixed(2);
  $('stat-lpd').textContent = grid.lpd.toFixed(1);
  $('leg-min').textContent = `${Math.round(grid.min_lx)}`;
  $('leg-max').textContent = `${Math.round(grid.max_lx)}`;
}

function updateMemoryHUD() {
  if (!sceneCtrl) return;
  const info = sceneCtrl.getMemoryInfo();
  const gAlive = info.threeMemory ? info.threeMemory.geometries : (info.geometriesCreated - info.geometriesDisposed);
  $('mem-stat').textContent = `G:${gAlive} / 回收:${info.geometriesDisposed}`;
}

function renderCatalog() {
  const q = ($('furn-search').value || '').trim().toLowerCase();
  const listEl = $('furn-list');
  const filtered = PRESETS.filter((p) => {
    if (activeGroup !== '全部' && p.group !== activeGroup) return false;
    if (!q) return true;
    return `${p.name} ${p.short_name} ${p.group} ${p.subcategory}`.toLowerCase().includes(q);
  });
  $('furn-count').textContent = `共 ${filtered.length} / ${PRESETS.length} 件实测 DIALux 家具`;
  listEl.innerHTML = '';
  const frag = document.createDocumentFragment();
  filtered.forEach((p) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'cat-item';
    btn.dataset.presetId = p.id;
    const isEcc = Math.abs(p.pivot_frac_xy[0]) > 0.05 || Math.abs(p.pivot_frac_xy[1]) > 0.05;
    btn.innerHTML = `
      <span class="cat-name" title="${p.name}">${p.name}</span>
      <span class="cat-sub">
        <span>${p.dims_m[0].toFixed(2)}×${p.dims_m[1].toFixed(2)}×${p.dims_m[2].toFixed(2)} m</span>
        <span>${p.group}${isEcc ? ' · 偏心枢轴' : ''}</span>
      </span>
    `;
    btn.onclick = () => addFurnitureFromPreset(p);
    frag.appendChild(btn);
  });
  listEl.appendChild(frag);
}

function renderInspector() {
  const emptyEl = $('inspector-empty');
  const bodyEl = $('inspector-body');
  const sel = sceneCtrl?.selected;
  if (!sel) {
    emptyEl.classList.remove('hidden');
    bodyEl.classList.add('hidden');
    bodyEl.innerHTML = '';
    return;
  }

  emptyEl.classList.add('hidden');
  bodyEl.classList.remove('hidden');

  if (sel.type === 'furniture') {
    const item = state.furniture.find((f) => f.id === sel.id);
    if (!item) { sceneCtrl.setSelected(null); renderInspector(); return; }
    const pPos = computePlacementPos(
      [item.x, item.y, item.min_z_m || 0],
      item.rotation,
      item.dims_m,
      item.pivot_frac_xy?.[0] ?? 0,
      item.pivot_frac_xy?.[1] ?? 0,
    );
    const sameGroup = PRESETS.filter((p) => p.group === (PRESETS.find((x) => x.file === item.file)?.group || '会议/办公桌'));
    bodyEl.innerHTML = `
      <div class="field-row">
        <label>名称 (${item.id})</label>
        <input id="insp-f-name" type="text" value="${item.name.replace(/"/g, '&quot;')}">
      </div>
      <div class="field-grid-3">
        <div class="field-row"><label>X (m)</label><input id="insp-f-x" type="number" step="0.05" value="${roundTo(item.x, 3)}"></div>
        <div class="field-row"><label>Y (m)</label><input id="insp-f-y" type="number" step="0.05" value="${roundTo(item.y, 3)}"></div>
        <div class="field-row"><label>旋转 (°)</label><input id="insp-f-rot" type="number" step="15" value="${roundTo(item.rotation, 1)}"></div>
      </div>
      <div class="field-row">
        <label>更换同组 .m3d 型号（锁定真实包围盒）</label>
        <select id="insp-f-model">
          ${(sameGroup.length ? sameGroup : PRESETS.slice(0, 30)).map((p) =>
            `<option value="${p.file}" ${p.file === item.file ? 'selected' : ''}>${p.short_name} (${p.dims_m[0].toFixed(2)}×${p.dims_m[1].toFixed(2)}m)</option>`
          ).join('')}
        </select>
      </div>
      <div class="mono-box">
        尺寸(m): ${item.dims_m.map((v) => v.toFixed(2)).join(' × ')}<br>
        枢轴偏移: [${(item.pivot_frac_xy?.[0] ?? 0).toFixed(3)}, ${(item.pivot_frac_xy?.[1] ?? 0).toFixed(3)}]<br>
        DIALux 原点: [${pPos.map((v) => v.toFixed(3)).join(', ')}]
      </div>
      <div class="action-row">
        <button class="btn" id="insp-f-rot90" type="button">↻ +90°</button>
        <button class="btn" id="insp-f-wallface" type="button">靠墙朝内</button>
      </div>
      <div class="action-row">
        <button class="btn" id="insp-dup" type="button">复制</button>
        <button class="btn danger" id="insp-del" type="button">删除</button>
      </div>
    `;

    const applyFurn = (label) => {
      const clamped = clampFurnitureToRoom(item, state.room.polygon);
      item.x = roundTo(clamped.x, 3);
      item.y = roundTo(clamped.y, 3);
      item.rotation = normalizeDeg(item.rotation);
      sceneCtrl.rebuildFurniture(state);
      commit(label);
      renderInspector();
    };
    $('insp-f-name').onchange = (e) => { item.name = e.target.value.trim() || item.name; commit('重命名家具'); };
    $('insp-f-x').onchange = (e) => { item.x = Number(e.target.value); applyFurn('修改家具X坐标'); };
    $('insp-f-y').onchange = (e) => { item.y = Number(e.target.value); applyFurn('修改家具Y坐标'); };
    $('insp-f-rot').onchange = (e) => { item.rotation = Number(e.target.value); applyFurn('旋转家具'); };
    $('insp-f-rot90').onclick = () => { item.rotation = normalizeDeg(item.rotation + 90); applyFurn('旋转家具90°'); };
    $('insp-f-wallface').onclick = () => {
      const bb = obbToAabb(item.x, item.y, item.dims_m[0], item.dims_m[1], 0);
      item.rotation = wallFacingRotationZ(bb[0], bb[1], bb[2], bb[3], state.room.polygon, item.rotation);
      applyFurn('家具靠墙朝内');
      showToast(`已对齐朝内角：${item.rotation}°`);
    };
    $('insp-f-model').onchange = (e) => {
      const np = findPreset(e.target.value);
      if (!np) return;
      item.name = np.name;
      item.short_name = np.short_name;
      item.dims_m = [...np.dims_m];
      item.pivot_frac_xy = [...np.pivot_frac_xy];
      item.min_z_m = Number(np.min_z_m || 0);
      item.mesh_kind = np.mesh_kind;
      item.ir_kind = np.ir_kind;
      item.category = np.category;
      item.subcategory = np.subcategory;
      item.file = np.file;
      item.wall_facing = Boolean(np.wall_facing);
      applyFurn('更换家具型号');
    };
    $('insp-dup').onclick = duplicateSelected;
    $('insp-del').onclick = deleteSelected;
    return;
  }

  if (sel.type === 'luminaire') {
    const lum = state.luminaires.find((l) => l.id === sel.id);
    if (!lum) { sceneCtrl.setSelected(null); renderInspector(); return; }
    bodyEl.innerHTML = `
      <div class="field-row">
        <label>分组符号 (${lum.id} · 同符号 STF 批量换型)</label>
        <input id="insp-l-sym" type="text" value="${lum.symbol}">
      </div>
      <div class="field-grid-3">
        <div class="field-row"><label>X (m)</label><input id="insp-l-x" type="number" step="0.05" value="${roundTo(lum.x, 3)}"></div>
        <div class="field-row"><label>Y (m)</label><input id="insp-l-y" type="number" step="0.05" value="${roundTo(lum.y, 3)}"></div>
        <div class="field-row"><label>Z (m)</label><input id="insp-l-z" type="number" step="0.05" value="${roundTo(lum.z, 3)}"></div>
      </div>
      <div class="field-grid-2">
        <div class="field-row"><label>光通量 (lm)</label><input id="insp-l-flux" type="number" step="100" value="${lum.flux_lm}"></div>
        <div class="field-row"><label>功率 (W)</label><input id="insp-l-power" type="number" step="1" value="${lum.power_w}"></div>
      </div>
      <div class="field-grid-3">
        <div class="field-row"><label>倾角 (°)</label><input id="insp-l-tilt" type="number" min="0" max="75" step="5" value="${lum.tilt_deg}"></div>
        <div class="field-row"><label>C0 (°)</label><input id="insp-l-c0" type="number" step="15" value="${lum.c0_deg}"></div>
        <div class="field-row"><label>调光</label><input id="insp-l-dim" type="number" min="0" max="1" step="0.05" value="${lum.dimming}"></div>
      </div>
      <div class="action-row">
        <button class="btn" id="insp-dup" type="button">复制</button>
        <button class="btn danger" id="insp-del" type="button">删除</button>
      </div>
    `;
    const applyLum = (label) => {
      const c = clampPointToRoom(lum.x, lum.y, state.room.polygon, 0.1);
      lum.x = roundTo(c.x, 3);
      lum.y = roundTo(c.y, 3);
      lum.z = roundTo(Math.max(0.5, Number(lum.z || state.room.ceil_h)), 3);
      lum.c0_deg = normalizeDeg(lum.c0_deg);
      sceneCtrl.rebuildLuminaires(state);
      sceneCtrl.rebuildWorkplane(state);
      commit(label);
    };
    $('insp-l-sym').onchange = (e) => { lum.symbol = e.target.value.trim() || lum.symbol; commit('修改灯具符号'); };
    $('insp-l-x').onchange = (e) => { lum.x = Number(e.target.value); applyLum('移动灯具'); };
    $('insp-l-y').onchange = (e) => { lum.y = Number(e.target.value); applyLum('移动灯具'); };
    $('insp-l-z').onchange = (e) => { lum.z = Number(e.target.value); applyLum('修改灯具挂高'); };
    $('insp-l-flux').onchange = (e) => { lum.flux_lm = Math.max(0, Number(e.target.value)); applyLum('修改光通量'); };
    $('insp-l-power').onchange = (e) => { lum.power_w = Math.max(0, Number(e.target.value)); applyLum('修改功率'); };
    $('insp-l-tilt').onchange = (e) => { lum.tilt_deg = Math.max(0, Math.min(75, Number(e.target.value))); applyLum('修改灯具倾角'); };
    $('insp-l-c0').onchange = (e) => { lum.c0_deg = Number(e.target.value); applyLum('修改灯具C0角'); };
    $('insp-l-dim').onchange = (e) => { lum.dimming = Math.max(0, Math.min(1, Number(e.target.value))); applyLum('修改调光比例'); };
    $('insp-dup').onclick = duplicateSelected;
    $('insp-del').onclick = deleteSelected;
    return;
  }

  if (sel.type === 'opening') {
    const op = state.openings.find((o) => o.id === sel.id);
    if (!op) { sceneCtrl.setSelected(null); renderInspector(); return; }
    bodyEl.innerHTML = `
      <div class="field-row">
        <label>名称 (${op.id} · ${op.kind === 'door' ? '门' : '窗'})</label>
        <input id="insp-o-name" type="text" value="${op.name}">
      </div>
      <div class="field-grid-3">
        <div class="field-row"><label>宽度 (m)</label><input id="insp-o-w" type="number" step="0.1" min="0.5" value="${op.width_m}"></div>
        <div class="field-row"><label>高度 (m)</label><input id="insp-o-h" type="number" step="0.1" min="0.5" value="${op.height_m}"></div>
        <div class="field-row"><label>窗台高 (m)</label><input id="insp-o-sill" type="number" step="0.05" min="0" value="${op.sill_m}"></div>
      </div>
      <div class="action-row">
        <button class="btn danger" id="insp-del" type="button">删除</button>
      </div>
    `;
    const applyOp = (label) => {
      sceneCtrl.rebuildOpenings(state);
      commit(label);
    };
    $('insp-o-name').onchange = (e) => { op.name = e.target.value.trim() || op.name; applyOp('重命名门窗'); };
    $('insp-o-w').onchange = (e) => { op.width_m = Math.max(0.5, Number(e.target.value)); applyOp('修改门窗宽度'); };
    $('insp-o-h').onchange = (e) => { op.height_m = Math.max(0.5, Number(e.target.value)); applyOp('修改门窗高度'); };
    $('insp-o-sill').onchange = (e) => { op.sill_m = Math.max(0, Number(e.target.value)); applyOp('修改窗台高'); };
    $('insp-del').onclick = deleteSelected;
  }
}

function commit(label) {
  history.commit(state, label);
  syncRoomForm();
}

function doUndo() {
  const prev = history.undo();
  if (!prev) return;
  state = prev;
  sceneCtrl.selected = null;
  sceneCtrl.rebuildAll(state);
  syncRoomForm();
  renderInspector();
  showToast('已撤销');
}

function doRedo() {
  const next = history.redo();
  if (!next) return;
  state = next;
  sceneCtrl.selected = null;
  sceneCtrl.rebuildAll(state);
  syncRoomForm();
  renderInspector();
  showToast('已重做');
}

function addFurnitureFromPreset(preset) {
  const b = polygonBounds(state.room.polygon);
  const jitter = (state.furniture.length % 5 - 2) * 0.25;
  const f = makeFurnFromPreset(preset, b.cx + jitter, b.cy + jitter * 0.5, 0);
  const clamped = clampFurnitureToRoom(f, state.room.polygon);
  f.x = roundTo(clamped.x, 3);
  f.y = roundTo(clamped.y, 3);
  state.furniture.push(f);
  sceneCtrl.setSelected({ type: 'furniture', id: f.id });
  sceneCtrl.rebuildFurniture(state);
  commit(`添加家具 ${preset.short_name}`);
  renderInspector();
  showToast(`已添加：${preset.short_name}`);
}

function addSingleLuminaire(kind) {
  const b = polygonBounds(state.room.polygon);
  const c = clampPointToRoom(b.cx, b.cy, state.room.polygon, 0.2);
  const sym = kind === 'area' ? 'PANEL600' : kind === 'linear' ? 'LINEAR1200' : 'DOWNLIGHT';
  const dims =
    kind === 'point'
      ? { radius_mm: 76 }
      : kind === 'linear'
        ? { w_mm: 1200, h_mm: 100 }
        : { w_mm: 600, h_mm: 600 };
  const lum = {
    id: genId('L'),
    symbol: sym,
    kind,
    x: roundTo(c.x, 3),
    y: roundTo(c.y, 3),
    z: roundTo(state.room.ceil_h, 3),
    mount: 'recessed',
    flux_lm: kind === 'point' ? 2400 : 3200,
    power_w: kind === 'point' ? 22 : 30,
    tilt_deg: 0,
    c0_deg: 0,
    dimming: 1.0,
    dims,
    model: '',
  };
  state.luminaires.push(lum);
  sceneCtrl.setSelected({ type: 'luminaire', id: lum.id });
  sceneCtrl.rebuildLuminaires(state);
  sceneCtrl.rebuildWorkplane(state);
  commit(`添加灯具 ${sym}`);
  renderInspector();
}

function addOpening(kind) {
  const b = polygonBounds(state.room.polygon);
  const wSeg = nearestWallSegment(b.cx, b.minY, state.room.polygon);
  const op = {
    id: genId('OP'),
    name: `${kind === 'door' ? '门' : '窗'}-${state.openings.length + 1}`,
    kind,
    x: roundTo(wSeg ? wSeg.projX : b.cx, 3),
    y: roundTo(wSeg ? wSeg.projY : b.minY, 3),
    width_m: kind === 'door' ? 1.0 : 1.8,
    height_m: kind === 'door' ? 2.1 : 1.5,
    sill_m: kind === 'door' ? 0 : 0.9,
    wall_index: wSeg?.segIndex ?? 0,
    rotation: wSeg?.wallAngleDeg ?? 0,
  };
  state.openings.push(op);
  sceneCtrl.setSelected({ type: 'opening', id: op.id });
  sceneCtrl.rebuildOpenings(state);
  commit(`添加${op.name}`);
  renderInspector();
}

function duplicateSelected() {
  const sel = sceneCtrl?.selected;
  if (!sel) return;
  if (sel.type === 'furniture') {
    const src = state.furniture.find((f) => f.id === sel.id);
    if (!src) return;
    const copy = { ...src, id: genId('F'), dims_m: [...src.dims_m], pivot_frac_xy: [...src.pivot_frac_xy] };
    const cl = clampFurnitureToRoom({ ...copy, x: src.x + 0.6, y: src.y + 0.3 }, state.room.polygon);
    copy.x = roundTo(cl.x, 3);
    copy.y = roundTo(cl.y, 3);
    state.furniture.push(copy);
    sceneCtrl.setSelected({ type: 'furniture', id: copy.id });
    sceneCtrl.rebuildFurniture(state);
    commit('复制家具');
    renderInspector();
  } else if (sel.type === 'luminaire') {
    const src = state.luminaires.find((l) => l.id === sel.id);
    if (!src) return;
    const copy = { ...src, id: genId('L'), dims: { ...src.dims } };
    const cl = clampPointToRoom(src.x + 0.6, src.y + 0.3, state.room.polygon, 0.12);
    copy.x = roundTo(cl.x, 3);
    copy.y = roundTo(cl.y, 3);
    state.luminaires.push(copy);
    sceneCtrl.setSelected({ type: 'luminaire', id: copy.id });
    sceneCtrl.rebuildLuminaires(state);
    sceneCtrl.rebuildWorkplane(state);
    commit('复制灯具');
    renderInspector();
  }
}

function deleteSelected() {
  const sel = sceneCtrl?.selected;
  if (!sel) return;
  if (sel.type === 'furniture') {
    state.furniture = state.furniture.filter((f) => f.id !== sel.id);
    sceneCtrl.selected = null;
    sceneCtrl.rebuildFurniture(state);
    commit('删除家具');
  } else if (sel.type === 'luminaire') {
    state.luminaires = state.luminaires.filter((l) => l.id !== sel.id);
    sceneCtrl.selected = null;
    sceneCtrl.rebuildLuminaires(state);
    sceneCtrl.rebuildWorkplane(state);
    commit('删除灯具');
  } else if (sel.type === 'opening') {
    state.openings = state.openings.filter((o) => o.id !== sel.id);
    sceneCtrl.selected = null;
    sceneCtrl.rebuildOpenings(state);
    commit('删除门窗');
  }
  renderInspector();
}

function downloadText(filename, content, mime = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type: mime });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}

function loadPreset(key) {
  state = createPresetState(key);
  history.reset(state, `载入 ${state.room.name}`);
  sceneCtrl.selected = null;
  sceneCtrl.rebuildAll(state);
  sceneCtrl.resetCamera(state);
  sceneCtrl.renderNow();
  syncRoomForm();
  renderInspector();
}

function bindUI() {
  // 左栏 Tabs
  document.querySelectorAll('.tab').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('.tab').forEach((b) => b.classList.toggle('active', b === btn));
      document.querySelectorAll('.tab-body').forEach((sec) => sec.classList.toggle('active', sec.id === `tab-${btn.dataset.tab}`));
    };
  });

  // 家具搜索与分类
  $('furn-search').oninput = renderCatalog;
  $('furn-groups').querySelectorAll('.chip').forEach((chip) => {
    chip.onclick = () => {
      activeGroup = chip.dataset.group;
      $('furn-groups').querySelectorAll('.chip').forEach((c) => c.classList.toggle('active', c === chip));
      renderCatalog();
    };
  });

  // 顶栏预设与导入导出
  $('preset-select').onchange = (e) => loadPreset(e.target.value);
  $('btn-undo').onclick = doUndo;
  $('btn-redo').onclick = doRedo;

  $('btn-import-ir').onclick = () => $('file-import-ir').click();
  $('file-import-ir').onchange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const obj = JSON.parse(await file.text());
      state = importIR(obj, PRESETS);
      history.reset(state, `导入 ${file.name}`);
      sceneCtrl.selected = null;
      sceneCtrl.rebuildAll(state);
      sceneCtrl.resetCamera(state);
      syncRoomForm();
      renderInspector();
      showToast(`已导入：${file.name}`);
    } catch (err) {
      showToast(`导入失败：${err.message}`, 3500);
    } finally {
      e.target.value = '';
    }
  };

  $('btn-export-ir').onclick = () => {
    const ir = exportIR(state);
    downloadText(`${state.room.name || 'room3d'}_ir.json`, JSON.stringify(ir, null, 2), 'application/json;charset=utf-8');
    showToast('已导出标准光枢 ir.json');
  };
  $('btn-export-stf').onclick = () => {
    const stf = exportSTF(state);
    downloadText(`${state.room.name || 'room3d'}.stf`, stf, 'text/plain;charset=utf-8');
    showToast('已导出 DIALux .stf');
  };

  // 吸附与视角开关
  $('btn-snap-wall').onclick = (e) => {
    const on = !e.currentTarget.classList.contains('on');
    e.currentTarget.classList.toggle('on', on);
    sceneCtrl.setOptions({ snapWall: on });
  };
  $('btn-snap-grid').onclick = (e) => {
    const on = !e.currentTarget.classList.contains('on');
    e.currentTarget.classList.toggle('on', on);
    sceneCtrl.setOptions({ snapGrid: on });
  };
  $('btn-view-3d').onclick = () => {
    $('btn-view-3d').classList.add('on');
    $('btn-view-2d').classList.remove('on');
    sceneCtrl.setViewMode('3d');
  };
  $('btn-view-2d').onclick = () => {
    $('btn-view-2d').classList.add('on');
    $('btn-view-3d').classList.remove('on');
    sceneCtrl.setViewMode('2d');
  };
  $('btn-reset-cam').onclick = () => sceneCtrl.resetCamera(state);

  // 图层开关
  const bindLayer = (btnId, key) => {
    $(btnId).onclick = (e) => {
      const on = !e.currentTarget.classList.contains('on');
      e.currentTarget.classList.toggle('on', on);
      sceneCtrl.setLayers({ [key]: on });
      if (key === 'heatmap') $('heat-legend').classList.toggle('hidden', !on);
    };
  };
  bindLayer('btn-layer-wp', 'workplane');
  bindLayer('btn-layer-heat', 'heatmap');
  bindLayer('btn-layer-cones', 'cones');
  bindLayer('btn-layer-walls', 'transparentWalls');

  // 主题切换
  $('btn-theme').onclick = () => {
    const isDark = document.documentElement.dataset.theme === 'dark';
    const nextDark = !isDark;
    document.documentElement.dataset.theme = nextDark ? 'dark' : 'light';
    $('btn-theme').textContent = nextDark ? '☀' : '☾';
    sceneCtrl.setTheme(nextDark);
  };

  // 灯具与门窗按钮
  $('btn-add-point').onclick = () => addSingleLuminaire('point');
  $('btn-add-area').onclick = () => addSingleLuminaire('area');
  $('btn-add-linear').onclick = () => addSingleLuminaire('linear');
  $('btn-apply-array').onclick = () => {
    const kind = $('arr-kind').value;
    const nx = Math.max(1, Math.min(12, Number($('arr-nx').value) || 1));
    const ny = Math.max(1, Math.min(12, Number($('arr-ny').value) || 1));
    const flux = Math.max(100, Number($('arr-flux').value) || 3000);
    const power = Math.max(1, Number($('arr-power').value) || 30);
    state.luminaires = makeLumGrid(state.room.polygon, state.room.ceil_h, nx, ny, kind, flux, power);
    sceneCtrl.selected = null;
    sceneCtrl.rebuildLuminaires(state);
    sceneCtrl.rebuildWorkplane(state);
    commit(`生成 ${nx}×${ny} 灯阵`);
    renderInspector();
    showToast(`已生成 ${state.luminaires.length} 盏灯具`);
  };
  $('btn-add-door').onclick = () => addOpening('door');
  $('btn-add-window').onclick = () => addOpening('window');

  // 右栏房间与反射率
  $('room-name').onchange = (e) => { state.room.name = e.target.value.trim() || '未命名房间'; commit('修改房间名'); };
  const updateRectDims = () => {
    if (!isRectRoom(state.room.polygon)) return;
    const w = Math.max(2, Math.min(40, Number($('room-w').value) || 8));
    const d = Math.max(2, Math.min(40, Number($('room-d').value) || 6));
    state.room.polygon = [[0, 0], [w, 0], [w, d], [0, d]];
    state.furniture.forEach((f) => {
      const c = clampFurnitureToRoom(f, state.room.polygon);
      f.x = roundTo(c.x, 3);
      f.y = roundTo(c.y, 3);
    });
    state.luminaires.forEach((l) => {
      const c = clampPointToRoom(l.x, l.y, state.room.polygon, 0.15);
      l.x = roundTo(c.x, 3);
      l.y = roundTo(c.y, 3);
    });
    sceneCtrl.rebuildAll(state);
    commit('调整房间尺寸');
  };
  $('room-w').onchange = updateRectDims;
  $('room-d').onchange = updateRectDims;
  $('room-h').onchange = (e) => {
    const h = Math.max(2.2, Math.min(12, Number(e.target.value) || 3.0));
    state.room.ceil_h = h;
    state.luminaires.forEach((l) => { l.z = h; });
    sceneCtrl.rebuildAll(state);
    commit('调整层高');
  };
  $('room-wp').onchange = (e) => {
    state.room.workplane_m = Math.max(0, Math.min(1.5, Number(e.target.value) || 0.75));
    sceneCtrl.rebuildLuminaires(state);
    sceneCtrl.rebuildWorkplane(state);
    commit('调整工作面高度');
  };

  const bindRefl = (id, valId, key) => {
    $(id).oninput = (e) => {
      const pct = Number(e.target.value);
      $(valId).textContent = `${pct}%`;
      state.room.reflectances[key] = roundTo(pct / 100, 2);
      sceneCtrl.rebuildRoom(state);
      sceneCtrl.rebuildWorkplane(state);
    };
    $(id).onchange = () => commit('调整表面反射率');
  };
  bindRefl('refl-ceil', 'refl-ceil-val', 'ceiling');
  bindRefl('refl-wall', 'refl-wall-val', 'wall');
  bindRefl('refl-floor', 'refl-floor-val', 'floor');

  $('btn-refl-gb').onclick = () => {
    state.room.reflectances = { ceiling: 0.7, wall: 0.5, floor: 0.2 };
    sceneCtrl.rebuildRoom(state);
    sceneCtrl.rebuildWorkplane(state);
    commit('重置 GB/T 50034 反射率');
    showToast('已重置为 70% / 50% / 20%');
  };

  // 全局快捷键
  window.addEventListener('keydown', (e) => {
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
      e.preventDefault();
      if (e.shiftKey) doRedo();
      else doUndo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
      e.preventDefault();
      doRedo();
      return;
    }
    if (e.key === 'Delete' || e.key === 'Backspace') {
      if (sceneCtrl?.selected) {
        e.preventDefault();
        deleteSelected();
      }
      return;
    }
    if (e.key.toLowerCase() === 'r' && sceneCtrl?.selected?.type === 'furniture') {
      const item = state.furniture.find((f) => f.id === sceneCtrl.selected.id);
      if (item) {
        item.rotation = normalizeDeg(item.rotation + 90);
        const cl = clampFurnitureToRoom(item, state.room.polygon);
        item.x = roundTo(cl.x, 3);
        item.y = roundTo(cl.y, 3);
        sceneCtrl.rebuildFurniture(state);
        commit('旋转家具90°');
        renderInspector();
      }
    }
  });
}

async function loadFromRunId(runId) {
  if (IS_STANDALONE) return false;
  const rid = String(runId || '').trim();
  if (!rid) return false;
  try {
    const resp = await fetch(`/api/room3d/scene?run_id=${encodeURIComponent(rid)}`);
    const data = await resp.json();
    if (!resp.ok || !data || !data.ok || !data.ir) {
      throw new Error((data && (data.message || data.error)) || `HTTP ${resp.status}`);
    }
    state = importIR(data.ir, PRESETS);
    currentRunId = rid;
    history.reset(state, `载入 ${state.room.name}`);
    sceneCtrl.selected = null;
    sceneCtrl.rebuildAll(state);
    sceneCtrl.resetCamera(state);
    sceneCtrl.renderNow();
    syncRoomForm();
    renderInspector();
    showToast(`已载入当前工程：${state.room.name}`);
    return true;
  } catch (err) {
    showToast(`载入工程失败：${err.message}`, 3200);
    return false;
  }
}

async function syncToGuangshu() {
  if (IS_STANDALONE) return;
  const btn = $('btn-sync-guangshu');
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  const origText = btn.textContent;
  btn.textContent = '同步中…';
  try {
    const payload = {
      ir: exportIR(state),
      run_id: currentRunId || null,
      name: state.room.name || 'room3d',
    };
    const resp = await fetch('/api/room3d/save', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const res = await resp.json();
    if (!resp.ok || !res || !res.ok) {
      throw new Error((res && (res.hint || res.message || res.error)) || `HTTP ${resp.status}`);
    }
    currentRunId = res.run_id || currentRunId;
    showToast(`已同步到光枢（run=${currentRunId}）`, 2800);
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'gs-room3d-saved', payload: res }, '*');
    }
  } catch (err) {
    showToast(`同步失败：${err.message}`, 3600);
  } finally {
    btn.disabled = false;
    btn.textContent = origText;
  }
}

function applyThemeMode(dark) {
  const nextDark = Boolean(dark);
  document.documentElement.dataset.theme = nextDark ? 'dark' : 'light';
  if ($('btn-theme')) $('btn-theme').textContent = nextDark ? '☀' : '☾';
  if (sceneCtrl) sceneCtrl.setTheme(nextDark);
}

async function init() {
  try {
    const resp = await fetch('./data/furniture_presets.json');
    if (resp.ok) {
      const data = await resp.json();
      PRESETS = Array.isArray(data.items) ? data.items : [];
    }
  } catch {
    PRESETS = [];
  }

  sceneCtrl = new RoomSceneController($('viewport'), {
    onSelect: () => renderInspector(),
    onLiveChange: () => renderInspector(),
    onCommit: (label) => commit(label),
    onPhotometry: (grid) => updatePhotometryHUD(grid),
    onOverlapChange: (ids) => {
      const badge = $('stat-overlap');
      if (ids.length > 0) {
        badge.classList.remove('hidden');
        badge.textContent = `⚠ 家具重叠 (${ids.length})`;
      } else {
        badge.classList.add('hidden');
      }
    },
  });

  bindUI();
  renderCatalog();

  if (IS_EMBEDDED && !IS_STANDALONE) {
    document.body.classList.add('embedded');
    if ($('btn-sync-guangshu')) {
      $('btn-sync-guangshu').classList.remove('hidden');
      $('btn-sync-guangshu').onclick = syncToGuangshu;
    }
    if ($('btn-export-ir')) $('btn-export-ir').classList.remove('primary');
  } else if ($('btn-sync-guangshu')) {
    $('btn-sync-guangshu').classList.add('hidden');
  }

  const initTheme = QP.get('theme');
  if (initTheme === 'light') applyThemeMode(false);
  else if (initTheme === 'dark') applyThemeMode(true);

  if (currentRunId) {
    const loaded = await loadFromRunId(currentRunId);
    if (!loaded) loadPreset('meeting_8x6');
  } else {
    loadPreset('meeting_8x6');
  }

  window.addEventListener('message', (e) => {
    const msg = e.data;
    if (!msg || typeof msg !== 'object') return;
    if (msg.type === 'gs-room3d-load-run' && msg.run_id) {
      loadFromRunId(msg.run_id);
    } else if (msg.type === 'gs-room3d-theme') {
      applyThemeMode(Boolean(msg.dark));
    } else if (msg.type === 'gs-room3d-new-preset') {
      currentRunId = '';
      loadPreset(msg.preset || 'meeting_8x6');
    }
  });

  // 暴露调试与自动化验收接口
  window.__ROOM3D_DEBUG__ = {
    getState: () => structuredClone(state),
    getMemoryInfo: () => sceneCtrl.getMemoryInfo(),
    getPresetCount: () => PRESETS.length,
    addFurnitureByIndex: (idx) => {
      const p = PRESETS[idx];
      if (!p) return null;
      addFurnitureFromPreset(p);
      return sceneCtrl.selected;
    },
    moveSelected: (x, y) => {
      const sel = sceneCtrl.selected;
      if (!sel) return false;
      if (sel.type === 'furniture') {
        const f = state.furniture.find((it) => it.id === sel.id);
        if (!f) return false;
        const c = clampFurnitureToRoom({ ...f, x, y }, state.room.polygon);
        f.x = roundTo(c.x, 3);
        f.y = roundTo(c.y, 3);
        sceneCtrl.rebuildFurniture(state);
        commit('移动家具');
        renderInspector();
        return true;
      }
      return false;
    },
    rotateSelected: (deg) => {
      const sel = sceneCtrl.selected;
      if (!sel || sel.type !== 'furniture') return false;
      const f = state.furniture.find((it) => it.id === sel.id);
      if (!f) return false;
      f.rotation = normalizeDeg(deg);
      sceneCtrl.rebuildFurniture(state);
      commit('旋转家具');
      renderInspector();
      return true;
    },
    deleteSelected,
    undo: doUndo,
    redo: doRedo,
    exportIR: () => exportIR(state),
    exportSTF: () => exportSTF(state),
    importIR: (irObj) => {
      state = importIR(irObj, PRESETS);
      history.reset(state, 'debug_import');
      sceneCtrl.selected = null;
      sceneCtrl.rebuildAll(state);
      sceneCtrl.resetCamera(state);
      syncRoomForm();
      renderInspector();
    },
    setViewMode: (mode) => {
      sceneCtrl.setViewMode(mode);
      sceneCtrl.renderNow();
    },
    loadPreset,
  };
}

init();
