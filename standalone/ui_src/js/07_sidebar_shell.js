// ── v1.12.0 Magpie/BetterGI 固定左栏 4 页工作台 + 家具三级命中徽章 ──────────
const LAYOUT_KEY = 'gs_layout';
const PAGE_KEY = 'gs_page';
const VALID_PAGES = ['start', 'drawing', 'room3d', 'lighting', 'delivery'];

function _normalizeTier(raw) {
  const s = String(raw || '').trim().toUpperCase();
  if (s === 'B' || s === 'CATALOG') return 'B';
  if (s === 'A' || s === 'IMPORT_3DS' || s === '3DS') return 'A';
  return 'Cuboid';
}

function tierBadgeHtml(tier, labelOverride) {
  const t = _normalizeTier(tier);
  if (t === 'B') return `<span class="tier-badge tier-b">${esc(labelOverride || 'B 内置库')}</span>`;
  if (t === 'A') return `<span class="tier-badge tier-a">${esc(labelOverride || 'A .3ds 导入')}</span>`;
  return `<span class="tier-badge tier-cuboid">${esc(labelOverride || 'Cuboid 兜底')}</span>`;
}

function renderFurnitureTierCard(data) {
  if (!data || typeof data !== 'object') return;
  const items = Array.isArray(data.furniture_tiers)
    ? data.furniture_tiers
    : (Array.isArray(data.items) ? data.items : []);
  const srcCounts = data.hit_tiers || data.by_tier || data.furniture_by_tier || null;
  const counts = { B: 0, A: 0, Cuboid: 0 };
  if (srcCounts && typeof srcCounts === 'object') {
    counts.B = Number(srcCounts.B || 0);
    counts.A = Number(srcCounts.A || 0);
    counts.Cuboid = Number(srcCounts.Cuboid || 0);
  } else {
    items.forEach((it) => {
      const k = _normalizeTier(it && (it.hit_tier || it.tier || it.placement_mode));
      counts[k] = (counts[k] || 0) + 1;
    });
  }
  const totalTierCount = counts.B + counts.A + counts.Cuboid;
  if (typeof LAST_FURN_COUNT === 'number' && (items.length > 0 || totalTierCount > 0)) {
    LAST_FURN_COUNT = Math.max(items.length, totalTierCount);
  }
  if ($('tier-count-b')) $('tier-count-b').textContent = `B 内置库 ${counts.B}`;
  if ($('tier-count-a')) $('tier-count-a').textContent = `A .3ds 导入 ${counts.A}`;
  if ($('tier-count-cuboid')) $('tier-count-cuboid').textContent = `Cuboid 兜底 ${counts.Cuboid}`;
  const list = $('furn-tier-list');
  if (!list) return;
  if (!items.length) {
    list.innerHTML = '<p class="hint">当前图纸未检测到家具实体（0 件）。</p>';
    return;
  }
  list.innerHTML = items.map((it, idx) => {
    const tier = _normalizeTier(it.hit_tier || it.tier || it.placement_mode);
    const catName = (it.catalog_entry && it.catalog_entry.ui_name)
      || it.catalog_name || it.matched_name || it.category || it.id || `家具 #${idx + 1}`;
    const meta = it.tier_reason
      || (it.height_m != null ? `高 ${rnum(it.height_m, 2)} m` : (it.category || ''));
    return `<div class="furn-tier-row" data-tier="${esc(tier)}">`
      + tierBadgeHtml(tier)
      + `<span class="furn-tier-name" title="${esc(catName)}">${esc(catName)}</span>`
      + (meta ? `<span class="furn-tier-meta">${esc(meta)}</span>` : '')
      + `</div>`;
  }).join('');
}

function setSidebarPage(page) {
  const p = VALID_PAGES.indexOf(page) >= 0 ? page : 'start';
  const root = document.documentElement;
  root.dataset.page = p;
  document.querySelectorAll('#gs-sidebar .gs-nav-item[data-page]').forEach((b) => {
    const on = b.dataset.page === p;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  if (root.dataset.layout === 'sidebar') {
    if ($('gs-room3d-page')) $('gs-room3d-page').hidden = (p !== 'room3d');
    if (p === 'room3d') {
      if (typeof window.__gsOpenRoom3dHost === 'function') window.__gsOpenRoom3dHost();
    } else if (p === 'drawing') {
      if (typeof setActiveStep === 'function') setActiveStep(1, { noScroll: true });
      if ($('pane-step3')) $('pane-step3').hidden = true;
      if (typeof setPlanView === 'function' && planView !== 'overlay') setPlanView('overlay');
    } else if (p === 'lighting') {
      if (typeof setActiveStep === 'function') setActiveStep(2, { noScroll: true });
      if ($('pane-step3')) $('pane-step3').hidden = false;
      if ($('panel-photo')) $('panel-photo').hidden = false;
      if ($('panel-compare')) $('panel-compare').hidden = false;
      if (typeof updateCompareCount === 'function') updateCompareCount();
    } else if (p === 'delivery') {
      if (typeof setActiveStep === 'function') setActiveStep(3, { noScroll: true });
      if ($('panel-photo')) $('panel-photo').hidden = true;
      if ($('panel-compare')) $('panel-compare').hidden = true;
    }
  }
  try { localStorage.setItem(PAGE_KEY, p); } catch (e) {}
}

function syncSettingsLabels() {
  const isSidebar = document.documentElement.dataset.layout === 'sidebar';
  const isDark = document.documentElement.dataset.theme === 'dark';
  if ($('layout-toggle')) {
    $('layout-toggle').textContent = isSidebar ? '经典视图' : '左栏视图';
  }
  if ($('settings-layout-btn')) {
    $('settings-layout-btn').textContent = isSidebar ? '切回经典视图' : '切到左栏视图';
  }
  if ($('settings-theme-btn')) {
    $('settings-theme-btn').textContent = isDark ? '切回浅色' : '切到深色';
  }
}

function setLayoutMode(mode, persist = true) {
  const root = document.documentElement;
  const isSidebar = mode === 'sidebar';
  if (isSidebar) {
    root.dataset.layout = 'sidebar';
    const curPage = root.dataset.page || (() => {
      try { return localStorage.getItem(PAGE_KEY) || 'start'; } catch { return 'start'; }
    })();
    setSidebarPage(curPage);
  } else {
    delete root.dataset.layout;
    delete root.dataset.page;
    if ($('panel-photo')) $('panel-photo').hidden = true;
    if ($('panel-compare')) $('panel-compare').hidden = true;
  }
  if (persist) {
    try { localStorage.setItem(LAYOUT_KEY, isSidebar ? 'sidebar' : 'classic'); } catch (e) {}
  }
  syncSettingsLabels();
  if (typeof fitStatusbar === 'function') fitStatusbar();
}

window.__gsRenderFurnitureTiers = renderFurnitureTierCard;
window.__gsSetLayout = (m) => setLayoutMode(m, false);
window.__gsSetPage = setSidebarPage;

(function initSidebarShell() {
  document.querySelectorAll('#gs-sidebar .gs-nav-item[data-page]').forEach((b) => {
    b.addEventListener('click', () => setSidebarPage(b.dataset.page));
  });

  if ($('layout-toggle')) {
    $('layout-toggle').onclick = () => {
      const next = document.documentElement.dataset.layout === 'sidebar' ? 'classic' : 'sidebar';
      setLayoutMode(next, true);
    };
  }

  // Start 页操作行接线
  if ($('start-go-evo')) {
    $('start-go-evo').onclick = () => {
      setSidebarPage('lighting');
      if ($('evo')) $('evo').focus();
    };
  }
  if ($('start-go-cad')) {
    $('start-go-cad').onclick = () => {
      setSidebarPage('drawing');
      if ($('dxf')) $('dxf').focus();
    };
  }
  const runStartDemo = async (presetId) => {
    setSidebarPage('drawing');
    const ok = await fillDemoInputs(presetId);
    if (ok && ($('dxf')?.value || '').trim()) $('all').click();
  };
  if ($('start-demo-case-c')) $('start-demo-case-c').onclick = () => runStartDemo('case_c_circle_furniture');
  if ($('start-demo-208')) $('start-demo-208').onclick = () => runStartDemo('meeting_208_real_regression');
  if ($('start-demo-small')) $('start-demo-small').onclick = () => runStartDemo();

  const startFurnEl = $('chk-start-furn') || $('start-auto-furn');
  if (startFurnEl) {
    startFurnEl.addEventListener('change', () => {
      const target = $('chk-include-furniture');
      if (target) target.checked = startFurnEl.checked;
    });
  }
  if ($('btn-furn-tier-refresh')) {
    $('btn-furn-tier-refresh').onclick = () => previewFurnitureMatch();
  }
  if ($('btn-furn-tier-place')) {
    $('btn-furn-tier-place').onclick = () => runSetupScene();
  }

  // 设置抽屉接线
  const toggleSettings = (forceOpen) => {
    const d = $('gs-settings-drawer');
    if (!d) return;
    const open = typeof forceOpen === 'boolean' ? forceOpen : d.hidden;
    if (open) {
      if ($('ai-drawer')) $('ai-drawer').hidden = true;
      if ($('meta-drawer')) $('meta-drawer').hidden = true;
    }
    d.hidden = !open;
    syncSettingsLabels();
  };
  if ($('nav-settings')) $('nav-settings').onclick = () => toggleSettings();
  if ($('gs-settings-close')) $('gs-settings-close').onclick = () => toggleSettings(false);
  if ($('settings-theme-btn')) {
    $('settings-theme-btn').onclick = () => {
      if ($('theme-toggle')) $('theme-toggle').click();
      syncSettingsLabels();
    };
  }
  if ($('settings-layout-btn')) {
    $('settings-layout-btn').onclick = () => {
      if ($('layout-toggle')) $('layout-toggle').click();
      toggleSettings(false);
    };
  }
  if ($('settings-open-wb')) $('settings-open-wb').onclick = () => { toggleSettings(false); if ($('btn-workspace')) $('btn-workspace').click(); };
  if ($('settings-open-ai')) $('settings-open-ai').onclick = () => { toggleSettings(false); if ($('btn-ai-open')) $('btn-ai-open').click(); };
  if ($('settings-open-meta')) $('settings-open-meta').onclick = () => { toggleSettings(false); if ($('btn-meta-open')) $('btn-meta-open').click(); };
  if ($('settings-open-tour')) $('settings-open-tour').onclick = () => { toggleSettings(false); if ($('tour-open')) $('tour-open').click(); };

  document.querySelectorAll('.view-tab').forEach((b) => {
    b.addEventListener('click', () => {
      if (document.documentElement.dataset.layout !== 'sidebar') return;
      const v = b.dataset.view;
      const cur = document.documentElement.dataset.page || 'start';
      if ((v === 'iso3d' || v === 'isolux' || v === 'c0' || v === 'ugr') && cur !== 'lighting') {
        setSidebarPage('lighting');
      } else if (v === 'overlay' && (cur === 'start' || cur === 'delivery')) {
        setSidebarPage('drawing');
      }
    }, true);
  });

  // 同步左栏版本号
  fetch('/api/ping').then((r) => r.json())
    .then((s) => { if (s && s.version && $('nav-ver')) $('nav-ver').textContent = 'v' + s.version; })
    .catch(() => {});

  // 默认开箱即用左栏 4 页布局；仅当显式选 classic 或 ?layout=classic 时切回经典视图
  try {
    const qp = new URLSearchParams(location.search);
    const qTheme = qp.get('theme');
    if (qTheme === 'dark' && typeof applyTheme === 'function') applyTheme(true);
    if (qTheme === 'light' && typeof applyTheme === 'function') applyTheme(false);
    const qLayout = qp.get('layout');
    const qPage = qp.get('page');
    const savedLayout = localStorage.getItem(LAYOUT_KEY);
    if (qLayout === 'classic' || (!qLayout && savedLayout === 'classic')) {
      setLayoutMode('classic', false);
    } else {
      setLayoutMode('sidebar', false);
      setSidebarPage(qPage || (() => {
        try { return localStorage.getItem(PAGE_KEY) || 'start'; } catch { return 'start'; }
      })());
    }
  } catch (e) {
    setLayoutMode('sidebar', false);
  }
})();
