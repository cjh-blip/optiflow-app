// ── 协作外壳抽屉：SSE 实时流 + 分槽位提案队列（rN 乐观锁 / Undo）+ 动态 AI 接入调试 ──
(function initCollabDrawer() {
  let sseSource = null;
  let aiConnectCache = null;

  function collabFetch(url, opts) {
    const o = Object.assign({}, opts || {});
    const hdrs = Object.assign({}, o.headers || {});
    if (window.__OPTIFLOW_HUMAN_TOKEN__) {
      hdrs['X-OptiFlow-Human-Token'] = window.__OPTIFLOW_HUMAN_TOKEN__;
    }
    o.headers = hdrs;
    return fetch(url, o);
  }

  function setSseBadge(text, ok) {
    const el = $('collab-sse-status');
    if (!el) return;
    el.textContent = text;
    el.style.color = ok ? 'var(--ok, #1a7f4b)' : '';
  }

  function appendSseLine(evType, rawData) {
    const log = $('collab-sse-log');
    if (!log) return;
    const ts = new Date().toTimeString().slice(0, 8);
    const line = `[${ts}] ${evType}: ${rawData}\n`;
    log.textContent = (log.textContent || '') + line;
    if (log.textContent.length > 24000) {
      log.textContent = log.textContent.slice(-18000);
    }
    log.scrollTop = log.scrollHeight;
  }

  function ensureSseConnected() {
    if (sseSource || typeof EventSource === 'undefined') return;
    try {
      sseSource = new EventSource('/api/events');
      sseSource.onopen = () => setSseBadge('SSE 已连接', true);
      sseSource.onerror = () => setSseBadge('SSE 重连中', false);
      const handle = (ev) => {
        const type = ev.type || 'message';
        appendSseLine(type, ev.data || '');
        if (type.startsWith('proposal.')) refreshProposals();
      };
      sseSource.onmessage = handle;
      [
        'proposal.created', 'proposal.accepted', 'proposal.rejected', 'proposal.undone',
        'workflow.created', 'workflow.stage', 'workflow.status', 'workflow.receipt',
        'job.submitted', 'job.completed', 'job.cancelled',
      ].forEach((name) => sseSource.addEventListener(name, handle));
    } catch (e) {
      setSseBadge('SSE 不可用', false);
    }
  }

  function renderDiffRows(diff) {
    if (!Array.isArray(diff) || !diff.length) return '';
    const rows = diff.map((d) =>
      `<div>${esc(d.label || d.field || '')}: ${esc(d.before)} → <b>${esc(d.after)}</b></div>`
    ).join('');
    return `<div class="hint" style="margin-top:4px">${rows}</div>`;
  }

  function renderAssetsLinks(assets, runId) {
    if (!Array.isArray(assets) || !assets.length || !runId) return '';
    return '<div class="wb-acts" style="margin-top:4px">' + assets.map((a) => {
      const key = typeof a === 'string' ? a : (a.key || '');
      if (!key) return '';
      return `<a class="btn sm" target="_blank" rel="noopener" href="/api/runs/${encodeURIComponent(runId)}/assets/${encodeURIComponent(key)}">${esc(key)}</a>`;
    }).join('') + '</div>';
  }

  async function refreshProposals() {
    const listBox = $('collab-proposal-list');
    const slotsBar = $('collab-slots-bar');
    if (!listBox) return;
    let data;
    try {
      const resp = await collabFetch('/api/proposals');
      data = await resp.json();
    } catch (e) {
      listBox.textContent = '读取提案失败：' + e.message;
      return;
    }
    const slots = data.slots || [];
    if (slotsBar) {
      if (!slots.length) {
        slotsBar.innerHTML = '';
      } else {
        slotsBar.innerHTML = slots.map((s) => {
          const canUndo = Array.isArray(s.history) && s.history.length > 0;
          return `<span class="badge">${esc(s.slot_key)} · ${esc(s.rev_label || ('r' + s.rev))}</span>`
            + (canUndo ? `<button class="btn sm collab-undo-btn" data-slot="${esc(s.slot_key)}" type="button">撤销 ${esc(s.slot_key)}</button>` : '');
        }).join('');
        slotsBar.querySelectorAll('.collab-undo-btn').forEach((btn) => {
          btn.onclick = async () => {
            const resp = await collabFetch('/api/proposals/undo', {
              method: 'POST',
              headers: { 'content-type': 'application/json' },
              body: JSON.stringify({ slot_key: btn.dataset.slot }),
            });
            const res = await resp.json();
            if (!resp.ok) alert(res.error || ('HTTP ' + resp.status));
            refreshProposals();
          };
        });
      }
    }
    const props = data.proposals || [];
    if (!props.length) {
      listBox.innerHTML = '<p class="hint">暂无提案。</p>';
      return;
    }
    listBox.innerHTML = props.map((p) => {
      const isPending = p.status === 'pending';
      const patchText = p.patch ? esc(JSON.stringify(p.patch)) : '';
      return `<div class="wb-item">`
        + `<div class="wb-top"><b>${esc(p.title || p.proposal_id)}</b><span class="badge">${esc(p.status)}</span></div>`
        + `<div class="hint">${esc(p.slot_key)} · base ${esc(p.base_rev_label || ('r' + p.base_rev))} · ${esc(p.source || 'ai')}</div>`
        + (p.summary ? `<div>${esc(p.summary)}</div>` : '')
        + (patchText ? `<pre style="margin:4px 0;white-space:pre-wrap">${patchText}</pre>` : '')
        + renderDiffRows(p.diff)
        + renderAssetsLinks(p.assets, p.run_id)
        + (isPending
          ? `<div class="wb-acts" style="margin-top:6px">`
            + `<button class="btn sm primary collab-acc-btn" data-pid="${esc(p.proposal_id)}" data-rev="${esc(p.base_rev)}" type="button">采用</button>`
            + `<button class="btn sm collab-rej-btn" data-pid="${esc(p.proposal_id)}" type="button">拒绝</button>`
            + `</div>`
          : '')
        + `</div>`;
    }).join('');
    listBox.querySelectorAll('.collab-acc-btn').forEach((btn) => {
      btn.onclick = async () => {
        const resp = await collabFetch(`/api/proposals/${encodeURIComponent(btn.dataset.pid)}/accept`, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ expected_base_rev: Number(btn.dataset.rev) }),
        });
        const res = await resp.json();
        if (!resp.ok) alert((res.code ? `[${res.code}] ` : '') + (res.error || ('HTTP ' + resp.status)));
        refreshProposals();
      };
    });
    listBox.querySelectorAll('.collab-rej-btn').forEach((btn) => {
      btn.onclick = async () => {
        const resp = await collabFetch(`/api/proposals/${encodeURIComponent(btn.dataset.pid)}/reject`, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({}),
        });
        const res = await resp.json();
        if (!resp.ok) alert(res.error || ('HTTP ' + resp.status));
        refreshProposals();
      };
    });
  }

  function renderToolList() {
    const box = $('collab-tool-list');
    if (!box || !aiConnectCache) return;
    const kw = ($('collab-tool-search')?.value || '').trim().toLowerCase();
    const tools = ((aiConnectCache.catalog && aiConnectCache.catalog.tools) || []).filter((t) => {
      if (!kw) return true;
      return `${t.name} ${t.description || ''} ${t.group || ''}`.toLowerCase().includes(kw);
    });
    if (!tools.length) {
      box.innerHTML = '<p class="hint">无匹配工具。</p>';
      return;
    }
    box.innerHTML = tools.map((t) => {
      const badge = t.read_only ? '只读' : '需人类审批';
      return `<div class="wb-item">`
        + `<div class="wb-top"><b>${esc(t.name)}</b><span class="badge">${esc(badge)}</span></div>`
        + `<div class="hint">${esc(t.description || '')}</div>`
        + `<div class="wb-acts"><button class="btn sm collab-pick-cmd" data-cmd="${esc(t.name)}" type="button">填入测试</button></div>`
        + `</div>`;
    }).join('');
    box.querySelectorAll('.collab-pick-cmd').forEach((btn) => {
      btn.onclick = () => {
        if ($('collab-cmd-id')) $('collab-cmd-id').value = btn.dataset.cmd;
      };
    });
  }

  async function refreshAiConnect() {
    const mcpBox = $('collab-mcp-json');
    if (!mcpBox) return;
    let data;
    try {
      const resp = await collabFetch('/api/ai-connect');
      data = await resp.json();
    } catch (e) {
      mcpBox.textContent = '读取 AI 接入信息失败：' + e.message;
      return;
    }
    aiConnectCache = data;
    mcpBox.textContent = JSON.stringify(data.mcp_config || {}, null, 2);
    if ($('collab-cli-examples')) {
      const ex = data.cli_examples || {};
      $('collab-cli-examples').textContent = Object.keys(ex).map((k) => `${k}: ${ex[k]}`).join('\n');
    }
    if ($('collab-skill-md')) $('collab-skill-md').textContent = data.skill_md || '';
    renderToolList();
  }

  function switchCollabTab(pane) {
    document.querySelectorAll('#collab-drawer .drawer-tabs button').forEach((b) => {
      b.classList.toggle('on', b.dataset.pane === pane);
    });
    if ($('collab-pane-stream')) $('collab-pane-stream').hidden = pane !== 'stream';
    if ($('collab-pane-connect')) $('collab-pane-connect').hidden = pane !== 'connect';
    if (pane === 'connect' && !aiConnectCache) refreshAiConnect();
  }

  function openCollabDrawer(forceOpen) {
    const d = $('collab-drawer');
    if (!d) return;
    const open = typeof forceOpen === 'boolean' ? forceOpen : d.hidden;
    if (open) {
      if ($('gs-settings-drawer')) $('gs-settings-drawer').hidden = true;
      if ($('ai-drawer')) $('ai-drawer').hidden = true;
      if ($('meta-drawer')) $('meta-drawer').hidden = true;
      ensureSseConnected();
      refreshProposals();
    }
    d.hidden = !open;
  }

  if ($('settings-open-collab')) $('settings-open-collab').onclick = () => openCollabDrawer(true);
  if ($('collab-close')) $('collab-close').onclick = () => openCollabDrawer(false);
  document.querySelectorAll('#collab-drawer .drawer-tabs button').forEach((b) => {
    b.addEventListener('click', () => switchCollabTab(b.dataset.pane));
  });
  if ($('collab-prop-refresh')) $('collab-prop-refresh').onclick = refreshProposals;
  if ($('collab-sse-clear')) $('collab-sse-clear').onclick = () => { if ($('collab-sse-log')) $('collab-sse-log').textContent = ''; };
  if ($('collab-connect-refresh')) $('collab-connect-refresh').onclick = refreshAiConnect;
  if ($('collab-tool-search')) $('collab-tool-search').addEventListener('input', renderToolList);
  if ($('collab-mcp-copy')) {
    $('collab-mcp-copy').onclick = async () => {
      const txt = ($('collab-mcp-json') && $('collab-mcp-json').textContent) || '';
      try {
        await navigator.clipboard.writeText(txt);
        $('collab-mcp-copy').textContent = '已复制';
        setTimeout(() => { if ($('collab-mcp-copy')) $('collab-mcp-copy').textContent = '复制 MCP 配置'; }, 1200);
      } catch (e) {
        alert('复制失败，请手动复制');
      }
    };
  }
  if ($('collab-cmd-run')) {
    $('collab-cmd-run').onclick = async () => {
      const outEl = $('collab-cmd-out');
      const cmdId = ($('collab-cmd-id')?.value || '').trim();
      let params = {};
      try {
        params = JSON.parse(($('collab-cmd-params')?.value || '{}').trim() || '{}');
      } catch (e) {
        if (outEl) outEl.textContent = '参数 JSON 解析失败：' + e.message;
        return;
      }
      if (outEl) outEl.textContent = '调用中…';
      try {
        const resp = await collabFetch('/api/commands/call', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ command: cmdId, params }),
        });
        const res = await resp.json();
        if (outEl) outEl.textContent = `HTTP ${resp.status}\n` + JSON.stringify(res, null, 2);
      } catch (e) {
        if (outEl) outEl.textContent = '调用失败：' + e.message;
      }
    };
  }
})();
