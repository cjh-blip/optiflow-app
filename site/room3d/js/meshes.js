/**
 * Three.js 程序化建筑家具/灯具/房间网格构建与显式内存回收。
 * 所有几何体在内部局部坐标系按 IR Z-up 尺寸构建后再映射到 Three.js Y-up，
 * 确保家具外形严格贴合 dims_m 包围盒，单面柜正面朝向明确（局部 -Y_ir -> +Z_three）。
 */
import * as THREE from '../vendor/three.module.js';
import { DEG2RAD, irRotZToThreeRotY, irToThree, polygonBounds } from './coords.js';

/** 显式资源计数追踪器（用于防泄漏核验） */
export class MemoryTracker {
  constructor() {
    this.geometriesCreated = 0;
    this.geometriesDisposed = 0;
    this.materialsCreated = 0;
    this.materialsDisposed = 0;
    this.texturesDisposed = 0;
  }

  trackGeometry(g) {
    this.geometriesCreated += 1;
    return g;
  }

  trackMaterial(m) {
    this.materialsCreated += 1;
    return m;
  }

  disposeObject(root) {
    if (!root) return;
    root.traverse((obj) => {
      if (obj.geometry) {
        obj.geometry.dispose();
        this.geometriesDisposed += 1;
      }
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of mats) {
          if (!m) continue;
          for (const key of ['map', 'alphaMap', 'roughnessMap', 'metalnessMap', 'normalMap', 'emissiveMap']) {
            if (m[key] && typeof m[key].dispose === 'function') {
              m[key].dispose();
              this.texturesDisposed += 1;
            }
          }
          m.dispose();
          this.materialsDisposed += 1;
        }
      }
    });
  }

  snapshot(renderer = null) {
    return {
      geometriesCreated: this.geometriesCreated,
      geometriesDisposed: this.geometriesDisposed,
      materialsCreated: this.materialsCreated,
      materialsDisposed: this.materialsDisposed,
      texturesDisposed: this.texturesDisposed,
      threeMemory: renderer?.info?.memory
        ? {
            geometries: renderer.info.memory.geometries,
            textures: renderer.info.memory.textures,
          }
        : null,
    };
  }
}

function addBox(group, tracker, w, h, d, mat, tx, ty, tz, castShadow = true, receiveShadow = true) {
  const geom = tracker.trackGeometry(new THREE.BoxGeometry(w, h, d));
  const mesh = new THREE.Mesh(geom, mat);
  mesh.position.set(tx, ty, tz);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = receiveShadow;
  group.add(mesh);
  return mesh;
}

function addCyl(group, tracker, rTop, rBot, h, segs, mat, tx, ty, tz, castShadow = true) {
  const geom = tracker.trackGeometry(new THREE.CylinderGeometry(rTop, rBot, h, segs));
  const mesh = new THREE.Mesh(geom, mat);
  mesh.position.set(tx, ty, tz);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = true;
  group.add(mesh);
  return mesh;
}

/** 构造与反射率对应的墙/地面/天花板灰度颜色 */
export function reflectanceToColor(refl, warmTint = 1.0) {
  const r = Math.max(0.08, Math.min(0.95, Number(refl ?? 0.5)));
  // sRGB 感知近似，避免极端纯黑/纯白丧失层次
  const v = Math.pow(r, 0.45);
  const red = Math.min(1, v * warmTint);
  const grn = Math.min(1, v * (0.99 + (warmTint - 1) * 0.4));
  const blu = Math.min(1, v * (2.0 - warmTint));
  return new THREE.Color(red, grn, blu);
}

/**
 * 构建单个家具 3D Group。
 * 输入尺寸 dims_m = [sx_ir, sy_ir, sz_ir]：
 *   Three.js 局部 X = sx_ir
 *   Three.js 局部 Y = sz_ir（高度，底面在 y=0）
 *   Three.js 局部 Z = sy_ir（深度；IR 正面 -Y_ir 对应 Three.js +Z）
 */
export function buildFurnitureGroup(item, tracker, { selected = false, overlapping = false, dark = true } = {}) {
  const [sx, sz, sy] = [
    Math.max(0.08, Number(item.dims_m[0])),
    Math.max(0.08, Number(item.dims_m[1])),
    Math.max(0.04, Number(item.dims_m[2])),
  ];
  const minZ = Number(item.min_z_m || 0);
  const group = new THREE.Group();
  group.userData = { entityType: 'furniture', entityId: item.id };

  const mkMat = (hex, rough = 0.65, metal = 0.08, extra = {}) =>
    tracker.trackMaterial(
      new THREE.MeshStandardMaterial({
        color: hex,
        roughness: rough,
        metalness: metal,
        ...extra,
      }),
    );

  const kind = item.mesh_kind || 'box';
  const woodMain = dark ? 0x9c7b58 : 0xc4a278;
  const woodDark = dark ? 0x614c37 : 0x8b6e4d;
  const metalCol = dark ? 0x454b54 : 0x6e7681;
  const fabricCol = kind === 'sofa' ? (dark ? 0x4c6278 : 0x607c96) : (dark ? 0x3b4856 : 0x4d5d6e);
  const cabCol = dark ? 0x7c858e : 0xb8bec6;

  if (kind === 'conference_table' || kind === 'desk') {
    const topThick = Math.min(0.055, Math.max(0.028, sy * 0.065));
    const legH = Math.max(0.05, sy - topThick);
    const matTop = mkMat(kind === 'conference_table' ? (dark ? 0x8b6948 : 0xab865e) : woodMain, 0.52, 0.05);
    const matLeg = mkMat(metalCol, 0.45, 0.55);
    addBox(group, tracker, sx, topThick, sz, matTop, 0, legH + topThick / 2, 0);

    const lx = Math.max(0.04, sx * 0.045);
    const lz = Math.max(0.04, sz * 0.07);
    const insetX = Math.max(0.06, Math.min(0.18, sx * 0.12));
    const insetZ = Math.max(0.06, Math.min(0.14, sz * 0.15));
    if (kind === 'conference_table' && sx >= 1.8) {
      // 会议桌双柱底座 + 横梁
      addBox(group, tracker, sx * 0.58, 0.06, 0.06, matLeg, 0, legH * 0.7, 0);
      addBox(group, tracker, 0.08, legH, sz * 0.46, matLeg, -sx * 0.28, legH / 2, 0);
      addBox(group, tracker, 0.08, legH, sz * 0.46, matLeg, sx * 0.28, legH / 2, 0);
      addBox(group, tracker, 0.24, 0.03, sz * 0.58, matLeg, -sx * 0.28, 0.015, 0);
      addBox(group, tracker, 0.24, 0.03, sz * 0.58, matLeg, sx * 0.28, 0.015, 0);
    } else {
      for (const px of [-sx / 2 + insetX, sx / 2 - insetX]) {
        for (const pz of [-sz / 2 + insetZ, sz / 2 - insetZ]) {
          addBox(group, tracker, lx, legH, lz, matLeg, px, legH / 2, pz);
        }
      }
      // 办公桌前挡板微标（正面在 +Z）
      addBox(group, tracker, sx * 0.78, legH * 0.42, 0.025, matTop, 0, legH * 0.72, -sz / 2 + insetZ + 0.02);
    }
  } else if (kind === 'chair') {
    const seatH = Math.min(0.46, sy * 0.52);
    const seatT = 0.06;
    const matSeat = mkMat(fabricCol, 0.8, 0.05);
    const matFrame = mkMat(metalCol, 0.4, 0.6);
    addBox(group, tracker, sx * 0.88, seatT, sz * 0.82, matSeat, 0, seatH - seatT / 2, sz * 0.04);
    // 靠背位于 -Z（背面），坐垫朝向 +Z（正面）
    const backH = Math.max(0.18, sy - seatH + 0.04);
    addBox(group, tracker, sx * 0.84, backH, 0.06, matSeat, 0, seatH + backH / 2 - 0.02, -sz * 0.36);
    // 气杆与五星脚底座
    addCyl(group, tracker, 0.028, 0.032, seatH - seatT - 0.05, 10, matFrame, 0, (seatH - seatT + 0.05) / 2, 0);
    addCyl(group, tracker, Math.min(sx, sz) * 0.42, Math.min(sx, sz) * 0.45, 0.045, 10, matFrame, 0, 0.025, 0);
  } else if (kind === 'cabinet' || kind === 'shelf') {
    const matBody = mkMat(kind === 'cabinet' ? cabCol : woodDark, 0.6, 0.12);
    const matTrim = mkMat(kind === 'cabinet' ? (dark ? 0x5c646d : 0x8f97a1) : woodMain, 0.55, 0.2);
    const matBack = mkMat(dark ? 0x434950 : 0x7b838c, 0.8, 0.05);
    if (kind === 'cabinet') {
      // 主柜体
      addBox(group, tracker, sx, sy, sz * 0.94, matBody, 0, sy / 2, -sz * 0.03);
      // 背面深色背板（+Y_ir -> -Z_three，贴墙面）
      addBox(group, tracker, sx * 0.98, sy * 0.98, sz * 0.04, matBack, 0, sy / 2, -sz * 0.48);
      // 正面门缝与拉手（-Y_ir -> +Z_three，朝房间内）
      const doors = sx >= 0.85 ? 2 : 1;
      const dw = (sx - 0.03 * (doors + 1)) / doors;
      for (let i = 0; i < doors; i++) {
        const dx = -sx / 2 + 0.03 + dw / 2 + i * (dw + 0.03);
        addBox(group, tracker, dw, sy * 0.9, 0.025, matTrim, dx, sy / 2, sz * 0.465);
        // 拉手小条
        const hx = doors === 2 ? dx + (i === 0 ? dw * 0.36 : -dw * 0.36) : dx + dw * 0.35;
        addBox(group, tracker, 0.02, Math.min(0.18, sy * 0.15), 0.03, mkMat(0xd5dbe3, 0.3, 0.7), hx, sy * 0.55, sz * 0.49);
      }
    } else {
      // 开放书架：立板 + 背板 + 层板
      const sideT = 0.032;
      addBox(group, tracker, sideT, sy, sz, matBody, -sx / 2 + sideT / 2, sy / 2, 0);
      addBox(group, tracker, sideT, sy, sz, matBody, sx / 2 - sideT / 2, sy / 2, 0);
      // 背板位于 -Z_three（贴墙）
      addBox(group, tracker, sx - sideT * 2, sy, 0.025, matBack, 0, sy / 2, -sz / 2 + 0.015);
      const levels = Math.max(2, Math.min(6, Math.round(sy / 0.38)));
      for (let i = 0; i <= levels; i++) {
        const ly = 0.02 + (i / levels) * (sy - 0.04);
        addBox(group, tracker, sx - sideT * 2, 0.028, sz - 0.02, matTrim, 0, ly, 0.01);
      }
    }
  } else if (kind === 'sofa') {
    const matSofa = mkMat(fabricCol, 0.88, 0.02);
    const matCushion = mkMat(dark ? 0x5c738a : 0x728da6, 0.85, 0.02);
    const seatH = sy * 0.48;
    const armW = Math.min(0.18, sx * 0.14);
    const backD = Math.min(0.22, sz * 0.28);
    // 底座 + 靠背（在 -Z）+ 双扶手
    addBox(group, tracker, sx, seatH * 0.65, sz, matSofa, 0, seatH * 0.325, 0);
    addBox(group, tracker, sx, sy, backD, matSofa, 0, sy / 2, -sz / 2 + backD / 2);
    addBox(group, tracker, armW, sy * 0.72, sz, matSofa, -sx / 2 + armW / 2, sy * 0.36, 0);
    addBox(group, tracker, armW, sy * 0.72, sz, matSofa, sx / 2 - armW / 2, sy * 0.36, 0);
    // 坐垫
    addBox(group, tracker, sx - armW * 2 - 0.02, seatH * 0.4, sz - backD - 0.02, matCushion, 0, seatH * 0.82, backD / 2);
  } else if (kind === 'whiteboard') {
    const matFrame = mkMat(0x8892a0, 0.42, 0.45);
    const matPanel = mkMat(0xf4f6f9, 0.3, 0.02);
    const footY = 0.05;
    addBox(group, tracker, sx * 0.9, footY, sz * 0.75, matFrame, 0, footY / 2, 0);
    addBox(group, tracker, 0.04, sy * 0.55, 0.04, matFrame, -sx * 0.38, sy * 0.28, 0);
    addBox(group, tracker, 0.04, sy * 0.55, 0.04, matFrame, sx * 0.38, sy * 0.28, 0);
    addBox(group, tracker, sx * 0.96, sy * 0.62, 0.045, matFrame, 0, sy * 0.68, 0);
    addBox(group, tracker, sx * 0.88, sy * 0.54, 0.058, matPanel, 0, sy * 0.68, 0.0);
  } else if (kind === 'bed') {
    const matBase = mkMat(woodDark, 0.7, 0.05);
    const matMatt = mkMat(0xe6e8ec, 0.9, 0.0);
    const matHead = mkMat(dark ? 0x566270 : 0x7b8896, 0.8, 0.05);
    addBox(group, tracker, sx, sy * 0.38, sz, matBase, 0, sy * 0.19, 0);
    addBox(group, tracker, sx * 0.96, sy * 0.36, sz * 0.95, matMatt, 0, sy * 0.56, 0.02);
    addBox(group, tracker, sx, sy, 0.08, matHead, 0, sy / 2, -sz / 2 + 0.04);
  } else if (kind === 'screen') {
    const matDark = mkMat(0x282d34, 0.4, 0.4);
    const matGlow = mkMat(0x3a4d66, 0.25, 0.1, { emissive: 0x162436, emissiveIntensity: 0.4 });
    addBox(group, tracker, sx * 0.5, 0.03, sz * 0.7, matDark, 0, 0.015, 0);
    addBox(group, tracker, 0.05, sy * 0.45, 0.04, matDark, 0, sy * 0.25, -sz * 0.15);
    addBox(group, tracker, sx, sy * 0.62, 0.035, matDark, 0, sy * 0.68, 0);
    addBox(group, tracker, sx * 0.92, sy * 0.54, 0.04, matGlow, 0, sy * 0.68, 0.005);
  } else {
    const matBox = mkMat(cabCol, 0.62, 0.12);
    addBox(group, tracker, sx, sy, sz, matBox, 0, sy / 2, 0);
  }

  // 选中 / 重叠状态：描边包围盒 + 正面方向指示条（朝 Three.js +Z，即 IR -Y）
  if (selected || overlapping) {
    const edgeColor = overlapping ? 0xf25c54 : 0xe8923c;
    const wireGeom = tracker.trackGeometry(new THREE.EdgesGeometry(new THREE.BoxGeometry(sx + 0.05, sy + 0.04, sz + 0.05)));
    const wireMat = tracker.trackMaterial(new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.95 }));
    const wire = new THREE.LineSegments(wireGeom, wireMat);
    wire.position.set(0, sy / 2, 0);
    group.add(wire);

    // 地面高亮框
    const footGeom = tracker.trackGeometry(new THREE.PlaneGeometry(sx + 0.12, sz + 0.12));
    const footMat = tracker.trackMaterial(
      new THREE.MeshBasicMaterial({
        color: edgeColor,
        transparent: true,
        opacity: overlapping ? 0.24 : 0.16,
        side: THREE.DoubleSide,
        depthWrite: false,
      }),
    );
    const foot = new THREE.Mesh(footGeom, footMat);
    foot.rotation.x = -Math.PI / 2;
    foot.position.set(0, 0.008, 0);
    group.add(foot);

    // 正面箭头指示（朝 +Z_three）
    const arrowGeom = tracker.trackGeometry(new THREE.ConeGeometry(Math.min(0.14, sx * 0.18), 0.2, 3));
    arrowGeom.rotateX(Math.PI / 2);
    const arrowMat = tracker.trackMaterial(new THREE.MeshBasicMaterial({ color: edgeColor }));
    const arrow = new THREE.Mesh(arrowGeom, arrowMat);
    arrow.position.set(0, 0.09, sz / 2 + 0.16);
    group.add(arrow);
  }

  // 将所有子网挂接标记，便于射线拾取向上反查 entityId
  group.traverse((ch) => {
    ch.userData.entityType = 'furniture';
    ch.userData.entityId = item.id;
  });

  const pos = irToThree(item.x, item.y, minZ);
  group.position.set(pos.x, pos.y, pos.z);
  group.rotation.y = irRotZToThreeRotY(item.rotation || 0);
  return group;
}

/**
 * 构建单个灯具 3D Group（含灯体、发光面与可选光锥）。
 */
export function buildLuminaireGroup(lum, tracker, { selected = false, showCone = true, ceilH = 3.0, workplaneH = 0.75 } = {}) {
  const group = new THREE.Group();
  const dim = Number(lum.dimming ?? 1.0);
  const lz = Number(lum.z ?? ceilH);
  const kind = lum.kind || 'point';

  const bodyMat = tracker.trackMaterial(
    new THREE.MeshStandardMaterial({
      color: selected ? 0xe8923c : 0xc8cfd9,
      roughness: 0.35,
      metalness: 0.25,
    }),
  );
  const emitColor = dim > 0.05 ? (selected ? 0xffc682 : 0xfff3d8) : 0x6b7280;
  const emitMat = tracker.trackMaterial(
    new THREE.MeshStandardMaterial({
      color: emitColor,
      emissive: emitColor,
      emissiveIntensity: dim > 0.05 ? 0.65 + dim * 0.65 : 0.05,
      roughness: 0.2,
    }),
  );

  if (kind === 'area') {
    const w = Math.max(0.25, Number(lum.dims?.w_mm || 600) / 1000);
    const d = Math.max(0.25, Number(lum.dims?.h_mm || 600) / 1000);
    addBox(group, tracker, w, 0.045, d, bodyMat, 0, -0.022, 0, false, false);
    addBox(group, tracker, w * 0.86, 0.02, d * 0.86, emitMat, 0, -0.05, 0, false, false);
  } else if (kind === 'linear') {
    const w = Math.max(0.4, Number(lum.dims?.w_mm || 1200) / 1000);
    const d = Math.max(0.06, Number(lum.dims?.h_mm || 100) / 1000);
    addBox(group, tracker, w, 0.055, d, bodyMat, 0, -0.028, 0, false, false);
    addBox(group, tracker, w * 0.94, 0.02, d * 0.78, emitMat, 0, -0.06, 0, false, false);
  } else {
    const r = Math.max(0.08, Math.min(0.22, Number(lum.dims?.radius_mm || 76) / 1000));
    addCyl(group, tracker, r * 1.25, r * 1.15, 0.05, 16, bodyMat, 0, -0.025, 0, false);
    addCyl(group, tracker, r * 0.92, r * 0.92, 0.02, 16, emitMat, 0, -0.055, 0, false);
  }

  // 选中光环
  if (selected) {
    const ringGeom = tracker.trackGeometry(new THREE.RingGeometry(0.32, 0.39, 24));
    const ringMat = tracker.trackMaterial(
      new THREE.MeshBasicMaterial({ color: 0xe8923c, side: THREE.DoubleSide }),
    );
    const ring = new THREE.Mesh(ringGeom, ringMat);
    ring.rotation.x = Math.PI / 2;
    ring.position.y = -0.08;
    group.add(ring);
  }

  // 倾斜光锥指示（严格按 tilt_deg / c0_deg 映射）
  if (showCone && dim > 0.03) {
    const dropH = Math.max(0.4, lz - workplaneH);
    const tiltRad = Number(lum.tilt_deg || 0) * DEG2RAD;
    const c0Rad = Number(lum.c0_deg || 0) * DEG2RAD;
    const dxIr = Math.sin(tiltRad) * Math.cos(c0Rad);
    const dyIr = Math.sin(tiltRad) * Math.sin(c0Rad);
    const dzIr = -Math.cos(tiltRad);
    const dirThree = new THREE.Vector3(dxIr, dzIr, -dyIr).normalize();
    const len = dropH / Math.max(0.3, -dzIr);
    const coneRadius = Math.max(0.35, Math.min(1.55, dropH * 0.42));

    const coneGeom = tracker.trackGeometry(new THREE.ConeGeometry(coneRadius, len, 18, 1, true));
    // 默认 ConeGeometry 尖端在 +Y，底面在 -Y，平移到局部原点在尖端
    coneGeom.translate(0, -len / 2, 0);
    const coneMat = tracker.trackMaterial(
      new THREE.MeshBasicMaterial({
        color: selected ? 0xffa74d : 0xf4b96a,
        transparent: true,
        opacity: selected ? 0.19 : 0.085 * Math.max(0.35, dim),
        side: THREE.DoubleSide,
        depthWrite: false,
      }),
    );
    const cone = new THREE.Mesh(coneGeom, coneMat);
    const downVec = new THREE.Vector3(0, -1, 0);
    cone.quaternion.setFromUnitVectors(downVec, dirThree);
    cone.position.y = -0.06;
    cone.userData.nonPickable = true;
    group.add(cone);
  }

  group.traverse((ch) => {
    if (!ch.userData.nonPickable) {
      ch.userData.entityType = 'luminaire';
      ch.userData.entityId = lum.id;
    }
  });

  const pos = irToThree(lum.x, lum.y, lz);
  group.position.set(pos.x, pos.y, pos.z);
  group.rotation.y = irRotZToThreeRotY(lum.c0_deg || 0);
  return group;
}

/**
 * 构建门窗 3D Group（沿墙体放置）
 */
export function buildOpeningGroup(op, tracker, { selected = false } = {}) {
  const group = new THREE.Group();
  const isDoor = op.kind === 'door';
  const w = Math.max(0.5, Number(op.width_m || (isDoor ? 1.0 : 1.8)));
  const h = Math.max(0.5, Number(op.height_m || (isDoor ? 2.1 : 1.5)));
  const sill = isDoor ? 0 : Number(op.sill_m ?? 0.9);
  const thick = 0.16;

  const frameMat = tracker.trackMaterial(
    new THREE.MeshStandardMaterial({
      color: selected ? 0xe8923c : (isDoor ? 0x8b623f : 0x5c7288),
      roughness: 0.55,
      metalness: 0.15,
    }),
  );
  const panelMat = tracker.trackMaterial(
    new THREE.MeshStandardMaterial({
      color: isDoor ? 0xa3774e : 0x76b9e8,
      transparent: !isDoor,
      opacity: isDoor ? 0.95 : 0.42,
      roughness: isDoor ? 0.65 : 0.12,
      metalness: isDoor ? 0.05 : 0.25,
      depthWrite: isDoor,
    }),
  );

  // 门窗面板
  addBox(group, tracker, w, h, isDoor ? 0.07 : 0.03, panelMat, 0, h / 2, 0, false, false);
  // 边框
  addBox(group, tracker, w + 0.08, 0.06, thick, frameMat, 0, h + 0.01, 0, false, false);
  addBox(group, tracker, 0.06, h, thick, frameMat, -w / 2, h / 2, 0, false, false);
  addBox(group, tracker, 0.06, h, thick, frameMat, w / 2, h / 2, 0, false, false);
  if (!isDoor) {
    addBox(group, tracker, w + 0.08, 0.06, thick, frameMat, 0, 0, 0, false, false);
  }

  group.traverse((ch) => {
    ch.userData.entityType = 'opening';
    ch.userData.entityId = op.id;
  });

  const pos = irToThree(op.x, op.y, sill);
  group.position.set(pos.x, pos.y, pos.z);
  group.rotation.y = irRotZToThreeRotY(op.rotation || 0);
  return group;
}

/**
 * 构建房间地面、墙体与外框。
 * 返回 { group, wallMeshes[] }，以便根据相机位置自动隐去遮挡视线的前墙。
 */
export function buildRoomShell(room, tracker, { transparentWalls = true, dark = true } = {}) {
  const group = new THREE.Group();
  const poly = room.polygon || [];
  const ceilH = Math.max(2.0, Number(room.ceil_h || 3.0));
  const refl = room.reflectances || { ceiling: 0.7, wall: 0.5, floor: 0.2 };
  const wallThickness = 0.12;

  // 1) 地板（Three.js Shape 在 XY 平面绘制，rotateX(-π/2) 后 (x, y_shape) -> (x, 0, -y_shape)）
  const shape = new THREE.Shape();
  poly.forEach(([px, py], i) => {
    if (i === 0) shape.moveTo(px, py);
    else shape.lineTo(px, py);
  });
  shape.closePath();

  const floorGeom = tracker.trackGeometry(new THREE.ShapeGeometry(shape));
  floorGeom.rotateX(-Math.PI / 2);
  const floorColor = reflectanceToColor(refl.floor, 1.03);
  const floorMat = tracker.trackMaterial(
    new THREE.MeshStandardMaterial({
      color: floorColor,
      roughness: 0.85,
      metalness: 0.02,
    }),
  );
  const floorMesh = new THREE.Mesh(floorGeom, floorMat);
  floorMesh.receiveShadow = true;
  floorMesh.position.y = 0;
  group.add(floorMesh);

  // 地板下方微厚基座
  const baseGeom = tracker.trackGeometry(new THREE.ExtrudeGeometry(shape, { depth: 0.14, bevelEnabled: false }));
  baseGeom.rotateX(Math.PI / 2); // 向下挤出
  const baseMat = tracker.trackMaterial(
    new THREE.MeshStandardMaterial({
      color: dark ? 0x262930 : 0x9aa3ad,
      roughness: 0.9,
      metalness: 0.05,
    }),
  );
  const baseMesh = new THREE.Mesh(baseGeom, baseMat);
  baseMesh.position.y = -0.002;
  group.add(baseMesh);

  // 2) 地板尺度网格（0.5m）
  const bounds = polygonBounds(poly);
  const maxSpan = Math.max(bounds.width, bounds.depth) + 2;
  const gridDiv = Math.max(4, Math.min(40, Math.round(maxSpan * 2)));
  const grid = new THREE.GridHelper(
    gridDiv * 0.5,
    gridDiv,
    dark ? 0x454c58 : 0x8b95a3,
    dark ? 0x333944 : 0xbcc4cf,
  );
  grid.position.set(bounds.cx, 0.003, -bounds.cy);
  if (Array.isArray(grid.material)) {
    grid.material.forEach((m) => { m.transparent = true; m.opacity = 0.42; });
  } else {
    grid.material.transparent = true;
    grid.material.opacity = 0.42;
  }
  tracker.trackGeometry(grid.geometry);
  if (Array.isArray(grid.material)) grid.material.forEach((m) => tracker.trackMaterial(m));
  else tracker.trackMaterial(grid.material);
  group.add(grid);

  // 3) 墙体（每段独立 Mesh 便于按视向半透明/剖切）
  const wallColor = reflectanceToColor(refl.wall, 1.02);
  const wallMeshes = [];
  for (let i = 0; i < poly.length; i++) {
    const [ax, ay] = poly[i];
    const [bx, by] = poly[(i + 1) % poly.length];
    const dx = bx - ax;
    const dy = by - ay;
    const len = Math.hypot(dx, dy);
    if (len < 1e-4) continue;
    // CCW 墙外法向 (dy/len, -dx/len)
    const ox = dy / len;
    const oy = -dx / len;
    const cx = (ax + bx) / 2 + ox * (wallThickness / 2);
    const cy = (ay + by) / 2 + oy * (wallThickness / 2);
    const angle = Math.atan2(dy, dx);

    const wGeom = tracker.trackGeometry(new THREE.BoxGeometry(len + wallThickness, ceilH, wallThickness));
    const wMat = tracker.trackMaterial(
      new THREE.MeshStandardMaterial({
        color: wallColor,
        roughness: 0.9,
        metalness: 0.02,
        transparent: transparentWalls,
        opacity: transparentWalls ? 0.58 : 0.96,
      }),
    );
    const wMesh = new THREE.Mesh(wGeom, wMat);
    const p3 = irToThree(cx, cy, ceilH / 2);
    wMesh.position.set(p3.x, p3.y, p3.z);
    wMesh.rotation.y = angle;
    wMesh.receiveShadow = true;
    wMesh.castShadow = !transparentWalls;
    wMesh.userData.wallOutwardNormalThree = new THREE.Vector3(ox, 0, -oy).normalize();
    wMesh.userData.wallCenterThree = new THREE.Vector3(p3.x, p3.y, p3.z);
    group.add(wMesh);
    wallMeshes.push(wMesh);
  }

  // 4) 天花板边线轮廓（不封死顶面以免遮挡俯视）
  const ceilPts = poly.map(([px, py]) => {
    const t = irToThree(px, py, ceilH);
    return new THREE.Vector3(t.x, t.y, t.z);
  });
  if (ceilPts.length >= 3) {
    ceilPts.push(ceilPts[0].clone());
    const cGeom = tracker.trackGeometry(new THREE.BufferGeometry().setFromPoints(ceilPts));
    const cMat = tracker.trackMaterial(
      new THREE.LineBasicMaterial({ color: dark ? 0x737f91 : 0x626e7d, transparent: true, opacity: 0.72 }),
    );
    group.add(new THREE.Line(cGeom, cMat));
  }

  // 5) 轻量坐标轴提示（原点 +X红 / +Y绿_IR / +Z蓝_上）
  const axes = new THREE.Group();
  const mkAxis = (to, col) => {
    const ag = tracker.trackGeometry(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0.02, 0), to]));
    const am = tracker.trackMaterial(new THREE.LineBasicMaterial({ color: col }));
    axes.add(new THREE.Line(ag, am));
  };
  mkAxis(new THREE.Vector3(0.9, 0.02, 0), 0xe05d5d);    // +X_ir
  mkAxis(new THREE.Vector3(0, 0.02, -0.9), 0x4fb477);   // +Y_ir
  mkAxis(new THREE.Vector3(0, 0.92, 0), 0x5294e2);      // +Z_ir
  group.add(axes);

  return { group, wallMeshes };
}

/**
 * 构建工作面参考平面 + 可选实时热力图 CanvasTexture。
 */
export function buildWorkplaneMesh(room, heatmapCanvas, tracker, { showWorkplane = true, showHeatmap = true } = {}) {
  if (!showWorkplane && !showHeatmap) return null;
  const poly = room.polygon || [];
  if (poly.length < 3) return null;
  const wpH = Number(room.workplane_m ?? 0.75);
  const group = new THREE.Group();

  const bounds = polygonBounds(poly);

  if (showHeatmap && heatmapCanvas) {
    const tex = new THREE.CanvasTexture(heatmapCanvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    const planeGeom = tracker.trackGeometry(new THREE.PlaneGeometry(bounds.width, bounds.depth));
    planeGeom.rotateX(-Math.PI / 2);
    const planeMat = tracker.trackMaterial(
      new THREE.MeshBasicMaterial({
        map: tex,
        transparent: true,
        opacity: 0.56,
        side: THREE.DoubleSide,
        depthWrite: false,
      }),
    );
    const mesh = new THREE.Mesh(planeGeom, planeMat);
    const p3 = irToThree(bounds.cx, bounds.cy, wpH + 0.002);
    mesh.position.set(p3.x, p3.y, p3.z);
    group.add(mesh);
  } else if (showWorkplane) {
    const shape = new THREE.Shape();
    poly.forEach(([px, py], i) => {
      if (i === 0) shape.moveTo(px, py);
      else shape.lineTo(px, py);
    });
    shape.closePath();
    const wpGeom = tracker.trackGeometry(new THREE.ShapeGeometry(shape));
    wpGeom.rotateX(-Math.PI / 2);
    const wpMat = tracker.trackMaterial(
      new THREE.MeshBasicMaterial({
        color: 0x58b4f5,
        transparent: true,
        opacity: 0.14,
        side: THREE.DoubleSide,
        depthWrite: false,
      }),
    );
    const mesh = new THREE.Mesh(wpGeom, wpMat);
    mesh.position.y = wpH;
    group.add(mesh);
  }

  // 工作面边界虚线
  const linePts = poly.map(([px, py]) => {
    const t = irToThree(px, py, wpH + 0.004);
    return new THREE.Vector3(t.x, t.y, t.z);
  });
  linePts.push(linePts[0].clone());
  const lGeom = tracker.trackGeometry(new THREE.BufferGeometry().setFromPoints(linePts));
  const lMat = tracker.trackMaterial(
    new THREE.LineBasicMaterial({ color: 0x58b4f5, transparent: true, opacity: 0.75 }),
  );
  group.add(new THREE.Line(lGeom, lMat));

  return group;
}
