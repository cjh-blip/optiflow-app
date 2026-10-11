import { hana } from './sdk.js';

const $ = (id) => document.getElementById(id);
const status = $('startup-status');

function setHint(el, text, kind = '') {
  el.textContent = text || '';
  el.dataset.kind = kind;
}

/* 请求体只有一个构造点：三个动作共用，杜绝“某一条动作漏传灯具图”。
   审查发现过真实缺陷：导出 STF 曾漏传 dxf_lum → 灯位算不出来。 */
function planBody() {
  return {
    dxf: $('dxf').value.trim(),
    dxf_lum: $('dxf-lum').value.trim() || null,
    ceil_h: Number($('ceil').value) || 4.0,
  };
}

function needDxf() {
  if (planBody().dxf) return true;
  setHint($('run-hint'), '先选一张布局图', 'warn');
  return false;
}

/* ── 选文件：按宿主 SDK 的类型形状调用，同时容忍老形状的返回 ─────────── */
async function pickFile(target) {
  try {
    const r = await hana.resources.pick({ mode: 'open', multiple: false });
    const p = r?.resources?.[0]?.path || r?.resources?.[0]?.filePath
           || r?.path || r?.filePath || r?.resource?.path || '';
    if (p) { target.value = p; setHint($('run-hint'), ''); return; }
    if (r === null || r === undefined) return;            // 用户取消
    setHint($('run-hint'), '选择器没返回可用路径，请手填', 'warn');
  } catch (e) {
    setHint($('run-hint'), `选择器不可用（${String(e.message || e)}），请手填路径`, 'warn');
  }
}

/* ── 渲染 ─────────────────────────────────────────────────────────── */
function renderSummary(r) {
  const f = r.furniture || {};
  const cells = [
    ['房间轮廓', r.room.points, '点'],
    ['净面积', r.room.area_m2, 'm²'],
    ['家具候选', f.count, f.excluded ? `件（采用 ${f.adopted}，排除 ${f.excluded} 件柜/架）` : '件'],
    ['灯位', r.luminaires.total, `个（线 ${r.luminaires.linear} + 点 ${r.luminaires.point}）`],
    ['外包尺寸', (r.room.bbox_m || []).map((v) => v.toFixed(2)).join(' × '), 'm'],
    ['净高', r.room.ceiling_h_m ?? '?', 'm'],
  ];
  $('sum-grid').innerHTML = cells.map(([k, v, u]) =>
    `<div class="cell"><div class="ck">${k}</div><div class="cv">${v}<span class="cu">${u}</span></div></div>`).join('');

  const passed = r.checks.filter((c) => c.pass).length;
  const when = $('sum-when');
  when.textContent = `完整性检查 ${passed}/${r.checks.length} · 耗时 ${r.elapsed_ms} ms · ${new Date().toLocaleTimeString()}`;
  when.dataset.kind = r.ok ? 'ok' : 'warn';

  $('checks').innerHTML = r.checks.map((c) =>
    `<li class="${c.pass ? 'ok' : 'warn'}"><span class="dot"></span>${c.name}<span class="det">${c.detail}</span></li>`).join('');
  $('sum-block').hidden = false;
  $('act-block').hidden = false;
}

/* ── 动作 ─────────────────────────────────────────────────────────── */
async function post(path, body) {
  const res = await hana.api.fetch(path, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
  });
  try { return await res.json(); } catch { return { ok: false, error: `响应不是 JSON（HTTP ${res.status}）` }; }
}

async function runParse() {
  if (!needDxf()) return;
  $('run').disabled = true;
  setHint($('run-hint'), '解析中…');
  try {
    const r = await post('/parse', planBody());
    if (!r.ok) { setHint($('run-hint'), `解析失败：${r.error || '未知原因'}`, 'warn'); return; }
    renderSummary(r);
    setHint($('run-hint'), '解析完成', 'ok');
    await hana.state.set('last', planBody());
  } catch (e) {
    setHint($('run-hint'), `解析异常：${String(e.message || e)}`, 'warn');
  } finally {
    $('run').disabled = false;
  }
}

async function doOverlay() {
  if (!needDxf()) return;
  setHint($('act-hint'), '生成中…');
  try {
    const r = await post('/overlay', planBody());
    if (!r.ok) { setHint($('act-hint'), `生成失败：${r.error || '未知原因'}`, 'warn'); return; }
    $('overlay-box').innerHTML = r.svg;
    $('overlay-box').hidden = false;
    const n = r.stats?.furniture;
    setHint($('act-hint'), `已叠出 ${Number.isFinite(n) ? `${n} 块家具` : '家具'}轮廓 + 房间轮廓`, 'ok');
  } catch (e) {
    setHint($('act-hint'), `异常：${String(e.message || e)}`, 'warn');
  }
}

async function doStf() {
  if (!needDxf()) return;
  setHint($('act-hint'), '导出中…');
  try {
    const r = await post('/stf', planBody());
    if (!r.ok) { setHint($('act-hint'), `导出失败：${r.error || '未知原因'}`, 'warn'); return; }
    setHint($('act-hint'), `已写出 ${r.path}（${r.bytes} B）· 点 ${r.nr_points} / 灯 ${r.nr_lums}`, 'ok');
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
