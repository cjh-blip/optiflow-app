/**
 * Three.js 场景控制器：相机轨道控制、射线点选拖拽、防穿墙/贴墙吸附与资源安全回收。
 */
import * as THREE from '../vendor/three.module.js';
import { irToThree, polygonBounds, threeToIr } from './coords.js';
import {
  clampFurnitureToRoom,
  clampPointToRoom,
  detectFurnitureOverlaps,
  nearestWallSegment,
  snapFurnitureToWall,
} from './collision.js';
import {
  buildFurnitureGroup,
  buildLuminaireGroup,
  buildOpeningGroup,
  buildRoomShell,
  buildWorkplaneMesh,
  MemoryTracker,
} from './meshes.js';
import { drawHeatmapCanvas, estimateWorkplaneGrid } from './photometry.js';

export class RoomSceneController {
  constructor(container, callbacks = {}) {
    this.container = container;
    this.callbacks = callbacks;
    this.tracker = new MemoryTracker();
    this.dark = true;
    this.viewMode = '3d'; // '3d' | '2d'
    this.layers = {
      workplane: true,
      heatmap: true,
      cones: true,
      transparentWalls: true,
    };
    this.options = {
      snapWall: true,
      snapGrid: true,
      gridStep: 0.1,
    };

    // 轨道球坐标
    this.orbit = {
      target: new THREE.Vector3(4, 1.0, -3),
      radius: 13.5,
      yaw: 0.62,     // 绕 +Y 水平角
      pitch: 0.62,   // 俯仰角（弧度）
    };

    this.state = null;
    this.selected = null; // { type: 'furniture'|'luminaire'|'opening', id }
    this.lastGrid = null;
    this.overlappingIds = new Set();

    // 交互态
    this._drag = null;
    this._wallMeshes = [];
    this._raf = 0;

    // 离屏热力图画布
    this._heatCanvas = document.createElement('canvas');
    this._heatCanvas.width = 256;
    this._heatCanvas.height = 256;

    this._initThree();
    this._bindEvents();
    this._startLoop();
  }

  _initThree() {
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x16191f);

    const w = Math.max(320, this.container.clientWidth || 800);
    const h = Math.max(240, this.container.clientHeight || 600);

    this.camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 150);
    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      preserveDrawingBuffer: true,
      powerPreference: 'high-performance',
    });
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    this.renderer.setSize(w, h);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.container.appendChild(this.renderer.domElement);

    // 基础建筑照明（仅作视觉辅助，照度计算由 photometry.js 独立完成）
    this.hemiLight = new THREE.HemisphereLight(0xeef3fa, 0x3b3d44, 0.85);
    this.scene.add(this.hemiLight);

    this.dirLight = new THREE.DirectionalLight(0xfff6e8, 0.92);
    this.dirLight.position.set(9, 15, 7);
    this.dirLight.castShadow = true;
    this.dirLight.shadow.mapSize.set(1024, 1024);
    this.dirLight.shadow.camera.near = 2;
    this.dirLight.shadow.camera.far = 42;
    this.dirLight.shadow.camera.left = -12;
    this.dirLight.shadow.camera.right = 12;
    this.dirLight.shadow.camera.top = 12;
    this.dirLight.shadow.camera.bottom = -12;
    this.dirLight.shadow.bias = -0.0005;
    this.scene.add(this.dirLight);

    // 场景分层容器
    this.roomGroup = new THREE.Group();
    this.workplaneGroup = new THREE.Group();
    this.furnitureGroup = new THREE.Group();
    this.luminaireGroup = new THREE.Group();
    this.openingGroup = new THREE.Group();
    this.previewLightsGroup = new THREE.Group();

    this.scene.add(
      this.roomGroup,
      this.workplaneGroup,
      this.furnitureGroup,
      this.luminaireGroup,
      this.openingGroup,
      this.previewLightsGroup,
    );

    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();
    this.dragPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  }

  _clearGroup(g) {
    while (g.children.length > 0) {
      const ch = g.children.pop();
      this.tracker.disposeObject(ch);
    }
  }

  setTheme(dark) {
    this.dark = Boolean(dark);
    this.scene.background = new THREE.Color(this.dark ? 0x16191f : 0xe9edf2);
    this.hemiLight.intensity = this.dark ? 0.85 : 1.05;
    if (this.state) {
      this.rebuildAll(this.state);
    }
  }

  setViewMode(mode) {
    this.viewMode = mode === '2d' ? '2d' : '3d';
    if (this.viewMode === '2d') {
      this.orbit.pitch = 1.52;
      this.orbit.yaw = 0.0;
    } else {
      this.orbit.pitch = 0.62;
      this.orbit.yaw = 0.62;
    }
    this._updateCamera();
  }

  resetCamera(state = this.state) {
    if (state?.room?.polygon?.length >= 3) {
      const b = polygonBounds(state.room.polygon);
      const t = irToThree(b.cx, b.cy, (state.room.ceil_h || 3.0) * 0.32);
      this.orbit.target.set(t.x, t.y, t.z);
      const span = Math.max(b.width, b.depth, state.room.ceil_h || 3.0);
      this.orbit.radius = Math.max(6.5, span * 1.48);
    }
    this.setViewMode(this.viewMode);
  }

  _updateCamera() {
    const r = Math.max(3.0, Math.min(45.0, this.orbit.radius));
    const pitch = Math.max(0.14, Math.min(1.54, this.orbit.pitch));
    const yaw = this.orbit.yaw;
    const x = this.orbit.target.x + r * Math.cos(pitch) * Math.sin(yaw);
    const y = this.orbit.target.y + r * Math.sin(pitch);
    const z = this.orbit.target.z + r * Math.cos(pitch) * Math.cos(yaw);
    this.camera.position.set(x, y, z);
    this.camera.lookAt(this.orbit.target);

    // 根据相机方位动态淡化靠近相机侧的墙体，防止遮挡观察室内
    for (const wMesh of this._wallMeshes) {
      const n = wMesh.userData.wallOutwardNormalThree;
      const c = wMesh.userData.wallCenterThree;
      if (!n || !c) continue;
      const toCam = new THREE.Vector3().subVectors(this.camera.position, c).normalize();
      const facingCam = n.dot(toCam) > 0.12;
      if (this.layers.transparentWalls) {
        wMesh.material.transparent = true;
        wMesh.material.opacity = facingCam ? 0.14 : 0.72;
        wMesh.material.depthWrite = !facingCam;
      } else {
        wMesh.material.transparent = facingCam;
        wMesh.material.opacity = facingCam ? 0.22 : 0.96;
        wMesh.material.depthWrite = !facingCam;
      }
    }
  }

  setLayers(partial) {
    this.layers = { ...this.layers, ...partial };
    if (this.state) {
      this.rebuildRoom(this.state);
      this.rebuildWorkplane(this.state);
      this.rebuildLuminaires(this.state);
    }
  }

  setOptions(partial) {
    this.options = { ...this.options, ...partial };
  }

  setSelected(sel) {
    this.selected = sel || null;
    if (this.state) {
      this.rebuildFurniture(this.state);
      this.rebuildLuminaires(this.state);
      this.rebuildOpenings(this.state);
    }
  }

  rebuildAll(state) {
    this.state = state;
    this.rebuildRoom(state);
    this.rebuildOpenings(state);
    this.rebuildFurniture(state);
    this.rebuildLuminaires(state);
    this.rebuildWorkplane(state);
    this._updateCamera();
  }

  rebuildRoom(state) {
    this._clearGroup(this.roomGroup);
    const { group, wallMeshes } = buildRoomShell(state.room, this.tracker, {
      transparentWalls: this.layers.transparentWalls,
      dark: this.dark,
    });
    this._wallMeshes = wallMeshes;
    this.roomGroup.add(group);
  }

  rebuildWorkplane(state) {
    this._clearGroup(this.workplaneGroup);
    const grid = estimateWorkplaneGrid(state, 0.35);
    this.lastGrid = grid;
    if (this.layers.heatmap) {
      drawHeatmapCanvas(grid, this._heatCanvas);
    }
    const mesh = buildWorkplaneMesh(state.room, this.layers.heatmap ? this._heatCanvas : null, this.tracker, {
      showWorkplane: this.layers.workplane,
      showHeatmap: this.layers.heatmap,
    });
    if (mesh) this.workplaneGroup.add(mesh);
    if (this.callbacks.onPhotometry) {
      this.callbacks.onPhotometry(grid);
    }
  }

  rebuildFurniture(state) {
    this._clearGroup(this.furnitureGroup);
    const items = state.furniture || [];
    this.overlappingIds = detectFurnitureOverlaps(items);
    for (const item of items) {
      const isSel = this.selected?.type === 'furniture' && this.selected.id === item.id;
      const g = buildFurnitureGroup(item, this.tracker, {
        selected: isSel,
        overlapping: this.overlappingIds.has(item.id),
        dark: this.dark,
      });
      this.furnitureGroup.add(g);
    }
    if (this.callbacks.onOverlapChange) {
      this.callbacks.onOverlapChange(Array.from(this.overlappingIds));
    }
  }

  rebuildLuminaires(state) {
    this._clearGroup(this.luminaireGroup);
    this._clearGroup(this.previewLightsGroup);
    const lums = state.luminaires || [];
    const ceilH = Number(state.room.ceil_h || 3.0);
    const wpH = Number(state.room.workplane_m ?? 0.75);

    for (const lum of lums) {
      const isSel = this.selected?.type === 'luminaire' && this.selected.id === lum.id;
      const g = buildLuminaireGroup(lum, this.tracker, {
        selected: isSel,
        showCone: this.layers.cones,
        ceilH,
        workplaneH: wpH,
      });
      this.luminaireGroup.add(g);
    }

    // 控制装饰性实时点光源上限为 4 盏，避免 WebGL 着色器卡顿
    const activeLums = lums.filter((l) => Number(l.dimming ?? 1) > 0.05);
    const step = Math.max(1, Math.ceil(activeLums.length / 4));
    for (let i = 0; i < activeLums.length && this.previewLightsGroup.children.length < 4; i += step) {
      const l = activeLums[i];
      const pt = new THREE.PointLight(0xfff1dc, 0.55 * Number(l.dimming ?? 1), 12, 1.8);
      const p3 = irToThree(l.x, l.y, Math.max(0.5, Number(l.z ?? ceilH) - 0.15));
      pt.position.set(p3.x, p3.y, p3.z);
      this.previewLightsGroup.add(pt);
    }
  }

  rebuildOpenings(state) {
    this._clearGroup(this.openingGroup);
    for (const op of state.openings || []) {
      const isSel = this.selected?.type === 'opening' && this.selected.id === op.id;
      this.openingGroup.add(buildOpeningGroup(op, this.tracker, { selected: isSel }));
    }
  }

  _updatePointer(e) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  }

  _pickEntity(e) {
    this._updatePointer(e);
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const targets = [
      ...this.furnitureGroup.children,
      ...this.luminaireGroup.children,
      ...this.openingGroup.children,
    ];
    const hits = this.raycaster.intersectObjects(targets, true);
    for (const h of hits) {
      if (h.object.userData?.entityType && h.object.userData?.entityId) {
        return {
          type: h.object.userData.entityType,
          id: h.object.userData.entityId,
          point: h.point,
        };
      }
    }
    return null;
  }

  _raycastHorizontalPlane(yThree) {
    this.dragPlane.set(new THREE.Vector3(0, 1, 0), -yThree);
    const hit = new THREE.Vector3();
    return this.raycaster.ray.intersectPlane(this.dragPlane, hit) ? hit : null;
  }

  _snapVal(v) {
    if (!this.options.snapGrid) return v;
    const s = this.options.gridStep;
    return Math.round(v / s) * s;
  }

  _bindEvents() {
    const dom = this.renderer.domElement;

    dom.addEventListener('contextmenu', (e) => e.preventDefault());

    dom.addEventListener('pointerdown', (e) => {
      if (!this.state) return;
      dom.setPointerCapture(e.pointerId);

      // 右键或 Alt+左键：轨道旋转；中键或 Shift+左键：平移
      if (e.button === 2 || (e.button === 0 && e.altKey)) {
        this._drag = {
          mode: 'orbit',
          startX: e.clientX,
          startY: e.clientY,
          yaw: this.orbit.yaw,
          pitch: this.orbit.pitch,
        };
        return;
      }
      if (e.button === 1 || (e.button === 0 && e.shiftKey)) {
        this._drag = {
          mode: 'pan',
          startX: e.clientX,
          startY: e.clientY,
          target: this.orbit.target.clone(),
        };
        return;
      }

      if (e.button === 0) {
        const hit = this._pickEntity(e);
        if (hit) {
          this.setSelected({ type: hit.type, id: hit.id });
          if (this.callbacks.onSelect) this.callbacks.onSelect({ type: hit.type, id: hit.id });

          if (hit.type === 'furniture') {
            const item = this.state.furniture.find((f) => f.id === hit.id);
            const planeHit = this._raycastHorizontalPlane(Number(item?.min_z_m || 0));
            if (item && planeHit) {
              const pIr = threeToIr(planeHit.x, planeHit.y, planeHit.z);
              this._drag = {
                mode: 'move_furniture',
                id: item.id,
                offsetX: item.x - pIr.x,
                offsetY: item.y - pIr.y,
                lastValid: { x: item.x, y: item.y },
                startPos: { x: item.x, y: item.y },
                moved: false,
              };
            }
          } else if (hit.type === 'luminaire') {
            const lum = this.state.luminaires.find((l) => l.id === hit.id);
            const planeHit = this._raycastHorizontalPlane(Number(lum?.z ?? this.state.room.ceil_h));
            if (lum && planeHit) {
              const pIr = threeToIr(planeHit.x, planeHit.y, planeHit.z);
              this._drag = {
                mode: 'move_luminaire',
                id: lum.id,
                offsetX: lum.x - pIr.x,
                offsetY: lum.y - pIr.y,
                startPos: { x: lum.x, y: lum.y },
                moved: false,
              };
            }
          } else if (hit.type === 'opening') {
            this._drag = {
              mode: 'move_opening',
              id: hit.id,
              moved: false,
            };
          }
        } else {
          // 点空白处：取消选中并允许左键直接旋转视角（符合 Atelier 3D 直觉）
          this.setSelected(null);
          if (this.callbacks.onSelect) this.callbacks.onSelect(null);
          this._drag = {
            mode: 'orbit',
            startX: e.clientX,
            startY: e.clientY,
            yaw: this.orbit.yaw,
            pitch: this.orbit.pitch,
          };
        }
      }
    });

    dom.addEventListener('pointermove', (e) => {
      if (!this._drag || !this.state) return;
      const d = this._drag;

      if (d.mode === 'orbit') {
        const dx = e.clientX - d.startX;
        const dy = e.clientY - d.startY;
        this.orbit.yaw = d.yaw - dx * 0.0075;
        this.orbit.pitch = Math.max(0.14, Math.min(1.54, d.pitch + dy * 0.0065));
        this._updateCamera();
        return;
      }

      if (d.mode === 'pan') {
        const dx = e.clientX - d.startX;
        const dy = e.clientY - d.startY;
        const panScale = this.orbit.radius * 0.0014;
        const right = new THREE.Vector3();
        const forward = new THREE.Vector3();
        this.camera.getWorldDirection(forward);
        forward.y = 0;
        if (forward.lengthSq() < 1e-6) forward.set(0, 0, -1);
        forward.normalize();
        right.crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();
        this.orbit.target
          .copy(d.target)
          .addScaledVector(right, -dx * panScale)
          .addScaledVector(forward, dy * panScale);
        this._updateCamera();
        return;
      }

      this._updatePointer(e);
      this.raycaster.setFromCamera(this.pointer, this.camera);

      if (d.mode === 'move_furniture') {
        const item = this.state.furniture.find((f) => f.id === d.id);
        if (!item) return;
        const hit = this._raycastHorizontalPlane(Number(item.min_z_m || 0));
        if (!hit) return;
        const pIr = threeToIr(hit.x, hit.y, hit.z);
        let nx = this._snapVal(pIr.x + d.offsetX);
        let ny = this._snapVal(pIr.y + d.offsetY);

        const clamped = clampFurnitureToRoom(
          { ...item, x: nx, y: ny },
          this.state.room.polygon,
          { lastValid: d.lastValid },
        );
        nx = clamped.x;
        ny = clamped.y;

        if (this.options.snapWall) {
          const snapped = snapFurnitureToWall({ ...item, x: nx, y: ny }, this.state.room.polygon, 0.25);
          nx = snapped.x;
          ny = snapped.y;
        }

        if (Math.hypot(nx - item.x, ny - item.y) > 0.002) {
          item.x = Number(nx.toFixed(4));
          item.y = Number(ny.toFixed(4));
          d.lastValid = { x: item.x, y: item.y };
          d.moved = true;
          this.rebuildFurniture(this.state);
          if (this.callbacks.onLiveChange) this.callbacks.onLiveChange('furniture', item);
        }
      } else if (d.mode === 'move_luminaire') {
        const lum = this.state.luminaires.find((l) => l.id === d.id);
        if (!lum) return;
        const hit = this._raycastHorizontalPlane(Number(lum.z ?? this.state.room.ceil_h));
        if (!hit) return;
        const pIr = threeToIr(hit.x, hit.y, hit.z);
        const clamped = clampPointToRoom(
          this._snapVal(pIr.x + d.offsetX),
          this._snapVal(pIr.y + d.offsetY),
          this.state.room.polygon,
          0.12,
        );
        if (Math.hypot(clamped.x - lum.x, clamped.y - lum.y) > 0.002) {
          lum.x = Number(clamped.x.toFixed(4));
          lum.y = Number(clamped.y.toFixed(4));
          d.moved = true;
          this.rebuildLuminaires(this.state);
          this.rebuildWorkplane(this.state);
          if (this.callbacks.onLiveChange) this.callbacks.onLiveChange('luminaire', lum);
        }
      } else if (d.mode === 'move_opening') {
        const op = this.state.openings.find((o) => o.id === d.id);
        if (!op) return;
        const hit = this._raycastHorizontalPlane(Number(op.sill_m || 0) + Number(op.height_m || 1.5) / 2);
        if (!hit) return;
        const pIr = threeToIr(hit.x, hit.y, hit.z);
        const wall = nearestWallSegment(pIr.x, pIr.y, this.state.room.polygon);
        if (wall) {
          op.x = Number(wall.projX.toFixed(4));
          op.y = Number(wall.projY.toFixed(4));
          op.rotation = Number(wall.wallAngleDeg.toFixed(2));
          op.wall_index = wall.segIndex;
          d.moved = true;
          this.rebuildOpenings(this.state);
          if (this.callbacks.onLiveChange) this.callbacks.onLiveChange('opening', op);
        }
      }
    });

    const endDrag = () => {
      if (!this._drag) return;
      const d = this._drag;
      this._drag = null;
      if (d.moved && this.callbacks.onCommit) {
        const label =
          d.mode === 'move_furniture' ? '移动家具' : d.mode === 'move_luminaire' ? '移动灯具' : '移动门窗';
        this.callbacks.onCommit(label);
      }
    };

    dom.addEventListener('pointerup', endDrag);
    dom.addEventListener('pointercancel', endDrag);

    dom.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        const factor = e.deltaY > 0 ? 1.09 : 0.91;
        this.orbit.radius = Math.max(3.0, Math.min(42.0, this.orbit.radius * factor));
        this._updateCamera();
      },
      { passive: false },
    );

    this._resizeObserver = new ResizeObserver(() => this.resize());
    this._resizeObserver.observe(this.container);
  }

  resize() {
    const w = Math.max(200, this.container.clientWidth || 800);
    const h = Math.max(200, this.container.clientHeight || 600);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _startLoop() {
    const tick = () => {
      this._raf = requestAnimationFrame(tick);
      this.renderer.render(this.scene, this.camera);
    };
    tick();
  }

  renderNow() {
    this.renderer.render(this.scene, this.camera);
  }

  getMemoryInfo() {
    return this.tracker.snapshot(this.renderer);
  }

  dispose() {
    cancelAnimationFrame(this._raf);
    this._resizeObserver?.disconnect();
    this._clearGroup(this.roomGroup);
    this._clearGroup(this.workplaneGroup);
    this._clearGroup(this.furnitureGroup);
    this._clearGroup(this.luminaireGroup);
    this._clearGroup(this.openingGroup);
    this._clearGroup(this.previewLightsGroup);
    this.renderer.dispose();
  }
}
