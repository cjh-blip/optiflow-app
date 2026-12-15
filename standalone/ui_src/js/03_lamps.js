// ── 灯具选择面板（灯库清单 + 多选）──────────────────────────────
// 三件不许让步的事：
//   1. IES 缺件的条目照样列出并标红——列表里看不到比标红更难查；
//   2. 「填入型号 .ies」只在单选时可用（多选填进去会悄悄只用一个型号）；
//   3. 「保存候选清单」只记型号，不猜盏数——盏数得从图纸灯位来，界面上不编。
const LAMP = { items: [], sel: new Set(), loaded: false, timer: null };

const lampQuery = () => {
  const p = new URLSearchParams();
  const q = $('lamp-q').value.trim(); if (q) p.set('q', q);
  const kind = $('lamp-kind').value; if (kind) p.set('kind', kind);
  const cct = $('lamp-cct').value.trim(); if (cct) p.set('cct_k', cct);
  const w = $('lamp-maxw').value.trim(); if (w) p.set('max_power', w);
  const f = $('lamp-minflux').value.trim(); if (f) p.set('min_flux', f);
  p.set('ies_only', '1');
  return p.toString();
};

function renderLamps(r) {
  const list = $('lamp-list');
  const online = $('lamp-source') && $('lamp-source').value !== 'local';
  if (!LAMP.items.length) {
    list.innerHTML = '<p class="hint">没有符合条件的灯具。换个筛选条件，或检查灯库文件。</p>';
  } else {
    list.innerHTML = LAMP.items.map((i) => {
      const sku = i.sku || i.item_id || '';
      const on = LAMP.sel.has(sku) ? ' checked' : '';
      const needFetch = online && !i.ies_path && i.item_id && i.ies_ok !== false;
      const w = i.power_w == null ? (needFetch ? '待下载' : '—') : i.power_w + ' W';
      const lm = i.flux_lm == null ? (needFetch ? '待下载' : '—') : Math.round(i.flux_lm) + ' lm';
      const k = i.cct_k == null ? '—' : Math.round(i.cct_k) + ' K';
      const fp = (i.ies_sha256 || '').slice(0, 8) || '—';
      const dis = needFetch ? ' disabled title="请先点右侧「下载 IES」获取光度文件"' : '';
      const last = needFetch
        ? `<button type="button" class="btn sm lamp-fetch-btn" data-item-id="${esc(i.item_id)}">下载 IES</button>`
        : `<span class="lamp-ies ${i.ies_ok ? 'ok' : 'bad'}">${i.ies_ok ? 'IES 就绪' : '缺 IES'}</span>`;
      return `<label class="lamp-row" title="${esc(sku)} · ${esc(i.ies_file || '无 IES')}${i.ies_sha256 ? ' · ' + esc(i.ies_sha256) : ''}">
        <input type="checkbox" data-sku="${esc(sku)}"${on}${dis}>
        <span class="lamp-sku">${esc(i.model || sku)}</span>
        <span class="lamp-mfr">${esc(i.manufacturer || '—')}</span>
        <span>${w}</span><span>${lm}</span><span>${k}</span>
        <span class="lamp-fp" title="IES sha256 前 8 位：换文件就会变">${fp}</span>
        ${last}
      </label>`;
    }).join('');
  }
  if (r.source === 'ieslibrary') {
    $('lamp-count').textContent = `在线 ieslibrary · 原始 ${r.total_raw ?? '?'} 条 · 匹配 ${LAMP.items.length} 件`;
  } else {
    const total = r.total == null ? LAMP.items.length : r.total;
    const ready = r.ies_ready == null ? '?' : r.ies_ready;
    $('lamp-count').textContent = `共 ${total} 件 · 可导入 ${ready} 件 · 当前列出 ${LAMP.items.length} 件`;
  }
  $('lamp-hint').textContent = r.note || '';
}

function syncLampFilterAvailability() {
  const online = $('lamp-source') && $('lamp-source').value !== 'local';
  const kindEl = $('lamp-kind');
  if (!kindEl) return;
  if (online) {
    kindEl.value = '';
    kindEl.disabled = true;
    kindEl.title = '在线 ieslibrary 目录不含分类字段，请直接用左侧关键词搜索（如 panel、downlight、linear）';
  } else {
    kindEl.disabled = false;
    kindEl.title = '灯具类型';
  }
}

async function loadLamps() {
  syncLampFilterAvailability();
  const src = $('lamp-source') ? $('lamp-source').value : 'local';
  $('lamp-hint').textContent = '读灯库…';
  let r;
  if (src === 'local') {
    try {
      const resp = await fetch('/api/lamps?' + lampQuery());
      r = await resp.json();
    } catch (e) {
      $('lamp-hint').textContent = '连不上本地服务，灯库读不到——服务停了就重新双击「_启动光枢.bat」。';
      return;
    }
    if (!r || !r.ok) {
      LAMP.items = [];
      renderLamps({ total: 0, ies_ready: 0, note: (r && (r.message || r.error)) || '灯库读不到' });
      $('lamp-hint').textContent = (r && (r.message || r.error)) || '灯库读不到';
      if (r && r.how) $('lamp-hint').textContent += ' ' + r.how;
      return;
    }
    LAMP.items = r.items || [];
    LAMP.loaded = true;
    renderLamps(r);
    return;
  }
  // 在线源（ieslibrary 等）：走 lampgate 网关检索，空结果也算成功（no_match）
  try {
    r = await post('/lampgate/search', {
      source: src,
      q: $('lamp-q').value.trim(),
      kind: $('lamp-kind').value,
      cct_k: $('lamp-cct').value.trim() || null,
      max_power_w: $('lamp-maxw').value.trim() || null,
      min_flux_lm: $('lamp-minflux').value.trim() || null,
      limit: 24,
    });
  } catch (e) {
    $('lamp-hint').textContent = '连不上本地服务，在线灯库搜不到——服务停了就重新双击「_启动光枢.bat」。';
    return;
  }
  if (r && r.ok) {
    LAMP.items = r.items || [];
    LAMP.loaded = true;
    const empty = !LAMP.items.length;
    renderLamps({
      total_raw: r.total_raw,
      items: LAMP.items,
      source: r.source || src,
      note: empty
        ? '在线源没有匹配的灯具，换个关键词或放宽筛选试试。'
        : '在线灯库只含型号目录：① 点行尾「下载 IES」解析瓦数与光通量 → ② 自动勾选就绪 → ③ 点「生成落灯方案」配给图纸灯位。',
    });
    return;
  }
  LAMP.items = [];
  renderLamps({ total_raw: r && r.total_raw, items: [], source: src, note: (r && (r.message || r.code)) || '在线检索失败' });
  $('lamp-hint').textContent = (r && (r.message || r.code)) || '在线检索失败';
}

function lampDebounced() {
  clearTimeout(LAMP.timer);
  LAMP.timer = setTimeout(loadLamps, 220);
}

$('lamp-refresh').onclick = () => loadLamps();
['lamp-q', 'lamp-cct', 'lamp-maxw', 'lamp-minflux'].forEach((id) => {
  $(id).addEventListener('input', lampDebounced);
});
$('lamp-kind').addEventListener('change', () => loadLamps());
if ($('lamp-source')) {
  $('lamp-source').addEventListener('change', () => {
    LAMP.sel.clear();
    syncLampFilterAvailability();
    loadLamps();
  });
}
$('lamp-list').addEventListener('change', (ev) => {
  const sku = ev.target && ev.target.dataset ? ev.target.dataset.sku : null;
  if (!sku) return;
  if (ev.target.checked) LAMP.sel.add(sku); else LAMP.sel.delete(sku);
});
// 在线源「取件」：按钮在 <label> 里，必须拦掉冒泡与默认行为，否则会顺带勾选复选框。
$('lamp-list').addEventListener('click', async (ev) => {
  const btn = ev.target && ev.target.closest ? ev.target.closest('.lamp-fetch-btn') : null;
  if (!btn) return;
  ev.preventDefault();
  ev.stopPropagation();
  const itemId = btn.dataset.itemId;
  btn.disabled = true;
  btn.textContent = '下载中…';
  let r;
  try { r = await post('/lampgate/fetch', { item_id: itemId }); }
  catch (e) { r = { ok: false, message: String(e.message || e) }; }
  if (r && r.ok) {
    const row = LAMP.items.find((i) => i.item_id === itemId);
    if (row) {
      row.ies_path = r.ies_path;
      row.ies_sha256 = r.ies_sha256;
      row.ies_bytes = r.ies_bytes;
      row.ies_ok = r.ies_ok;
      row.power_w = r.power_w;
      row.flux_lm = r.flux_lm;
      row.flux_source = r.flux_source;
      row.source_url = r.source_url;
      row.fetched_at = r.fetched_at;
      LAMP.sel.add(row.sku || row.item_id);
    }
    $('lamp-hint').textContent = '下载完成：'
      + ((row && (row.model || row.sku || row.item_id)) || itemId) + ' 已就绪并自动勾选，点下方「生成落灯方案」即可配给图纸灯位。';
    renderLamps({
      total_raw: LAMP.items.length,
      items: LAMP.items,
      source: $('lamp-source').value,
      note: $('lamp-hint').textContent,
    });
  } else {
    btn.disabled = false;
    btn.textContent = '下载 IES';
    $('lamp-hint').textContent = (r && (r.message || r.code)) || '下载 IES 失败';
  }
});

// 身份链：填入 .ies 时把该型号的指纹一并记住；导入时带上它，
// 后端会在起线程前比对，不一致就不送（宁可不送，也不送错灯）。
const IES_FP = { path: '', sha256: '' };

$('lamp-verify').onclick = async () => {
  const picked = [...LAMP.sel];
  if (!picked.length) { $('lamp-hint').textContent = '先勾选一个型号再校验。'; return; }
  $('lamp-hint').textContent = '校验中…';
  let bad = [];
  let okCount = 0;
  for (const pickedSku of picked) {
    const row = LAMP.items.find((i) => (i.sku || i.item_id) === pickedSku);
    if (!row) { bad.push(pickedSku + '（清单里找不到）'); continue; }
    let r;
    try {
      if (row.ies_path) {
        r = await post('/lamps/verify', { ies_path: row.ies_path, ies_sha256: row.ies_sha256 });
      } else if (row.item_id) {
        r = await post('/lamps/verify', { item_id: row.item_id, ies_sha256: row.ies_sha256 });
      } else {
        bad.push(pickedSku + '（无 IES 路径）'); continue;
      }
    } catch (e) { bad.push(pickedSku + '（' + String(e.message || e) + '）'); continue; }
    if (r && r.ok) okCount += 1; else bad.push(pickedSku + '：' + ((r && r.message) || '校验没通过'));
  }
  $('lamp-hint').textContent = bad.length
    ? `校验未过（${bad.length}）：${bad.join('；')}`
    : `指纹一致：${okCount} 个型号，送进 DIALux 的就是现在这份文件。`;
};

$('lamp-fill').onclick = () => {
  const picked = [...LAMP.sel];
  if (picked.length !== 1) {
    $('lamp-hint').textContent = picked.length
      ? `选中的是 ${picked.length} 个型号：多选不能填进一个 .ies，请用「保存候选清单」。`
      : '先勾选一个型号（单选才能填入 .ies）。';
    return;
  }
  const row = LAMP.items.find((i) => (i.sku || i.item_id) === picked[0]);
  if (!row || !row.ies_ok) {
    $('lamp-hint').textContent = '这个型号的 IES 文件不可用，不能填进 .ies。';
    return;
  }
  $('ies').value = row.ies_path || '';
  $('ies').dispatchEvent(new Event('input', { bubbles: true }));
  IES_FP.path = row.ies_path || '';
  IES_FP.sha256 = row.ies_sha256 || '';
  $('lamp-hint').textContent = `已填入：${row.model || row.sku}`
    + (row.ies_sha256 ? `（指纹 ${String(row.ies_sha256).slice(0, 8)}，导入时会核对）` : '（该条目没有指纹，导入时无法核对）');
};

$('lamp-save').onclick = async () => {
  const picked = [...LAMP.sel];
  if (!picked.length) { $('lamp-hint').textContent = '先勾选至少一个型号。'; return; }
  $('lamp-hint').textContent = '保存中…';
  const selectedItems = picked.map((sku) => LAMP.items.find((i) => (i.sku || i.item_id) === sku)).filter(Boolean);
  let r;
  try { r = await post('/lamps/select', { skus: picked, selected_items: selectedItems }); }
  catch (e) { $('lamp-hint').textContent = String(e.message || e); return; }
  if (!r || !r.ok) {
    $('lamp-hint').textContent = (r && (r.message || r.error)) || '保存失败';
    return;
  }
  $('lamp-hint').textContent =
    `已保存候选清单（${r.count} 个型号）：${r.path}。这是候选清单、不是选灯快照——` +
    `盏数要由图纸灯位决定，界面不替你猜。`;
};

// ── 落灯方案：把型号配到图纸的每一组灯位 ─────────────────────────
// 规则（与后端同一套）：同房间 + 去序号符号 + 类型 为一组；
// 一组只对一个型号才自动配，对上多个或对不上就**问你**，不替你选。

function renderPlan(r, assignments) {
  const box = $('lamp-plan');
  if (!r || (r.status !== 'ok' && r.status !== 'ask')) { box.hidden = true; box.innerHTML = ''; return; }
  box.hidden = false;
  if (r.status === 'ok') {
    const rows = (r.groups || []).map((g) => `<tr><td>${esc(g.symbol)}</td><td>${esc(g.kind)}</td>
      <td>${g.count}</td><td>${esc(g.model || g.sku)}</td>
      <td>${esc(String(g.ies_sha256 || '').slice(0, 8) || '—')}</td></tr>`).join('');
    box.innerHTML = `<table><thead><tr><th>图纸符号</th><th>类型</th><th>盏数</th>
      <th>配的型号</th><th>IES 指纹</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="sum">共 ${r.total_count} 盏 · 方案已存：${esc(r.plan_path || '')}
      ${(r.unused_skus || []).length ? ` · 未用到的型号：${esc(r.unused_skus.join('、'))}` : ''}</p>`;
    return;
  }
  const asks = (r.questions || []).map((q, qi) => {
    const opts = (q.options || []).slice(0, 6).map((o) =>
      `<button class="btn sm opt" type="button" data-group="${esc(q.group)}"
        data-sku="${esc(o.sku)}">${esc(o.model || o.sku)}</button>`).join('');
    return `<div class="ask"><p>${esc(q.question)}</p>${opts}</div>`;
  }).join('');
  box.innerHTML = `<p>${esc(r.message || '需要你定一下型号对应')}</p>${asks}
    <p class="sum">点一个型号就按它配这一组；不点就不会往下走。</p>`;
  box.querySelectorAll('.opt').forEach((btn) => {
    btn.onclick = () => {
      const next = { ...(assignments || {}), [btn.dataset.group]: btn.dataset.sku };
      mapLamps(next);
    };
  });
}

async function mapLamps(assignments, skusOverride) {
  const picked = (Array.isArray(skusOverride) && skusOverride.length) ? skusOverride : [...LAMP.sel];
  if (!picked.length) { $('lamp-hint').textContent = '先勾选型号，再生成落灯方案。'; return null; }
  $('lamp-hint').textContent = '配型号中…';
  const payload = { skus: picked };
  const selectedItems = picked.map((sku) => LAMP.items.find((i) => (i.sku || i.item_id) === sku)).filter(Boolean);
  if (selectedItems.length) payload.selected_items = selectedItems;
  const rid = LAST_RUN || RUN.job;
  if (rid) payload.run_id = rid;   // 方案落这次运行的 artifacts/，不落共享 work/
  if (LAST_IR) payload.ir_path = LAST_IR;
  if (assignments && Object.keys(assignments).length) payload.assignments = assignments;
  let r;
  try { r = await post('/lamps/map', payload); }
  catch (e) { $('lamp-hint').textContent = String(e.message || e); return null; }
  if (r && r.status === 'ok') {
    $('lamp-hint').textContent = `方案已生成：${r.total_count} 盏，型号与盏数都来自图纸。`
      + `下一步：直接点下方「按型号批量换型」（未开 DIALux 或未建 .evo 时会自动启动并由图纸新建工程）。`;
  } else if (r && r.status === 'ask') {
    $('lamp-hint').textContent = r.message || '有几组需要你定型号。';
  } else {
    $('lamp-hint').textContent = (r && (r.message || r.error)) || '配型号没做成';
  }
  renderPlan(r, assignments);
  return r;
}

$('lamp-map').onclick = () => mapLamps(null);

