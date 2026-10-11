import { hana } from './sdk.js';

/* 主题：三级取值链（custom → 旧名 → 默认），跟随宿主主题 */
const css = document.documentElement.style;
const theme = hana.theme || {};
const pick = (...names) => names.map((n) => (theme && theme[n]) || '').find(Boolean) || '';

const $ = (id) => document.getElementById(id);
const status = $('startup-status');
let last = null;              // 最近一次解析结果

function setHint(el, text, kind = '') {
  el.textContent = text || '';
  el.dataset.kind = kind;
}

/* ── 选文件：优先宿主资源选择器，失败就退回手填路径 ───────────────── */
async function pickFile(target) {
  try {
    const r = await hana.resources.pick({ kind: 'file', filters: [{ name: 'DXF', extensions: ['dxf'] }] });
    const p = r?.path || r?.filePath || r?.resource?.path || '';
    if (p) { target.value = p; return; }
    if (r === null || r === undefined) return;               // 用户取消
    setHint($('run-hint'), '选择器没返回可用路径，请手填', 'warn');
  } catch (e) {
    setHint($('run-hint'), `选择器不可用（${String(e.message || e)}），请手填路径`, 'warn');
  }
}

/* ── 渲染 ─────────────────────────────────────────────────────────── */
function renderSummary(r) {
  const g = $('sum-grid');
  const cells = [
    ['房间轮廓', r.room.points, '点'],
    ['净面积', r.room.area_m2, 'm²'],
    ['家具候选', r.furniture.count, '件'],
    ['灯位', r.luminaires.total, `个（线 ${r.luminaires.linear} + 点 ${r.luminaires.point}）`],
    ['外包尺寸', (r.room.bbox_m || []).map((v) => v.toFixed(2)).join(' × '), 'm'],
    ['净高', r.room.ceiling_h_m ?? '?', 'm'],
  ];
  g.innerHTML = cells.map(([k, v, u]) =>
    `<div class="cell"><div class="ck">${k}</div><div class="cv">${v}<span class="cu">${u}</span></div></div>`).join('');

  const passed = r.checks.filter((c) => c.pass).length;
  $('sum-when').textContent = `完整性检查 ${passed}/${r.checks.length} · 耗时 ${r.elapsed_ms} ms · ${new Date().toLocaleTimeString()}`;
  $('sum-when').dataset.kind = r.ok ? 'ok' : 'warn';

  $('checks').innerHTML = r.checks.map((c) =>
    `<li class="${c.pass ? 'ok' : 'warn'}"><span class="dot"></span>${c.name}<span class="det">${c.detail}</span></li>`).join('');
  $('sum-block').hidden = false;
  $('act-block').hidden = false;
}

/* ── 动作 ─────────────────────────────────────────────────────────── */
async function runParse() {
  const dxf = $('dxf').value.trim();
  if (!dxf) { setHint($('run-hint'), '先选一张布局图', 'warn'); return; }
  $('run').disabled = true;
  setHint($('run-hint'), '解析中…');
  try {
    const res = await hana.api.fetch('/parse', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ dxf, dxf_lum: $('dxf-lum').value.trim() || null, ceil_h: Number($('ceil').value) || 4.0 }),
    });
    const r = await res.json();
    last = r;
    if (!r.ok) { setHint($('run-hint'), `解析失败：${r.error || '未知原因'}`, 'warn'); return; }
    renderSummary(r);
    setHint($('run-hint'), '解析完成', 'ok');
    await hana.state.set('last', { dxf, dxf_lum: $('dxf-lum').value.trim(), ceil_h: $('ceil').value });
  } catch (e) {
    setHint($('run-hint'), `解析异常：${String(e.message || e)}`, 'warn');
  } finally {
    $('run').disabled = false;
  }
}

async function doOverlay() {
  setHint($('act-hint'), '生成中…');
  try {
    const res = await hana.api.fetch('/overlay', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ dxf: $('dxf').value.trim(), dxf_lum: $('dxf-lum').value.trim() || null, ceil_h: Number($('ceil').value) || 4.0 }),
    });
    const r = await res.json();
    if (!r.ok) { setHint($('act-hint'), `生成失败：${r.error || '未知原因'}`, 'warn'); return; }
    $('overlay-box').innerHTML = r.svg;
    $('overlay-box').hidden = false;
    setHint($('act-hint'), `已在图上叠出 ${r.stats.furniture} 块家具轮廓 + 房间轮廓`, 'ok');
  } catch (e) {
    setHint($('act-hint'), `异常：${String(e.message || e)}`, 'warn');
  }
}

async function doStf() {
  setHint($('act-hint'), '导出中…');
  try {
    const res = await hana.api.fetch('/stf', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ dxf: $('dxf').value.trim(), ceil_h: Number($('ceil').value) || 4.0 }),
    });
    const r = await res.json();
    if (!r.ok) { setHint($('act-hint'), `导出失败：${r.error || '未知原因'}`, 'warn'); return; }
    setHint($('act-hint'), `已写出：${r.path}（${r.bytes} B）`, 'ok');
  } catch (e) {
    setHint($('act-hint'), `异常：${String(e.message || e)}`, 'warn');
  }
}

/* ── 启动 ─────────────────────────────────────────────────────────── */
async function boot() {
  await hana.ready();
  $('pick-dxf').addEventListener('click', () => pickFile($('dxf')));
  $('pick-lum').addEventListener('click', () => pickFile($('dxf-lum')));
  $('run').addEventListener('click', runParse);
  $('overlay').addEventListener('click', doOverlay);
  $('stf').addEventListener('click', doStf);

  try {
    const saved = await hana.state.get('last');
    if (saved) {
      $('dxf').value = saved.dxf || '';
      $('dxf-lum').value = saved.dxf_lum || '';
      $('ceil').value = saved.ceil_h || '4.0';
    }
  } catch { /* 首次运行没有存档，正常 */ }

  status.textContent = '就绪：选两张 DXF，点「解析」。';
}

boot();
