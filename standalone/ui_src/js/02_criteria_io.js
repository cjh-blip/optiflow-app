// ── 底部状态栏留白：inline style 才会计入 body 的 scrollHeight（CSS 在 height:100% flex 下不计） ──
// 固定状态栏占窗口最底一条；把等量空间加进可滚动内容，滚到底时最后一张卡正好停在它上方。
function fitStatusbar() {
  const sb = document.getElementById('statusbar');
  if (!sb) return;
  document.body.style.paddingBottom = (sb.offsetHeight + 14) + 'px';
}
fitStatusbar();
window.addEventListener('resize', fitStatusbar);

// ── 版本号：从后端读，界面不写死（2026-12-08 之前 /api/ping 里写死 0.1.0，改了十几次版本都没动）
fetch('/api/ping').then((r) => r.json())
  .then((s) => { if (s && s.version) { $('ver').textContent = 'v' + s.version; $('sb-ver').textContent = 'v' + s.version; } })
  .catch(() => {});

// ── 三步工作台 + 分裂按钮下拉 + 随步引导（v0.11.1）────────────────────
let activeStep = 1;
function closeSplitMenus() {
  document.querySelectorAll('.split-menu').forEach((m) => { m.hidden = true; });
  document.querySelectorAll('.split-caret').forEach((b) => b.setAttribute('aria-expanded', 'false'));
}
function setActiveStep(step, opts) {
  const n = Math.max(1, Math.min(3, Number(step) || 1));
  activeStep = n;
  closeSplitMenus();
  if (!(opts && opts.keepCollapsed) && document.querySelector('.wrap').classList.contains('collapsed')) {
    setTopCollapsed(false, true);
  }
  [1, 2, 3].forEach((i) => {
    const pane = $('pane-step' + i);
    const tab = $('tab-step' + i);
    const on = i === n;
    if (pane) pane.hidden = !on;
    if (tab) {
      tab.classList.toggle('active', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
    }
  });
  if (n === 2) {
    if (!LAMP.loaded) loadLamps();
    if (typeof probeEvoScene === 'function') probeEvoScene();
  }
}
document.querySelectorAll('.step-tab[data-step]').forEach((tab) => {
  tab.addEventListener('click', () => setActiveStep(Number(tab.dataset.step)));
});
document.querySelectorAll('#rail li[data-k]').forEach((li) => {
  li.addEventListener('click', () => {
    const k = Number(li.dataset.k);
    setActiveStep(k <= 1 ? 1 : (k <= 3 ? 2 : 3));
  });
});
document.querySelectorAll('.split-caret').forEach((btn) => {
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const menuId = btn.getAttribute('aria-controls');
    const menu = menuId ? $(menuId) : null;
    if (!menu) return;
    const willOpen = menu.hidden;
    closeSplitMenus();
    menu.hidden = !willOpen;
    btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
  });
});
document.querySelectorAll('.split-menu').forEach((menu) => {
  menu.addEventListener('click', (e) => {
    if (e.target.closest('.split-item')) closeSplitMenus();
  });
});
document.addEventListener('click', (e) => {
  if (!e.target.closest('.split')) closeSplitMenus();
});
if ($('welcome-pick')) {
  $('welcome-pick').onclick = () => {
    const btn = document.querySelector('.pick[data-kind="dxf"]');
    if (btn) btn.click();
  };
}
if ($('welcome-demo')) {
  $('welcome-demo').onclick = async () => {
    const ok = await fillDemoInputs();
    if (ok && ($('dxf').value || '').trim()) $('all').click();
  };
}
if ($('welcome-demo-case-c')) {
  $('welcome-demo-case-c').onclick = async () => {
    const ok = await fillDemoInputs('case_c_circle_furniture');
    if (ok && ($('dxf').value || '').trim()) $('all').click();
  };
}
if ($('welcome-demo-208')) {
  $('welcome-demo-208').onclick = async () => {
    const ok = await fillDemoInputs('meeting_208_real_regression');
    if (ok && ($('dxf').value || '').trim()) $('all').click();
  };
}
if ($('welcome-demo-empty')) {
  $('welcome-demo-empty').onclick = async () => {
    const ok = await fillDemoInputs('meeting_regular_300');
    if (ok && ($('dxf').value || '').trim()) $('all').click();
  };
}
if ($('go-step2')) $('go-step2').onclick = () => setActiveStep(2);
if ($('go-step3')) $('go-step3').onclick = () => setActiveStep(3);
if ($('toggle-crit')) {
  $('toggle-crit').onclick = () => {
    setActiveStep(3);
    const panel = $('panel-crit');
    if (!panel) return;
    panel.hidden = !panel.hidden;
    $('toggle-crit').textContent = panel.hidden ? '编辑国标判据' : '收起国标判据';
  };
}
if ($('toggle-entry')) {
  $('toggle-entry').onclick = () => {
    setActiveStep(3);
    const panel = $('panel-entry');
    if (!panel) return;
    panel.hidden = !panel.hidden;
    $('toggle-entry').textContent = panel.hidden ? '从指定步骤续跑' : '收起指定步骤续跑';
  };
}

// ── 三步速查弹窗：不拦首次进入，右下角 ? 随时查看 ─────────────────────
const TOUR_KEY = 'gs.tour.seen';
const tour = $('tour');
$('tour-open').onclick = () => { tour.hidden = false; };
$('tour-ok').onclick = () => {
  if ($('tour-never').checked) { try { localStorage.setItem(TOUR_KEY, '1'); } catch (e) {} }
  tour.hidden = true;
};
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { tour.hidden = true; $('confirm').hidden = true; closeSplitMenus(); }
});
// Ctrl/Cmd+Enter ＝ 解析并核对。和点按钮走同一条路径，不另起一套流程。
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !$('all').disabled) {
    e.preventDefault();
    $('all').click();
  }
});

// ── 文件选择器：每个路径框后面的「…」 → 后端弹原生对话框 ──
document.querySelectorAll('.pick').forEach((b) => {
  b.onclick = async () => {
    const kind = b.dataset.kind;
    b.disabled = true;
    try {
      const r = await (await fetch('/api/pick?kind=' + kind)).json();
      if (r.ok && r.path) {
        const id = b.dataset.target || (kind === 'dxf_lum' ? 'dxf-lum' : kind);
        $(id).value = r.path;
        saveInputs();
        syncProject();
        syncWelcome();
        if (id === 'evo' && typeof probeEvoScene === 'function') probeEvoScene();
        hint($('act-hint'), '已选：' + r.path);
      } else if (!r.ok) {
        hint($('act-hint'), '选择器没开起来：' + (r.error || r.message || '未知错误'), 'warn');
      }
      // r.ok && cancelled：用户取消了，不动
    } catch (e) {
      hint($('act-hint'), '连不上文件选择器', 'warn');
    }
    b.disabled = false;
  };
});

// ── 国标判据：内置复核表 + 手改覆盖 + 导入国标 PDF 识别候选 ──
// 判据只用于「达标/未达标」显示，不影响解析、落灯、计算。
let CRIT = null;
async function loadCriteria() {
  try {
    const r = await (await fetch('/api/criteria')).json();
    if (!r.ok) return;
    CRIT = r.criteria || {};
    RES.crit = CRIT;
    renderCrit();
  } catch { /* 服务没起就不画，别挡主界面 */ }
}
function renderCrit() {
  if (!CRIT) return;
  $('crit-grid').innerHTML = Object.entries(CRIT).map(([m, c]) => {
    const v = c.value == null ? '' : c.value;
    const src = `${c.standard || ''} ${c.table || ''} 第 ${c.clause || ''} 条`.trim();
    return `<div class="row"><label class="lbl">${esc(c.label || m)}</label>
      <input class="num" data-metric="${esc(m)}" type="number" step="any" value="${esc(String(v))}" title="${esc(src)}">
      <span class="unit">${esc(c.unit || '')} ${esc(c.op || '')}</span>
      ${c.overridden ? '<span class="ov">已改</span>' : ''}</div>`;
  }).join('');
}
function readCritInputs() {
  const out = {};
  document.querySelectorAll('#crit-grid input').forEach((i) => {
    const v = i.value.trim();
    out[i.dataset.metric] = v === '' ? null : Number(v);
  });
  return out;
}
$('crit-save').onclick = async () => {
  const r = await post('/criteria', { values: readCritInputs() });
  if (!r.ok) return hint($('act-hint'), '判据没存上：' + why(r), 'warn');
  CRIT = r.criteria || {};
  RES.crit = CRIT;
  renderCrit();
  renderRes();
  hint($('act-hint'), '判据已保存（只影响达标显示）', 'ok');
};
$('crit-reset').onclick = async () => {
  const ok = await askConfirm('恢复默认判据', '你改过的达标阈值会全部丢弃，恢复成内置复核表。', '恢复默认');
  if (!ok) return;
  const r = await post('/criteria/reset', {});
  if (!r.ok) return hint($('act-hint'), '没恢复成：' + why(r), 'warn');
  CRIT = r.criteria || {};
  RES.crit = CRIT;
  renderCrit();
  renderRes();
  hint($('act-hint'), '判据已恢复内置默认', 'ok');
};
$('gb-ingest').onclick = async () => {
  const pdf = $('gb').value.trim();
  if (!pdf) return hint($('act-hint'), '先填国标 PDF 路径（点「…」选文件）', 'warn');
  hint($('act-hint'), '识别中（切条文＋抽数值，大文件要等一会）…', 'busy');
  const r = await post('/criteria/ingest', { pdf });
  if (!r.ok) return hint($('act-hint'), '没识别成：' + why(r), 'warn');
  const cands = r.candidates || [];
  if (!cands.length) {
    $('crit-cand').innerHTML = `<p class="note">${esc(r.note || '没抽出条文。国标若是扫描件（没有文本层），识别不了；可手改上方数字。')}</p>`;
    return hint($('act-hint'), '没抽出数值候选', 'warn');
  }
  const labelOf = (m) => ((CRIT || {})[m] || {}).label || m;
  $('crit-cand').innerHTML = `<p class="note">入库 ${r.clauses} 条条文，抽到 ${cands.length} 条数值候选——逐条核对再点「应用」（只填进上方输入框，点「保存判据」才生效）：</p>`
    + cands.map((c, i) => `<div class="cand"><span class="ck">第 ${esc(c.clause_no || '?')} 条 · 第 ${esc(String(c.page || '?'))} 页</span>
        <span class="qt">${esc(c.quote)}</span>
        <div class="acts">${Object.entries(c.values).map(([m, v]) =>
          `<button class="btn sm" data-app="${i}:${esc(m)}:${v}">${esc(labelOf(m))} = ${v}</button>`).join(' ')}</div></div>`).join('');
  hint($('act-hint'), `国标入库 ${r.clauses} 条，抽到 ${cands.length} 条候选`, 'ok');
};
$('crit-cand').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-app]');
  if (!btn) return;
  const [i, m, v] = btn.dataset.app.split(':');
  const inp = document.querySelector(`#crit-grid input[data-metric="${CSS.escape(m)}"]`);
  if (inp) inp.value = v;
  hint($('act-hint'), `候选 ${Number(i) + 1} 已填进「${m}」输入框——核对无误后点「保存判据」生效`, 'ok');
});
loadCriteria();

// ── 拖放：壳把落下的文件路径塞进来（网页自己拿不到路径） ──
window.__gsDropFiles = (paths) => {
  const dxf = [], pdf = [], ies = [], evo = [];
  for (const p of (paths || [])) {
    const ext = ((p || '').split('.').pop() || '').toLowerCase();
    if (ext === 'dxf') dxf.push(p);
    else if (ext === 'pdf') pdf.push(p);
    else if (ext === 'ies') ies.push(p);
    else if (ext === 'evo') evo.push(p);
  }
  if (dxf.length >= 1) { $('dxf').value = dxf[0]; $('dxf-lum').value = dxf.length >= 2 ? dxf[1] : $('dxf-lum').value; }
  if (pdf.length >= 1) $('pdf').value = pdf[0];
  if (ies.length >= 1) $('ies').value = ies[0];
  if (evo.length >= 1) $('evo').value = evo[0];
  const n = dxf.length + pdf.length + ies.length + evo.length;
  hint($('act-hint'), n ? ('已放入 ' + n + ' 个文件（按类型归位）') : '没有认出的文件（要 .dxf / .pdf / .ies / .evo）', n ? '' : 'warn');
  syncProject();
  syncWelcome();
  if (evo.length >= 1 && typeof probeEvoScene === 'function') probeEvoScene();
};
// ── 拖放提示层：壳在 Enter/Leave 时调 __gsDragState ──
// 浏览器直开（开发态）没有 __GS_TOKEN，也没有壳，才用原生 drag 事件兜底；
// exe 里不让页面接管 HTML5 拖放，免得挡住壳侧的路径注入。
function dragState(on) {
  const el = $('drop-mask');
  if (el) el.hidden = !on;
}
window.__gsDragState = dragState;
if (!GS_TOKEN) {
  ['dragenter', 'dragover'].forEach((t) => window.addEventListener(t, (e) => {
    const types = (e.dataTransfer && e.dataTransfer.types) || [];
    if (Array.prototype.indexOf.call(types, 'Files') < 0) return;
    e.preventDefault();
    dragState(true);
  }));
  window.addEventListener('dragleave', (e) => { if (!e.relatedTarget) dragState(false); });
  window.addEventListener('drop', () => dragState(false));
}

// ── 0.9 A：图纸与参数的收起/展开 ────────────────────────────────────────────
// 规则（cjh 2026-12-10 拍板）：
//   ① 首次打开展开——新人第一次用不该先找「怎么展开」；
//   ② 解析成功自动收起——把高度让给核对图；
//   ③ 用户手动点过「展开输入」后，本次会话不再自动收——意图优先。
// 收起只藏 #card-inputs 这一张卡，「核对与产出」「运行」照常显示（它们不是输入）。
let topPinnedOpen = false;

function syncInputBar() {
  const raw = ($('dxf').value || '').trim();
  const name = raw.split(/[\\/]/).pop();
  $('ib-file').textContent = name || '未选图纸';
  $('ib-file').title = raw || '还没选房间布局图';
  $('ib-ceil').textContent = ($('ceil').value || '—') + ' m';
  $('ib-flux').textContent = ($('flux').value || '—') + ' lm';
  $('ib-target').textContent = ($('target').value || '—') + ' lx';
}

function setTopCollapsed(on, manual) {
  if (manual && !on) topPinnedOpen = true;
  document.querySelector('.wrap').classList.toggle('collapsed', !!on);
  syncInputBar();
}

function autoCollapseAfterParse() {
  if (!topPinnedOpen) setTopCollapsed(true);
}

$('ib-expand').onclick = () => setTopCollapsed(false, true);
$('top-collapse').onclick = () => setTopCollapsed(true, false);
['dxf', 'ceil', 'flux', 'target'].forEach((id) => $(id).addEventListener('input', syncInputBar));
// 缺必填时先把面板展开，别让人对着收起态找输入框（capture：抢在原来的提示之前）
['run', 'all'].forEach((id) => $(id).addEventListener('click', () => {
  if (!($('dxf').value || '').trim()) { setTopCollapsed(false); setActiveStep(1); }
}, true));
syncInputBar();


// ── 0.9 C：暗色模式 ─────────────────────────────────────────────────────────
// 默认浅色（与团队周报/deck 一致），手动切深色才记；主题不是路径，记忆合理。
// 只换 html[data-theme] 上的 token，组件不写第二套样式。
const THEME_KEY = 'gs_theme';
function applyTheme(dark) {
  const root = document.documentElement;
  if (dark) root.dataset.theme = 'dark';
  else delete root.dataset.theme;
  const btn = $('theme-toggle');
  btn.textContent = dark ? '☀' : '☾';
  btn.title = dark ? '切回浅色' : '切到深色（AutoCAD 那种底）';
  if (typeof planView !== 'undefined' && planView === 'iso3d' && typeof ISO3D !== 'undefined' && ISO3D.scene) {
    renderIso3dScene(ISO3D.scene);
  }
}
function currentTheme() {
  return document.documentElement.dataset.theme === 'dark';
}
$('theme-toggle').onclick = () => {
  const next = !currentTheme();
  applyTheme(next);
  try { localStorage.setItem(THEME_KEY, next ? 'dark' : 'light'); } catch (e) { /* 隐私模式不挡主流程 */ }
};
try { applyTheme(localStorage.getItem(THEME_KEY) === 'dark'); } catch (e) { applyTheme(false); }

