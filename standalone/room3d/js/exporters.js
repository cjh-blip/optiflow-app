/**
 * 光枢 IR v0.1 JSON 导入/导出 与 DIALux .stf 导出器。
 * IR 严格对齐 D:\dev\OptiFlow\spec\ir.schema.json；
 * STF 严格对齐 D:\homework\optiflow-app\standalone\core_stf.py::build_stf_rooms。
 */
import {
  computePlacementPos,
  normalizeDeg,
  polygonArea,
  roundTo,
} from './coords.js';
import { obbCorners2D, obbToAabb } from './collision.js';

const LUM_SEQ_SUFFIX = /-\d+$/;
const LUM_NAME_BAD = /[^0-9A-Za-z._\-\u4e00-\u9fff]+/g;

function fmt3(v) {
  const r = Math.round(Number(v) * 1000) / 1000;
  return String(Object.is(r, -0) ? 0 : r);
}

function fmtLum(v) {
  const r = Math.round(Number(v) * 10000) / 10000;
  return String(Object.is(r, -0) ? 0 : r);
}

function lumSymbolBase(symbol) {
  return String(symbol || '').replace(LUM_SEQ_SUFFIX, '').trim();
}

export function lumNameFor(lum, index = 1) {
  let raw = String(lum.model || '').trim();
  if (!raw) raw = lumSymbolBase(lum.symbol);
  if (!raw) raw = lum.kind === 'linear' ? 'RECT-1555.0x300.0' : 'CIRCLE-r7.6';
  const token = raw.replace(LUM_NAME_BAD, '_').replace(/^_+|_+$/g, '');
  return `GS_SRC_${token || `Lum${index}`}`.slice(0, 48);
}

/** 导出符合 ir.schema.json v0.1 的标准 JSON 对象 */
export function exportIR(state) {
  const room = state.room;
  const poly = room.polygon.map(([x, y]) => [roundTo(x, 4), roundTo(y, 4)]);
  const areaM2 = roundTo(polygonArea(poly), 4);
  const ceilH = roundTo(room.ceil_h, 4);
  const wpH = roundTo(room.workplane_m ?? 0.75, 4);
  const rc = roundTo(room.reflectances?.ceiling ?? 0.7, 3);
  const rw = roundTo(room.reflectances?.wall ?? 0.5, 3);
  const rf = roundTo(room.reflectances?.floor ?? 0.2, 3);

  const furniture = (state.furniture || []).map((f, idx) => {
    const sx = roundTo(f.dims_m[0], 4);
    const sy = roundTo(f.dims_m[1], 4);
    const sz = roundTo(f.dims_m[2], 4);
    const rot = roundTo(normalizeDeg(f.rotation || 0), 2);
    const cx = roundTo(f.x, 4);
    const cy = roundTo(f.y, 4);
    const zBase = roundTo(f.min_z_m || 0, 4);
    const pfx = Number(f.pivot_frac_xy?.[0] ?? 0);
    const pfy = Number(f.pivot_frac_xy?.[1] ?? 0);
    const poly4 = obbCorners2D(cx, cy, sx, sy, rot).map(([px, py]) => [roundTo(px, 4), roundTo(py, 4)]);
    const bbox = obbToAabb(cx, cy, sx, sy, rot).map((v) => roundTo(v, 4));
    const placementPos = computePlacementPos([cx, cy, zBase], rot, [sx, sy, sz], pfx, pfy);

    return {
      id: String(f.id || `F${idx + 1}`),
      room_id: String(room.id || 'R1'),
      name: String(f.name || f.short_name || f.id || `家具${idx + 1}`),
      polygon: poly4,
      bbox,
      area_m2: roundTo(Math.max(0.01, sx * sy), 4),
      kind: String(f.ir_kind || 'furniture'),
      height_m: sz,
      rotation: rot,
      confidence: 1.0,
      source_layer: 'ROOM3D_EDITOR',
      source_entity: 'PRESET',
      dims_m: [sx, sy, sz],
      center_m: [cx, cy, roundTo(zBase + sz / 2, 4)],
      min_z_m: zBase,
      pivot_frac_xy: [roundTo(pfx, 4), roundTo(pfy, 4)],
      placement_pos_m: placementPos,
      ...(f.category ? { m3d_category: f.category } : {}),
      ...(f.subcategory != null ? { m3d_subcategory: f.subcategory } : {}),
      ...(f.file ? { m3d_file: f.file } : {}),
      ...(f.mesh_kind ? { mesh_kind: f.mesh_kind } : {}),
    };
  });

  const luminaires = (state.luminaires || []).map((l, idx) => {
    const kind = ['point', 'linear', 'area', 'unknown'].includes(l.kind) ? l.kind : 'point';
    const c0 = roundTo(normalizeDeg(l.c0_deg || 0), 2);
    const tilt = roundTo(l.tilt_deg || 0, 2);
    const dims =
      kind === 'point'
        ? { radius_mm: roundTo(l.dims?.radius_mm || 76, 1) }
        : { w_mm: roundTo(l.dims?.w_mm || (kind === 'linear' ? 1200 : 600), 1), h_mm: roundTo(l.dims?.h_mm || (kind === 'linear' ? 100 : 600), 1) };

    return {
      id: String(l.id || `L${idx + 1}`),
      symbol: String(l.symbol || (kind === 'area' ? 'PANEL600' : kind === 'linear' ? 'LINEAR1200' : 'DOWNLIGHT')),
      x: roundTo(l.x, 4),
      y: roundTo(l.y, 4),
      z: roundTo(l.z ?? ceilH, 4),
      catalog_match: false,
      kind,
      dims,
      mount: ['recessed', 'surface', 'pendant', 'wall', 'floor', 'other'].includes(l.mount) ? l.mount : 'recessed',
      rotation: [0, 0, c0],
      params: {
        flux_lm: roundTo(l.flux_lm ?? 3000, 1),
        power_w: roundTo(l.power_w ?? 30, 1),
        tilt_deg: tilt,
        c0_deg: c0,
        dimming: roundTo(l.dimming ?? 1.0, 3),
        ...(l.model ? { model: String(l.model) } : {}),
      },
    };
  });

  const openings = (state.openings || []).map((op, idx) => ({
    name: String(op.name || `${op.kind === 'door' ? '门' : '窗'}-${idx + 1}`),
    kind: ['window', 'door', 'opening', 'skylight'].includes(op.kind) ? op.kind : 'window',
    center: [roundTo(op.x, 4), roundTo(op.y, 4)],
    width_m: roundTo(op.width_m ?? (op.kind === 'door' ? 1.0 : 1.8), 3),
    height: roundTo(op.height_m ?? (op.kind === 'door' ? 2.1 : 1.5), 3),
    sill_h: roundTo(op.kind === 'door' ? 0 : (op.sill_m ?? 0.9), 3),
    wall_index: Number.isInteger(op.wall_index) ? op.wall_index : undefined,
    rotation: roundTo(normalizeDeg(op.rotation || 0), 2),
  }));

  const space = {
    id: String(room.id || 'R1'),
    name: String(room.name || '未命名房间'),
    polygon: poly,
    area_m2: areaM2,
    ceil_h: ceilH,
    elevation: 0,
    workplane_m: wpH,
    ceil_reflect: rc,
    wall_reflect: rw,
    floor_reflect: rf,
    surface_reflectances: {
      ceiling: rc,
      wall: rw,
      floor: rf,
    },
    openings,
    furniture,
    luminaires,
  };

  return {
    schema_version: '0.1',
    project: {
      name: String(state.projectName || room.name || 'guangshu_room3d'),
      source: { editor: 'guangshu-room3d-proto' },
      units: 'm',
    },
    storeys: [
      {
        level: 0,
        elevation: 0,
        name: '1F',
        spaces: [space],
      },
    ],
    _meta: {
      rooms: 1,
      luminaires: luminaires.length,
      rooms_closed: 1,
      workplane_m: wpH,
      maintenance_factor: roundTo(room.maintenance_factor ?? 0.8, 3),
    },
  };
}

/** 导出与光枢 core_stf.py::build_stf_rooms 对齐的 DIALux .stf 文本 */
export function exportSTF(state, dateStr = null) {
  const room = state.room;
  const poly = room.polygon || [];
  const lums = state.luminaires || [];
  const ceilH = Number(room.ceil_h ?? 3.0);
  const rc = Number(room.reflectances?.ceiling ?? 0.7);
  const rw = Number(room.reflectances?.wall ?? 0.5);
  const rf = Number(room.reflectances?.floor ?? 0.2);
  const projectName = String(state.projectName || room.name || 'optiflow_plan');
  const today = dateStr || new Date().toISOString().slice(0, 10);

  const lines = [
    '[VERSION]',
    'STFF=1.0',
    'Progname=optiflow-core',
    'Progvers=0.1',
    '',
    '[PROJECT]',
    `Name=${projectName}`,
    `Date=${today}`,
    'Planer=optiflow-core',
    'Description=',
    'NrRooms=1',
    'Room1=ROOM.R1',
    '',
    '[ROOM.R1]',
    `Name=${room.name || 'ROOM1'}`,
    `Description=${room.name || 'ROOM1'}`,
    `Height=${fmt3(ceilH)}`,
    `R_Ceiling=${fmt3(rc)}`,
    `R_Wall=${fmt3(rw)}`,
    `R_Floor=${fmt3(rf)}`,
    `NrPoints=${poly.length}`,
  ];
  poly.forEach((p, i) => {
    lines.push(`Point${i + 1}=${fmt3(p[0])} ${fmt3(p[1])} 0`);
  });
  lums.forEach((l, i) => {
    const lumName = lumNameFor(l, i + 1);
    const z = Number(l.z ?? ceilH);
    const rotZ = Number(l.c0_deg || 0);
    const rotY = Number(l.tilt_deg || 0);
    lines.push(`Lum${i + 1}=${lumName}`);
    lines.push(`Lum${i + 1}.Pos=${fmtLum(l.x)} ${fmtLum(l.y)} ${fmtLum(z)}`);
    lines.push(`Lum${i + 1}.Rot=0 ${fmt3(rotY)} ${fmt3(rotZ)}`);
  });
  lines.push('NrStruct=0', `NrLums=${lums.length}`, 'NrFurns=0', '');
  return lines.join('\n');
}

function guessMeshKind(kindStr, nameStr) {
  const s = `${kindStr || ''} ${nameStr || ''}`.toLowerCase();
  if (s.includes('白板') || s.includes('flipchart') || s.includes('whiteboard')) return 'whiteboard';
  if (s.includes('沙发') || s.includes('sofa')) return 'sofa';
  if (s.includes('椅') || s.includes('chair') || s.includes('stuhl')) return 'chair';
  if (s.includes('架') || s.includes('shelf') || s.includes('regal')) return 'shelf';
  if (s.includes('柜') || s.includes('cabinet') || s.includes('schrank')) return 'cabinet';
  if (s.includes('会议桌') || s.includes('konferenz')) return 'conference_table';
  if (s.includes('桌') || s.includes('desk') || s.includes('table') || s.includes('tisch')) return 'desk';
  if (s.includes('床') || s.includes('bed')) return 'bed';
  return 'box';
}

/**
 * 导入标准 IR v0.1 JSON（或现役光枢运行产出的简化 ir.json）。
 * 自动兼容缺失 schema_version、家具仅给 bbox、灯具缺少 symbol/params 等历史结构。
 */
export function importIR(irObj, presets = []) {
  if (!irObj || typeof irObj !== 'object') {
    throw new Error('IR 文件不是有效的 JSON 对象');
  }
  const storeys = Array.isArray(irObj.storeys) ? irObj.storeys : [];
  if (storeys.length === 0 || !Array.isArray(storeys[0].spaces) || storeys[0].spaces.length === 0) {
    throw new Error('IR 中未找到有效的 storeys[0].spaces[0]');
  }
  const sp = storeys[0].spaces[0];
  if (!Array.isArray(sp.polygon) || sp.polygon.length < 3) {
    throw new Error('IR 房间轮廓 polygon 顶点数少于 3');
  }
  const poly = sp.polygon.map((p) => [Number(p[0]), Number(p[1])]);
  const ceilH = Number(sp.ceil_h || sp.ceiling_height_m || sp.height || 3.0);
  const wpH = Number(sp.workplane_m ?? irObj._meta?.workplane_m ?? 0.75);
  const sr = sp.surface_reflectances || {};
  const reflectances = {
    ceiling: Number(sp.ceil_reflect ?? sr.ceiling ?? 0.7),
    wall: Number(sp.wall_reflect ?? sr.wall ?? 0.5),
    floor: Number(sp.floor_reflect ?? sr.floor ?? 0.2),
  };

  const presetByFile = new Map();
  for (const p of presets || []) {
    if (p.file) presetByFile.set(`${p.category}|${p.subcategory}|${p.file}`, p);
  }

  const furniture = (sp.furniture || []).map((f, idx) => {
    let cx = 0;
    let cy = 0;
    let sx = 1.2;
    let sy = 0.8;
    const sz = Number(f.dims_m?.[2] ?? f.height_m ?? 0.75);
    if (Array.isArray(f.center_m) && f.center_m.length >= 2 && Array.isArray(f.dims_m) && f.dims_m.length >= 2) {
      cx = Number(f.center_m[0]);
      cy = Number(f.center_m[1]);
      sx = Number(f.dims_m[0]);
      sy = Number(f.dims_m[1]);
    } else if (Array.isArray(f.bbox) && f.bbox.length === 4) {
      const [x0, y0, x1, y1] = f.bbox.map(Number);
      cx = (x0 + x1) / 2;
      cy = (y0 + y1) / 2;
      sx = Math.max(0.15, Math.abs(x1 - x0));
      sy = Math.max(0.15, Math.abs(y1 - y0));
    } else if (Array.isArray(f.polygon) && f.polygon.length >= 3) {
      const xs = f.polygon.map((p) => Number(p[0]));
      const ys = f.polygon.map((p) => Number(p[1]));
      cx = (Math.min(...xs) + Math.max(...xs)) / 2;
      cy = (Math.min(...ys) + Math.max(...ys)) / 2;
      sx = Math.max(0.15, Math.max(...xs) - Math.min(...xs));
      sy = Math.max(0.15, Math.max(...ys) - Math.min(...ys));
    }

    const pMatch = f.m3d_file ? presetByFile.get(`${f.m3d_category || ''}|${f.m3d_subcategory || ''}|${f.m3d_file}`) : null;
    return {
      id: String(f.id || `F${idx + 1}`),
      name: String(f.name || pMatch?.name || f.kind || `家具${idx + 1}`),
      short_name: String(pMatch?.short_name || f.name || f.id || `F${idx + 1}`),
      x: cx,
      y: cy,
      min_z_m: Number(f.min_z_m ?? pMatch?.min_z_m ?? 0),
      dims_m: [sx, sy, sz],
      rotation: normalizeDeg(Number(f.rotation || 0)),
      ir_kind: String(f.kind || pMatch?.ir_kind || 'furniture'),
      mesh_kind: String(f.mesh_kind || pMatch?.mesh_kind || guessMeshKind(f.kind, f.name)),
      category: String(f.m3d_category ?? pMatch?.category ?? ''),
      subcategory: String(f.m3d_subcategory ?? pMatch?.subcategory ?? ''),
      file: String(f.m3d_file ?? pMatch?.file ?? ''),
      pivot_frac_xy: Array.isArray(f.pivot_frac_xy)
        ? [Number(f.pivot_frac_xy[0]), Number(f.pivot_frac_xy[1])]
        : (pMatch?.pivot_frac_xy ? [...pMatch.pivot_frac_xy] : [0, 0]),
      wall_facing: Boolean(pMatch?.wall_facing || ['cabinet', 'shelf'].includes(f.mesh_kind)),
    };
  });

  const luminaires = (sp.luminaires || []).map((l, idx) => {
    const params = l.params || {};
    const rotArr = Array.isArray(l.rotation) ? l.rotation : [0, 0, Number(l.rotation || 0)];
    const kind = ['point', 'linear', 'area'].includes(l.kind) ? l.kind : 'point';
    return {
      id: String(l.id || `L${idx + 1}`),
      symbol: String(l.symbol || (kind === 'area' ? 'PANEL600' : kind === 'linear' ? 'LINEAR1200' : 'DOWNLIGHT')),
      kind,
      x: Number(l.x ?? 0),
      y: Number(l.y ?? 0),
      z: Number(l.z && Number(l.z) > 0 ? l.z : ceilH),
      mount: String(l.mount || 'recessed'),
      flux_lm: Number(params.flux_lm ?? l.flux ?? 3000),
      power_w: Number(params.power_w ?? l.power_w ?? 30),
      tilt_deg: Number(params.tilt_deg ?? l.tilt_deg ?? 0),
      c0_deg: normalizeDeg(Number(params.c0_deg ?? l.c0_deg ?? rotArr[2] ?? 0)),
      dimming: Number(params.dimming ?? l.dimming ?? 1.0),
      dims: l.dims ? { ...l.dims } : (kind === 'point' ? { radius_mm: 76 } : { w_mm: 600, h_mm: 600 }),
      model: params.model ? String(params.model) : '',
    };
  });

  const openings = (sp.openings || []).map((op, idx) => {
    const c = Array.isArray(op.center) ? op.center : [Number(op.x ?? 0), Number(op.y ?? 0)];
    return {
      id: String(op.id || `OP${idx + 1}`),
      name: String(op.name || `${op.kind === 'door' ? '门' : '窗'}-${idx + 1}`),
      kind: op.kind === 'door' ? 'door' : 'window',
      x: Number(c[0]),
      y: Number(c[1]),
      width_m: Number(op.width_m ?? op.width ?? (op.kind === 'door' ? 1.0 : 1.8)),
      height_m: Number(op.height ?? op.height_m ?? (op.kind === 'door' ? 2.1 : 1.5)),
      sill_m: op.kind === 'door' ? 0 : Number(op.sill_h ?? op.sill_m ?? 0.9),
      wall_index: Number.isInteger(op.wall_index) ? op.wall_index : undefined,
      rotation: normalizeDeg(Number(op.rotation || 0)),
    };
  });

  return {
    projectName: String(irObj.project?.name || sp.name || 'imported_room'),
    room: {
      id: String(sp.id || 'R1'),
      name: String(sp.name || '导入房间'),
      preset: 'imported',
      polygon: poly,
      ceil_h: ceilH,
      workplane_m: wpH,
      reflectances,
      maintenance_factor: Number(irObj._meta?.maintenance_factor ?? 0.8),
    },
    furniture,
    luminaires,
    openings,
  };
}
