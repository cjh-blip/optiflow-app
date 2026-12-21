// ── v1.14.0 离线 Three.js Room3D 房间与照明设计器宿主胶水 ─────────────────────
(function initRoom3dHost() {
  let mounted = false;
  let loadedRunId = '';

  function _frame() {
    return $('room3d-frame');
  }

  function _currentTheme() {
    return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
  }

  function _buildSrc() {
    const qp = new URLSearchParams();
    qp.set('embedded', '1');
    qp.set('theme', _currentTheme());
    const rid = (typeof LAST_RUN === 'string' && LAST_RUN) ? LAST_RUN : '';
    if (rid) qp.set('run_id', rid);
    if (typeof GS_TOKEN === 'string' && GS_TOKEN) qp.set('t', GS_TOKEN);
    return `/room3d/?${qp.toString()}`;
  }

  function openRoom3dHost() {
    const frame = _frame();
    if (!frame) return;
    const rid = (typeof LAST_RUN === 'string' && LAST_RUN) ? LAST_RUN : '';
    if (!mounted || !frame.getAttribute('src')) {
      mounted = true;
      loadedRunId = rid;
      frame.setAttribute('src', _buildSrc());
      return;
    }
    try {
      const win = frame.contentWindow;
      if (!win) return;
      win.postMessage({ type: 'gs-room3d-theme', dark: _currentTheme() === 'dark' }, '*');
      if (rid && rid !== loadedRunId) {
        loadedRunId = rid;
        win.postMessage({ type: 'gs-room3d-load-run', run_id: rid }, '*');
      }
    } catch (e) { /* 忽略 iframe 尚未 ready 时的跨域/未初始化提示 */ }
  }

  function _gotoRoom3dPage() {
    if (document.documentElement.dataset.layout !== 'sidebar' && typeof setLayoutMode === 'function') {
      setLayoutMode('sidebar', true);
    }
    if (typeof setSidebarPage === 'function') setSidebarPage('room3d');
    else openRoom3dHost();
  }

  if ($('btn-open-room3d')) $('btn-open-room3d').onclick = _gotoRoom3dPage;
  if ($('menu-open-room3d')) $('menu-open-room3d').onclick = _gotoRoom3dPage;

  // 监听主界面主题切换，实时同步给已挂载的 Room3D iframe
  const themeObserver = new MutationObserver(() => {
    const frame = _frame();
    if (!mounted || !frame || !frame.contentWindow) return;
    try {
      frame.contentWindow.postMessage({ type: 'gs-room3d-theme', dark: _currentTheme() === 'dark' }, '*');
    } catch (e) {}
  });
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  // 监听 Room3D「同步到光枢主流程」保存回执
  window.addEventListener('message', (e) => {
    const msg = e.data;
    if (!msg || typeof msg !== 'object' || msg.type !== 'gs-room3d-saved') return;
    const payload = msg.payload;
    if (!payload || !payload.ok) return;

    try {
      if (payload.run_id && typeof _resetOfflinePhotometryCache === 'function') {
        _resetOfflinePhotometryCache(payload.run_id);
      }
      if (payload.run_id) {
        LAST_RUN = payload.run_id;
        loadedRunId = payload.run_id;
      }
      if (payload.ir_path) LAST_IR = payload.ir_path;
      if (typeof noteStage === 'function') noteStage(payload);

      if (payload.summary && typeof renderSummary === 'function') {
        renderSummary(payload.summary);
        const ceilH = payload.summary.room && payload.summary.room.ceiling_h_m;
        if (ceilH != null && $('ceil')) $('ceil').value = ceilH;
      }

      if (payload.overlay && payload.overlay.svg && typeof PHOTO_VIZ !== 'undefined') {
        PHOTO_VIZ.overlaySvg = payload.overlay.svg;
      }

      if (typeof renderFurnitureTierCard === 'function') {
        renderFurnitureTierCard({
          by_tier: payload.by_tier || { B: 0, A: 0, Cuboid: 0 },
          items: Array.isArray(payload.furniture_tiers) ? payload.furniture_tiers : [],
        });
      }

      const roomName = (payload.summary && payload.summary.room && payload.summary.room.name)
        || (payload.ir_path ? '3D 设计房间' : '未选图纸');
      if ($('sb-project')) {
        $('sb-project').textContent = roomName;
        $('sb-project').title = payload.ir_path || roomName;
      }
      if (payload.inputs && payload.inputs.stf && typeof out === 'function') {
        out(`3D 设计器已同步 · STF：${payload.inputs.stf}`);
      }
      if ($('act-hint') && typeof hint === 'function') {
        hint($('act-hint'), `已从 3D 房间设计器同步（run=${payload.run_id}）`, 'ok');
      }

      if (typeof setSidebarPage === 'function') setSidebarPage('drawing');
      if (typeof setPlanView === 'function') setPlanView('overlay');
    } catch (err) {
      if ($('act-hint') && typeof hint === 'function') {
        hint($('act-hint'), `同步 3D 场景状态异常：${err.message || err}`, 'warn');
      }
    }
  });

  window.__gsOpenRoom3dHost = openRoom3dHost;

  // 若初始 URL 已直达 ?page=room3d（07_sidebar_shell.js 早于本模块执行），立即挂载 iframe
  if (document.documentElement.dataset.layout === 'sidebar' && document.documentElement.dataset.page === 'room3d') {
    openRoom3dHost();
  }
})();
