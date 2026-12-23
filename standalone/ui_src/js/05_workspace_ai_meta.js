// ── v1.0.0 多项目工作区抽屉 + AI 助手（受控人审 · 无模型 100% 离线自足）──────────
let WB_FILTER = 'active';

async function loadWorkspaceProjects() {
  const box = $('wb-list');
  if (!box) return;
  box.innerHTML = '<p class="hint">刷新项目运行中…</p>';
  let r;
  try { r = await (await fetch('/api/workspace/projects')).json(); }
  catch (e) { box.textContent = '读取工作区失败：' + e.message; return; }
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const rows = (r.projects || []).filter((p) => (WB_FILTER === 'archived' ? p.archived : !p.archived));
  if (!rows.length) {
    box.innerHTML = `<p class="hint">暂无${WB_FILTER === 'archived' ? '已归档' : '进行中'}项目记录。</p>`;
    return;
  }
  box.innerHTML = rows.slice(0, 30).map((p) => `
    <div class="wb-item ${p.run_id === LAST_RUN ? 'cur' : ''}">
      <div class="wb-top"><b>${esc(p.title || p.run_id)}</b><span class="badge">${esc(p.stage || 'queued')}</span></div>
      <div class="hint">${esc(p.run_id)} · ${esc((p.updated_at || '').slice(0, 19))}</div>
      <div class="wb-acts">
        <button class="btn sm wb-open" data-rid="${esc(p.run_id)}" type="button">切换到此项目</button>
        <button class="btn sm wb-arch" data-rid="${esc(p.run_id)}" data-arch="${p.archived ? '0' : '1'}" type="button">${p.archived ? '恢复进行中' : '归档'}</button>
      </div>
    </div>`).join('');
  box.querySelectorAll('.wb-open').forEach((btn) => {
    btn.onclick = async () => {
      LAST_RUN = btn.dataset.rid;
      hint($('act-hint'), `已切换当前工作运行：${LAST_RUN}`, 'ok');
      await checkResumePlan(true);
      loadWorkspaceProjects();
    };
  });
  box.querySelectorAll('.wb-arch').forEach((btn) => {
    btn.onclick = async () => {
      await post('/workspace/archive', { run_id: btn.dataset.rid, archived: btn.dataset.arch === '1' });
      loadWorkspaceProjects();
    };
  });
}

if ($('btn-workspace')) $('btn-workspace').onclick = () => {
  const d = $('wb-drawer');
  if (!d) return;
  d.hidden = !d.hidden;
  if (!d.hidden) loadWorkspaceProjects();
};
if ($('wb-close')) $('wb-close').onclick = () => { if ($('wb-drawer')) $('wb-drawer').hidden = true; };
if ($('wb-refresh')) $('wb-refresh').onclick = () => loadWorkspaceProjects();
if ($('wb-filter-active')) $('wb-filter-active').onclick = () => {
  WB_FILTER = 'active';
  $('wb-filter-active').classList.add('on');
  $('wb-filter-archived')?.classList.remove('on');
  loadWorkspaceProjects();
};
if ($('wb-filter-archived')) $('wb-filter-archived').onclick = () => {
  WB_FILTER = 'archived';
  $('wb-filter-archived').classList.add('on');
  $('wb-filter-active')?.classList.remove('on');
  loadWorkspaceProjects();
};

function switchAiTab(pane) {
  document.querySelectorAll('#ai-drawer .drawer-tabs button').forEach((b) => b.classList.toggle('on', b.dataset.pane === pane));
  ['intent', 'purpose', 'vision', 'gb', 'cfg'].forEach((p) => {
    const el = $('ai-pane-' + p);
    if (el) el.hidden = p !== pane;
  });
}
document.querySelectorAll('#ai-drawer .drawer-tabs button').forEach((b) => {
  b.addEventListener('click', () => switchAiTab(b.dataset.pane));
});

async function refreshAiConfigUi() {
  try {
    const r = await (await fetch('/api/ai/config')).json();
    if (!r || !r.ok) return;
    const prov = r.provider || 'openai_compat';
    if ($('ai-cfg-provider')) $('ai-cfg-provider').value = prov;
    if ($('ai-cfg-url')) $('ai-cfg-url').value = r.base_url || '';
    if ($('ai-cfg-model')) $('ai-cfg-model').value = r.model || (prov === 'gemini' ? 'gemini-helium' : 'group/deepseek');
    if ($('ai-cfg-enabled')) $('ai-cfg-enabled').checked = Boolean(r.enabled);
    const label = prov === 'gemini' ? `Gemini (${r.model})` : `${r.model}（${r.base_url}）`;
    if ($('ai-cfg-status')) $('ai-cfg-status').textContent = r.configured ? `已启用大模型：${label}` : '当前：100% 离线确定性模式（未启用外部模型）';
    if ($('btn-ai-open')) $('btn-ai-open').textContent = r.configured ? `AI 助手 · ${prov === 'gemini' ? 'Gemini' : '已连模型'}` : 'AI 助手 · 离线';
  } catch { /* 静默保留离线态 */ }
  refreshAiChatContext();
}

// ── 极简统一对话流（无需预选功能页签） ──────────────────────────────────────
let AI_CHAT_INTERACTION_ID = null;
let AI_CHAT_BUSY = false;
let AI_CHAT_PENDING_FILE = null; // { name, mime, b64 }
let AI_CHAT_USE_VIEW = true;

function _aiHasRunView() {
  return Boolean(LAST_RUN || (typeof RUN !== 'undefined' && RUN && RUN.job) || (typeof PHOTO_VIZ !== 'undefined' && PHOTO_VIZ && (PHOTO_VIZ.isoluxBeforeSvg || PHOTO_VIZ.overlaySvg)));
}

function _aiActiveRunId() {
  return LAST_RUN || (typeof RUN !== 'undefined' && RUN && RUN.job) || '';
}

function _setAiDrawerView(mode) {
  const showCfg = mode === 'cfg';
  if ($('ai-pane-chat')) $('ai-pane-chat').hidden = showCfg;
  if ($('ai-pane-cfg')) $('ai-pane-cfg').hidden = !showCfg;
  if ($('ai-cfg-toggle')) $('ai-cfg-toggle').textContent = showCfg ? '对话' : '设置';
}

function _renderAiAttachBar() {
  const bar = $('ai-chat-attach-bar');
  const viewBtn = $('ai-chat-attach-view');
  const hasView = _aiHasRunView();
  if (viewBtn) {
    viewBtn.hidden = !hasView || Boolean(AI_CHAT_PENDING_FILE);
    viewBtn.classList.toggle('on', Boolean(AI_CHAT_USE_VIEW && !AI_CHAT_PENDING_FILE));
  }
  if (!bar) return;
  if (AI_CHAT_PENDING_FILE) {
    bar.hidden = false;
    bar.innerHTML = `<span class="ai-chat-chip">${esc(AI_CHAT_PENDING_FILE.name)} <button type="button" id="ai-chat-clear-file" title="移除附件">×</button></span>`;
    if ($('ai-chat-clear-file')) $('ai-chat-clear-file').onclick = () => {
      AI_CHAT_PENDING_FILE = null;
      if ($('ai-chat-file')) $('ai-chat-file').value = '';
      _renderAiAttachBar();
    };
  } else {
    bar.hidden = true;
    bar.innerHTML = '';
  }
}

function refreshAiChatContext() {
  const ctxEl = $('ai-chat-ctx');
  const startersEl = $('ai-chat-starters');
  const hasView = _aiHasRunView();
  const rid = _aiActiveRunId();
  if (ctxEl) {
    ctxEl.textContent = hasView
      ? `已识别当前图纸${rid ? ' · ' + rid : ''}（提问会自动参考）`
      : '尚未载入图纸 · 也可以直接问标准或聊需求';
  }
  if (startersEl && !startersEl.dataset.inited) {
    startersEl.dataset.inited = '1';
  }
  if (startersEl) {
    const prompts = hasView
      ? ['看看当前图纸有什么问题或暗区？', '这间房按国标应该用多少照度？', '我不太懂灯光，下一步该做什么？']
      : ['我不知道从哪一步开始，能带我走一遍吗？', '普通办公室和会议室的照度标准是多少？', '我有房间照片或平面图，该怎么开始设计？'];
    startersEl.innerHTML = prompts.map((p) => `<button type="button" class="ai-chat-starter" data-q="${esc(p)}">${esc(p)}</button>`).join('');
    startersEl.querySelectorAll('.ai-chat-starter').forEach((btn) => {
      btn.onclick = () => sendAiChat(btn.dataset.q || '');
    });
  }
  _renderAiAttachBar();
}

function _formatAiText(raw) {
  const safe = esc(String(raw || '').trim());
  const lines = safe.split(/\r?\n/);
  const out = [];
  let inList = false;
  for (const line of lines) {
    const t = line.trim();
    if (/^[-•*]\s+/.test(t)) {
      if (!inList) { out.push('<ul>'); inList = true; }
      out.push(`<li>${t.replace(/^[-•*]\s+/, '').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')}</li>`);
    } else {
      if (inList) { out.push('</ul>'); inList = false; }
      if (t) out.push(`<div>${t.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')}</div>`);
    }
  }
  if (inList) out.push('</ul>');
  return out.join('') || '<div>（无回复内容）</div>';
}

function _scrollAiChatBottom() {
  const st = $('ai-chat-stream');
  if (st) st.scrollTop = st.scrollHeight;
}

function _resetAiChat() {
  AI_CHAT_INTERACTION_ID = null;
  AI_CHAT_PENDING_FILE = null;
  if ($('ai-chat-file')) $('ai-chat-file').value = '';
  if ($('ai-chat-list')) $('ai-chat-list').innerHTML = '';
  if ($('ai-chat-empty')) $('ai-chat-empty').hidden = false;
  if ($('ai-chat-input')) { $('ai-chat-input').value = ''; $('ai-chat-input').style.height = ''; }
  _setAiDrawerView('chat');
  refreshAiChatContext();
}

async function _attachAiChatFile(file) {
  if (!file) return;
  const mime = file.type || (file.name.toLowerCase().endsWith('.pdf') ? 'application/pdf' : 'image/png');
  const b64 = await _readFileAsBase64(file);
  AI_CHAT_PENDING_FILE = { name: file.name || 'image.png', mime, b64 };
  _renderAiAttachBar();
}

async function sendAiChat(presetText) {
  const inp = $('ai-chat-input');
  const list = $('ai-chat-list');
  const sendBtn = $('ai-chat-send');
  if (!list || AI_CHAT_BUSY) return;
  const msg = (presetText !== undefined ? String(presetText) : String(inp?.value || '')).trim();
  const pending = AI_CHAT_PENDING_FILE;
  if (!msg && !pending) return;

  if ($('ai-chat-empty')) $('ai-chat-empty').hidden = true;
  _setAiDrawerView('chat');

  const userEl = document.createElement('div');
  userEl.className = 'ai-msg user';
  const userTag = pending ? `<div class="ai-msg-meta">📎 ${esc(pending.name)}</div>` : '';
  userEl.innerHTML = `<div class="ai-msg-bubble">${esc(msg || '帮我看看这个附件')}</div>${userTag}`;
  list.appendChild(userEl);

  const botEl = document.createElement('div');
  botEl.className = 'ai-msg assistant';
  botEl.innerHTML = '<div class="ai-msg-bubble hint">思考中（0s）…</div>';
  list.appendChild(botEl);
  _scrollAiChatBottom();

  if (inp && presetText === undefined) {
    inp.value = '';
    inp.style.height = '';
  }
  AI_CHAT_PENDING_FILE = null;
  if ($('ai-chat-file')) $('ai-chat-file').value = '';
  _renderAiAttachBar();

  AI_CHAT_BUSY = true;
  if (sendBtn) sendBtn.disabled = true;
  const t0 = Date.now();
  const timer = setInterval(() => {
    const sec = Math.max(0, Math.floor((Date.now() - t0) / 1000));
    const b = botEl.querySelector('.ai-msg-bubble');
    if (b) b.textContent = `思考中（${sec}s）…`;
  }, 1000);

  try {
    const rid = _aiActiveRunId();
    const payload = {
      message: msg,
      attach_view: pending ? 'none' : (AI_CHAT_USE_VIEW ? 'auto' : 'none'),
      current_state: {
        target_lux: Number($('target')?.value || 300),
        ceil_h: Number($('ceil')?.value || 4.0),
        flux: Number($('flux')?.value || 3000),
      },
      ...(rid ? { run_id: rid } : {}),
      ...(AI_CHAT_INTERACTION_ID ? { previous_interaction_id: AI_CHAT_INTERACTION_ID } : {}),
      ...(pending ? { filename: pending.name, mime_type: pending.mime, file_base64: pending.b64 } : {}),
    };
    const r = await post('/ai/chat', payload);
    clearInterval(timer);
    if (!r || !r.ok) {
      botEl.innerHTML = `<div class="ai-msg-bubble ai-msg-err">发送失败：${esc(why(r))}</div>`;
      return;
    }
    AI_CHAT_INTERACTION_ID = r.interaction_id || AI_CHAT_INTERACTION_ID;
    const actions = r.actions || [];
    const diffRows = (r.diff || []).map((d) => `<tr><td>${esc(d.label)}</td><td>${esc(String(d.before ?? '—'))}</td><td><b>${esc(String(d.after))}</b></td></tr>`).join('');
    const diffHtml = diffRows
      ? `<div class="ai-diff-card"><table class="ai-diff-tbl"><thead><tr><th>参数</th><th>原值</th><th>建议值</th></tr></thead><tbody>${diffRows}</tbody></table><button class="btn sm primary ai-chat-apply" type="button">确认应用变更</button></div>`
      : '';
    const gbHtml = (r.gb_references || []).length
      ? `<div class="ai-msg-meta">标准：${(r.gb_references || []).map((g) => esc(g)).join(' · ')}</div>`
      : '';
    const metaParts = [];
    if (r.attached_label) metaParts.push(`已参考 ${r.attached_label}`);
    metaParts.push(r.mode === 'gemini_multimodal' ? `Gemini · ${r.model}` : (r.mode === 'llm_multimodal' ? `${r.model}` : '离线规则'));
    const fusHtml = (r.follow_ups || []).length
      ? `<div class="ai-msg-fus">${(r.follow_ups || []).map((q) => `<button class="ai-msg-fu" type="button" data-q="${esc(q)}">${esc(q)}</button>`).join('')}</div>`
      : '';
    botEl.innerHTML = `<div class="ai-msg-bubble">${_formatAiText(r.reply)}${diffHtml}</div>${gbHtml}<div class="ai-msg-meta">${esc(metaParts.join(' · '))}</div>${fusHtml}`;
    const applyBtn = botEl.querySelector('.ai-chat-apply');
    if (applyBtn) applyBtn.onclick = () => applyControlledActions(actions);
    botEl.querySelectorAll('.ai-msg-fu').forEach((btn) => {
      btn.onclick = () => sendAiChat(btn.dataset.q || '');
    });
  } catch (e) {
    clearInterval(timer);
    botEl.innerHTML = `<div class="ai-msg-bubble ai-msg-err">发送异常：${esc(String((e && e.message) || e))}</div>`;
  } finally {
    clearInterval(timer);
    AI_CHAT_BUSY = false;
    if (sendBtn) sendBtn.disabled = false;
    _scrollAiChatBottom();
  }
}

let LAST_INTENT_ACTIONS = [];

async function applyControlledActions(actions) {
  if (!actions.length) return;
  let critPatch = null;
  let lampFilt = false;
  for (const a of actions) {
    const p = a.params || {};
    if (a.action === 'set_target_lux' && $('target')) {
      $('target').value = p.value;
      if ($('dim-target-lx')) $('dim-target-lx').value = p.value;
      $('target').dispatchEvent(new Event('change'));
    } else if (a.action === 'set_ceil_h' && $('ceil')) {
      $('ceil').value = p.value;
      $('ceil').dispatchEvent(new Event('change'));
    } else if (a.action === 'set_flux' && $('flux')) {
      $('flux').value = p.value;
      $('flux').dispatchEvent(new Event('change'));
    } else if (a.action === 'filter_lamps') {
      if (p.kind !== undefined && $('lamp-kind')) $('lamp-kind').value = p.kind;
      if (p.cct_k !== undefined && $('lamp-cct')) $('lamp-cct').value = p.cct_k;
      if (p.max_power !== undefined && $('lamp-maxw')) $('lamp-maxw').value = p.max_power;
      if (p.min_flux !== undefined && $('lamp-minflux')) $('lamp-minflux').value = p.min_flux;
      if (p.q !== undefined && $('lamp-q')) $('lamp-q').value = p.q;
      lampFilt = true;
    } else if (a.action === 'apply_criteria') {
      critPatch = { ...(critPatch || {}), ...p };
    }
  }
  if (critPatch) await post('/criteria', { values: critPatch });
  if (lampFilt) { setActiveStep(2); await loadLamps(); }
  hint($('act-hint'), `已按人工确认应用 ${actions.length} 条参数/判据变更`, 'ok');
}

async function runAiIntent() {
  const text = ($('ai-intent-input')?.value || '').trim();
  const box = $('ai-intent-preview');
  if (!text || !box) return;
  const r = await post('/ai/intent', {
    text,
    current_state: { target_lux: Number($('target')?.value || 300), ceil_h: Number($('ceil')?.value || 4.0), flux: Number($('flux')?.value || 3000) },
  });
  if (!r || !r.ok) { box.textContent = why(r); return; }
  LAST_INTENT_ACTIONS = r.actions || [];
  const rows = (r.diff || []).map((d) => `<tr><td>${esc(d.label)}</td><td>${esc(String(d.before ?? '—'))}</td><td><b>${esc(String(d.after))}</b></td></tr>`).join('');
  if (!rows) {
    box.innerHTML = `<p class="hint">未识别到白名单内可调参数，请尝试给出具体数值或灯具类型。</p>`;
    return;
  }
  box.innerHTML = `<div class="hint">来源：${esc(r.source)}（${r.dry_run ? '仅预览，未改文件' : ''}）</div>
    <table class="ai-diff-tbl"><thead><tr><th>参数</th><th>原值</th><th>建议值</th></tr></thead><tbody>${rows}</tbody></table>
    <button class="btn sm primary" id="ai-intent-apply" type="button">确认应用以上变更</button>`;
  if ($('ai-intent-apply')) $('ai-intent-apply').onclick = () => applyControlledActions(LAST_INTENT_ACTIONS);
}

async function runAiPurpose() {
  const box = $('ai-purpose-out');
  if (!box) return;
  if (!LAST_RUN && !LAST_IR) { box.innerHTML = '<p class="hint">先在第 1 步解析图纸，才能分析房间与家具语义。</p>'; return; }
  const r = await post('/ai/infer_purpose', {
    ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
    ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    user_hint: ($('ai-purpose-hint')?.value || '').trim(),
  });
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const rc = r.room_candidate || {};
  const fcHtml = (r.furniture_candidates || []).map((f) =>
    `<div class="gb-hit"><b>${esc(f.name)}（${rnum(f.area_m2, 2)} m²）</b>
      <span>建议用途：${esc(f.suggested_purpose)} · 模式：<b>${esc(f.suggested_mode)}</b>（置信度 ${rnum(f.confidence, 2)}）</span>
      <span class="hint">${esc(f.basis)}</span></div>`).join('') || '<p class="hint">无待人工裁决的模糊尺度家具。</p>';
  box.innerHTML = `<div class="gb-hit">
      <div class="gb-head"><b>推荐场所：${esc(rc.room_type)}（${rnum(rc.target_lux, 0)} lx）</b><span>置信度 ${rnum(rc.confidence, 2)}</span></div>
      <p class="gb-quote">${esc(rc.basis || '')}（${esc(rc.citation || '')}）</p>
      <button class="btn sm primary" id="ai-purpose-adopt" type="button">采纳此目标照度 (${rnum(rc.target_lux, 0)} lx)</button>
    </div>${fcHtml}`;
  if ($('ai-purpose-adopt')) $('ai-purpose-adopt').onclick = () => applyControlledActions([
    { action: 'set_target_lux', params: { value: Number(rc.target_lux || 300) } },
    { action: 'apply_criteria', params: { illuminance_avg: Number(rc.target_lux || 300), ugr: Number(rc.ugr_max || 19), uniformity_u0: Number(rc.u0_min || 0.6) } },
  ]);
}

async function runAiGbSearch() {
  const box = $('ai-gb-out');
  if (!box) return;
  const r = await post('/ai/gb_search', { query: ($('ai-gb-input')?.value || '').trim(), top_k: 5 });
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const hits = r.hits || [];
  if (!hits.length) { box.innerHTML = '<p class="hint">未检索到匹配条文，请换关键词（如：会议室 / 维护系数 / LPD）。</p>'; return; }
  box.innerHTML = hits.map((h, i) => {
    const hasVals = h.criteria_values && Object.keys(h.criteria_values).length > 0;
    return `<div class="gb-hit">
      <div class="gb-head"><b>${esc(h.standard)} · ${esc(h.clause_no)}</b><span>PDF p.${esc(h.pdf_page)}（印 ${esc(h.print_page)}）</span></div>
      <div class="hint">${esc(h.place)}</div>
      <p class="gb-quote">${esc(h.quote)}</p>
      ${hasVals ? `<button class="btn sm gb-apply" data-i="${i}" type="button">一键套用此条判据</button>` : ''}
    </div>`;
  }).join('');
  box.querySelectorAll('.gb-apply').forEach((btn) => {
    btn.onclick = async () => {
      const vals = hits[Number(btn.dataset.i)]?.criteria_values;
      if (!vals) return;
      await applyControlledActions([
        ...(vals.illuminance_avg ? [{ action: 'set_target_lux', params: { value: vals.illuminance_avg } }] : []),
        { action: 'apply_criteria', params: vals },
      ]);
    };
  });
}

async function runAiDeepOptimize() {
  if (!LAST_RUN && !LAST_IR) {
    hint($('act-hint'), '先在第 1 步完成「解析并核对」，再执行 AI 深度优化', 'warn');
    setActiveStep(1);
    return;
  }
  const box = $('lamp-ai-diff');
  if (!box) return;
  hint($('act-hint'), 'AI 深度优化计算中（生成方案 diff 预览）…', 'busy');
  const r = await post('/ai/deep_optimize', {
    ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
    ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    target_lx: Number($('target')?.value || 300),
    target_u0: Number($('dim-target-u0')?.value || 0.60),
    ceil_h: Number($('ceil')?.value || 0) || undefined,
  });
  if (!r || !r.ok) return hint($('act-hint'), 'AI 深度优化失败：' + why(r), 'warn');
  const rows = (r.diff || []).map((d) => `<tr><td>${esc(d.label)}</td><td>${esc(String(d.before ?? '—'))}</td><td><b>${esc(String(d.after))}</b></td></tr>`).join('');
  box.innerHTML = `<div><b>AI 深度优化建议（${r.mode === 'llm' ? '大模型+光度联合' : '离线确定性自足模式'}）</b></div>
    <p class="hint" style="margin:4px 0">${esc(r.rationale || '')}</p>
    <table class="ai-diff-tbl"><thead><tr><th>变更项</th><th>当前</th><th>建议方案</th></tr></thead><tbody>${rows}</tbody></table>
    <button class="btn sm primary" id="lamp-ai-apply" type="button">确认采用优化方案并刷新热力图</button>`;
  box.hidden = false;
  if ($('lamp-ai-apply')) $('lamp-ai-apply').onclick = async () => {
    const plan = r.recommended_plan || {};
    const mapRes = await mapLamps(plan.assignments || {}, plan.skus || []);
    if (mapRes && mapRes.status === 'ok') await runPhotometryEval('isolux');
  };
  hint($('act-hint'), '已生成 AI 深度优化 diff 预览，确认后才写入方案', 'ok');
}

let LAST_VISION_INTERACTION_ID = null;
let LAST_VISION_ACTIONS = [];
let VISION_BUSY = false;

function _readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const s = String(reader.result || '');
      const idx = s.indexOf(',');
      resolve(idx >= 0 ? s.slice(idx + 1) : s);
    };
    reader.onerror = () => reject(reader.error || new Error('读取文件失败'));
    reader.readAsDataURL(file);
  });
}

function bindEnterSubmit(inputId, fn) {
  const el = $(inputId);
  if (!el) return;
  el.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === 'Enter') {
      e.preventDefault();
      e.stopPropagation();
      fn();
    }
  });
}

function _renderVisionOut(r, askedQuestion = '') {
  const box = $('ai-vision-out');
  if (!box) return;
  const sevCls = { high: 'warn', medium: 'info', low: 'ok' };
  const modeTag = r.mode === 'gemini_multimodal' ? `Gemini 多模态 · ${r.model}` : (r.mode === 'llm_multimodal' ? `多模态 · ${r.model}` : '离线确定性核查');
  const qHtml = askedQuestion
    ? `<div class="hint" style="margin-bottom:4px"><b>你问：</b>${esc(askedQuestion)}</div>`
    : '';
  const fHtml = (r.findings || []).map((f) => `<div class="gb-hit">
    <div class="gb-head"><b>${esc(f.title || '')}</b><span class="meta-pill ${sevCls[f.severity] || 'info'}">${esc(f.category || f.severity)}</span></div>
    <div class="hint">${esc(f.detail || '')}</div>
  </div>`).join('');
  const gbHtml = (r.gb_references || []).length
    ? `<div class="hint" style="margin-top:4px"><b>国标提示：</b>${(r.gb_references || []).map((g) => esc(g)).join('；')}</div>`
    : '';
  const diffRows = (r.diff || []).map((d) => `<tr><td>${esc(d.label)}</td><td>${esc(String(d.before ?? '—'))}</td><td><b>${esc(String(d.after))}</b></td></tr>`).join('');
  const diffHtml = diffRows
    ? `<table class="ai-diff-tbl"><thead><tr><th>参数</th><th>原值</th><th>建议值</th></tr></thead><tbody>${diffRows}</tbody></table>
       <button class="btn sm primary" id="ai-vision-apply" type="button">确认应用建议变更</button>`
    : '';
  const fuHtml = (r.follow_up_questions || []).length
    ? `<div class="wb-acts" style="margin-top:6px;flex-wrap:wrap">${(r.follow_up_questions || []).map((q) =>
        `<button class="btn sm ai-vision-fu" data-q="${esc(q)}" type="button">${esc(q)}</button>`).join('')}</div>`
    : '';
  box.innerHTML = `${qHtml}<div class="hint">来源：${esc(r.source_label || '—')} · ${esc(modeTag)}${r.interaction_id ? ' · 可多轮追问' : ''}</div>
    <p class="gb-quote" style="margin:4px 0">${esc(r.summary || '')}</p>${fHtml}${gbHtml}${diffHtml}${fuHtml}`;
  if ($('ai-vision-apply')) $('ai-vision-apply').onclick = () => applyControlledActions(LAST_VISION_ACTIONS);
  box.querySelectorAll('.ai-vision-fu').forEach((btn) => {
    btn.onclick = () => {
      if ($('ai-vision-prompt')) $('ai-vision-prompt').value = btn.dataset.q || '';
      runAiVisionReview(btn.dataset.q || '');
    };
  });
}

async function runAiVisionReview(followUpQuestion) {
  const box = $('ai-vision-out');
  if (!box || VISION_BUSY) return;
  const runBtn = $('ai-vision-run');
  const promptEl = $('ai-vision-prompt');
  const src = $('ai-vision-source')?.value || 'overlay';
  const promptText = (followUpQuestion !== undefined ? followUpQuestion : (promptEl?.value || '')).trim();
  const activeRunId = LAST_RUN || (typeof RUN !== 'undefined' && RUN && RUN.job) || '';
  const payload = {
    question: promptText,
    current_state: {
      target_lux: Number($('target')?.value || 300),
      ceil_h: Number($('ceil')?.value || 4.0),
      flux: Number($('flux')?.value || 3000),
    },
    ...(activeRunId ? { run_id: activeRunId } : {}),
  };

  VISION_BUSY = true;
  if (runBtn) {
    runBtn.disabled = true;
    runBtn.dataset.origText = runBtn.dataset.origText || runBtn.textContent;
    runBtn.textContent = '发送中…';
  }
  const startedAt = Date.now();
  const tick = () => {
    const sec = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
    box.innerHTML = `<p class="hint">视觉审图分析中（${sec}s）…</p>`;
  };
  let timer = null;

  try {
    const isFollowUp = Boolean(LAST_VISION_INTERACTION_ID && promptText);
    if (isFollowUp) {
      payload.previous_interaction_id = LAST_VISION_INTERACTION_ID;
    } else if (src === 'upload') {
      const file = $('ai-vision-file')?.files?.[0];
      if (!file && !promptText) {
        box.innerHTML = '<p class="hint">请先选择一张 PNG / JPEG / WebP 图片或 PDF 文件，或直接输入问题。</p>';
        return;
      }
      if (file) {
        payload.filename = file.name;
        payload.mime_type = file.type || (file.name.toLowerCase().endsWith('.pdf') ? 'application/pdf' : 'image/png');
        payload.file_base64 = await _readFileAsBase64(file);
      }
    } else {
      payload.artifact = src;
    }

    tick();
    timer = setInterval(tick, 1000);
    const r = await post('/ai/vision_review', payload);
    if (!r || !r.ok) {
      box.innerHTML = `<p class="hint" style="color:var(--warn,#c2410c)">发送失败：${esc(why(r))}</p>`;
      return;
    }
    LAST_VISION_INTERACTION_ID = r.interaction_id || LAST_VISION_INTERACTION_ID;
    LAST_VISION_ACTIONS = r.actions || [];
    if (promptEl && followUpQuestion === undefined && promptText) promptEl.value = '';
    _renderVisionOut(r, promptText);
  } catch (e) {
    box.innerHTML = `<p class="hint" style="color:var(--warn,#c2410c)">发送异常：${esc(String((e && e.message) || e))}</p>`;
  } finally {
    if (timer) clearInterval(timer);
    VISION_BUSY = false;
    if (runBtn) {
      runBtn.disabled = false;
      runBtn.textContent = runBtn.dataset.origText || '视觉审图';
    }
  }
}

if ($('btn-ai-open')) $('btn-ai-open').onclick = () => {
  const d = $('ai-drawer');
  if (!d) return;
  const open = d.hidden;
  if (open) {
    if ($('meta-drawer')) $('meta-drawer').hidden = true;
    if ($('gs-settings-drawer')) $('gs-settings-drawer').hidden = true;
  }
  d.hidden = !open;
  if (open) {
    refreshAiConfigUi();
    setTimeout(() => $('ai-chat-input')?.focus(), 50);
  }
};
if ($('ai-close')) $('ai-close').onclick = () => { if ($('ai-drawer')) $('ai-drawer').hidden = true; };
if ($('ai-chat-new')) $('ai-chat-new').onclick = () => _resetAiChat();
if ($('ai-cfg-toggle')) $('ai-cfg-toggle').onclick = () => {
  const showingCfg = $('ai-pane-cfg') && !$('ai-pane-cfg').hidden;
  _setAiDrawerView(showingCfg ? 'chat' : 'cfg');
};
if ($('ai-cfg-back')) $('ai-cfg-back').onclick = () => _setAiDrawerView('chat');
if ($('ai-chat-send')) $('ai-chat-send').onclick = () => sendAiChat();
if ($('ai-chat-pick')) $('ai-chat-pick').onclick = () => $('ai-chat-file')?.click();
if ($('ai-chat-file')) $('ai-chat-file').onchange = async (e) => {
  const f = e.target?.files?.[0];
  if (f) await _attachAiChatFile(f);
};
if ($('ai-chat-attach-view')) $('ai-chat-attach-view').onclick = () => {
  AI_CHAT_USE_VIEW = !AI_CHAT_USE_VIEW;
  _renderAiAttachBar();
};
if ($('ai-chat-input')) {
  const chatInp = $('ai-chat-input');
  chatInp.addEventListener('input', () => {
    chatInp.style.height = 'auto';
    chatInp.style.height = `${Math.min(chatInp.scrollHeight, 120)}px`;
  });
  chatInp.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      e.stopPropagation();
      sendAiChat();
    }
  });
  chatInp.addEventListener('paste', async (e) => {
    const items = e.clipboardData?.items || [];
    for (const it of items) {
      if (it.kind === 'file') {
        const f = it.getAsFile();
        if (f) { await _attachAiChatFile(f); e.preventDefault(); break; }
      }
    }
  });
}
if ($('ai-chat-composer')) {
  const comp = $('ai-chat-composer');
  comp.addEventListener('dragover', (e) => { e.preventDefault(); comp.classList.add('dragover'); });
  comp.addEventListener('dragleave', () => comp.classList.remove('dragover'));
  comp.addEventListener('drop', async (e) => {
    e.preventDefault();
    comp.classList.remove('dragover');
    const f = e.dataTransfer?.files?.[0];
    if (f) await _attachAiChatFile(f);
  });
}
if ($('ai-intent-run')) $('ai-intent-run').onclick = () => runAiIntent();
if ($('ai-purpose-run')) $('ai-purpose-run').onclick = () => runAiPurpose();
if ($('ai-gb-run')) $('ai-gb-run').onclick = () => runAiGbSearch();
if ($('ai-vision-run')) $('ai-vision-run').onclick = () => runAiVisionReview();
bindEnterSubmit('ai-vision-prompt', () => runAiVisionReview());
bindEnterSubmit('ai-intent-input', () => runAiIntent());
bindEnterSubmit('ai-purpose-hint', () => runAiPurpose());
bindEnterSubmit('ai-gb-input', () => runAiGbSearch());
if ($('ai-vision-reset')) $('ai-vision-reset').onclick = () => {
  LAST_VISION_INTERACTION_ID = null;
  LAST_VISION_ACTIONS = [];
  if ($('ai-vision-prompt')) $('ai-vision-prompt').value = '';
  if ($('ai-vision-out')) $('ai-vision-out').innerHTML = '<p class="hint">已开启新对话，请选择图纸产物或上传文件后点击「视觉审图」。</p>';
};
if ($('ai-vision-source')) $('ai-vision-source').onchange = () => {
  const isUp = $('ai-vision-source').value === 'upload';
  if ($('ai-vision-file-row')) $('ai-vision-file-row').hidden = !isUp;
  LAST_VISION_INTERACTION_ID = null;
};
if ($('ai-vision-file')) $('ai-vision-file').onchange = () => { LAST_VISION_INTERACTION_ID = null; };
if ($('ai-cfg-provider')) $('ai-cfg-provider').onchange = () => {
  const prov = $('ai-cfg-provider').value;
  if (prov === 'gemini') {
    if ($('ai-cfg-url') && (!$('ai-cfg-url').value || $('ai-cfg-url').value.includes('127.0.0.1:3425'))) {
      $('ai-cfg-url').value = 'https://generativelanguage.googleapis.com';
    }
    if ($('ai-cfg-model') && (!$('ai-cfg-model').value || $('ai-cfg-model').value === 'group/deepseek')) {
      $('ai-cfg-model').value = 'gemini-helium';
    }
  } else {
    if ($('ai-cfg-url') && $('ai-cfg-url').value.includes('generativelanguage.googleapis.com')) {
      $('ai-cfg-url').value = 'http://127.0.0.1:3425/v1';
    }
    if ($('ai-cfg-model') && $('ai-cfg-model').value.startsWith('gemini-')) {
      $('ai-cfg-model').value = 'group/deepseek';
    }
  }
};
if ($('lamp-ai-opt-btn')) $('lamp-ai-opt-btn').onclick = () => runAiDeepOptimize();
if ($('ai-cfg-save')) $('ai-cfg-save').onclick = async () => {
  await post('/ai/config', {
    action: 'save',
    provider: $('ai-cfg-provider')?.value || 'openai_compat',
    base_url: ($('ai-cfg-url')?.value || '').trim(),
    model: ($('ai-cfg-model')?.value || '').trim(),
    enabled: Boolean($('ai-cfg-enabled')?.checked),
    ...(($('ai-cfg-key')?.value || '').trim() ? { api_key: $('ai-cfg-key').value.trim() } : {}),
  });
  await refreshAiConfigUi();
};
if ($('ai-cfg-test')) $('ai-cfg-test').onclick = async () => {
  const r = await post('/ai/config', {
    action: 'test',
    provider: $('ai-cfg-provider')?.value || 'openai_compat',
    base_url: ($('ai-cfg-url')?.value || '').trim(),
    model: ($('ai-cfg-model')?.value || '').trim(),
    enabled: true,
    ...(($('ai-cfg-key')?.value || '').trim() ? { api_key: $('ai-cfg-key').value.trim() } : {}),
  });
  if ($('ai-cfg-status')) $('ai-cfg-status').textContent = r.ok ? `连通成功（发现 ${r.models_count} 个模型）` : `连通失败：${r.error || '不可达'}`;
};
refreshAiConfigUi();

// ── v1.6.0 元认知三大黄金决策门与跨项目经验账本 ──────────────────────────────
function switchMetaTab(pane) {
  document.querySelectorAll('#meta-drawer .drawer-tabs button').forEach((b) => b.classList.toggle('on', b.dataset.pane === pane));
  ['g1', 'g2', 'g3', 'mem'].forEach((p) => {
    const el = $('meta-pane-' + p);
    if (el) el.hidden = p !== pane;
  });
}
function openMetaDrawer(pane = 'g1') {
  const d = $('meta-drawer');
  if (!d) return;
  if ($('ai-drawer')) $('ai-drawer').hidden = true;
  if ($('gs-settings-drawer')) $('gs-settings-drawer').hidden = true;
  d.hidden = false;
  switchMetaTab(pane);
  if (pane === 'mem') loadMetaLessons();
}
document.querySelectorAll('#meta-drawer .drawer-tabs button').forEach((b) => {
  b.addEventListener('click', () => {
    switchMetaTab(b.dataset.pane);
    if (b.dataset.pane === 'mem') loadMetaLessons();
  });
});

async function loadMetaAssumptions() {
  const box = $('meta-g1-assumptions');
  if (!box) return;
  if (!LAST_RUN) { box.innerHTML = '<p class="hint">请先在第 1 步解析图纸生成运行 ID。</p>'; return; }
  const r = await (await fetch(`/api/meta/assumptions?run_id=${encodeURIComponent(LAST_RUN)}&refresh=1`)).json();
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const rows = (r.items || []).map((it) => {
    const cls = it.status === 'known_from_source' ? 'ok' : (it.status === 'must_ask' ? 'warn' : 'info');
    return `<div class="gb-hit">
      <div class="gb-head"><b>${esc(it.label)}</b><span class="meta-pill ${cls}">${esc(it.status)}</span></div>
      <div class="hint">${esc(it.rationale)}（<code>${esc(JSON.stringify(it.value))}</code>）</div>
    </div>`;
  }).join('');
  box.innerHTML = `<div class="hint">可自动优化=${r.can_proceed_auto_optimize ? '放行' : '拦截（含 must_ask）'} · ${esc(r.calibration_status)}</div>${rows}`;
}

async function runMetaStrategy() {
  const box = $('meta-g1-strategy-out');
  if (!box) return;
  if (!LAST_RUN && !LAST_IR) { box.innerHTML = '<p class="hint">请先解析图纸。</p>'; return; }
  const sid = $('meta-strategy-id')?.value || 'general_office';
  const r = await post('/meta/strategy', {
    ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
    ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    strategy_id: sid,
    target_lx: Number($('target')?.value || 300),
  });
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const rows = (r.tier1_pareto || []).map((c) => `<tr>
    <td>${esc(c.label)}${c.id === r.recommended_candidate_id ? ' ★' : ''}</td>
    <td>${rnum(c.predicted_avg_lx, 1)}</td><td>${rnum(c.predicted_u0, 3)}</td><td>${rnum(c.predicted_lpd_w_m2, 2)}</td><td>${rnum(c.strategy_score, 1)}</td>
  </tr>`).join('');
  box.innerHTML = `<div class="hint">策略：${esc(r.profile?.name)} · Tier0 ${r.timings_ms?.tier0_ms} ms / Tier1 ${r.timings_ms?.tier1_ms} ms</div>
    <table class="ai-diff-tbl"><thead><tr><th>方案</th><th>预估Ē</th><th>U₀</th><th>LPD</th><th>得分</th></tr></thead><tbody>${rows}</tbody></table>`;
}

async function runMetaDiagnose() {
  const box = $('meta-g2-out');
  if (!box) return;
  if (!LAST_RUN && !LAST_IR) { box.innerHTML = '<p class="hint">请先解析图纸。</p>'; return; }
  const r = await post('/meta/diagnose', {
    ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
    ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    target_lx: Number($('target')?.value || 300),
  });
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const fHtml = (r.findings || []).map((f) => `<div class="gb-hit"><b>${esc(f.fault_code)}</b><div class="hint">${esc(f.summary)}</div></div>`).join('')
    || '<p class="hint">未发现物理故障（predicted 达标）。</p>';
  box.innerHTML = `<div class="hint">故障数：${r.fault_count} · 预估 Ē=${rnum(r.metrics?.predicted_avg_lx, 1)} lx / U₀=${rnum(r.metrics?.predicted_u0, 3)}</div>${fHtml}`;
}

async function runMetaSelfCorrect() {
  const box = $('meta-g2-out');
  if (!box) return;
  if (!LAST_RUN && !LAST_IR) { box.innerHTML = '<p class="hint">请先解析图纸。</p>'; return; }
  const r = await post('/meta/self_correct', {
    ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
    ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    strategy_id: $('meta-strategy-id')?.value || 'general_office',
    target_lx: Number($('target')?.value || 300),
  });
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const tr = (r.trace || []).map((t) => `<li>第${t.round}轮 ${esc(t.action_taken)}（改善 ${rnum(t.improvement_pct, 1)}%）</li>`).join('');
  const l2 = (r.l2_proposals || []).map((p) => `<div class="gb-hit"><b>${esc(p.title)}</b><div class="hint">${esc(p.rationale)}</div></div>`).join('');
  box.innerHTML = `<div class="hint">状态：${esc(r.status)} · 轮次 ${r.rounds_executed}/${r.max_rounds} · 须确认=${r.requires_confirmation}</div>
    <ul style="margin:4px 0;padding-left:18px">${tr}</ul>${l2}`;
}

async function runMetaWhatIf() {
  const box = $('meta-g3-out');
  if (!box) return;
  if (!LAST_RUN && !LAST_IR) { box.innerHTML = '<p class="hint">请先解析图纸。</p>'; return; }
  const r = await post('/meta/what_if', {
    ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
    ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    target_lx: Number($('target')?.value || 300),
  });
  if (!r || !r.ok) { box.textContent = why(r); return; }
  const rows = [];
  (r.dimensions || []).forEach((d) => (d.cases || []).forEach((c) => {
    rows.push(`<tr><td>${esc(d.name)}</td><td>${esc(c.scenario || 'DALI 节能')}</td><td>${esc(String(c.predicted_avg_lx ?? c.predicted_dimmed_avg_lx ?? '—'))} lx</td></tr>`);
  }));
  box.innerHTML = `<div class="hint">4维扫描完成（${r.elapsed_ms} ms · ${esc(r.calibration_status)}）</div>
    <table class="ai-diff-tbl"><thead><tr><th>维度</th><th>情景</th><th>预估Ē</th></tr></thead><tbody>${rows.join('')}</tbody></table>`;
}

async function loadMetaExplain() {
  const box = $('meta-g3-out');
  if (!box || !LAST_RUN) return;
  const r = await (await fetch(`/api/meta/explain?run_id=${encodeURIComponent(LAST_RUN)}`)).json();
  if (!r || !r.ok) { box.textContent = why(r); return; }
  box.innerHTML = `<div class="gb-hit"><b>可解释设计说明（${esc(r.mode)}）</b><p class="gb-quote">${esc(r.text)}</p></div>`;
}

async function decideMetaGate(gate, decision) {
  if (!LAST_RUN) return hint($('act-hint'), '先解析图纸生成 run_id', 'warn');
  const r = await post('/meta/gate_decide', { run_id: LAST_RUN, gate, decision });
  if (!r || !r.ok) return hint($('act-hint'), `${gate} 拦截：${why(r)}`, 'warn');
  hint($('act-hint'), `${gate} 已记录决策：${decision}`, 'ok');
}

async function loadMetaLessons() {
  const box = $('meta-mem-list');
  if (!box) return;
  const r = await (await fetch('/api/meta/lessons')).json();
  if (!r || !r.ok) { box.textContent = why(r); return; }
  box.innerHTML = (r.entries || []).map((e) => `<div class="gb-hit">
    <div class="gb-head"><b>${e.pinned ? '📌 ' : ''}${esc(e.title)}</b><span class="meta-pill info">${esc(e.category)}</span></div>
    <p class="gb-quote">${esc(e.content)}</p>
    <div class="wb-acts">
      <span class="hint">${esc(e.source_badge || '')}</span>
      <button class="btn sm mem-pin" data-lid="${esc(e.id)}" type="button">置顶</button>
      <button class="btn sm mem-del" data-lid="${esc(e.id)}" type="button">删除</button>
    </div>
  </div>`).join('') || '<p class="hint">暂无跨项目经验条目。</p>';
  box.querySelectorAll('.mem-pin').forEach((b) => { b.onclick = async () => { await post('/meta/lessons', { action: 'pin', id: b.dataset.lid }); loadMetaLessons(); }; });
  box.querySelectorAll('.mem-del').forEach((b) => { b.onclick = async () => { await post('/meta/lessons', { action: 'delete', id: b.dataset.lid }); loadMetaLessons(); }; });
}

if ($('btn-meta-open')) $('btn-meta-open').onclick = () => {
  const d = $('meta-drawer');
  if (!d) return;
  if (d.hidden) openMetaDrawer('g1'); else d.hidden = true;
};
if ($('meta-close')) $('meta-close').onclick = () => { if ($('meta-drawer')) $('meta-drawer').hidden = true; };
if ($('meta-open-g1')) $('meta-open-g1').onclick = () => openMetaDrawer('g1');
if ($('meta-open-g2')) $('meta-open-g2').onclick = () => openMetaDrawer('g2');
if ($('meta-open-g3')) $('meta-open-g3').onclick = () => openMetaDrawer('g3');
if ($('meta-g1-load')) $('meta-g1-load').onclick = () => loadMetaAssumptions();
if ($('meta-g1-strategy')) $('meta-g1-strategy').onclick = () => runMetaStrategy();
if ($('meta-g1-confirm')) $('meta-g1-confirm').onclick = () => decideMetaGate('gate1', 'confirmed');
if ($('meta-g2-diagnose')) $('meta-g2-diagnose').onclick = () => runMetaDiagnose();
if ($('meta-g2-correct')) $('meta-g2-correct').onclick = () => runMetaSelfCorrect();
if ($('meta-g2-confirm')) $('meta-g2-confirm').onclick = () => decideMetaGate('gate2', 'confirmed');
if ($('meta-g3-whatif')) $('meta-g3-whatif').onclick = () => runMetaWhatIf();
if ($('meta-g3-explain')) $('meta-g3-explain').onclick = () => loadMetaExplain();
if ($('meta-g3-draft')) $('meta-g3-draft').onclick = () => decideMetaGate('gate3', 'draft_unverified_only');
if ($('meta-g3-verify')) $('meta-g3-verify').onclick = () => decideMetaGate('gate3', 'compliance_verified');
if ($('meta-mem-add')) $('meta-mem-add').onclick = async () => {
  await post('/meta/lessons', {
    action: 'add',
    category: $('meta-mem-cat')?.value || 'user_preference',
    title: ($('meta-mem-title')?.value || '').trim(),
    content: ($('meta-mem-content')?.value || '').trim(),
    run_id: LAST_RUN || '',
  });
  if ($('meta-mem-title')) $('meta-mem-title').value = '';
  if ($('meta-mem-content')) $('meta-mem-content').value = '';
  loadMetaLessons();
};

// ── 抽屉拖拽调宽 + 一键加宽/还原 + localStorage 持久化 ──────────────────────
const DRAWER_W_KEY = 'gs.drawer.widths.v1';
const DRAWER_MIN_W = 320;
const drawerMaxW = () => Math.max(DRAWER_MIN_W, Math.floor(window.innerWidth * 0.92));
const drawerWideW = () => Math.min(Math.max(680, Math.round(window.innerWidth * 0.56)), drawerMaxW());

function _loadDrawerWidths() {
  try {
    const raw = JSON.parse(localStorage.getItem(DRAWER_W_KEY) || '{}');
    return (raw && typeof raw === 'object') ? raw : {};
  } catch (e) {
    return {};
  }
}

function _saveDrawerWidths(map) {
  try {
    localStorage.setItem(DRAWER_W_KEY, JSON.stringify(map));
  } catch (e) { /* 隐私模式/配额满：静默忽略 */ }
}

function _syncDrawerWideBtn(drawer) {
  const btn = drawer.querySelector('.drawer-wide-btn');
  if (!btn) return;
  const curW = drawer.style.width ? parseInt(drawer.style.width, 10) : 0;
  const isWide = curW >= 560;
  const flag = isWide ? '1' : '0';
  if (btn.dataset.wide === flag) return;
  btn.dataset.wide = flag;
  btn.textContent = isWide ? '还原' : '加宽';
  btn.setAttribute('aria-pressed', isWide ? 'true' : 'false');
}

function applyDrawerWidth(drawer, px, persist = false) {
  if (!drawer) return;
  const map = persist ? _loadDrawerWidths() : null;
  if (px == null) {
    drawer.style.width = '';
    if (map && drawer.id) {
      delete map[drawer.id];
      _saveDrawerWidths(map);
    }
  } else {
    const clamped = Math.max(DRAWER_MIN_W, Math.min(Math.round(px), drawerMaxW()));
    drawer.style.width = `${clamped}px`;
    if (map && drawer.id) {
      map[drawer.id] = clamped;
      _saveDrawerWidths(map);
    }
  }
  _syncDrawerWideBtn(drawer);
}

function initDrawerResizers() {
  const saved = _loadDrawerWidths();
  document.querySelectorAll('.drawer').forEach((drawer) => {
    if (drawer.querySelector(':scope > .drawer-resizer')) return;
    if (drawer.id && typeof saved[drawer.id] === 'number' && Number.isFinite(saved[drawer.id])) {
      applyDrawerWidth(drawer, saved[drawer.id], false);
    } else {
      _syncDrawerWideBtn(drawer);
    }
    const isLeft = drawer.classList.contains('drawer-left');
    const handle = document.createElement('div');
    handle.className = 'drawer-resizer';
    handle.setAttribute('role', 'separator');
    handle.setAttribute('aria-orientation', 'vertical');
    handle.tabIndex = 0;
    handle.title = '拖动边缘调整宽度（双击还原默认）';
    drawer.prepend(handle);

    let dragging = false;
    let startX = 0;
    let startW = 0;

    handle.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      dragging = true;
      startX = e.clientX;
      startW = Math.round(drawer.getBoundingClientRect().width) || 420;
      drawer.classList.add('resizing');
      document.body.classList.add('gs-resizing-drawer');
      try { handle.setPointerCapture(e.pointerId); } catch (err) {}
      e.preventDefault();
    });
    handle.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      const dx = e.clientX - startX;
      const nextW = isLeft ? (startW + dx) : (startW - dx);
      applyDrawerWidth(drawer, nextW, false);
    });
    const finishDrag = (e) => {
      if (!dragging) return;
      dragging = false;
      drawer.classList.remove('resizing');
      document.body.classList.remove('gs-resizing-drawer');
      try { handle.releasePointerCapture(e.pointerId); } catch (err) {}
      applyDrawerWidth(drawer, parseInt(drawer.style.width, 10) || startW, true);
    };
    handle.addEventListener('pointerup', finishDrag);
    handle.addEventListener('pointercancel', finishDrag);
    handle.addEventListener('dblclick', () => applyDrawerWidth(drawer, null, true));
    handle.addEventListener('keydown', (e) => {
      const step = e.shiftKey ? 100 : 40;
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        const curW = parseInt(drawer.style.width, 10) || Math.round(drawer.getBoundingClientRect().width) || 420;
        const delta = (e.key === 'ArrowRight' ? 1 : -1) * step * (isLeft ? 1 : -1);
        applyDrawerWidth(drawer, curW + delta, true);
        e.preventDefault();
      } else if (e.key === 'Home' || e.key === '0') {
        applyDrawerWidth(drawer, null, true);
        e.preventDefault();
      }
    });

    const wideBtn = drawer.querySelector('.drawer-wide-btn');
    if (wideBtn) {
      wideBtn.addEventListener('click', () => {
        const curW = drawer.style.width ? parseInt(drawer.style.width, 10) : 0;
        applyDrawerWidth(drawer, curW >= 560 ? null : drawerWideW(), true);
      });
    }
  });

  window.addEventListener('resize', () => {
    document.querySelectorAll('.drawer').forEach((drawer) => {
      if (!drawer.style.width) return;
      const curW = parseInt(drawer.style.width, 10);
      if (Number.isFinite(curW)) applyDrawerWidth(drawer, curW, false);
    });
  });
}

initDrawerResizers();

