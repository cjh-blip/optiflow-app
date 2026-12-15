// ── v0.14.0 断点续跑条 / 双模交接包 / SHA-256 资产核验卡 ──────────────────
function renderAssetCard(data) {
  const box = $('deliver-assets');
  if (!box) return;
  if (!data || !data.ok) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  const rev = esc(data.revision || 'V1');
  const mismatch = Boolean(data.quantity_mismatch || (data.evo_check?.verify?.code === 'QuantityMismatch'));
  const miss = Array.isArray(data.missing) ? data.missing : [];
  const complete = data.complete !== undefined ? Boolean(data.complete) : (!mismatch && !(data.warnings || []).length);
  const statusCls = complete ? 'ok' : 'warn';
  const statusTxt = mismatch ? '灯数不一致 (QuantityMismatch)' : (complete ? '资产已核对齐备' : `缺 ${miss.length || (data.warnings || []).length} 项`);
  const rows = [];
  if (data.manifest_sha256 && Array.isArray(data.manifest_sha256.files)) {
    data.manifest_sha256.files.forEach((f) => {
      rows.push([f.path || '—', f.bytes != null ? `${f.bytes} B` : '—', String(f.sha256 || '').slice(0, 12)]);
    });
  } else if (data.assets && typeof data.assets === 'object') {
    Object.entries(data.assets).forEach(([k, v]) => {
      if (v && typeof v === 'object') {
        rows.push([k, v.bytes != null ? `${v.bytes} B` : '—', String(v.sha256 || '').slice(0, 12)]);
      }
    });
  }
  const warnHtml = mismatch
    ? `<div class="asset-warn">${esc(data.evo_check?.verify?.summary || '回传 .evo 灯具数量与选灯方案不一致，请核对')}</div>`
    : ((data.warnings || []).length ? `<div class="asset-warn">${esc(data.warnings.join('；'))}</div>` : '');
  const tblHtml = rows.length
    ? `<table class="asset-tbl"><thead><tr><th>资产</th><th>大小</th><th>SHA-256</th></tr></thead><tbody>`
      + rows.slice(0, 12).map(([p, sz, h]) => `<tr><td>${esc(p)}</td><td>${esc(sz)}</td><td><code>${esc(h || '—')}</code></td></tr>`).join('')
      + `</tbody></table>`
    : '';
  box.innerHTML = `<div class="asset-head"><span class="rev-badge">${rev}</span>`
    + `<span class="asset-status ${statusCls}">${esc(statusTxt)}</span>`
    + `<span class="hint">${esc(data.run_id || '')}</span></div>${warnHtml}${tblHtml}`;
  box.hidden = false;
}

async function checkResumePlan(quiet = false) {
  const rid = LAST_RUN || RUN.job;
  if (!rid) {
    if (!quiet) hint($('act-hint'), '还没有运行记录（先解析或跑过一次）', 'warn');
    return null;
  }
  let r;
  try {
    r = await (await fetch('/api/workflows/' + encodeURIComponent(rid) + '/resume')).json();
  } catch {
    return null;
  }
  if (!r || !r.ok) {
    if (!quiet) hint($('act-hint'), why(r), 'warn');
    return null;
  }
  const bar = $('resume-bar');
  const detail = $('resume-detail');
  const skips = (r.skipped_steps || []).length;
  const pends = (r.pending_steps || []).length;
  const summaryTxt = `跳过 ${skips} 步 · 待续跑 ${pends} 步${r.next_step ? '（下一步：' + r.next_step + '）' : ''}`;
  if (bar) {
    if (r.can_resume && pends > 0) {
      $('resume-msg').textContent = `运行 ${rid} 可断点续跑：${summaryTxt}`;
      bar.hidden = false;
    } else {
      bar.hidden = true;
    }
  }
  if (detail && !quiet) {
    const lines = (r.steps || []).map((st) =>
      `<div>[${st.status === 'skip' ? '跳过' : '待跑'}] <b>${esc(st.id)}</b> — ${esc(st.evidence || '')}</div>`
    ).join('');
    detail.innerHTML = `<div><b>${esc(rid)}</b>（${esc(r.status || '')}）：${esc(summaryTxt)}</div>${lines}`;
    detail.hidden = false;
  }
  return r;
}

async function runArtifactResume() {
  const rid = LAST_RUN || RUN.job;
  if (!rid) return hint($('act-hint'), '先选或跑过一次运行，才能按产物续跑', 'warn');
  const ok = await askConfirm('按产物断点续跑', `将对 ${rid} 跳过已验证的磁盘产物步骤，仅重跑缺失/脏步骤。确认继续？`, '开始续跑');
  if (!ok) return;
  hint($('act-hint'), '正在按磁盘产物断点续跑…', 'busy');
  let r;
  try {
    r = await post('/workflows/' + encodeURIComponent(rid) + '/resume', { dry_run: false, allow_failed: true });
  } catch (e) {
    return hint($('act-hint'), '续跑异常：' + e.message, 'warn');
  }
  if (!r || !r.ok) return hint($('act-hint'), '续跑没做成：' + why(r), 'warn');
  if ($('resume-bar')) $('resume-bar').hidden = true;
  hint($('act-hint'), `断点续跑完成：跳过 ${(r.skipped_steps || []).length} 步，执行 ${(r.executed_steps || []).length} 步`, 'ok');
  checkResumePlan(true);
}

if ($('btn-resume-plan')) $('btn-resume-plan').onclick = () => checkResumePlan(false);
if ($('btn-resume-now')) $('btn-resume-now').onclick = () => runArtifactResume();

if ($('toggle-handoff')) {
  $('toggle-handoff').onclick = () => {
    setActiveStep(3);
    const panel = $('panel-handoff');
    if (!panel) return;
    panel.hidden = !panel.hidden;
    $('toggle-handoff').textContent = panel.hidden ? '双模交接包（导出 / 回传）' : '收起双模交接包';
  };
}

if ($('btn-handoff-export')) {
  $('btn-handoff-export').onclick = async () => {
    const rid = LAST_RUN || RUN.job;
    hint($('act-hint'), '正在导出标准交接包 ZIP…', 'busy');
    let r;
    try {
      r = await post('/handoff/export', { ...(rid ? { run_id: rid } : {}) });
    } catch (e) {
      return hint($('act-hint'), '交接导出异常：' + e.message, 'warn');
    }
    if (!r || !r.ok) return hint($('act-hint'), '交接导出失败：' + why(r), 'warn');
    if (r.run_id) LAST_RUN = r.run_id;
    const miss = r.missing || [];
    if ($('handoff-out')) {
      $('handoff-out').textContent = `已导出 ${(r.entries || []).length} 个文件${miss.length ? `（缺 ${miss.join('、')}）` : ''}：${r.zip_path}`;
    }
    hint($('act-hint'), `标准交接 ZIP 已导出（含 task.md）`, miss.length ? 'warn' : 'ok');
  };
}

if ($('btn-handoff-ingest')) {
  $('btn-handoff-ingest').onclick = async () => {
    const rid = LAST_RUN || RUN.job;
    const evo = ($('handoff-evo')?.value || '').trim();
    const pdf = ($('handoff-pdf')?.value || '').trim();
    if (!evo && !pdf) {
      return hint($('act-hint'), '先填入外部复算后的 .evo 或报告 PDF 路径', 'warn');
    }
    hint($('act-hint'), '正在核对外部回传成果 SHA-256…', 'busy');
    let r;
    try {
      r = await post('/handoff/ingest', {
        ...(rid ? { run_id: rid } : {}),
        ...(evo ? { evo } : {}),
        ...(pdf ? { pdf } : {}),
      });
    } catch (e) {
      return hint($('act-hint'), '入库异常：' + e.message, 'warn');
    }
    if (!r || !r.ok) return hint($('act-hint'), '回传入库失败：' + why(r), 'warn');
    if (r.run_id) LAST_RUN = r.run_id;
    renderAssetCard(r);
    if (r.report?.actual) {
      RES.real = r.report.actual;
      renderRes();
    }
    hint($('act-hint'),
      r.quantity_mismatch ? '外部成果已入库，但检测到灯具数量不一致 (QuantityMismatch)' : `外部成果已入库（${r.revision || 'V1'}）`,
      r.quantity_mismatch ? 'warn' : 'ok');
  };
}

// ── v0.15.0 单灯微调弹窗 + UGR 棒棒糖图 + 多方案并排对比看板 ─────────────────
async function runUgrSvg() {
  const payload = {
    limit: 19.0,
    ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
  };
  let r;
  try {
    r = await post('/photometry/ugr_svg', payload);
  } catch (e) {
    return hint($('act-hint'), 'UGR 图加载失败：' + e.message, 'warn');
  }
  if (!r || !r.ok || !r.svg) return hint($('act-hint'), why(r), 'warn');
  PHOTO_VIZ.ugrSvg = r.svg;
  setPlanView('ugr');
  hint($('act-hint'), r.measured_count ? `已展示 ${r.measured_count} 处 UGR 实测点` : '未检测到 DIALux UGR 观察点，显示空态（绝不估算）');
}

let TUNE_ITEMS = [];

async function openLampTuneModal() {
  if (!LAST_RUN && !LAST_IR) {
    hint($('act-hint'), '先在第 1 步完成「解析并核对」，再微调单灯参数', 'warn');
    setActiveStep(1);
    return;
  }
  const modal = $('lamp-tune-modal');
  const body = $('lamp-tune-body');
  if (!modal || !body) return;
  body.textContent = '读取灯位参数中…';
  modal.hidden = false;
  let r;
  try {
    r = await post('/lamps/tune', {
      action: 'list',
      ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
      ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    });
  } catch (e) {
    body.textContent = '读取失败：' + e.message;
    return;
  }
  if (!r || !r.ok) {
    body.textContent = '读取失败：' + why(r);
    return;
  }
  if (r.run_id && !LAST_RUN) LAST_RUN = r.run_id;
  TUNE_ITEMS = Array.isArray(r.luminaires) ? r.luminaires : [];
  if (!TUNE_ITEMS.length) {
    body.textContent = '当前 IR 中没有可微调的灯位。';
    return;
  }
  const rows = TUNE_ITEMS.map((m, i) => `<tr>
    <td>#${i + 1}${m.overridden ? ' *' : ''}</td>
    <td><input class="tune-in wide" data-idx="${m.index}" data-field="model" value="${esc(m.model || '')}"></td>
    <td><input class="tune-in" type="number" step="0.05" data-idx="${m.index}" data-field="x" value="${rnum(m.x, 3)}"></td>
    <td><input class="tune-in" type="number" step="0.05" data-idx="${m.index}" data-field="y" value="${rnum(m.y, 3)}"></td>
    <td><input class="tune-in" type="number" step="0.05" data-idx="${m.index}" data-field="z" value="${rnum(m.z, 2)}"></td>
    <td><input class="tune-in" type="number" step="15" data-idx="${m.index}" data-field="c0_deg" value="${rnum(m.c0_deg || 0, 1)}"></td>
    <td><input class="tune-in" type="number" step="5" min="-90" max="90" data-idx="${m.index}" data-field="tilt_deg" value="${rnum(m.tilt_deg || 0, 1)}"></td>
    <td><input class="tune-in" type="number" step="0.05" min="0" max="1" data-idx="${m.index}" data-field="dimming" value="${rnum(m.dimming ?? 1, 2)}"></td>
    <td><input class="tune-in wide" data-idx="${m.index}" data-field="group_id" value="${esc(m.group_id || '')}"></td>
  </tr>`).join('');
  body.innerHTML = `<table class="tune-tbl"><thead><tr>
    <th>#</th><th>型号</th><th>X (m)</th><th>Y (m)</th><th>Z (m)</th><th>C0 (°)</th><th>倾角 (°)</th><th>调光</th><th>分组</th>
  </tr></thead><tbody>${rows}</tbody></table>`;
}

async function saveLampTune() {
  const body = $('lamp-tune-body');
  if (!body || !TUNE_ITEMS.length) return;
  const byIdx = {};
  body.querySelectorAll('input[data-idx]').forEach((inp) => {
    const idx = Number(inp.dataset.idx);
    const fld = inp.dataset.field;
    if (!byIdx[idx]) byIdx[idx] = { index: idx };
    byIdx[idx][fld] = inp.type === 'number' ? Number(inp.value) : inp.value.trim();
  });
  hint($('act-hint'), '正在保存单灯微调…', 'busy');
  let r;
  try {
    r = await post('/lamps/tune', {
      action: 'save',
      overrides: Object.values(byIdx),
      ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
      ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    });
  } catch (e) {
    return hint($('act-hint'), '微调保存异常：' + e.message, 'warn');
  }
  if (!r || !r.ok) return hint($('act-hint'), '微调保存失败：' + why(r), 'warn');
  if ($('lamp-tune-modal')) $('lamp-tune-modal').hidden = true;
  PHOTO_VIZ.isoluxBeforeSvg = '';
  PHOTO_VIZ.c0Svg = '';
  await runPhotometryEval('isolux');
  hint($('act-hint'), `已保存 ${r.overrides_count} 盏单灯微调并刷新离线光度预览`, 'ok');
}

async function resetLampTune() {
  let r;
  try {
    r = await post('/lamps/tune', {
      action: 'reset',
      ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
      ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    });
  } catch (e) {
    return hint($('act-hint'), '重置失败：' + e.message, 'warn');
  }
  if (!r || !r.ok) return hint($('act-hint'), why(r), 'warn');
  await openLampTuneModal();
  hint($('act-hint'), '已清除单灯微调，恢复分组默认值', 'ok');
}

if ($('btn-lamp-tune')) $('btn-lamp-tune').onclick = () => openLampTuneModal();
if ($('lamp-tune-close')) $('lamp-tune-close').onclick = () => { if ($('lamp-tune-modal')) $('lamp-tune-modal').hidden = true; };
if ($('lamp-tune-save')) $('lamp-tune-save').onclick = () => saveLampTune();
if ($('lamp-tune-reset')) $('lamp-tune-reset').onclick = () => resetLampTune();

const COMPARE_VARIANTS = [];

function updateCompareCount(countOverride) {
  const n = (typeof countOverride === 'number' && Number.isFinite(countOverride))
    ? countOverride
    : COMPARE_VARIANTS.length;
  const el = $('compare-count');
  if (el) {
    el.dataset.count = String(n);
    el.textContent = `已保存 ${n} 个对比方案（至少 2 个可并排对比）`;
  }
}

function saveCurrentVariant() {
  const n = COMPARE_VARIANTS.length + 1;
  let added = 0;
  if (PHOTO_VIZ.dimming && PHOTO_VIZ.dimming.after) {
    const bef = PHOTO_VIZ.dimming.before || {};
    const aft = PHOTO_VIZ.dimming.after || {};
    COMPARE_VARIANTS.push({
      label: `方案 ${n} · DALI调光`,
      source_track: 'predicted',
      avg_lx: aft.predicted_avg_lx,
      u0: aft.predicted_u0,
      installed_lpd_w_m2: bef.installed_lpd_w_m2,
      dimmed_lpd_w_m2: aft.dimmed_lpd_w_m2,
      installed_power_w: bef.installed_power_w,
      dimmed_power_w: aft.dimmed_power_w,
      luminaire_count: PHOTO_VIZ.dimming.luminaire_count,
    });
    added += 1;
  } else if (PHOTO_VIZ.eval && PHOTO_VIZ.eval.predicted_avg_lx != null) {
    const ev = PHOTO_VIZ.eval;
    COMPARE_VARIANTS.push({
      label: `方案 ${n} · 预估直算`,
      source_track: 'predicted',
      avg_lx: ev.predicted_avg_lx,
      u0: ev.predicted_u0,
      installed_lpd_w_m2: ev.predicted_lpd_w_m2,
      installed_power_w: ev.predicted_installed_power_w,
      luminaire_count: ev.luminaire_count,
    });
    added += 1;
  } else if (RES.est && RES.est.available !== false && RES.est.e_avg != null) {
    COMPARE_VARIANTS.push({
      label: `方案 ${n} · 预估直算`,
      source_track: 'predicted',
      avg_lx: RES.est.e_avg,
      u0: RES.est.u0,
    });
    added += 1;
  }
  const rm = (RES.real && RES.real.metrics) || {};
  const realAvg = rm.e_avg?.value ?? RES.real?.e_avg;
  if (realAvg != null) {
    COMPARE_VARIANTS.push({
      label: `方案 ${COMPARE_VARIANTS.length + 1} · DIALux 实测`,
      source_track: 'measured',
      avg_lx: realAvg,
      u0: rm.u0?.value ?? RES.real?.u0,
      ugr_max: rm.ugr?.value ?? RES.real?.ugr,
      installed_lpd_w_m2: rm.lpd?.value ?? RES.real?.lpd,
    });
    added += 1;
  }
  if (!added) {
    updateCompareCount();
    return hint($('act-hint'), '先运行「估算热力图」「DALI 调光优化」或抽取 PDF 实测后再加入对比', 'warn');
  }
  updateCompareCount();
  if ($('panel-compare')) $('panel-compare').hidden = false;
  if ($('toggle-compare')) $('toggle-compare').textContent = '收起多方案对比';
  hint($('act-hint'), `已加入对比列表（共 ${COMPARE_VARIANTS.length} 个方案）`, 'ok');
  runCompareVariants();
}

async function runCompareVariants() {
  const body = $('compare-body');
  updateCompareCount();
  if (!body) return;
  if (COMPARE_VARIANTS.length < 2) {
    const single = COMPARE_VARIANTS.length === 1
      ? `<p class="hint">当前已存 1 个：${esc(COMPARE_VARIANTS[0].label)}（Ē=${COMPARE_VARIANTS[0].avg_lx != null ? rnum(COMPARE_VARIANTS[0].avg_lx, 1) + ' lx' : '—'}）</p>`
      : '';
    body.innerHTML = `${single}<p class="hint">至少需要保存 2 个方案才能并排对比：可在第 3 步热力图/调光面板点击「加入对比方案」。</p>`;
    return;
  }
  let r;
  try {
    r = await post('/compare', {
      variants: COMPARE_VARIANTS,
      ...(LAST_RUN ? { run_id: LAST_RUN } : {}),
    });
  } catch (e) {
    body.textContent = '对比失败：' + e.message;
    return;
  }
  if (!r || !r.ok) {
    body.textContent = '对比失败：' + why(r);
    return;
  }
  const rows = Array.isArray(r.variants) ? r.variants : [];
  updateCompareCount(rows.length);
  const warnHtml = r.warning ? `<div class="compare-warn">${esc(r.warning)}</div>` : '';
  const trs = rows.map((v) => {
    const trk = v.source_track === 'measured' ? '实测轨' : '预估轨';
    const lpd = v.dimmed_lpd_w_m2 ?? v.installed_lpd_w_m2;
    const pwr = v.dimmed_power_w ?? v.installed_power_w;
    const sav = v.is_baseline ? '基准' : (v.power_saving_pct != null ? `${rnum(v.power_saving_pct, 1)}%` : '—');
    return `<tr>
      <td>${esc(v.label)}</td><td>${esc(trk)}</td>
      <td>${v.avg_lx != null ? rnum(v.avg_lx, 1) + ' lx' : '—'}</td>
      <td>${v.u0 != null ? rnum(v.u0, 3) : '—'}</td>
      <td>${v.ugr_max != null ? rnum(v.ugr_max, 1) : '—'}</td>
      <td>${lpd != null ? rnum(lpd, 2) + ' W/m²' : '—'}</td>
      <td>${pwr != null ? rnum(pwr, 0) + ' W' : '—'}</td>
      <td>${v.delta_avg_lx != null ? rnum(v.delta_avg_lx, 1) + ' lx' : '—'}</td>
      <td>${v.delta_u0 != null ? rnum(v.delta_u0, 3) : '—'}</td>
      <td>${esc(sav)}</td>
    </tr>`;
  }).join('');
  body.innerHTML = `${warnHtml}<table class="compare-tbl"><thead><tr>
    <th>方案</th><th>口径轨</th><th>平均照度</th><th>U₀</th><th>UGR</th><th>运行 LPD</th><th>运行功率</th><th>ΔĒ</th><th>ΔU₀</th><th>节能比</th>
  </tr></thead><tbody>${trs}</tbody></table>`;
}

if ($('toggle-compare')) {
  $('toggle-compare').onclick = () => {
    setActiveStep(3);
    const panel = $('panel-compare');
    if (!panel) return;
    panel.hidden = !panel.hidden;
    $('toggle-compare').textContent = panel.hidden ? '多方案指标对比' : '收起多方案对比';
    updateCompareCount();
    if (!panel.hidden) runCompareVariants();
  };
}
if ($('btn-save-variant')) $('btn-save-variant').onclick = () => saveCurrentVariant();
if ($('btn-compare-run')) $('btn-compare-run').onclick = () => runCompareVariants();
if ($('btn-compare-clear')) {
  $('btn-compare-clear').onclick = () => {
    COMPARE_VARIANTS.length = 0;
    updateCompareCount();
    if ($('compare-body')) $('compare-body').innerHTML = '';
  };
}
updateCompareCount();

