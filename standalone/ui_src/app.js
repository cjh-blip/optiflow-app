
// 壳注入 window.__GS_TOKEN（每次启动随机生成）；浏览器直开（开发态）没有它，后端也不校验。
// 包一层 fetch 自动带 Bearer，页面里其余代码不用关心鉴权。
const GS_TOKEN = window.__GS_TOKEN || '';
if (GS_TOKEN) {
  const _rawFetch = window.fetch.bind(window);
  window.fetch = (u, o) => {
    o = Object.assign({}, o || {});
    o.headers = Object.assign({}, o.headers || {}, { authorization: 'Bearer ' + GS_TOKEN });
    return _rawFetch(u, o);
  };
}
const $ = (id) => document.getElementById(id);
const hint = (el, t, k = '') => { el.textContent = t || ''; el.dataset.kind = k; };
// 页头副标题＝「现在该做什么」。只写真实回执里的数，不按点过哪些按钮推算。
const setStatus = (t, tip = '') => {
  const el = $('status');
  el.textContent = t || '';
  el.title = tip || t || '';
};

// ── 记住上次输入（零摩擦区）：路径与常用参数存本机，下次打开直接恢复 ──
// 只存值、不校验存在性；文件不在了，解析会给出明确错误，不假装成功。
const STORE_KEY = 'gs.inputs.v1';
const INPUT_IDS = ['dxf', 'dxf-lum', 'pdf', 'ceil', 'flux', 'target'];
const saveInputs = () => {
  try {
    const o = {};
    INPUT_IDS.forEach((id) => { if ($(id)) o[id] = $(id).value; });
    localStorage.setItem(STORE_KEY, JSON.stringify(o));
  } catch (e) { /* 隐私模式/配额满：不挡主流程 */ }
};
const loadInputs = () => {
  try {
    const o = JSON.parse(localStorage.getItem(STORE_KEY) || '{}');
    let n = 0;
    INPUT_IDS.forEach((id) => {
      if ($(id) && o[id] !== undefined && o[id] !== '') { $(id).value = o[id]; n++; }
    });
    if (n) hint($('act-hint'), '已恢复上次的路径与参数；换图直接改，点「清空输入」重来');
  } catch (e) { /* 坏数据就当没存过 */ }
};
INPUT_IDS.forEach((id) => {
  const el = $(id);
  if (el) el.addEventListener('change', saveInputs);
});
// 底部工程名：就是用户选的布局图文件名，不做额外猜测。
function syncProject() {
  const v = ($('dxf') && $('dxf').value.trim()) || '';
  const name = v.split(/[\\/]/).pop() || '未选图纸';
  $('sb-project').textContent = name;
  $('sb-project').title = v || '未选图纸';
}
function syncWelcome() {
  const wb = $('welcome-bar');
  if (!wb) return;
  wb.hidden = Boolean(($('dxf') && $('dxf').value.trim()) || '');
}
$('dxf').addEventListener('change', () => { syncProject(); syncWelcome(); });
$('dxf').addEventListener('input', () => { syncProject(); syncWelcome(); });
syncProject();
loadInputs();
syncWelcome();

// ── 通用确认框：只给高风险/不可逆动作加阻力 ──
// 默认兜底：askConfirm 未调用时，取消/确认也能关框，避免空框卡住界面。
$('confirm-no').onclick = () => { $('confirm').hidden = true; };
$('confirm-yes').onclick = () => { $('confirm').hidden = true; };
const askConfirm = (title, body, yesLabel = '继续') => new Promise((resolve) => {
  $('confirm-title').textContent = title;
  $('confirm-body').textContent = body;
  $('confirm-yes').textContent = yesLabel;
  const box = $('confirm');
  box.hidden = false;
  const done = (v) => {
    box.hidden = true;
    $('confirm-yes').onclick = null;
    $('confirm-no').onclick = null;
    resolve(v);
  };
  $('confirm-yes').onclick = () => done(true);
  $('confirm-no').onclick = () => done(false);
  $('confirm-no').focus();
});
const out = (html) => { const el = $('out-links'); el.innerHTML = html || ''; el.hidden = !el.textContent.trim(); };
// 产物路径 → /file/ 链接。旧口径在 work/ 下只给文件名；新口径是 runs/<id>/artifacts/，
// 路径里带 runs/ 就原样带上（后端只认 work/ 与 runs/ 两棵树）。别再把新路径压成文件名。
const fileUrl = (p) => {
  const s = String(p || '').replace(/\\/g, '/');
  const i = s.indexOf('/runs/');
  return i >= 0 ? '/file/' + s.slice(i + 1) : '/file/' + s.split('/').pop();
};
// 后端已给结构化错误：`error_code` 给程序判分支、`hint` 给用户看下一步（app.py:_fail）。
// 界面只读 hint，不再拿正则去翻译后端中文——那张表本来就是「八条债」里的一条，
// 后端一改词就失效，而且永远补不齐。
const why = (r) => {
  const o = (r && typeof r === 'object') ? r : { error: r };
  return String(o.hint || '').trim() || String(o.error || '').trim()
    || '操作没有完成，后端没给原因';
};
const body = () => ({ dxf: $('dxf').value.trim(), dxf_lum: $('dxf-lum').value.trim() || null,
                      ceil_h: $('ceil').value.trim() === '' ? null : Number($('ceil').value),
                      pdf: $('pdf').value.trim() || null });
async function post(p, b) {
  let r;
  try {
    r = await fetch('/api' + p, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(b) });
  } catch (e) {
    // 连不上本地服务（服务停了 / 窗口被关 / 端口不对）
    throw new Error('连不上本地服务——服务可能已停止。请回到那个黑色窗口确认它还开着；若已关闭，重新双击「_启动光枢.bat」，然后用它给的地址打开页面。');
  }
  try { return await r.json(); } catch { return { ok: false, error: 'HTTP ' + r.status }; }
}

// ── 照度结果：预估 / 实测两轨，缺就写「缺」 ───────────────────────────
// 后端 `_report_split()` 已经把两轨分开：
//   estimate {available, source, e_avg…}   —— 只认清单里登记过的 details.estimate
//   actual   {available, metrics{}, missing[{key,label,why}]}
// 三种状态必须分开表达，混了就回到「报告不显示数据」的老路：
//   还没跑   →「—」
//   跑了但缺 →「缺」（悬停给 why）
//   有数     → 数字 + 单位
const RES = { est: null, real: null, crit: null };
let SUM = null;                                    // 最近一次解析的摘要，供「复制」用
const rnum = (v, d = 1) => {
  const n = Number(v);
  if (v === null || v === undefined || v === '' || !Number.isFinite(n)) return null;
  return Number.isInteger(n) ? String(n) : n.toFixed(d);
};
// 六项指标 key → 判据表 metric；达标标记只做显示，不拦任何流程
const RULE_OF = { e_avg: 'illuminance_avg', u0: 'uniformity_u0', ugr: 'ugr', ra: 'ra', lpd: 'lpd_target' };
const judgeMark = (k, v) => {
  const c = (RES.crit || {})[RULE_OF[k]];
  if (!c || v == null || c.value == null || c.op == null) return '';
  const ok = (c.op === '>=' || c.op === '≥') ? v >= c.value : v <= c.value;
  return `<em class="mark ${ok ? 'ok' : 'bad'}" title="判据：${esc(c.clause_text || '')}">${ok ? '✓' : '✗'}</em>`;
};
const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const resCell = (label, v, unit, mark = '') => (v == null
  ? `<span class="na">${label} —</span>`
  : `<span>${label} <b>${v}</b><i>${unit || ''}</i>${mark}</span>`);
// 「缺」不是 0、也不是留白：说明白是哪一个数没拿到、为什么没拿到。
const missCell = (label, whyText) =>
  `<span class="na miss" title="${esc(whyText || '报告里没有这个数')}">${label} 缺</span>`;

function renderRes() {
  // 预估
  if (!RES.est) {
    $('res-est').innerHTML = '<span class="na">跑流水线后出数</span>';
  } else if (RES.est.available === false) {
    $('res-est').innerHTML = `<span class="na" title="${esc(RES.est.reason || '')}">这次没有预估</span>`;
  } else {
    $('res-est').innerHTML = [
      resCell('Ē', rnum(RES.est.e_avg), 'lx'),
      resCell('E_min', rnum(RES.est.e_min), 'lx'),
      resCell('U₀', rnum(RES.est.u0, 3), ''),
    ].join('');
  }
  // 实测
  if (!RES.real) {
    $('res-real').innerHTML = '<span class="na">取了 PDF 后出数</span>';
  } else {
    const m = RES.real.metrics || {};
    const miss = RES.real.missing || [];
    const whyOf = (k) => { const x = miss.find((i) => i.key === k); return x ? x.why : ''; };
    const cell = (k, label, d, unit) => (m[k]
      ? resCell(label, rnum(m[k].value, d), m[k].unit != null ? m[k].unit : unit, judgeMark(k, m[k].value))
      : missCell(label, whyOf(k)));
    $('res-real').innerHTML = [
      cell('e_avg', 'Ē', 0, 'lx'), cell('u0', 'U₀', 2, ''),
      cell('lpd', 'LPD', 2, 'W/m²'), cell('ugr', 'UGR', 1, ''),
    ].join('') + (() => {
      // 次一级的数降成一行小字：它们影响观感与合规，但不是"够不够亮"的判据。
      const have = [
        m.e_min ? `E_min ${rnum(m.e_min.value, 0)}` : '',
        m.ra ? `Ra ${rnum(m.ra.value, 0)}` : '',
        m.cct ? `${rnum(m.cct.value, 0)} K` : '',
      ].filter(Boolean).join(' · ');
      // 缺的项也要在界面上列出来。只写在 hint 里不够——hint 会被下一次点击冲掉。
      // 缺项只报个数，名称与原因进 title：一行放不下六个指标的全名，挤成两行更难看。
      const lack = miss.length ? `缺 ${miss.length} 项` : '';
      const extra = [have, lack].filter(Boolean).join('　｜　');
      const tip = miss.map((x) => `${x.label}：${x.why}`).join('\n');
      return extra ? `<span class="res-extra" title="${esc(tip)}">${esc(extra)}</span>` : '';
    })();
  }
  // 偏差徽章：只在两轨都有平均照度时出现；实测为分母，差值带符号与百分比。
  // 不染色、不判达标 —— 它只回答「算法预估离实测差多少」，不是另一个判据。
  const delta = $('res-delta');
  const ea = RES.est && Number(RES.est.e_avg);
  const ra = RES.real && RES.real.metrics && RES.real.metrics.e_avg && Number(RES.real.metrics.e_avg.value);
  if (Number.isFinite(ea) && Number.isFinite(ra) && ra !== 0) {
    const d = ea - ra;
    const pct = (d / ra) * 100;
    delta.textContent = `偏差 ${d >= 0 ? '+' : ''}${d.toFixed(0)} lx / ${pct >= 0 ? '+' : ''}${pct.toFixed(1)}%`;
    delta.title = `算法预估 ${ea.toFixed(1)} lx，DIALux 实测 ${ra.toFixed(1)} lx；差值＝预估−实测`;
    delta.hidden = false;
  } else {
    delta.hidden = true;
    delta.textContent = '';
  }
  const b = $('res-badge');
  if (RES.real && RES.real.available) { b.textContent = '含实测'; b.dataset.kind = 'ok'; }
  else if (RES.real) { b.textContent = '实测缺项'; b.dataset.kind = 'est'; }
  else if (RES.est) { b.textContent = '仅预估'; b.dataset.kind = 'est'; }
  else { b.textContent = '未跑'; b.dataset.kind = ''; }
}
// ── 六步轨道：只读 manifest_stage，绝不读 stage ───────────────────────
// 两个字段的区别（`_run_snapshot` 里能看全）：
//   stage          —— 跑动中是"当前步骤名"（plan / export / real），终态被覆写成
//                     done / failed / cancelled / interrupted；
//   manifest_stage —— 七阶段 queued→parsed→confirmed→selected→inputs_ready→
//                     real_results→delivered。
// 拿 stage 画轨道，跑到一半会显示成「认图」，跑完显示成「已完成」，判据全错。
const RAIL_DONE = { queued: -1, parsed: 1, confirmed: 1, selected: 2,
                    inputs_ready: 3, real_results: 4, delivered: 5 };
// 五步工作台主航道 ↔ 七阶段：01 图纸与空间 / 02 选灯与调光 / 03 生成与交接 / 04 真机复算 / 05 验收与交付。
const RAIL = { done: -1, now: 0, realOk: null };

function renderRail() {
  const lis = $('rail').children;
  for (let i = 0; i < lis.length; i++) {
    const k = i + 1;
    const li = lis[i];
    const name = li.dataset.name || (li.dataset.name = li.textContent.trim());
    let cls = '';
    let tail = '';
    if (RAIL.done >= k) cls = 'done';
    else if (RAIL.now === k) cls = 'now';
    // 第 4 格是唯一靠"另一个软件在场"的步骤：DIALux 没运行时如实标出来，
    // 但不拦着点按钮——点了会拿到真机回执里的错，比灰着不解释好。
    if (k === 4 && RAIL.realOk === false && cls !== 'done') {
      cls = 'blocked';
      tail = '<span class="why">未运行</span>';
    }
    li.className = cls;
    li.innerHTML = esc(name) + tail;
  }
  const s1 = $('tab-step1'), s2 = $('tab-step2'), s3 = $('tab-step3');
  if (s1) s1.classList.toggle('done', RAIL.done >= 1);
  if (s2) s2.classList.toggle('done', RAIL.done >= 4);
  if (s3) s3.classList.toggle('done', RAIL.done >= 5);
}

// 每个动作回执都带 manifest_stage，就地推进轨道。
// 少了这一步，只有「跑流水线」会动轨道，解析/核对/生成输入/抽数/打包都白跑。
function noteStage(r) {
  const ms = String((r && r.manifest_stage) || '');
  if (!Object.prototype.hasOwnProperty.call(RAIL_DONE, ms)) return;
  // 阶段只许前进（与 run_manifest 的 STAGE_ORDER 同义）。真机动作会新建一个 run，
  // 它的 manifest 还是 queued——照单全收会把轨道从「选灯」打回「选图纸」，
  // 把刚跑完的进度抹掉。倒退的一律不采纳。
  if (RAIL_DONE[ms] < RAIL.done) return;
  RAIL.done = RAIL_DONE[ms];
  RAIL.now = RAIL.done >= 5 ? 0 : RAIL.done + 1;
  renderRail();
}

async function refreshReal() {
  const el = $('real-state');
  try {
    const s = await (await fetch('/api/real/status')).json();
    if (!s.ok) { el.textContent = '状态未知'; el.dataset.kind = ''; return; }
    RAIL.realOk = !!s.dialux_running;
    el.dataset.kind = RAIL.realOk ? 'ok' : 'warn';
    // 底部状态栏复用同一份只读事实，不另起判断
    $('sb-dialux-dot').classList.toggle('on', RAIL.realOk);
    $('sb-dialux').textContent = RAIL.realOk ? 'DIALux 在场' : 'DIALux 没运行';
    el.textContent = RAIL.realOk
      ? ('在场' + (s.last_calc_lux != null ? ` · 上次 ${s.last_calc_lux} lx` : ' · 还没算过'))
      : '没运行';
    renderRail();
  } catch {
    el.textContent = '连不上服务';
    el.dataset.kind = 'warn';
  }
}

function renderSummary(r) {
  const f = r.furniture || {};
  const bbox = (r.room.bbox_m || []).map((v) => v.toFixed(2)).join('×');
  $('sum-grid').innerHTML = [
    ['房间轮廓', r.room.points, '点'],
    ['净面积', r.room.area_m2, 'm²'],
    ['灯位', r.luminaires.total, '个'],
    ['家具', `${f.adopted}/${f.count}`, '件'],
    ['外包尺寸', bbox, 'm'],
    ['净高', r.room.ceiling_h_m ?? '?', 'm'],
  ].map(([k, v, u]) => `<div class="cell"><div class="ck">${k}</div><div class="cv">${v}<span class="cu">${u}</span></div></div>`).join('');
  // 家具 0 件时要解释一句：默认示例就是空房间，不解释会像"解析坏了"
  const noFurn = (f.count === 0 && f.excluded === 0)
    ? '　·　这张图里没有家具实体（只有房间轮廓与灯位），属正常，不是解析失败'
    : '';
  $('sum-note').textContent = `灯位：线 ${r.luminaires.linear} · 点 ${r.luminaires.point}　｜　家具候选 ${f.count} 件，排除 ${f.excluded} 件柜/架` + noFurn;
  const passed = r.checks.filter((c) => c.pass).length;
  SUM = { area: r.room.area_m2, points: r.room.points, lum: r.luminaires.total,
          furn: `${f.adopted}/${f.count}`, ceil: r.room.ceiling_h_m, passed, total: r.checks.length };
  $('sum-copy').hidden = false;
  setStatus(`已解析 ${r.room.area_m2} m² · 检查 ${passed}/${r.checks.length}`,
    `房间 ${r.room.points} 点，灯位 ${r.luminaires.total} 个，家具 ${f.adopted}/${f.count} 件。`);
  $('sum-when').textContent = `${passed}/${r.checks.length} 通过 · ${new Date().toLocaleTimeString()}`;
  $('sum-when').dataset.kind = r.ok ? 'ok' : 'warn';
  if ($('next-txt-1') && $('next-bar-1')) {
    $('next-txt-1').textContent = `已识别 ${r.room.area_m2} m²、${r.luminaires.total} 个灯位`;
    $('next-bar-1').hidden = false;
  }
  // 0.9 A：解析成功就把「图纸与参数」收起，把高度让给核对图（用户手动展开过则不动）
  autoCollapseAfterParse();
  $('checks').innerHTML = r.checks.map((c) => `<li class="${c.pass ? 'ok' : 'warn'}"><span class="dot"></span>${c.name}<span class="det">${c.detail}</span></li>`).join('');
}
// 摘要复制：给周报/汇报用。数就在屏上，所以不弹 toast，只在操作提示里回一句。
$('sum-copy').onclick = async () => {
  if (!SUM) return;
  const text = [
    '光枢解析摘要',
    `房间轮廓 ${SUM.points} 点 · 净面积 ${SUM.area} m² · 净高 ${SUM.ceil ?? '?'} m`,
    `灯位 ${SUM.lum} 个 · 家具 ${SUM.furn} 件`,
    `检查 ${SUM.passed}/${SUM.total} 通过`,
  ].join('\n');
  let ok = false;
  try { await navigator.clipboard.writeText(text); ok = true; }
  catch {
    const ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
  }
  hint($('act-hint'), ok ? '摘要已复制' : '复制没成功：应用没拿到剪贴板权限', ok ? 'ok' : 'warn');
};
// 清空输入：高频可逆动作，一键归零并忘掉恢复记录
$('clear-inputs').onclick = async () => {
  const ok = await askConfirm('清空输入', '清空所有路径与参数，并忘掉上次的记录。', '清空');
  if (!ok) return;
  ['dxf', 'dxf-lum', 'pdf', 'ies', 'evo', 'gb'].forEach((id) => { const el = $(id); if (el) el.value = ''; });
  $('ceil').value = '4.0'; $('flux').value = '3000'; $('target').value = '300';
  try { localStorage.removeItem(STORE_KEY); } catch (e) {}
  syncProject();
  syncWelcome();
  if ($('next-bar-1')) $('next-bar-1').hidden = true;
  if ($('next-bar-2')) $('next-bar-2').hidden = true;
  hint($('act-hint'), '已清空输入', 'ok');
};

async function fillDemoInputs(presetId) {
  try {                                    // 示例图纸随包携带，路径问服务要（到别人机器上也能用）
    const s = await (await fetch('/api/samples')).json();
    if (!s.ok) throw new Error('no samples');
    const pick = (presetId && Array.isArray(s.samples))
      ? (s.samples.find((x) => x.id === presetId) || s)
      : s;
    $('dxf').value = pick.dxf; $('dxf-lum').value = pick.dxf_lum || '';
    if (pick.ceiling_height != null && $('ceil')) $('ceil').value = pick.ceiling_height;
    if (pick.flux != null && $('flux')) $('flux').value = pick.flux;
    if (pick.target_lux != null && $('target')) $('target').value = pick.target_lux;
    if (!dimTargetTouched && $('dim-target-lx') && $('target')) {
      $('dim-target-lx').value = $('target').value;
    }
    saveInputs();
    syncProject();
    syncWelcome();
    hint($('act-hint'), presetId ? `已填入示例（${pick.name || presetId}）` : '已填入示例路径');
    return true;
  } catch {
    // 不再回落到本机开发路径：写死的 D:\dev\... 在别人电脑上必然指向不存在的位置，
    // 而且界面还会说「已填入」，看起来一切正常。查不到就说查不到。
    $('dxf').value = ''; $('dxf-lum').value = '';
    syncProject();
    syncWelcome();
    hint($('act-hint'), '示例图纸没找到——请手动填你的 .dxf 完整路径', 'warn');
    return false;
  }
}
$('demo').onclick = () => fillDemoInputs();
if ($('demo-empty')) $('demo-empty').onclick = () => fillDemoInputs('meeting_regular_300');
$('run').onclick = async () => {
  if (!body().dxf) { setActiveStep(1); $('dxf').focus(); return hint($('act-hint'), '先填布局图路径', 'warn'); }
  $('run').disabled = true; hint($('act-hint'), '解析中…');
  try {
    const r = await post('/parse', body());
    // 注意：`ok` 是"校验是否全绿"，不是"动作成没成"。样例 8×6 没有家具，
    // ok=false 但房间、灯位都读出来了——这时该照常显示摘要，把没过的那项标出来，
    // 而不是一句「没做成」把结果全吞掉。真正的失败看有没有 room。
    if (!r.room) return hint($('act-hint'), '没做成：' + why(r), 'warn');
    noteStage(r);
    if (r.ir_path) LAST_IR = r.ir_path;
    if (r.run_id) LAST_RUN = r.run_id;
    renderSummary(r);
    const bad = (r.checks || []).filter((c) => !c.pass);
    hint($('act-hint'), bad.length
      ? `解析完成，${bad.length} 项没过：${bad.map((c) => c.name).join('、')}`
      : '解析完成', bad.length ? 'warn' : 'ok');
  }
  catch (e) { hint($('act-hint'), '异常：' + e.message, 'warn'); }
  finally { $('run').disabled = false; }
};
$('all').onclick = async () => {
  if (!body().dxf) { setActiveStep(1); $('dxf').focus(); return hint($('act-hint'), '先填布局图路径', 'warn'); }
  hint($('act-hint'), '一条龙进行中（解析→核对→生成输入）…');
  try {
    const r = await post('/all', body());
    if (!r.summary) return hint($('act-hint'), '没做成：' + why(r), 'warn');
    noteStage(r);
    if (r.evidence && r.evidence.artifacts && r.evidence.artifacts.ir) LAST_IR = r.evidence.artifacts.ir;
    if (r.run_id) LAST_RUN = r.run_id;
    renderSummary(r.summary);
    if (r.overlay?.path) {
      PHOTO_VIZ.overlaySvg = await (await fetch(fileUrl(r.overlay.path))).text();
      setPlanView('overlay');
    }
    out(r.inputs?.stf
      ? `DIALux 房间文件（STF）：${r.inputs.stf} ｜ 家具模型 ${r.inputs.models} 件：${r.inputs.furniture_dir}`
      : '');
    const badAll = ((r.summary || {}).checks || []).filter((c) => !c.pass);
    hint($('act-hint'), badAll.length
      ? `一条龙完成，${badAll.length} 项没过：${badAll.map((c) => c.name).join('、')}`
      : '一条龙完成', badAll.length ? 'warn' : 'ok');
  } catch (e) { hint($('act-hint'), '异常：' + e.message, 'warn'); }
};
$('overlay').onclick = async () => {
  hint($('act-hint'), '生成中…');
  const r = await post('/overlay', body());
  if (!r.ok) return hint($('act-hint'), '没做成：' + why(r), 'warn');
  noteStage(r);
  PHOTO_VIZ.overlaySvg = r.svg;
  setPlanView('overlay');
  hint($('act-hint'), `已叠出 ${r.stats?.furniture ?? '?'} 块家具轮廓`, 'ok');
};
$('ov-make').onclick = () => $('overlay').click();
$('inputs').onclick = async () => {
  hint($('act-hint'), '生成中…');
  // 带 run_id：STF 落到这次运行里，才会读这次运行的落灯方案（灯名=型号名）。
  const r = await post('/inputs', { ...body(), run_id: LAST_RUN || RUN.job || null });
  if (!r.ok) return hint($('act-hint'), '没做成：' + why(r), 'warn');
  noteStage(r);
  out(`DIALux 房间文件（STF）：${r.stf} ｜ 家具模型 ${r.models} 件 ｜ 家具落位表：${r.placement || '—'}`);
  hint($('act-hint'), '已生成 DIALux 输入', 'ok');
};
$('report').onclick = async () => {
  if (!body().pdf) { setActiveStep(3); $('pdf').focus(); return hint($('act-hint'), '先填 DIALux 报告 PDF 路径', 'warn'); }
  hint($('act-hint'), '抽数中（大报告要等一两分钟）…');
  const r = await post('/report', body());
  if (!r.ok) return hint($('act-hint'), '没做成：' + why(r), 'warn');
  noteStage(r);
  // 后端分轨后：estimate / actual 直接给，values 保留给旧读法（别两边各读一套）。
  if (r.actual) {
    RES.real = r.actual;
    if (r.estimate) RES.est = r.estimate;
    if (r.criteria) RES.crit = r.criteria;
  } else {                                  // 旧后端兜底：把 values 拼成同形状
    const v = r.values || {};
    const mk = (k, label, val, unit) => (val == null ? null : { label, value: val, unit });
    const m = {};
    [['e_avg', '平均照度 Ē', v.avg_lx, 'lx'], ['e_min', '最小照度 E_min', v.min_lx, 'lx'],
     ['u0', '均匀度 U₀', v.u0, ''], ['lpd', '功率密度 LPD', v.lpd_w_m2, 'W/m²'],
     ['ra', '显色指数 Ra', v.cri, ''], ['cct', '相关色温 CCT', v.cct_k, 'K']]
      .forEach(([k, label, val, unit]) => { const o = mk(k, label, val, unit); if (o) m[k] = o; });
    RES.real = { available: Object.keys(m).length > 0, metrics: m,
                 missing: [{ key: 'ugr', label: '眩光 UGR', why: '报告里没有带标签的值' }] };
  }
  renderRes();
  const mm = RES.real.metrics || {};
  const miss = RES.real.missing || [];
  const has = (k, d, u) => (mm[k] ? `${rnum(mm[k].value, d)}${u}` : '缺');
  const htmlPath = (r.evidence && r.evidence.artifacts && r.evidence.artifacts.html) || '';
  out(`报告页已生成：<a href="${esc(fileUrl(htmlPath || 'report.html'))}" target="_blank">打开报告</a> ｜ `
    + `Ē ${has('e_avg', 0, ' lx')} ／ U₀ ${has('u0', 2, '')} ／ LPD ${has('lpd', 2, ' W/m²')}`
    + ` ／ UGR ${has('ugr', 1, '')}`
    + (miss.length ? `　｜　缺 ${miss.length} 项（悬停照度条可看原因）` : ''));
  hint($('act-hint'), miss.length ? `抽数完成，${miss.length} 项报告里没有` : '抽数完成', miss.length ? 'warn' : 'ok');
};

// ── 运行区（P0-F）：进度、流水、停止 ─────────────────────────────────
// 数据只有一个来源：GET /api/job/<id> → 后端 ServiceJob.to_dict()
//   status / stage / percent / message / elapsed / steps[{name,adapter,metrics,artifacts,checks}]
// 三条硬约束（cjh 2026-11-03 定）：
//   ① 算法步是纯 Python 会抢 GIL，/api/job 可能十几秒答不上来 —— 界面必须自己说「还在算」，
//      不能因为拿不到新数据就看着像死了；
//   ② percent 口径由后端定（5 起 / 按完成步数推进 / 95 封顶 / 完成跳 100），前端只显示，不另算一套；
//   ③ 点停止后只认后端回的 status==='cancelled'，不拿按钮变色冒充状态。
const REAL_LABEL = { import_luminaire: '导入型号', place_luminaire_at: '按坐标落灯',
                     import_stf: '导入 STF', place_furniture: '落家具',
                     place_luminaires: '阵列落灯', replace_luminaires: '换型号',
                     replace_from_plan: '按方案换型', replace_in_evo: '原地换型',
                     setup_scene: '建房装家具',
                     ugr: '算眩光', export_report: '导出报告' };
const TERMINAL = ['done', 'failed', 'cancelled', 'interrupted'];
// cancelled 只代表「请求已受理」。后端粒度是「步」：线程还在跑最后一步时 status 已经是 cancelled，
// 但 finished_at 还没落，to_dict() 里就没有 elapsed。只有带 elapsed 才是真停住，否则继续轮询。
const settled = (s) => s.status === 'done' || s.status === 'failed' || s.status === 'interrupted'
  || (s.status === 'cancelled' && s.elapsed !== undefined && s.elapsed !== null);
const pendingCancel = (s) => s.status === 'cancelled' && !settled(s);
const STATUS_TEXT = { queued: '排队中', running: '运行中', done: '已完成',
                      failed: '失败', cancelled: '已取消', interrupted: '已中断' };
const POLL_MS = 700;          // 正常节奏：后端答得上就跟紧
const POLL_SLOW_MS = 1200;    // 超时之后放慢，别在 GIL 上手拉手排队
const POLL_TIMEOUT = 12000;   // 单次查询最多等 12 秒，超了就算「还没回话」，但不算失败

const RUN = { job: null, phase: 'idle', poll: null, tick: null, inflight: false,
              slow: false, flow: null, startedAt: 0, lastOk: 0, lastMove: 0, lastPct: -1, lastSteps: -1,
              curStage: '' };      // 最近一次「正在跑哪一步」，步名只在这里留着给秒数行用

const fmtNum = (v) => (typeof v === 'number' && !Number.isInteger(v))
  ? String(Math.round(v * 100) / 100) : String(v);
// 运行区的反馈只写在运行卡自己的消息行里；act-hint 归「解析/一条龙/核对/报告」四个按钮。
// 消息行是 nowrap + 省略号（行高固定，不许它把卡顶高），所以必须同时挂 title——
// 后端原话里最有用的半句（哪条校验没过）往往正好在被截掉的那一段。
const runMsg = (t, k = '') => {
  const el = $('run-msg');
  el.textContent = t || '';
  el.title = t || '';
  el.dataset.kind = k;
};

function stepHtml(st, cur) {
  // 真机步骤是另一套形状：{name,title,ok,detail,progress}——没有 adapter/metrics/checks。
  // 硬套流水线那套会显示成「无校验 / （无指标）」，把真机每步的 detail 全吞掉。
  if (st.title !== undefined || st.detail !== undefined) {
    return `<li class="${cur && st.name === cur ? 'cur' : ''}">`
      + `<div class="fl-head"><span class="fl-name">${esc(st.title || st.name)}</span>`
      + `<span class="fl-ok ${st.ok ? 'pass' : 'fail'}">${st.ok ? '✓' : '✗'}</span></div>`
      + (st.detail ? `<div class="fl-metrics" title="${esc(st.detail)}">${esc(st.detail)}</div>` : '')
      + '</li>';
  }
  const checks = st.checks || [];
  const bad = checks.filter((c) => !c.passed);
  const cls = bad.length ? 'fail' : (checks.length ? 'pass' : 'wait');
  const txt = bad.length ? `${bad.length}/${checks.length} 未过`
    : (checks.length ? '校验通过' : '无校验');
  const tip = checks.map((c) => (c.passed ? '✓ ' : '✗ ') + c.name
    + (c.detail ? '：' + c.detail : '')).join('\n');
  const ms = st.metrics || [];
  const shown = ms.slice(0, 6).map((m) => `${esc(m.name)}=${esc(fmtNum(m.value))}${esc(m.unit || '')}`);
  if (ms.length > 6) shown.push(`+${ms.length - 6} 项`);
  // 产物只报名字和全路径（title）；不生成下载链接——平台产物不一定落在 /file/ 可服务的目录下，
  // 给一个点开 404 的链接比不给更糟。
  const arts = Object.entries(st.artifacts || {});
  const art = arts.length
    ? `<div class="fl-art">产出：${arts.slice(0, 4)
        .map(([k, v]) => `<span title="${esc(v)}">${esc(k)}</span>`).join(' · ')}`
      + `${arts.length > 4 ? ` · +${arts.length - 4}` : ''}</div>`
    : '';
  return `<li class="${cur && st.name === cur ? 'cur' : ''}">`
    + `<div class="fl-head"><span class="fl-name">${esc(st.name)}</span>`
    + `<span class="fl-adapter">${esc(st.adapter || '—')}</span>`
    + `<span class="fl-ok ${cls}"${tip ? ` title="${esc(tip)}"` : ''}>${txt}</span></div>`
    + `<div class="fl-metrics" title="${esc(shown.join(' · '))}">${shown.length ? shown.join(' · ') : '（无指标）'}</div>${art}</li>`;
}

function renderRun(s) {
  const status = s.status || 'running';
  // 只显示后端给的 percent。没有就 0，绝不按已跑的秒数猜一个。
  const raw = Number(s.percent);
  const pct = Number.isFinite(raw) ? Math.max(0, Math.min(100, raw)) : 0;
  RUN.lastOk = Date.now();
  if (pct !== RUN.lastPct) { RUN.lastPct = pct; RUN.lastMove = Date.now(); }

  $('prog-fill').style.width = pct + '%';
  $('run-pct').textContent = (Number.isInteger(pct) ? pct : pct.toFixed(1)) + '%';

  // 终态时后端把 stage 覆写成 done / failed / cancelled / error（**不是步名**），
  // 所以「正在跑哪一步」只能从 running 期间的 stage 取；收尾文案一律以 message 为准。
  // 真机验证：cancel 之后 stage 也从 plan 变成 cancelled，拿它拼「停在 X 之前」会出病句。
  const STAGE_STOP = ['queued', 'running', 'done', 'failed', 'cancelled', 'error', 'interrupted'];
  const stageRaw = (s.stage && STAGE_STOP.indexOf(String(s.stage)) < 0) ? String(s.stage) : '';
  // 真机任务的 stage 固定是 'real'；显示成动作名才有意义。
  const stage = stageRaw === 'real' ? (REAL_LABEL[s.action] || '真机') : stageRaw;
  const running = status === 'running' || status === 'queued';
  const waiting = pendingCancel(s);                 // 「已请求取消」不等于「已停」：显示 取消中
  if (running && stage) RUN.curStage = stage;
  // 轨道只认 manifest_stage。字段缺席就保持原样——拿 stage 补出来的就是假状态。
  // 真机任务终态会把阶段推到 inputs_ready（或 ugr/报告推到 real_results），
  // 所以这条在真机跑完后也会动，不用按钮自己记「点过第几步」。
  noteStage(s);
  $('run-stage').textContent = waiting ? '取消中'
    : (running ? (STATUS_TEXT[status] || status) + (stage ? ' · 步骤 ' + stage : '')
               : (STATUS_TEXT[status] || status));
  $('run-stage').dataset.kind = status === 'done' ? 'ok'
    : (waiting ? 'busy' : (TERMINAL.indexOf(status) >= 0 ? 'warn' : 'busy'));

  if (s.message) runMsg(s.message);                    // 后端有话就以后端为准，清掉本地的 warn/ok 色

  // 终态快照不一定带 steps；一旦渲染过就不许退回占位符，否则跑完那一刻列表会自己清空。
  const steps = Array.isArray(s.steps) ? s.steps : [];
  if (steps.length) { RUN.flow = steps; RUN.lastSteps = steps.length; RUN.lastMove = Date.now(); }
  const shown = RUN.flow || [];
  // plan 步的三项照度：按平台给的英文名取，不按顺序取（顺序会变）。
  // 三个数同源同路径，界面把它们摆在一行，看不出「平均是维护值、最小是直射值」那种混账。
  const planStep = shown.find((st) => st.name === 'plan' || st.name === 'layout');
  if (planStep && Array.isArray(planStep.metrics)) {
    const m = {};
    planStep.metrics.forEach((it) => { m[it.name] = it.value; });
    if (m.illuminance_avg != null) {
      RES.est = { available: true, source: 'plan metrics',
                  e_avg: m.illuminance_avg, e_min: m.illuminance_min, u0: m.uniformity_u0 };
      renderRes();
    }
  }
  const cur = (running || waiting) ? stage : '';   // 取消中这一步仍是「当前步」，别把高亮撤掉
  $('flow').innerHTML = shown.length
    ? shown.map((st) => stepHtml(st, cur)).join('')
    : '<li class="muted">跑起来后逐条列出：步骤名 ／ 适配器 ／ 关键指标 ／ 校验</li>';
  const fl = $('flow');                      // 真溢出才给底部渐隐，不然末行会被吃掉
  fl.classList.toggle('more', fl.scrollHeight > fl.clientHeight + 1);

  // 后端一旦答上话，立刻把「仍在算」收掉，别等下一个 0.5 秒的心跳。
  RUN.slow = false;
  $('prog').classList.remove('stale');
  tickAge();
}

// 每 0.5 秒自己走一格：一是让「已跑 N 秒」在动（证明没死），二是判断后端是不是被 GIL 卡住了。
function tickAge() {
  const el = $('run-age');
  if (!RUN.job && RUN.phase !== 'starting') { el.hidden = true; return; }
  if (TERMINAL.indexOf(RUN.phase) >= 0) return;          // 终态文案由 finish() 定，别覆盖
  el.hidden = false;
  const now = Date.now();
  const total = Math.max(0, Math.round((now - RUN.startedAt) / 1000));
  const silent = Math.max(0, Math.round((now - RUN.lastOk) / 1000));   // 后端多久没回话
  const idle = Math.max(0, Math.round((now - RUN.lastMove) / 1000));   // 多久没新进度
  const prog = $('prog');

  if (RUN.phase === 'starting') {
    const stuck = silent >= 5;
    prog.classList.toggle('stale', stuck);
    el.dataset.kind = stuck ? 'stall' : '';
    el.textContent = stuck
      ? `正在解析图纸…已 ${total} 秒（解析要跑 Python，慢是正常的，别关窗口）`
      : `正在解析图纸…已 ${total} 秒`;
    return;
  }
  if (RUN.phase === 'cancelling') {
    prog.classList.add('stale');
    el.dataset.kind = 'stall';
    // 真机上这条能挂几十秒：取消粒度是步，当前步跑完才停。要说清卡在谁身上。
    el.textContent = `取消中：${RUN.curStage ? '步骤 ' + RUN.curStage + ' ' : '当前这一步'}要跑完才停 · 已 ${total} 秒`;
    return;
  }
  const stuck = RUN.slow || silent >= 4;
  prog.classList.toggle('stale', stuck || idle >= 5);
  el.dataset.kind = (stuck || idle >= 5) ? 'stall' : '';
  if (stuck) {
    el.textContent = `仍在算：后端 ${silent} 秒没回话（算法步占满 CPU），还在等 · 已 ${total} 秒`;
  } else if (idle >= 5) {
    // 真机上最长的沉默不是「不回话」，是「一直在回、percent 不动」：
    // 算法步只在步首/步尾报进度，一步跑 43 秒，进度条就站住 43 秒。这么说才不骗人。
    el.textContent = `${RUN.curStage ? '步骤 ' + RUN.curStage + ' 在算' : '这一步还在算'}：`
      + `已 ${idle} 秒没有新进度 · 总计 ${total} 秒`;
  } else {
    el.textContent = `已跑 ${total} 秒`;
  }
}

function startTicker() {
  if (RUN.tick) return;
  RUN.tick = setInterval(tickAge, 500);
  tickAge();
}

function stopTimers() {
  if (RUN.poll) { clearTimeout(RUN.poll); RUN.poll = null; }
}

function schedulePoll(ms) {
  stopTimers();
  RUN.poll = setTimeout(pollOnce, ms);
}

// 一份 job 快照（不管来自轮询还是 cancel 的回应）都从这里进；返回 true ＝ 已经是终态。
function ingest(s) {
  renderRun(s);
  const status = s.status || 'running';
  const busy = status === 'queued' || status === 'running';
  // 「取消中」这段窗口里任务其实还活着：不能放开开始按钮，否则会起第二条流水线。
  const alive = busy || pendingCancel(s);
  $('btn-start').disabled = alive || RUN.phase === 'starting';
  $('btn-stop').disabled = !busy || RUN.phase === 'cancelling';
  if (settled(s)) { finish(s); return true; }
  return false;
}

function finish(s) {
  const wasCancelling = RUN.phase === 'cancelling';
  stopTimers();
  if (RUN.tick) { clearInterval(RUN.tick); RUN.tick = null; }
  RUN.phase = s.status;
  RUN.slow = false;
  const prog = $('prog');
  prog.classList.remove('stale');
  prog.classList.toggle('cancelled', s.status === 'cancelled');
  prog.classList.toggle('failed', s.status === 'failed' || s.status === 'interrupted');
  $('btn-start').disabled = false;
  $('btn-stop').disabled = true;
  const el = $('run-age');
  el.hidden = false;
  const secs = s.elapsed ? ` · 用时 ${s.elapsed} 秒` : '';
  if (s.status === 'cancelled') {                       // 只在这里承认「已取消」
    el.dataset.kind = 'stall';
    // 不写「停在 X 之前/之后」：终态的 stage 已经被后端覆写成 cancelled，步名只剩 message 里有。
    el.textContent = `已取消：后端在步与步之间停下${secs}`;
    runMsg(s.message || '已取消', 'warn');
  } else if (s.status === 'done') {
    el.dataset.kind = '';
    el.textContent = wasCancelling
      ? `停止没赶上：最后一步已经跑完${secs}`
      : `跑完${secs}`;
    if (!s.message) runMsg(wasCancelling ? '停止没赶上：任务此时已完成' : '流水线跑完', wasCancelling ? 'warn' : 'ok');
  } else if (wasCancelling && s.status === 'failed') {
    // 真机撞出来的第二条（2026-11-03，布局图 4.3 秒点停止）：
    // 取消粒度是「步」，这一步跑完后校验没过，失败先把任务收走了，cancel_requested 再没机会被看见。
    // 既不能写「失败」（像是点停止点出来的），也不能写「已取消」（它没停住）。
    el.dataset.kind = 'stall';
    el.textContent = `停止没赶上：这一步跑完后校验没过，任务以失败收尾${secs}`;
    runMsg((s.message || s.error || '校验未过') + '（停止请求未及生效）', 'warn');
  } else {
    el.dataset.kind = 'stall';
    // 真机任务的失败原文是 app_real 抛的（如 init：no-window-process），没走 _fail，
    // 所以没有 hint。它多半就是「DIALux 没开」，但这句只在真查过状态后才加。
    const tail = (s.action && RAIL.realOk === false) ? '（DIALux 没运行：先打开工程再试）' : '';
    el.textContent = (s.error || s.message || '中断') + tail + secs;
    runMsg('失败：' + (s.error || s.message || '') + tail, 'warn');
  }
  if (s.status === 'interrupted' || s.status === 'ready') {
    checkResumePlan(true);
  }
  // 「算完读数」把三段串成一个动作，回执里直接带分轨结果：
  // 这里就地渲染，不再补打一次 /report——补打会让同一份数据有两条读法。
  if (s.status === 'done' && s.receipt && s.receipt.actual
      && s.receipt.actual.metrics && Object.keys(s.receipt.actual.metrics).length) {
    RES.real = s.receipt.actual;
    if (s.receipt.estimate) RES.est = s.receipt.estimate;
    if (s.receipt.criteria) RES.crit = s.receipt.criteria;
    renderRes();
    const em = RES.real.metrics || {};
    if (em.e_avg) setStatus(`DIALux 实测 Ē ${rnum(em.e_avg.value, 0)} lx`,
      '实测值从 DIALux 报告里抽；达标标记按国标判据显示。');
  }
  if (s.status === 'done' && s.receipt && s.receipt.evo && $('evo')) {
    $('evo').value = s.receipt.evo;
    refreshReal();
    if (typeof probeEvoScene === 'function') probeEvoScene();
  }
  if (s.status === 'done' && ['replace_from_plan', 'replace_in_evo', 'setup_scene', 'import_luminaire', 'place_luminaire_at'].indexOf(String(s.action || '')) >= 0) {
    if ($('next-bar-2')) $('next-bar-2').hidden = false;
  }
}

async function pollOnce() {
  if (!RUN.job || RUN.inflight) return;
  RUN.inflight = true;
  const ctl = new AbortController();
  const cut = setTimeout(() => ctl.abort(), POLL_TIMEOUT);
  try {
    const res = await fetch('/api/job/' + encodeURIComponent(RUN.job), { signal: ctl.signal });
    const r = await res.json();
    if (!r.ok) {                                  // 任务不存在（服务重启过）：不能无限轮询
      const err = new Error(r.error || '查不到任务');
      err.fatal = true;
      throw err;
    }
    RUN.slow = false;
    if (!ingest(r)) schedulePoll(POLL_MS);
  } catch (e) {
    if (e && e.fatal) {
      stopTimers();
      if (RUN.tick) { clearInterval(RUN.tick); RUN.tick = null; }
      RUN.phase = 'idle';
      RUN.job = null;
      $('btn-start').disabled = false;
      $('btn-stop').disabled = true;
      $('run-stage').textContent = '连接断开';
      $('run-stage').dataset.kind = 'warn';
      $('run-age').hidden = true;
      runMsg('查不到任务：' + e.message + '（服务重启过？重跑一次）', 'warn');
      return;
    }
    // 超时/拿不到：这就是 GIL 被算法步占住的现场。不弹错、不退出轮询，
    // 只把 slow 立起来让 tickAge 说明白「还在算」，然后慢一拍再问。
    RUN.slow = true;
    schedulePoll(POLL_SLOW_MS);
  } finally {
    clearTimeout(cut);
    RUN.inflight = false;
  }
}

function resetRun() {
  stopTimers();
  if (RUN.tick) { clearInterval(RUN.tick); RUN.tick = null; }
  RUN.job = null; RUN.phase = 'idle'; RUN.slow = false; RUN.flow = null; RUN.curStage = '';
  RUN.startedAt = 0; RUN.lastOk = 0; RUN.lastMove = 0; RUN.lastPct = -1; RUN.lastSteps = -1;
  RES.est = null; renderRes();          // 重跑时旧预估必须清掉，不能挂着上一轮的数
  $('prog').className = 'prog';
  $('prog-fill').style.width = '0';
  $('run-pct').textContent = '—';
  $('run-stage').textContent = '未开始';
  $('run-stage').dataset.kind = '';
  $('run-msg').textContent = '等待开始';
  $('run-age').hidden = true;
  $('run-age').textContent = '';
  $('flow').innerHTML = '<li class="muted">运行后在此列出各步状态与校验</li>';
  $('btn-stop').disabled = true;
  if ($('resume-bar')) $('resume-bar').hidden = true;
}

// 真机动作与「开始跑流水线」共用同一条轮询：回执给 run_id，轮 /api/job/<run_id>，
// 进度、步骤流、终态判据全部复用 renderRun / pollOnce / finish，不另起一套状态机。
async function startJob(path, payload, waitText) {
  resetRun();
  RUN.phase = 'starting';
  RUN.startedAt = RUN.lastOk = RUN.lastMove = Date.now();
  $('btn-start').disabled = true;
  startTicker();
  runMsg(waitText || '已提交，等后端接单…', 'busy');
  let r;
  try {
    r = await post(path, payload);
  } catch (e) {
    RUN.phase = 'idle';
    if (RUN.tick) { clearInterval(RUN.tick); RUN.tick = null; }
    $('btn-start').disabled = false;
    $('run-age').hidden = true;
    runMsg('没发出去：' + e.message, 'warn');
    return;
  }
  if (!r.ok) {
    RUN.phase = 'failed';
    RUN.job = null;
    if (RUN.tick) { clearInterval(RUN.tick); RUN.tick = null; }
    $('run-stage').textContent = '没起成';
    $('run-stage').dataset.kind = 'warn';
    $('run-age').hidden = true;
    $('btn-start').disabled = false;
    runMsg('没做成：' + why(r), 'warn');
    return;
  }
  noteStage(r);
  RUN.job = r.run_id;
  RUN.phase = 'running';
  RUN.startedAt = RUN.lastOk = RUN.lastMove = Date.now();
  $('btn-stop').disabled = false;
  renderRun({ status: 'queued', percent: 0, stage: '', manifest_stage: r.manifest_stage || '',
              message: waitText || '已受理，等第一条进度' });
  pollOnce();
}

// 高级输入默认收起：IES 与 evo 只在导入型号、打包交付时用得到，
// 常驻会把卡片 1 撑高 76px，下排核对图跟着矮一截。
const advRows = () => document.querySelectorAll('.adv');
let advOpen = false;
function setAdv(on) {
  advOpen = on;
  advRows().forEach((r) => { r.hidden = !on; });
  $('adv').textContent = on ? '收起单型号 IES' : '单型号 IES';
}
$('adv').onclick = () => setAdv(!advOpen);

$('btn-launch').onclick = async () => {
  // 启动必须走后端：DIALux 只能由 WMI 拉起（子进程直启会被宿主沙箱注入 DLL，
  // 计算进程 3 秒必崩），这条约束属于执行器，不该让界面背。
  const evo = ($('evo')?.value || '').trim();
  const msg = evo
    ? '正在启动 DIALux 并打开工程（大工程要十几秒）…'
    : '正在启动空白 DIALux（无需预先建工程，稍后换型时自动由图纸新建）…';
  await startJob('/real/launch_dialux', { evo }, msg);
  refreshReal();
};

$('btn-ies').onclick = async () => {
  const ies = $('ies').value.trim();
  if (!ies) {
    setActiveStep(2);
    setAdv(true);                        // 缺什么就把那个框露出来，别让人去猜藏在哪
    $('ies').focus();
    return hint($('act-hint'), '先填「型号 .ies」路径', 'warn');
  }
  const payload = { ies };
  // 有指纹就带上：后端在起线程前比对，文件被换过直接拒，不会静默送错灯。
  if (IES_FP.path === ies && IES_FP.sha256) payload.ies_sha256 = IES_FP.sha256;
  await startJob('/real/import_luminaire', payload, '正在把型号导入 DIALux…');
};

$('btn-place').onclick = async () => {
  const ok = await askConfirm('按坐标落灯', '会把灯位写进当前打开的 DIALux 工程并保存。跑起来后别动鼠标；同位置已有的灯会跳过。', '开始落灯');
  if (!ok) return;
  // 坐标来自 IR（解析产物），不是界面猜的：x / y / z 都是解析时按净高写进去的。
  // prototype 故意不给 —— 让 DIALux 用当前选中的型号；拿图块名（CIRCLE-r7.6）冒充型号会落错灯。
  let ir;
  try { ir = await (await fetch('/file/ir.json')).json(); }
  catch { return hint($('act-hint'), '还拿不到灯位：先在第 1 步完成「解析并核对」', 'warn'); }
  const lum = ((ir.storeys || []).flatMap((st) => st.spaces || []))
    .flatMap((sp) => sp.luminaires || []);
  if (!lum.length) return hint($('act-hint'), '这张图没解析出灯位：换一张带灯位的布局图', 'warn');
  const placements = lum.map((l) => ({ x: l.x, y: l.y, z: l.z, rot_z: l.rot_z || 0 }));
  await startJob('/real/place_luminaire_at', { placements, save: true },
                 `正在按图纸坐标落 ${placements.length} 盏灯…`);
};

$('btn-readout').onclick = async () => {
  // 一条动作串三段（计算 → 导 PDF → 抽数）。分开点三次，人会在第二次和第三次
  // 之间忘掉自己算的是哪一轮，而报告只认「当前结果」。
  const pdf = body().pdf;
  await startJob('/real/readout', pdf ? { pdf } : {},
                 '正在算（大工程要一两分钟），算完自动导报告并取数…');
};

// 行动表从后端取：顺序与前置只许有一份真相，页面里不再抄一遍。
(async () => {
  try {
    const r = await (await fetch('/api/group')).json();
    const sel = $('entry');
    (r.actions || []).forEach((a) => {
      const o = document.createElement('option');
      o.value = a.id;
      o.textContent = `从「${a.label}」开始`;
      sel.appendChild(o);
    });
  } catch { /* 服务没起就只留「一条龙」这一项，不假装有表 */ }
})();

$('btn-group').onclick = async () => {
  const from = ($('entry').value || '').trim();
  const b = { ...body(),
              evo: ($('evo')?.value || '').trim() || null,
              ies: ($('ies')?.value || '').trim() || null,
              from: from || null };
  const pick = $('entry').selectedOptions[0];
  await startJob('/group/run', b,
                 from ? `从「${pick.textContent}」开始跑…` : '一条龙跑起来…');
};

$('deliver').onclick = async () => {
  const ok = await askConfirm('打包交付', '会生成一个新的交付 zip；同名旧包会被覆盖。确认当前结果就是你要交付的那一轮。', '打包');
  if (!ok) return;
  hint($('act-hint'), '打包中…');
  const r = await post('/deliver', {
    run_id: LAST_RUN || RUN.job || null,
    evo: $('evo').value.trim() || null,
    pdf: body().pdf,
  });
  if (!r.ok) return hint($('act-hint'), '没打成包：' + why(r), 'warn');
  // 交付回执不带 manifest_stage（stage 只在包里有非 stale 实算产物时才推进），
  // 所以这里不抢着点亮第 6 格——去问一次运行状态，以清单为准。
  if (r.run_id) fetch('/api/job/' + encodeURIComponent(r.run_id)).then((x) => x.json())
    .then((snap) => { if (snap && snap.ok) noteStage(snap); }).catch(() => {});
  renderAssetCard(r);
  // 缺件必须当场列出来，不能只在包里写：用户不看 zip 里的 md。
  const parts = String(r.zip || '').split(/[\\/]/);
  const base = parts.pop();
  const run = parts.pop();
  const miss = r.missing || [];
  out(`交付包：<a href="/file/deliver/${encodeURIComponent(run)}/${encodeURIComponent(base)}" target="_blank">${esc(base)}</a>`
    + ` ｜ ${(r.entries || []).length} 个文件`
    + (miss.length ? ` ｜ <b>缺 ${miss.length} 件</b>：${miss.map((m) => esc(m.what)).join('、')}`
                   : ' ｜ 齐了'));
  setStatus(`交付包 ${(r.entries || []).length} 个文件${miss.length ? ` · 缺 ${miss.length} 件` : ''}`,
    miss.length ? `缺：${miss.map((m) => m.what).join('、')}。补法写在包里的「缺失清单.md」。`
                : '包已齐，可以直接交给别人。');
  hint($('act-hint'), miss.length
    ? `包打好了，但缺 ${miss.length} 件 —— 补法写在包里的「缺失清单.md」`
    : '交付包齐了', miss.length ? 'warn' : 'ok');
};

$('btn-start').onclick = async () => {
  const b = body();
  if (!b.dxf) return hint($('act-hint'), '先填布局图路径', 'warn');
  resetRun();
  RUN.phase = 'starting';
  RUN.startedAt = RUN.lastOk = RUN.lastMove = Date.now();
  $('btn-start').disabled = true;
  $('run-stage').textContent = '启动中';
  $('run-msg').textContent = '正在解析图纸并起流水线…';
  startTicker();
  runMsg('正在解析图纸并起流水线…', 'busy');
  try {
    const r = await post('/run', Object.assign({}, b, {
      flux: Number($('flux').value) || 3000,
      target_lux: Number($('target').value) || 300,
    }));
    if (!r.ok) {
      RUN.phase = 'failed';
      RUN.job = null;
      if (RUN.tick) { clearInterval(RUN.tick); RUN.tick = null; }
      $('run-stage').textContent = '失败';
      $('run-age').hidden = true;
      $('btn-start').disabled = false;
      runMsg('没跑起来：' + why(r), 'warn');
      return;
    }
    RUN.job = r.job_id;
    RUN.phase = 'running';
    RUN.startedAt = RUN.lastOk = RUN.lastMove = Date.now();
    $('btn-stop').disabled = false;
    // 立刻给一帧「排队中」：解析/算法步可能十几秒不回话，标题不能一直停在「启动中」
    renderRun({ status: 'queued', percent: 0, stage: '',
      message: `已起任务 ${r.job_id}（${r.rooms} 间房），等第一条进度` });
    pollOnce();
  } catch (e) {
    RUN.phase = 'idle';
    if (RUN.tick) { clearInterval(RUN.tick); RUN.tick = null; }
    $('run-stage').textContent = '未开始';
    $('run-age').hidden = true;
    $('btn-start').disabled = false;
    runMsg('异常：' + e.message, 'warn');
  }
};

$('btn-stop').onclick = async () => {
  if (!RUN.job || RUN.phase === 'cancelling') return;
  RUN.phase = 'cancelling';
  $('btn-stop').disabled = true;
  startTicker();                                   // 让「取消中」的秒数也走起来
  runMsg('已请求停止：后端粒度是「步」，正在跑的那一步要先跑完', 'busy');
  // 这个 POST 同样可能被 GIL 卡住，给它 8 秒。超时不算失败——请求已经发出去了，
  // 真正的判据是随后 /api/job 回的 status。
  try {
    const ctl = new AbortController();
    const cut = setTimeout(() => ctl.abort(), 8000);
    let r = null;
    try {
      const res = await fetch('/api/job/cancel', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ job_id: RUN.job }), signal: ctl.signal,
      });
      r = await res.json();
    } finally { clearTimeout(cut); }
    if (r && r.ok) {
      if (!ingest(r)) pollOnce();
    } else if (r && !r.ok) {
      runMsg('停止没生效：' + why(r), 'warn');
    }
  } catch (e) {
    runMsg('停止请求已发出，后端忙回得慢——继续看状态', 'busy');
  }
  pollOnce();
};

// 暂停：后端没有这个能力。原先是「可点 + 点了才解释」，但那等于让用户点一个永远不生效的键；
// 现在按钮常驻 disabled，解释走 title（悬停即见），不进 Tab 焦点，也不冒充可用。

// 心跳：每 5 秒报一次到。窗口关掉→心跳停→程序自己退出（只依赖我们自己的页面，不猜进程/标题）
setInterval(() => { fetch('/api/ping').catch(() => {}); }, 5000);
// 真机在场状态：8 秒一刷。只读端点，不碰 DIALux 窗口。
renderRail();
refreshReal();
setInterval(refreshReal, 8000);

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

// ── 0.9 B：核对图图层 / 缩放平移 / 灯位浮层 / 对象联动 ──────────────────────
// 边界（都是实测/契约决定的，不是随手写的）：
//   · SVG 是后端整段 innerHTML 注入的，所以用 MutationObserver 重挂，不假设生命周期；
//   · 图层开关只切 display，不重绘 —— 重绘会让「字节不变」这条自证失效；
//   · 缩放只改外层 transform，不动 viewBox —— 图仍按自身比例缩放，不裁不拉伸；
//   · 灯位只显示数据里真有的：序号 / 坐标 / z。型号与光通量 IR 没给，就不显示。
const OV_LAYERS = { base: 'gs-base', room: 'gs-room', furn: 'gs-furn', lum: 'gs-lum' };
const ovBox = $('overlay-box');
const ovTip = $('ov-tip');
const ovView = { k: 1, x: 0, y: 0 };
let ovSvg = null;
let ovDrag = null;
let ovMoved = false;
// 核对图三视图：overlay（核对图）/ isolux（等照度热力图）/ c0（C0 朝向图）。
// planView 决定 #ov-tools 是否显示；shownSvg 记住当前画布上的 SVG 文本，避免同视图重复注入把缩放冲掉。
let planView = 'overlay';
let shownSvg = '';

function ovApply() {
  if (!ovSvg) return;
  ovSvg.style.transform = `translate(${ovView.x}px,${ovView.y}px) scale(${ovView.k})`;
}

function ovReset() {
  ovView.k = 1; ovView.x = 0; ovView.y = 0;
  ovApply();
  ovTip.hidden = true;
}

function ovZoomAt(cx, cy, factor) {
  const k = Math.min(8, Math.max(0.5, ovView.k * factor));
  if (k === ovView.k) return;
  const r = k / ovView.k;
  ovView.x = cx - (cx - ovView.x) * r;
  ovView.y = cy - (cy - ovView.y) * r;
  ovView.k = k;
  ovApply();
}

function ovLayers() {
  if (!ovSvg) return;
  document.querySelectorAll('#ov-tools .pill[data-layer]').forEach((b) => {
    const g = ovSvg.querySelector('g.' + OV_LAYERS[b.dataset.layer]);
    if (g) g.style.display = b.classList.contains('on') ? '' : 'none';
  });
}

function ovSync() {
  // 图层胶囊只在核对图视图下有意义：热力图/C0 视图里没有 gs-base/room/furn/lum 分组。
  const toolsOn = !!ovSvg && planView === 'overlay';
  $('ov-tools').hidden = !toolsOn;
  if (!toolsOn) { ovTip.hidden = true; }
  if (!ovSvg) return;
  ovLayers();
}

new MutationObserver(() => {
  const s = ovBox.querySelector('svg');
  if (s === ovSvg) return;
  ovSvg = s;
  ovReset();
  ovSync();
}).observe(ovBox, { childList: true });

document.querySelectorAll('#ov-tools .pill[data-layer]').forEach((b) => {
  b.addEventListener('click', () => { b.classList.toggle('on'); ovLayers(); });
});
$('ov-reset').addEventListener('click', ovReset);

ovBox.addEventListener('wheel', (e) => {
  if (!ovSvg) return;
  e.preventDefault();
  const r = ovBox.getBoundingClientRect();
  ovZoomAt(e.clientX - r.left, e.clientY - r.top, e.deltaY < 0 ? 1.12 : 1 / 1.12);
}, { passive: false });

ovBox.addEventListener('pointerdown', (e) => {
  if (!ovSvg || e.button !== 0) return;
  ovDrag = { x: e.clientX, y: e.clientY, vx: ovView.x, vy: ovView.y };
  ovMoved = false;
  ovBox.classList.add('grabbing');
  ovBox.setPointerCapture(e.pointerId);
});
ovBox.addEventListener('pointermove', (e) => {
  if (!ovDrag) return;
  const dx = e.clientX - ovDrag.x, dy = e.clientY - ovDrag.y;
  if (Math.abs(dx) + Math.abs(dy) > 3) ovMoved = true;
  ovView.x = ovDrag.vx + dx;
  ovView.y = ovDrag.vy + dy;
  ovApply();
});
['pointerup', 'pointercancel'].forEach((t) => ovBox.addEventListener(t, () => {
  ovDrag = null;
  ovBox.classList.remove('grabbing');
}));
ovBox.addEventListener('dblclick', () => { if (ovSvg) ovReset(); });

// 点灯位：只报数据里有的东西。拖动时松手不算点击（ovMoved）。
ovBox.addEventListener('click', (e) => {
  if (!ovSvg || ovMoved) return;
  const c = e.target.closest && e.target.closest('circle[data-x]');
  if (!c) { ovTip.hidden = true; return; }
  const no = Number(c.dataset.i) + 1;
  const z = c.dataset.z ? `${c.dataset.z} m` : '—';
  ovTip.innerHTML = `<b>${no} 号灯</b><br><span class="k">坐标</span> x ${esc(c.dataset.x)} · y ${esc(c.dataset.y)} m`
    + `<br><span class="k">安装高度</span> ${esc(z)}`;
  const r = ovBox.getBoundingClientRect();
  ovTip.hidden = false;
  const tw = ovTip.offsetWidth, th = ovTip.offsetHeight;
  let px = e.clientX - r.left + 12, py = e.clientY - r.top + 12;
  if (px + tw > r.width - 6) px = Math.max(6, e.clientX - r.left - tw - 12);
  if (py + th > r.height - 6) py = Math.max(6, e.clientY - r.top - th - 12);
  ovTip.style.left = px + 'px';
  ovTip.style.top = py + 'px';
});
// 图外点一下收浮层
document.addEventListener('click', (e) => {
  if (!ovTip.hidden && !ovBox.contains(e.target)) ovTip.hidden = true;
});

// 空格复位：只在没焦点输入框时生效，别抢用户打字
window.addEventListener('keydown', (e) => {
  if (e.code !== 'Space' || !ovSvg) return;
  const t = e.target;
  if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
  e.preventDefault();
  ovReset();
});

// 摘要 → 画布联动：点「房间轮廓 / 灯位 / 家具」把对应层打开并复位。
// 不做「点未达标指标就高亮某个房间」——单房间图纸上没有对应房间，那是假联动。
const OV_FOCUS = { '房间轮廓': 'room', '灯位': 'lum', '家具': 'furn' };
$('sum-grid').addEventListener('click', (e) => {
  const cell = e.target.closest('.cell');
  if (!cell || !ovSvg) return;
  const k = (cell.querySelector('.ck') || {}).textContent || '';
  const layer = OV_FOCUS[k.trim()];
  if (!layer) return;
  const btn = document.querySelector(`#ov-tools .pill[data-layer="${layer}"]`);
  if (btn && !btn.classList.contains('on')) { btn.classList.add('on'); ovLayers(); }
  ovReset();
  const g = ovSvg.querySelector('g.' + OV_LAYERS[layer]);
  if (g) { g.classList.add('hl'); setTimeout(() => g.classList.remove('hl'), 900); }
});
ovSync();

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
let LAST_IR = '';
// 解析这一次运行的 id：方案（lamp_plan.json）与 STF 必须落进同一个 run，
// 否则「STF 按型号命名」读不到刚生成的方案。RUN.job 是运行区当前 job，不是同一件事。
let LAST_RUN = '';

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

// ── 按方案换型：位置来自补灯图，动作数 = 型号数 ────────────────────
// STF 导入时灯位已按补灯图坐标就位（占位符），缺的只是配光。
// 所以这里不点画布、不自动布灯：一次型号一次「更换该类型的所有灯具」。
$('lamp-batch').onclick = async () => {
  const evo = ($('evo')?.value || '').trim();
  if (evo && EVO_PROBE_STATE && EVO_PROBE_STATE.has_furniture) {
    hint($('act-hint'), '该 .evo 已有家具，请用上方「在原工程原地换型（保留家具）」，或清空工程 .evo 栏再从图纸新建', 'warn');
    if ($('btn-evo-replace-inplace')) $('btn-evo-replace-inplace').focus();
    return;
  }
  const incFurn = !evo && Boolean($('chk-include-furniture')?.checked);
  const ok = await askConfirm('按方案换型',
    (evo ? '按当前工程关联方案批换配光' : '将自动确保 STF 带上所选型号、未开 DIALux 时自动启动并由图纸新建 room.evo，再按型号批量换配光')
    + (incFurn ? '，并在换灯后按图纸自动摆入家具尺寸块' : '')
    + '。跑起来后请勿移动鼠标。',
    '开始换型');
  if (!ok) return;
  const payload = {};
  const rid = LAST_RUN || RUN.job;
  if (rid) payload.run_id = rid;
  // 启动 DIALux 会新建一次 run；换型必须把界面填的工程路径直接带过去，
  // 不能只靠解析那次 run 的详情去找——找不到就不会起任何步骤，看着像「没反应」。
  if (evo) payload.evo = evo;
  if (incFurn) {
    payload.include_furniture = true;
    if (LAST_IR) payload.ir_path = LAST_IR;
  }
  await startJob('/real/replace_from_plan', payload,
                 incFurn ? '正在建房、换配光并自动装填家具…' : '正在按型号批量换配光（动作数 = 型号数）…');
};

// 手动兜底：DIALux 的占位原型名（点灯位 N）由它自己生成，按型号名找不到源类型。
// 用户在 DIALux 里点好源灯位后走这条：不猜选择，只做换型。
$('lamp-batch-manual').onclick = async () => {
  const ok = await askConfirm('继续换型（已手动选好灯位）',
    '确认你已经在 DIALux 里选中了要替换的源灯位（灯具目录里那一项）。'
    + '工具不会再自动查找源类型，直接按型号换配光。', '开始换型');
  if (!ok) return;
  const payload = { assume_selected: true };
  const rid = LAST_RUN || RUN.job;
  if (rid) payload.run_id = rid;
  const evo = ($('evo')?.value || '').trim();
  if (evo) payload.evo = evo;
  await startJob('/real/replace_from_plan', payload, '正在换配光（使用你手动选好的源灯位）…');
};

// ── 核对图三视图 + 离线热力图 / DALI 调光（v0.12.0）──────────────────────────
// 只接已上线的 POST /api/photometry/evaluate 与 /api/photometry/dimming，不改后端。
// 三视图共用 #overlay-box 这块画布：切视图就是把对应 SVG 文本重放进去，
// MutationObserver 会重新挂 ovSvg 并复位缩放/拖拽，所以缩放平移逻辑一套复用。
const PHOTO_VIZ = {
  overlaySvg: '', isoluxBeforeSvg: '', isoluxDimmedSvg: '', c0Svg: '', ugrSvg: '',
  isoluxMode: 'before', dimming: null, eval: null,
};
const LEGEND_TEXT = {
  overlay: '蓝＝房间 ／ 橙＝家具 ／ 黑点＝灯位，压在图纸线条上，重合即对',
  isolux: '颜色越暖照度越高（进程内直算预估，未计墙顶互反射）',
  c0: '箭头表示灯具 C0 朝向与安装位置',
  ugr: '逐席位统一眩光值 UGR（国标限值 ≤ 19；未在 DIALux 布测时诚实显示空态）',
  iso3d: '2.5D/3D 空间轴测（拖拽旋转 · 吊顶 Z / 门窗 / 家具 / 倾角光锥与热力联动）',
};

function svgForView(mode) {
  if (mode === 'isolux') {
    return (PHOTO_VIZ.isoluxMode === 'after' && PHOTO_VIZ.isoluxDimmedSvg)
      ? PHOTO_VIZ.isoluxDimmedSvg : PHOTO_VIZ.isoluxBeforeSvg;
  }
  if (mode === 'c0') return PHOTO_VIZ.c0Svg;
  if (mode === 'ugr') return PHOTO_VIZ.ugrSvg;
  return PHOTO_VIZ.overlaySvg;
}

const INITIAL_OV_HTML = $('overlay-box') ? $('overlay-box').innerHTML : '';

function paintPlanSvg(svg) {
  if (!svg) {
    if (shownSvg) {
      $('overlay-box').innerHTML = INITIAL_OV_HTML;
      const mk = $('ov-make');
      if (mk) mk.onclick = () => $('overlay').click();
      shownSvg = '';
    }
    return;
  }
  if (svg === shownSvg) return;   // 同视图同 SVG 不重放，保住当前缩放平移
  $('overlay-box').innerHTML = svg;
  shownSvg = svg;
}

function renderPhotoBanner(mode, svg) {
  const banner = $('photo-banner');
  if (!banner) return;
  const show = (mode !== 'overlay' && !!svg) || (mode === 'iso3d' && !!ISO3D.scene);
  banner.hidden = !show;
  if (!show) return;
  const dm = PHOTO_VIZ.dimming;
  if (mode === 'iso3d') {
    const hm = ISO3D.scene?.heatmap;
    const avgTxt = hm && hm.predicted_avg_lx != null ? ` · 预估平均 ${rnum(hm.predicted_avg_lx, 1)} lx` : '';
    banner.textContent = `预估轨 · 2.5D/3D 轴测空间预览${avgTxt}（拖拽画布可旋转，不替代 DIALux 实测）`;
    return;
  }
  if (mode === 'isolux' && dm) {
    const isAfter = PHOTO_VIZ.isoluxMode === 'after' && !!PHOTO_VIZ.isoluxDimmedSvg;
    const bAvg = rnum((dm.before || {}).predicted_avg_lx, 1);
    const aAvg = rnum((dm.after || {}).predicted_avg_lx, 1);
    const pct = rnum((dm.delta || {}).power_saving_pct, 1);
    const desc = isAfter
      ? `调光后热力图（平均 ${aAvg} lx · 节能 ${pct}% · 同色标对比，不替代 DIALux 实测）`
      : `调光前满功率热力图（平均 ${bAvg} lx · 预估轨，不替代 DIALux 实测）`;
    banner.innerHTML = `<span class="pb-txt">${esc(desc)}</span>`
      + `<button id="btn-banner-before" class="btn sm ${isAfter ? '' : 'on'}" type="button" ${PHOTO_VIZ.isoluxBeforeSvg ? '' : 'disabled'}>调光前</button>`
      + `<button id="btn-banner-after" class="btn sm ${isAfter ? 'on' : ''}" type="button" ${PHOTO_VIZ.isoluxDimmedSvg ? '' : 'disabled'}>调光后</button>`;
    const bb = $('btn-banner-before');
    const ba = $('btn-banner-after');
    if (bb) bb.onclick = () => { PHOTO_VIZ.isoluxMode = 'before'; renderPhotoResult(); setPlanView('isolux'); };
    if (ba) ba.onclick = () => { if (!PHOTO_VIZ.isoluxDimmedSvg) return; PHOTO_VIZ.isoluxMode = 'after'; renderPhotoResult(); setPlanView('isolux'); };
    return;
  }
  if (mode === 'ugr') {
    banner.textContent = '实测轨 · 逐席位 UGR 眩光分布（未在 DIALux 放观察点时保留空态，绝不估算）';
    return;
  }
  banner.textContent = '预估轨 · 未标定相对排序，不替代 DIALux 实测';
}

function setPlanView(mode) {
  mode = (mode === 'isolux' || mode === 'c0' || mode === 'ugr' || mode === 'iso3d') ? mode : 'overlay';
  const is3d = mode === 'iso3d';
  if ($('overlay-box')) $('overlay-box').hidden = is3d;
  if ($('iso3d-wrap')) $('iso3d-wrap').hidden = !is3d;
  if ($('iso3d-tools')) $('iso3d-tools').hidden = !is3d;
  if (is3d) {
    document.querySelectorAll('.view-tab').forEach((b) => {
      const on = b.dataset.view === mode;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const lg = document.querySelector('.ov-legend');
    if (lg) lg.textContent = LEGEND_TEXT[mode];
    planView = mode;
    ovSync();
    openIso3dView();
    return;
  }
  const svg = svgForView(mode);
  if (mode === 'ugr' && !svg) {
    runUgrSvg();
    return;
  }
  if (mode !== 'overlay' && mode !== 'ugr' && !svg) {
    if (!LAST_RUN && !LAST_IR) {
      hint($('act-hint'), '先在第 1 步完成「解析并核对」', 'warn');
      return;                             // 没有解析数据：保持当前视图，只提示空态
    }
    runPhotometryEval(mode);              // 已解析：自动拉取并展示对应 SVG
    return;
  }
  document.querySelectorAll('.view-tab').forEach((b) => {
    const on = b.dataset.view === mode;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  const lg = document.querySelector('.ov-legend');
  if (lg) lg.textContent = LEGEND_TEXT[mode];
  planView = mode;
  paintPlanSvg(svg);
  renderPhotoBanner(mode, svg);
  ovSync();
}

function _weightRows(dm) {
  const gw = dm.group_weights;
  if (gw && typeof gw === 'object' && !Array.isArray(gw)) {
    return Object.keys(gw).map((k) => [k, gw[k]]);
  }
  if (Array.isArray(gw)) {
    return gw.map((x) => (Array.isArray(x) ? x : [x.group ?? x.id ?? '—', x.weight ?? x.w]));
  }
  const ws = Array.isArray(dm.weights) ? dm.weights : [];
  if (ws.length && typeof ws[0] === 'object') {
    return ws.map((x) => [x.group ?? x.id ?? '—', x.weight ?? x.w]);
  }
  if (ws.length) {
    const nums = ws.map(Number).filter(Number.isFinite);
    if (nums.length) {
      const mn = Math.min(...nums), mx = Math.max(...nums);
      return [['逐灯', `${nums.length} 盏 · ${mn.toFixed(2)}–${mx.toFixed(2)}`]];
    }
  }
  return [];
}

function renderWeights(dm) {
  const rows = _weightRows(dm);
  if (!rows.length) return '';
  const trs = rows.map(([g, w]) => {
    const val = (typeof w === 'number' && Number.isFinite(w)) ? w.toFixed(3) : String(w);
    return `<tr><td>${esc(g)}</td><td>${esc(val)}</td></tr>`;
  }).join('');
  return `<table class="photo-weights"><thead><tr><th>分组</th><th>调光系数</th></tr></thead><tbody>${trs}</tbody></table>`;
}

function renderPhotoResult() {
  const box = $('photo-result');
  if (!box) return;
  const ev = PHOTO_VIZ.eval;
  const dm = PHOTO_VIZ.dimming;
  if (!ev && !dm) { box.hidden = true; box.innerHTML = ''; return; }
  const parts = [];
  if (ev) {
    parts.push(`<div class="photo-metrics">
      <span>预估平均照度 <b>${rnum(ev.predicted_avg_lx, 1)}</b><i>lx</i></span>
      <span>U₀ <b>${rnum(ev.predicted_u0, 3)}</b></span>
      <span>LPD <b>${rnum(ev.predicted_lpd_w_m2, 2)}</b><i>W/m²</i></span>
    </div>`);
  }
  if (dm) {
    const b = dm.before || {}, a = dm.after || {}, d = dm.delta || {};
    parts.push(`<div class="photo-metrics">
      <span>调光前 <b>${rnum(b.installed_power_w, 0)}</b> W · <b>${rnum(b.predicted_avg_lx, 1)}</b><i>lx</i> · <b>${rnum(b.installed_lpd_w_m2, 2)}</b><i>W/m²</i></span>
      <span>调光后 <b>${rnum(a.dimmed_power_w, 0)}</b> W · <b>${rnum(a.predicted_avg_lx, 1)}</b><i>lx</i> · <b>${rnum(a.dimmed_lpd_w_m2, 2)}</b><i>W/m²</i></span>
      <span class="${dm.achievable ? 'ok' : 'warn'}">节能 <b>${rnum(d.power_saving_pct, 1)}</b>% · ${dm.achievable ? '达标' : '未达标'}</span>
    </div>`);
    const sav = Number(d.power_saving_pct || 0);
    const targetLx = Number($('dim-target-lx')?.value || 0);
    const beforeLx = Number(b.predicted_avg_lx || 0);
    if (sav <= 0.1 && targetLx > 0 && beforeLx > 0 && beforeLx < targetLx) {
      const suggest = Math.max(50, Math.floor((beforeLx * 0.8) / 10) * 10);
      parts.push(`<p class="photo-disc">提示：当前满功率预估 ${rnum(beforeLx, 1)} lx 已低于目标 ${rnum(targetLx, 0)} lx，DALI 调光只能调暗不能调亮，因此全亮维持 100%（节能 0%）。把「目标照度」调低（例如 ${suggest} lx）或换更高光通量灯具，再点优化即可看到调光节能与热力图变化。</p>`);
    }
    const isAfter = PHOTO_VIZ.isoluxMode === 'after' && !!PHOTO_VIZ.isoluxDimmedSvg;
    parts.push(`<div class="photo-iso">
      <button id="btn-iso-before" class="btn sm ${isAfter ? '' : 'on'}" type="button" ${PHOTO_VIZ.isoluxBeforeSvg ? '' : 'disabled'}>调光前热力图</button>
      <button id="btn-iso-after" class="btn sm ${isAfter ? 'on' : ''}" type="button" ${PHOTO_VIZ.isoluxDimmedSvg ? '' : 'disabled'}>调光后热力图</button>
    </div>`);
    parts.push(renderWeights(dm));
    if (dm.disclaimer) parts.push(`<p class="photo-disc">${esc(dm.disclaimer)}</p>`);
  } else if (ev && ev.disclaimer) {
    parts.push(`<p class="photo-disc">${esc(ev.disclaimer)}</p>`);
  }
  box.innerHTML = parts.join('');
  box.hidden = false;
  const bb = $('btn-iso-before');
  const ba = $('btn-iso-after');
  if (bb) bb.onclick = () => { PHOTO_VIZ.isoluxMode = 'before'; renderPhotoResult(); setPlanView('isolux'); };
  if (ba) ba.onclick = () => {
    if (!PHOTO_VIZ.isoluxDimmedSvg) return;
    PHOTO_VIZ.isoluxMode = 'after'; renderPhotoResult(); setPlanView('isolux');
  };
}

async function runPhotometryEval(targetMode) {
  targetMode = (targetMode === 'c0') ? 'c0' : 'isolux';
  if (!LAST_RUN && !LAST_IR) {
    hint($('act-hint'), '先在第 1 步完成「解析并核对」', 'warn');
    setActiveStep(1);
    return;
  }
  hint($('act-hint'), '估算热力图中…', 'busy');
  const payload = { target_lx: Number($('target')?.value) || 300 };
  if (LAST_RUN) payload.run_id = LAST_RUN;
  if (LAST_IR) payload.ir = LAST_IR;
  let r;
  try { r = await post('/photometry/evaluate', payload); }
  catch (e) { hint($('act-hint'), '异常：' + e.message, 'warn'); return; }
  if (!r || !r.ok) return hint($('act-hint'), '估算没做成：' + why(r), 'warn');
  PHOTO_VIZ.eval = r;
  try {
    if (r.urls?.isolux_predicted_svg) PHOTO_VIZ.isoluxBeforeSvg = await (await fetch(r.urls.isolux_predicted_svg)).text();
    if (r.urls?.c0_orientation_svg) PHOTO_VIZ.c0Svg = await (await fetch(r.urls.c0_orientation_svg)).text();
  } catch (e) { /* SVG 拉取失败不致命，指标已拿到 */ }
  RES.est = { available: true, source: 'photometry_eval',
              e_avg: r.predicted_avg_lx, e_min: r.predicted_min_lx, u0: r.predicted_u0 };
  renderRes();
  PHOTO_VIZ.isoluxMode = 'before';
  renderPhotoResult();
  if (svgForView(targetMode)) setPlanView(targetMode);   // SVG 没拉到就不硬切，避免空转
  hint($('act-hint'), `预估 ${rnum(r.predicted_avg_lx, 1)} lx · U₀ ${rnum(r.predicted_u0, 3)}`, 'ok');
}

async function runDimming() {
  if (!LAST_RUN && !LAST_IR) {
    hint($('act-hint'), '先在第 1 步完成「解析并核对」', 'warn');
    setActiveStep(1);
    return;
  }
  hint($('act-hint'), 'DALI 调光优化中…', 'busy');
  const payload = {
    target_lx: Number($('dim-target-lx').value) || 500,
    target_u0: Number($('dim-target-u0').value) || 0.50,
    group_by_model: Boolean($('dim-group-model').checked),
  };
  if (LAST_RUN) payload.run_id = LAST_RUN;
  if (LAST_IR) payload.ir = LAST_IR;
  let r;
  try { r = await post('/photometry/dimming', payload); }
  catch (e) { hint($('act-hint'), '异常：' + e.message, 'warn'); return; }
  if (!r || !r.ok) return hint($('act-hint'), '调光没做成：' + why(r), 'warn');
  PHOTO_VIZ.dimming = r;
  try {
    if (r.urls?.isolux_dimmed_svg) PHOTO_VIZ.isoluxDimmedSvg = await (await fetch(r.urls.isolux_dimmed_svg)).text();
  } catch (e) { /* 同上 */ }
  PHOTO_VIZ.isoluxMode = 'after';
  renderPhotoResult();
  if (svgForView('isolux')) setPlanView('isolux');
  const savPct = Number(r.delta?.power_saving_pct || 0);
  const aftLx = Number(r.after?.predicted_avg_lx || 0);
  const befLx = Number(r.before?.predicted_avg_lx || 0);
  if (savPct <= 0.1 && befLx > 0 && befLx < payload.target_lx) {
    const suggest = Math.max(50, Math.floor((befLx * 0.8) / 10) * 10);
    hint($('act-hint'), `满功率预估 ${rnum(befLx, 1)} lx 低于目标 ${payload.target_lx} lx，全亮维持 100%（调低到 ${suggest} lx 可看调光变化）`, 'warn');
  } else {
    hint($('act-hint'), `节能 ${rnum(savPct, 1)}% · 调光后 ${rnum(aftLx, 1)} lx`, 'ok');
  }
}

document.querySelectorAll('.view-tab').forEach((b) => {
  b.addEventListener('click', () => setPlanView(b.dataset.view));
});
if ($('btn-photo-open')) {
  $('btn-photo-open').onclick = () => {
    setActiveStep(3);
    const panel = $('panel-photo');
    if (panel) panel.hidden = false;
    if ($('toggle-photo')) $('toggle-photo').textContent = '收起热力图与调光';
    hint($('act-hint'), '在第 3 步面板里点「估算热力图」或「DALI 调光优化」');
  };
}
if ($('toggle-photo')) {
  $('toggle-photo').onclick = () => {
    setActiveStep(3);
    const panel = $('panel-photo');
    if (!panel) return;
    panel.hidden = !panel.hidden;
    $('toggle-photo').textContent = panel.hidden ? '离线热力图与 DALI 调光' : '收起热力图与调光';
  };
}
if ($('btn-eval-ies')) $('btn-eval-ies').onclick = () => runPhotometryEval('isolux');
if ($('btn-dim-opt')) $('btn-dim-opt').onclick = () => runDimming();

// #target 变化时，若用户没手动改过调光目标照度，就同步一份参考值（不强制覆盖）。
let dimTargetTouched = false;
if ($('dim-target-lx')) $('dim-target-lx').addEventListener('input', () => { dimTargetTouched = true; });
if ($('target')) $('target').addEventListener('change', () => {
  if (!dimTargetTouched && $('dim-target-lx')) $('dim-target-lx').value = $('target').value;
});

// ── v0.13.0 / v1.11.0 场景智能分流（已有 .evo 原地换型 + 从图纸建房摆家具）──────────
let EVO_PROBE_TIMER = null;
let EVO_PROBE_STATE = null;
let REC_PLANS = [];

function _readyLampOptionsHtml() {
  const ready = (LAMP.items || []).filter((i) => i && i.ies_ok && i.ies_path);
  const preSku = LAMP.sel.size === 1 ? [...LAMP.sel][0] : '';
  const opts = ['<option value="">— 保持不变 —</option>'];
  ready.forEach((it) => {
    const sku = it.sku || it.item_id || '';
    const label = `${it.model || sku}${it.power_w != null ? ' · ' + it.power_w + 'W' : ''}${it.flux_lm != null ? ' · ' + Math.round(it.flux_lm) + 'lm' : ''}`;
    const sel = (preSku && sku === preSku) ? ' selected' : '';
    opts.push(`<option value="${esc(sku)}"${sel}>${esc(label)}</option>`);
  });
  return opts.join('');
}

function renderEvoProbe(state) {
  const box = $('evo-probe');
  if (!box) return;
  if (!state || !state.message) {
    box.hidden = true;
    box.innerHTML = '';
    box.dataset.kind = '';
    return;
  }
  box.hidden = false;
  box.dataset.kind = state.kind || '';

  let protoHtml = '';
  let acts = '';
  if (state.inplace && Array.isArray(state.prototypes) && state.prototypes.length) {
    const optsHtml = _readyLampOptionsHtml();
    const rows = state.prototypes.map((p, idx) => {
      const disp = p.display_name || p.article_name || p.article_no || `灯型 #${p.id || idx + 1}`;
      const srcKey = p.source_key || p.article_name || p.article_no || p.brand || disp;
      const cnt = p.element_count != null ? `${p.element_count} 盏` : '—';
      const ord = p.is_placeholder ? (idx + 1) : 0;
      return `<div class="ep-row">`
        + `<span class="ep-src" title="${esc(disp)}">${esc(disp)}</span>`
        + `<span class="ep-cnt">${esc(cnt)}</span>`
        + `<select class="ep-map-sel" data-src="${esc(srcKey)}" data-ord="${ord}" aria-label="替换 ${esc(disp)}">${optsHtml}</select>`
        + `</div>`;
    }).join('');
    protoHtml = `<div class="ep-table">${rows}</div>`;
    acts = `<div class="ep-acts">`
      + `<button class="btn sm primary" id="btn-evo-replace-inplace" type="button">在原工程原地换型（保留家具）</button>`
      + `<button class="btn sm" id="btn-evo-apply-sel" type="button" title="把上方灯具表唯一勾选的型号填到全部行">套用上方已勾型号</button>`
      + (state.canAppendFurniture
        ? `<button class="btn sm" id="btn-evo-append-furn" type="button">仅补摆家具</button>`
        : '')
      + `</div>`;
  } else {
    const chk = state.hasIrFurniture
      ? `<label class="ep-chk"><input type="checkbox" id="chk-include-furniture" checked> 建房换灯后自动摆家具（${state.irFurnitureCount} 件尺寸块）</label>`
      : '';
    const furnActs = state.skipFurniture
      ? ''
      : `<button class="btn sm" id="btn-furn-preview" type="button">预演家具匹配</button>`
        + `<button class="btn sm" id="btn-setup-scene" type="button">${state.hasRoom ? '自动装填家具' : '一键建房装家具'}</button>`;
    acts = (chk || furnActs) ? `<div class="ep-acts">${chk}${furnActs}</div>` : '';
  }

  const preview = state.previewHtml ? `<div class="ep-msg" style="flex-basis:100%">${state.previewHtml}</div>` : '';
  box.innerHTML = `<span class="ep-msg">${esc(state.message)}</span>${acts}${protoHtml}${preview}`;
  if ($('btn-evo-replace-inplace')) $('btn-evo-replace-inplace').onclick = () => runInplaceEvoReplace();
  if ($('btn-evo-apply-sel')) {
    $('btn-evo-apply-sel').onclick = () => {
      if (LAMP.sel.size !== 1) return hint($('act-hint'), '请在上方灯具列表先勾选 1 个目标型号', 'warn');
      const sku = [...LAMP.sel][0];
      box.querySelectorAll('.ep-map-sel').forEach((sel) => { sel.value = sku; });
    };
  }
  if ($('btn-furn-preview')) $('btn-furn-preview').onclick = () => previewFurnitureMatch();
  if ($('btn-setup-scene')) $('btn-setup-scene').onclick = () => runSetupScene();
  if ($('btn-evo-append-furn')) $('btn-evo-append-furn').onclick = () => runSetupScene();
}

async function runInplaceEvoReplace() {
  const evo = ($('evo')?.value || '').trim();
  if (!evo) return hint($('act-hint'), '请先填入或选择现有 .evo 工程路径', 'warn');
  const box = $('evo-probe');
  const sels = box ? [...box.querySelectorAll('.ep-map-sel')] : [];
  const mappings = [];
  sels.forEach((sel) => {
    const sku = (sel.value || '').trim();
    if (!sku) return;
    const row = (LAMP.items || []).find((i) => (i.sku || i.item_id) === sku);
    const m = {
      source_prototype: sel.dataset.src || '',
      sku,
    };
    const ord = Number(sel.dataset.ord || 0);
    if (ord > 0) m.source_ordinal = ord;
    if (row) {
      if (row.ies_path) m.ies_path = row.ies_path;
      if (row.ies_sha256) m.ies_sha256 = row.ies_sha256;
      if (row.model) m.prototype_name = row.model;
    }
    mappings.push(m);
  });
  if (!mappings.length) {
    return hint($('act-hint'), '请先为至少 1 个原工程灯型选择要换的新型号', 'warn');
  }
  const ok = await askConfirm(
    '在原工程原地换型（保留家具）',
    `将在 ${evo} 中原地替换 ${mappings.length} 个灯型，不重导 STF、不改动房间和家具。若 DIALux 未打开将自动启动该工程。`,
    '开始原地换型',
  );
  if (!ok) return;
  await startJob('/real/replace_in_evo', { evo, mappings }, '正在原工程原地换型（保留家具）…');
}

async function probeEvoScene() {
  const evo = ($('evo')?.value || '').trim();
  const rid = LAST_RUN || RUN.job;
  const furnN = Number(SUM?.furniture?.count || 0);
  if (!evo) {
    EVO_PROBE_STATE = null;
    if ((rid || LAST_IR) && furnN > 0) {
      renderEvoProbe({
        kind: 'warn',
        hasRoom: false,
        skipFurniture: false,
        hasIrFurniture: true,
        irFurnitureCount: furnN,
        message: `未填 .evo（从图纸新建模式）：点下方「按型号批量换型」可一次完成建房、换灯与摆家具`,
      });
    } else {
      renderEvoProbe(null);
    }
    return;
  }
  let r;
  try {
    r = await post('/evo/inspect', { evo, ...(rid ? { run_id: rid } : {}) });
  } catch {
    EVO_PROBE_STATE = null;
    return;
  }
  if (!r || !r.ok) {
    EVO_PROBE_STATE = null;
    renderEvoProbe({
      kind: 'warn',
      hasRoom: false,
      skipFurniture: false,
      message: (r && (r.error || r.message)) || '无法快检该 .evo 工程（启动后将按图纸建房）',
    });
    return;
  }
  const sr = r.scene_routing || {};
  EVO_PROBE_STATE = r;
  if (sr.has_room && Number(r.luminaire_count || 0) > 0 && Array.isArray(r.prototypes) && r.prototypes.length) {
    if (!LAMP.loaded) await loadLamps();
    renderEvoProbe({
      kind: sr.skip_furniture ? 'ok' : 'warn',
      hasRoom: true,
      skipFurniture: Boolean(sr.skip_furniture),
      inplace: true,
      prototypes: r.prototypes,
      canAppendFurniture: !sr.skip_furniture && Boolean(rid || LAST_IR) && furnN > 0,
      message: `原工程：${r.space_count || 0} 间房 · ${r.luminaire_count || 0} 盏灯 · ${r.furniture_count || 0} 件家具（原地换型模式，绝不重导 STF、不破坏家具）`,
    });
    return;
  }
  renderEvoProbe({
    kind: sr.skip_furniture ? 'ok' : 'warn',
    hasRoom: Boolean(sr.has_room),
    skipFurniture: Boolean(sr.skip_furniture),
    message: sr.message || (sr.skip_furniture
      ? `已检测到 ${r.furniture_count || 0} 件家具，跳过家具生成`
      : '未检测到家具，可根据图纸自动装填'),
  });
}

async function previewFurnitureMatch() {
  const rid = LAST_RUN || RUN.job;
  if (!rid && !LAST_IR) {
    return hint($('act-hint'), '先在第 1 步解析图纸，才能匹配家具库', 'warn');
  }
  let r;
  try {
    r = await post('/furniture/match', { ...(rid ? { run_id: rid } : {}), ...(LAST_IR ? { ir_path: LAST_IR } : {}) });
  } catch (e) {
    return hint($('act-hint'), String(e.message || e), 'warn');
  }
  if (!r || !r.ok) return hint($('act-hint'), why(r), 'warn');
  const cats = Object.entries(r.by_category || {}).map(([k, v]) => `${k}:${v}`).join(' · ') || '无';
  const srcLabel = r.catalog_found ? `494 条实测库 (${String(r.catalog_sha256 || '').slice(0, 8)})` : '几何启发式兜底';
  const box = $('evo-probe');
  if (box && !box.hidden) {
    const sample = (r.items || []).slice(0, 4).map((it) => `${it.category}(${it.height_m}m)`).join('、');
    const prev = box.querySelector('.ep-preview');
    const txt = `已匹配 ${r.count} 件（${cats} · 来源：${srcLabel}${sample ? ' · 示例：' + sample : ''}）`;
    if (prev) prev.textContent = txt;
    else {
      const div = document.createElement('div');
      div.className = 'ep-msg ep-preview';
      div.style.flexBasis = '100%';
      div.textContent = txt;
      box.appendChild(div);
    }
  }
  hint($('act-hint'), `家具匹配完成：共 ${r.count} 件（${cats}）`, 'ok');
}

async function runSetupScene() {
  const rid = LAST_RUN || RUN.job;
  const evo = ($('evo')?.value || '').trim();
  if (!rid && !LAST_IR && !evo) {
    return hint($('act-hint'), '先解析图纸或填入 .evo 工程路径', 'warn');
  }
  const ok = await askConfirm(
    '自动建房并装填家具',
    '若 .evo 内已有家具将自动跳过；否则将通过 STF 建房并按家具库匹配的高度逐件写入 DIALux。确认 DIALux 已准备就绪。',
    '开始装填',
  );
  if (!ok) return;
  const payload = {};
  if (rid) payload.run_id = rid;
  if (LAST_IR) payload.ir_path = LAST_IR;
  if (evo) payload.evo = evo;
  await startJob('/real/setup_scene', payload, '正在按场景分流建房并装填家具…');
}

function renderRecommendCards(r) {
  const box = $('lamp-rec');
  if (!box) return;
  const plans = (r && r.plans) || [];
  if (!plans.length) {
    box.hidden = true;
    box.innerHTML = '';
    REC_PLANS = [];
    return;
  }
  REC_PLANS = plans;
  box.hidden = false;
  const cards = plans.map((p, idx) => {
    const badgeCls = p.predicted_meets_target ? 'ok' : 'warn';
    const badgeTxt = p.predicted_meets_target ? '预估达标' : '低于目标';
    const grpHtml = (p.groups || []).map((g) =>
      `<li>${esc(g.symbol || g.kind)} ×${g.count} → <b>${esc(g.model || g.sku)}</b>（${rnum(g.power_w, 0) || '?'}W）</li>`
    ).join('');
    return `<div class="rec-card${idx === 0 ? ' best' : ''}">`
      + `<div class="rec-top"><b>#${p.rank} ${esc(p.label || '推荐方案')}</b><span class="rec-badge ${badgeCls}">${badgeTxt}</span></div>`
      + `<ul class="rec-groups">${grpHtml}</ul>`
      + `<div class="rec-metrics">预估 Ē=${rnum(p.predicted_avg_lx, 1)} lx · U₀=${rnum(p.predicted_u0, 2)} · ${rnum(p.predicted_installed_power_w, 0)} W · LPD ${rnum(p.predicted_lpd_w_m2, 2)} W/m²</div>`
      + `<div class="rec-foot"><button class="btn sm rec-adopt" type="button" data-rec-idx="${idx}">采用</button></div>`
      + `</div>`;
  }).join('');
  box.innerHTML = `<div class="rec-head"><b>快速选灯 Top-${plans.length}（目标 ${r.target_lx} lx · ${r.elapsed_ms} ms）</b>`
    + `<span class="hint">${esc(r.disclaimer || '')}</span></div>`
    + `<div class="rec-grid">${cards}</div>`;
  box.querySelectorAll('.rec-adopt').forEach((btn) => {
    btn.onclick = () => adoptRecommendPlan(Number(btn.dataset.recIdx));
  });
}

async function recommendLamps() {
  const rid = LAST_RUN || RUN.job;
  if (!rid && !LAST_IR) {
    $('lamp-hint').textContent = '先在第 1 步解析图纸，才能一键快速选灯。';
    return;
  }
  const btn = $('lamp-recommend-btn');
  if (btn) btn.disabled = true;
  $('lamp-hint').textContent = '正在扫描本地灯库并计算多组灯位推荐方案…';
  const payload = {
    ...(rid ? { run_id: rid } : {}),
    ...(LAST_IR ? { ir_path: LAST_IR } : {}),
    target_lx: Number($('dim-target-lx')?.value) || Number($('target')?.value) || 300,
    u0_min: Number($('dim-target-u0')?.value) || 0.60,
    top_k: 3,
  };
  const cct = $('lamp-cct')?.value.trim();
  const maxW = $('lamp-maxw')?.value.trim();
  if (cct) payload.cct_k = Number(cct);
  if (maxW) payload.max_power = Number(maxW);
  let r;
  try {
    r = await post('/lamps/recommend', payload);
  } catch (e) {
    $('lamp-hint').textContent = String(e.message || e);
    if (btn) btn.disabled = false;
    return;
  }
  if (btn) btn.disabled = false;
  if (!r || !r.ok) {
    $('lamp-hint').textContent = (r && (r.message || r.error)) || '快速选灯没算出方案';
    renderRecommendCards(null);
    return;
  }
  renderRecommendCards(r);
  $('lamp-hint').textContent = `已给出 ${r.plans.length} 套原厂配光方案（评估 ${r.evaluated_combinations} 种组合 · ${r.elapsed_ms} ms），点「采用」一键落盘并出热力图。`;
}

async function adoptRecommendPlan(idx) {
  const plan = REC_PLANS[idx];
  if (!plan) return;
  if ($('lamp-source') && $('lamp-source').value !== 'local') {
    $('lamp-source').value = 'local';
    await loadLamps();
  }
  LAMP.sel.clear();
  (plan.skus || []).forEach((s) => LAMP.sel.add(s));
  document.querySelectorAll('#lamp-list input[type="checkbox"][data-sku]').forEach((cb) => {
    cb.checked = LAMP.sel.has(cb.dataset.sku);
  });
  const mapRes = await mapLamps(plan.assignments || {}, plan.skus || []);
  if (mapRes && mapRes.status === 'ok') {
    await runPhotometryEval('isolux');
    $('lamp-hint').textContent = `已采用「${plan.label || '推荐方案'}」并落盘 lamp_plan.json，已刷新热力图与 C0 朝向预览。`;
  }
}

if ($('lamp-recommend-btn')) $('lamp-recommend-btn').onclick = () => recommendLamps();
if ($('evo')) {
  $('evo').addEventListener('change', () => probeEvoScene());
  $('evo').addEventListener('input', () => {
    clearTimeout(EVO_PROBE_TIMER);
    EVO_PROBE_TIMER = setTimeout(probeEvoScene, 350);
  });
}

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

function updateCompareCount() {
  if ($('compare-count')) {
    $('compare-count').textContent = `已保存 ${COMPARE_VARIANTS.length} 个对比方案（至少 2 个可并排对比）`;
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
  }
  if (RES.real && RES.real.e_avg != null) {
    COMPARE_VARIANTS.push({
      label: `方案 ${COMPARE_VARIANTS.length + 1} · DIALux 实测`,
      source_track: 'measured',
      avg_lx: RES.real.e_avg,
      u0: RES.real.u0,
      ugr_max: RES.real.ugr,
      installed_lpd_w_m2: RES.real.lpd,
    });
    added += 1;
  }
  if (!added) {
    return hint($('act-hint'), '先运行「估算热力图」「DALI 调光优化」或抽取 PDF 实测后再加入对比', 'warn');
  }
  updateCompareCount();
  if ($('panel-compare')) $('panel-compare').hidden = false;
  if ($('toggle-compare')) $('toggle-compare').textContent = '收起多方案对比';
  hint($('act-hint'), `已加入对比列表（共 ${COMPARE_VARIANTS.length} 个方案）`, 'ok');
  if (COMPARE_VARIANTS.length >= 2) runCompareVariants();
}

async function runCompareVariants() {
  const body = $('compare-body');
  if (!body) return;
  if (COMPARE_VARIANTS.length < 2) {
    body.innerHTML = '<p class="hint">至少需要保存 2 个方案才能并排对比：可在第 3 步热力图/调光面板点击「加入对比方案」。</p>';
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
  const warnHtml = r.warning ? `<div class="compare-warn">${esc(r.warning)}</div>` : '';
  const trs = (r.variants || []).map((v) => {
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
  ['intent', 'purpose', 'gb', 'cfg'].forEach((p) => {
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
    if ($('ai-cfg-url')) $('ai-cfg-url').value = r.base_url || '';
    if ($('ai-cfg-model')) $('ai-cfg-model').value = r.model || 'group/deepseek';
    if ($('ai-cfg-enabled')) $('ai-cfg-enabled').checked = Boolean(r.enabled);
    if ($('ai-cfg-status')) $('ai-cfg-status').textContent = r.configured ? `已启用大模型：${r.model}（${r.base_url}）` : '当前：100% 离线确定性模式（未启用外部模型）';
    if ($('btn-ai-open')) $('btn-ai-open').textContent = r.configured ? 'AI 助手 · 已连模型' : 'AI 助手 · 离线';
  } catch { /* 静默保留离线态 */ }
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

if ($('btn-ai-open')) $('btn-ai-open').onclick = () => {
  const d = $('ai-drawer');
  if (!d) return;
  d.hidden = !d.hidden;
  if (!d.hidden) refreshAiConfigUi();
};
if ($('ai-close')) $('ai-close').onclick = () => { if ($('ai-drawer')) $('ai-drawer').hidden = true; };
if ($('ai-intent-run')) $('ai-intent-run').onclick = () => runAiIntent();
if ($('ai-purpose-run')) $('ai-purpose-run').onclick = () => runAiPurpose();
if ($('ai-gb-run')) $('ai-gb-run').onclick = () => runAiGbSearch();
if ($('lamp-ai-opt-btn')) $('lamp-ai-opt-btn').onclick = () => runAiDeepOptimize();
if ($('ai-cfg-save')) $('ai-cfg-save').onclick = async () => {
  await post('/ai/config', {
    action: 'save',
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

// ── v1.9.0 纯前端零依赖 Canvas 2.5D/3D 空间轴测预览 ───────────────────────────
const ISO3D = {
  yaw: -0.64,
  pitch: 0.56,
  scene: null,
  layers: { cones: true, heat: true, walls: true },
};

function _heatColor(val, vmin, vmax) {
  const span = Math.max(1e-6, vmax - vmin);
  const t = Math.max(0, Math.min(1, (val - vmin) / span));
  const r = Math.round(t < 0.5 ? 50 + 380 * t : 240);
  const g = Math.round(t < 0.5 ? 130 + 180 * t : 220 - 150 * (t - 0.5) * 2);
  const b = Math.round(t < 0.5 ? 220 - 260 * t : 60);
  return `rgba(${r},${g},${b},0.62)`;
}

function _polyFromItem(item) {
  if (Array.isArray(item.polygon) && item.polygon.length >= 3) {
    return item.polygon.map((p) => Array.isArray(p) ? [Number(p[0]), Number(p[1])] : [Number(p.x), Number(p.y)]);
  }
  if (Array.isArray(item.bbox) && item.bbox.length === 4) {
    const [x0, y0, x1, y1] = item.bbox.map(Number);
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  }
  if (item.x != null && item.y != null) {
    const hx = Number(item.sx || item.width || 1.0) / 2;
    const hy = Number(item.sy || item.depth || 0.8) / 2;
    const cx = Number(item.x), cy = Number(item.y);
    return [[cx - hx, cy - hy], [cx + hx, cy - hy], [cx + hx, cy + hy], [cx - hx, cy + hy]];
  }
  return [];
}

function renderIso3dScene(scene) {
  const canvas = $('iso3d-canvas');
  const wrap = $('iso3d-wrap');
  if (!canvas || !wrap) return;
  ISO3D.scene = scene || null;

  const cs = getComputedStyle(document.documentElement);
  const cFg = cs.getPropertyValue('--fg').trim() || '#2d2d2d';
  const cDim = cs.getPropertyValue('--fg-dim').trim() || '#666';
  const cLine = cs.getPropertyValue('--line-strong').trim() || '#999';
  const cAccent = cs.getPropertyValue('--accent').trim() || '#e8923c';
  const cAccentDeep = cs.getPropertyValue('--accent-deep').trim() || '#c76c19';
  const cSurface = cs.getPropertyValue('--surface').trim() || '#ffffff';
  const isDark = currentTheme();

  const w = Math.max(320, wrap.clientWidth || 640);
  const h = Math.max(220, wrap.clientHeight || 300);
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  if (!scene || !Array.isArray(scene.room_polygon) || scene.room_polygon.length < 3) {
    ctx.fillStyle = cDim;
    ctx.font = '13px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('先在第 1 步「解析并核对」或传入运行数据，即可渲染 2.5D/3D 空间轴测预览', w / 2, h / 2);
    canvas.dataset.renderedStats = JSON.stringify({ walls: 0, zones: 0, openings: 0, furniture: 0, luminaires: 0, cones: 0, heatCells: 0, theme: isDark ? 'dark' : 'light' });
    return;
  }

  const ring = scene.room_polygon.map((p) => Array.isArray(p) ? [Number(p[0]), Number(p[1])] : [Number(p.x), Number(p.y)]);
  const xs = ring.map((p) => p[0]);
  const ys = ring.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const ceilH = Math.max(2.0, Number(scene.ceiling_height_m || 3.0));
  const wpH = Number(scene.workplane_m || 0.75);
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2, cz = ceilH * 0.45;
  const span = Math.max(2.0, maxX - minX, maxY - minY, ceilH * 1.4);
  const scale = Math.min(w, h) * 0.68 / span;
  const cyaw = Math.cos(ISO3D.yaw), syaw = Math.sin(ISO3D.yaw);
  const cpitch = Math.cos(ISO3D.pitch), spitch = Math.sin(ISO3D.pitch);

  function proj(x, y, z) {
    const rx = (x - cx) * cyaw - (y - cy) * syaw;
    const ry = (x - cx) * syaw + (y - cy) * cyaw;
    const dz = z - cz;
    return {
      sx: w * 0.5 + rx * scale,
      sy: h * 0.54 + (ry * spitch - dz * cpitch) * scale,
      depth: ry * cpitch + dz * spitch,
    };
  }

  function fillPoly(pts3d, fill, stroke, lineW = 1, dash = []) {
    const ps = pts3d.map((p) => proj(p[0], p[1], p[2]));
    ctx.save();
    if (dash.length) ctx.setLineDash(dash);
    ctx.beginPath();
    ps.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.sx, p.sy) : ctx.lineTo(p.sx, p.sy)));
    ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lineW; ctx.stroke(); }
    ctx.restore();
    return ps.reduce((acc, p) => acc + p.depth, 0) / Math.max(1, ps.length);
  }

  // 1) 地面轮廓
  fillPoly(ring.map(([x, y]) => [x, y, 0]), isDark ? 'rgba(255,255,255,0.03)' : 'rgba(0,0,0,0.03)', cLine, 1.4);

  // 2) 工作面热力网格投影
  let heatCells = 0;
  const hm = scene.heatmap;
  if (ISO3D.layers.heat && hm && Array.isArray(hm.xs) && Array.isArray(hm.ys) && Array.isArray(hm.values)) {
    const hxs = hm.xs, hys = hm.ys, vals = hm.values;
    const dx = hxs.length > 1 ? Math.abs(hxs[1] - hxs[0]) * 0.5 : 0.3;
    const dy = hys.length > 1 ? Math.abs(hys[1] - hys[0]) * 0.5 : 0.3;
    const vmin = Number(hm.vmin ?? 0), vmax = Number(hm.vmax ?? 500);
    for (let iy = 0; iy < hys.length; iy++) {
      const row = vals[iy] || [];
      for (let ix = 0; ix < hxs.length; ix++) {
        const v = row[ix];
        if (v == null) continue;
        const gx = Number(hxs[ix]), gy = Number(hys[iy]);
        fillPoly(
          [[gx - dx, gy - dy, wpH], [gx + dx, gy - dy, wpH], [gx + dx, gy + dy, wpH], [gx - dx, gy + dy, wpH]],
          _heatColor(Number(v), vmin, vmax),
          null,
        );
        heatCells++;
      }
    }
  }

  // 3) 画家队列：墙体 + 家具 + 门窗 + 吊顶分区 + 光锥
  const drawables = [];
  let wallCount = 0;
  if (ISO3D.layers.walls) {
    for (let i = 0; i < ring.length; i++) {
      const [x1, y1] = ring[i];
      const [x2, y2] = ring[(i + 1) % ring.length];
      const pts = [[x1, y1, 0], [x2, y2, 0], [x2, y2, ceilH], [x1, y1, ceilH]];
      const d = pts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / 4;
      drawables.push({
        depth: d,
        draw: () => fillPoly(pts, isDark ? 'rgba(255,255,255,0.04)' : 'rgba(60,70,90,0.06)', cLine, 1.1),
      });
      wallCount++;
    }
  }

  let openCount = 0;
  (scene.openings || []).forEach((op) => {
    const c = Array.isArray(op.center) ? op.center : [op.x, op.y];
    if (c[0] == null || c[1] == null) return;
    const ox = Number(c[0]), oy = Number(c[1]);
    const ow = Math.max(0.5, Number(op.width_m || op.width || 1.2)) * 0.5;
    const oh = Math.max(0.8, Number(op.height_m || op.height || (op.kind === 'door' ? 2.1 : 1.4)));
    const z0 = op.kind === 'door' ? 0.0 : Number(op.sill_m || 0.85);
    const onYWall = Math.min(Math.abs(ox - minX), Math.abs(ox - maxX)) < Math.min(Math.abs(oy - minY), Math.abs(oy - maxY));
    const pts = onYWall
      ? [[ox, oy - ow, z0], [ox, oy + ow, z0], [ox, oy + ow, z0 + oh], [ox, oy - ow, z0 + oh]]
      : [[ox - ow, oy, z0], [ox + ow, oy, z0], [ox + ow, oy, z0 + oh], [ox - ow, oy, z0 + oh]];
    const d = pts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / 4 + 0.05;
    const isWin = String(op.kind || '').toLowerCase() === 'window';
    drawables.push({
      depth: d,
      draw: () => fillPoly(pts, isWin ? 'rgba(90,180,245,0.28)' : 'rgba(210,145,75,0.32)', isWin ? '#58b4f5' : cAccentDeep, 1.5),
    });
    openCount++;
  });

  let furnCount = 0;
  (scene.furniture || []).forEach((f) => {
    const fPoly = _polyFromItem(f);
    if (fPoly.length < 3) return;
    const fh = Math.max(0.3, Number(f.height_m || 0.75));
    const topPts = fPoly.map(([x, y]) => [x, y, fh]);
    const topD = topPts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / topPts.length;
    drawables.push({
      depth: topD,
      draw: () => {
        for (let i = 0; i < fPoly.length; i++) {
          const [x1, y1] = fPoly[i], [x2, y2] = fPoly[(i + 1) % fPoly.length];
          fillPoly([[x1, y1, 0], [x2, y2, 0], [x2, y2, fh], [x1, y1, fh]], isDark ? 'rgba(232,146,60,0.16)' : 'rgba(232,146,60,0.20)', cAccentDeep, 1);
        }
        fillPoly(topPts, isDark ? 'rgba(232,146,60,0.28)' : 'rgba(232,146,60,0.34)', cAccentDeep, 1.2);
      },
    });
    furnCount++;
  });

  let zoneCount = 0;
  (scene.ceiling_zones || []).forEach((z, zi) => {
    const zPoly = _polyFromItem(z);
    if (zPoly.length < 3) return;
    const zh = Number(z.height_m || ceilH);
    const pts = zPoly.map(([x, y]) => [x, y, zh]);
    const d = pts.reduce((a, p) => a + proj(p[0], p[1], p[2]).depth, 0) / pts.length;
    drawables.push({
      depth: d,
      draw: () => {
        fillPoly(pts, isDark ? 'rgba(130,180,255,0.10)' : 'rgba(70,130,210,0.10)', '#4b86d4', 1.4, [5, 3]);
        const lp = proj(pts[0][0], pts[0][1], zh);
        ctx.fillStyle = cFg;
        ctx.font = '11px sans-serif';
        ctx.fillText(`${z.name || '分区' + (zi + 1)} Z=${zh.toFixed(2)}m`, lp.sx + 4, lp.sy - 4);
      },
    });
    zoneCount++;
  });

  let lumCount = 0;
  let coneCount = 0;
  (scene.luminaires || []).forEach((lum) => {
    const lx = Number(lum.x), ly = Number(lum.y), lz = Number(lum.z || ceilH);
    const dim = Number(lum.dimming ?? 1.0);
    const tilt = Number(lum.tilt_deg || 0.0);
    const c0 = Number(lum.c0_deg || 0.0);
    const psi = (c0 * Math.PI) / 180;
    const beta = (tilt * Math.PI) / 180;
    const bx = Math.sin(beta) * Math.cos(psi);
    const by = Math.sin(beta) * Math.sin(psi);
    const bz = -Math.cos(beta);
    const dropH = Math.max(0.4, lz - wpH);
    const tHit = dropH / Math.max(0.2, -bz);
    const hx = lx + bx * tHit;
    const hy = ly + by * tHit;
    const lp = proj(lx, ly, lz);
    const hp = proj(hx, hy, wpH);

    drawables.push({
      depth: lp.depth + 0.1,
      draw: () => {
        if (ISO3D.layers.cones && dim > 0.02) {
          const rad = Math.max(0.35, Math.min(1.4, dropH * 0.34));
          const ringPts = [];
          for (let k = 0; k < 12; k++) {
            const ang = (k / 12) * Math.PI * 2;
            ringPts.push([hx + Math.cos(ang) * rad, hy + Math.sin(ang) * rad, wpH]);
          }
          const alpha = (0.08 + 0.14 * dim).toFixed(2);
          ctx.save();
          ctx.fillStyle = `rgba(232,146,60,${alpha})`;
          ctx.strokeStyle = `rgba(232,146,60,${(0.35 + 0.4 * dim).toFixed(2)})`;
          ctx.lineWidth = 1;
          for (let k = 0; k < 12; k += 2) {
            const pA = proj(...ringPts[k]), pB = proj(...ringPts[(k + 2) % 12]);
            ctx.beginPath();
            ctx.moveTo(lp.sx, lp.sy);
            ctx.lineTo(pA.sx, pA.sy);
            ctx.lineTo(pB.sx, pB.sy);
            ctx.closePath();
            ctx.fill();
          }
          ctx.beginPath();
          ctx.moveTo(lp.sx, lp.sy);
          ctx.lineTo(hp.sx, hp.sy);
          ctx.stroke();
          ctx.restore();
          coneCount++;
        }
        ctx.save();
        ctx.fillStyle = dim > 0.05 ? cAccent : cDim;
        ctx.strokeStyle = cSurface;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(lp.sx, lp.sy, 4.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        if (Math.abs(tilt) >= 0.5) {
          ctx.fillStyle = cFg;
          ctx.font = '10px sans-serif';
          ctx.fillText(`${tilt.toFixed(0)}°`, lp.sx + 6, lp.sy + 3);
        }
        ctx.restore();
      },
    });
    lumCount++;
  });

  drawables.sort((a, b) => a.depth - b.depth);
  drawables.forEach((d) => d.draw());

  ctx.save();
  ctx.fillStyle = cDim;
  ctx.font = '11px sans-serif';
  ctx.fillText(`层高 ${ceilH.toFixed(2)}m · 灯具 ${lumCount} · 分区 ${zoneCount} · 门窗 ${openCount} · 家具 ${furnCount}`, 10, h - 10);
  ctx.restore();

  canvas.dataset.renderedStats = JSON.stringify({
    walls: wallCount,
    zones: zoneCount,
    openings: openCount,
    furniture: furnCount,
    luminaires: lumCount,
    cones: coneCount,
    heatCells,
    theme: isDark ? 'dark' : 'light',
  });
}

window.__gsRenderIso3d = renderIso3dScene;

async function openIso3dView() {
  if (!LAST_RUN) {
    renderIso3dScene(ISO3D.scene);
    renderPhotoBanner('iso3d', null);
    return;
  }
  try {
    const r = await (await fetch(`/api/meta/scene3d?run_id=${encodeURIComponent(LAST_RUN)}`)).json();
    if (r && r.ok) {
      renderIso3dScene(r);
      renderPhotoBanner('iso3d', 'ok');
    } else {
      renderIso3dScene(null);
    }
  } catch {
    renderIso3dScene(ISO3D.scene);
  }
}

(function initIso3dControls() {
  const c = $('iso3d-canvas');
  let drag = null;
  if (c) {
    c.addEventListener('mousedown', (e) => {
      drag = { x: e.clientX, y: e.clientY, yaw: ISO3D.yaw, pitch: ISO3D.pitch };
      c.classList.add('grabbing');
    });
    window.addEventListener('mousemove', (e) => {
      if (!drag) return;
      ISO3D.yaw = drag.yaw + (e.clientX - drag.x) * 0.01;
      ISO3D.pitch = Math.max(0.15, Math.min(1.25, drag.pitch + (e.clientY - drag.y) * 0.008));
      renderIso3dScene(ISO3D.scene);
    });
    window.addEventListener('mouseup', () => {
      if (!drag) return;
      drag = null;
      c.classList.remove('grabbing');
    });
  }
  if ($('iso-rot-l')) $('iso-rot-l').onclick = () => { ISO3D.yaw -= 0.25; renderIso3dScene(ISO3D.scene); };
  if ($('iso-rot-r')) $('iso-rot-r').onclick = () => { ISO3D.yaw += 0.25; renderIso3dScene(ISO3D.scene); };
  if ($('iso-reset')) $('iso-reset').onclick = () => { ISO3D.yaw = -0.64; ISO3D.pitch = 0.56; renderIso3dScene(ISO3D.scene); };
  [['iso-layer-cones', 'cones'], ['iso-layer-heat', 'heat'], ['iso-layer-walls', 'walls']].forEach(([bid, key]) => {
    const btn = $(bid);
    if (!btn) return;
    btn.onclick = () => {
      ISO3D.layers[key] = !ISO3D.layers[key];
      btn.classList.toggle('on', ISO3D.layers[key]);
      renderIso3dScene(ISO3D.scene);
    };
  });
})();
