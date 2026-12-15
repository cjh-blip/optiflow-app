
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
let LAST_FURN_COUNT = 0;                           // 最近一次解析或家具匹配得到的家具总数
const _getStartFurnCheckbox = () => $('chk-start-furn') || $('start-auto-furn');
const _getAutoFurnEnabled = () => {
  const el = _getStartFurnCheckbox();
  return el ? Boolean(el.checked) : true;
};
let LAST_IR = '';
// 解析这一次运行的 id：方案（lamp_plan.json）与 STF 必须落进同一个 run，
// 否则「STF 按型号命名」读不到刚生成的方案。RUN.job 是运行区当前 job，不是同一件事。
let LAST_RUN = '';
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
  else if (SUM) { b.textContent = '图纸检查'; b.dataset.kind = ''; }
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
    // 底部状态栏与左栏底部的 DIALux 状态复用同一份只读事实，不另起判断
    $('sb-dialux-dot').classList.toggle('on', RAIL.realOk);
    $('sb-dialux').textContent = RAIL.realOk ? 'DIALux 在场' : 'DIALux 没运行';
    if ($('nav-dialux-dot')) $('nav-dialux-dot').classList.toggle('on', RAIL.realOk);
    if ($('nav-dialux-text')) $('nav-dialux-text').textContent = RAIL.realOk ? 'DIALux 状态：在场' : 'DIALux 状态：未运行';
    el.textContent = RAIL.realOk
      ? ('在场' + (s.last_calc_lux != null ? ` · 上次 ${s.last_calc_lux} lx` : ' · 还没算过'))
      : '没运行';
    renderRail();
  } catch {
    el.textContent = '连不上服务';
    el.dataset.kind = 'warn';
    if ($('nav-dialux-dot')) $('nav-dialux-dot').classList.remove('on');
    if ($('nav-dialux-text')) $('nav-dialux-text').textContent = 'DIALux 状态：离线';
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
  const furnCount = Number(f.count || 0);
  LAST_FURN_COUNT = furnCount;
  SUM = {
    area: r.room.area_m2, points: r.room.points, lum: r.luminaires.total,
    furn: `${f.adopted}/${f.count}`,
    furniture: { count: furnCount, adopted: Number(f.adopted || 0), excluded: Number(f.excluded || 0) },
    ceil: r.room.ceiling_h_m, passed, total: r.checks.length,
  };
  $('sum-copy').hidden = false;
  setStatus(`已解析 ${r.room.area_m2} m² · 图纸检查 ${passed}/${r.checks.length}`,
    `房间 ${r.room.points} 点，灯位 ${r.luminaires.total} 个，家具 ${f.adopted}/${f.count} 件。`);
  $('sum-when').textContent = `图纸检查 ${passed}/${r.checks.length} 通过 · ${new Date().toLocaleTimeString()}`;
  $('sum-when').dataset.kind = r.ok ? 'ok' : 'warn';
  renderRes();
  if ($('next-txt-1') && $('next-bar-1')) {
    $('next-txt-1').textContent = `已识别 ${r.room.area_m2} m²、${r.luminaires.total} 个灯位`;
    $('next-bar-1').hidden = false;
  }
  // 0.9 A：解析成功就把「图纸与参数」收起，把高度让给核对图（用户手动展开过则不动）
  autoCollapseAfterParse();
  $('checks').innerHTML = r.checks.map((c) => `<li class="${c.pass ? 'ok' : 'warn'}"><span class="dot"></span>${c.name}<span class="det">${c.detail}</span></li>`).join('');
  if (typeof probeEvoScene === 'function' && (LAST_RUN || LAST_IR || ($('evo')?.value || '').trim())) {
    probeEvoScene();
  }
}
// 摘要复制：给周报/汇报用。数就在屏上，所以不弹 toast，只在操作提示里回一句。
$('sum-copy').onclick = async () => {
  if (!SUM) return;
  const text = [
    '光枢解析摘要',
    `房间轮廓 ${SUM.points} 点 · 净面积 ${SUM.area} m² · 净高 ${SUM.ceil ?? '?'} m`,
    `灯位 ${SUM.lum} 个 · 家具 ${SUM.furn} 件`,
    `图纸检查 ${SUM.passed}/${SUM.total} 通过`,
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
      ? (s.samples.find((x) => x.id === presetId || (x.dxf || '').includes(presetId)) || null)
      : s;
    if (presetId && !pick) {
      hint($('act-hint'), `未找到示例预设 ${presetId}，请手动选择 .dxf`, 'warn');
      return false;
    }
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
if ($('demo-case-c')) $('demo-case-c').onclick = () => fillDemoInputs('case_c_circle_furniture');
if ($('demo-208')) $('demo-208').onclick = () => fillDemoInputs('meeting_208_real_regression');
if ($('demo-empty')) $('demo-empty').onclick = () => fillDemoInputs('meeting_regular_300');
function _resetOfflinePhotometryCache(newRunId) {
  if (!newRunId || newRunId === LAST_RUN) return;
  if (typeof PHOTO_VIZ !== 'undefined') {
    PHOTO_VIZ.eval = null;
    PHOTO_VIZ.dimming = null;
    PHOTO_VIZ.isoluxBeforeSvg = '';
    PHOTO_VIZ.isoluxDimmedSvg = '';
    PHOTO_VIZ.c0Svg = '';
  }
  if (typeof ISO3D !== 'undefined') ISO3D.scene = null;
  if (RES.est && (RES.est.source === 'photometry_eval' || RES.est.source === 'scene3d')) {
    RES.est = null;
  }
}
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
    _resetOfflinePhotometryCache(r.run_id);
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
    _resetOfflinePhotometryCache(r.run_id);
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
  const furnN = Number(SUM?.furniture?.count || LAST_FURN_COUNT || 0);
  const wantFurn = $('chk-include-furniture')
    ? Boolean($('chk-include-furniture').checked)
    : _getAutoFurnEnabled();
  const incFurn = !evo && wantFurn && furnN > 0;
  const ok = await askConfirm('按方案换型',
    (evo ? '按当前工程关联方案批换配光' : '将自动确保 STF 带上所选型号、未开 DIALux 时自动启动并由图纸新建 room.evo，再按型号批量换配光')
    + (incFurn ? '，并在换灯后按图纸自动摆入 3D 家具（内置库 B 优先 / .3ds 兜底 / Cuboid 保底）' : '')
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
    const sameRunEval = (PHOTO_VIZ.eval && (!PHOTO_VIZ.eval.run_id || !LAST_RUN || PHOTO_VIZ.eval.run_id === LAST_RUN))
      ? PHOTO_VIZ.eval : null;
    const unifiedAvg = (hm && hm.predicted_avg_lx != null)
      ? hm.predicted_avg_lx
      : (sameRunEval && sameRunEval.predicted_avg_lx != null ? sameRunEval.predicted_avg_lx : null);
    const unifiedU0 = (hm && hm.predicted_u0 != null)
      ? hm.predicted_u0
      : (sameRunEval && sameRunEval.predicted_u0 != null ? sameRunEval.predicted_u0 : null);
    const avgTxt = unifiedAvg != null
      ? ` · 预估平均 ${rnum(unifiedAvg, 1)} lx${unifiedU0 != null ? ` · U₀ ${rnum(unifiedU0, 3)}` : ''}`
      : '';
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
  if (typeof ISO3D !== 'undefined' && ISO3D.scene && ISO3D.scene.heatmap && r.predicted_avg_lx != null) {
    ISO3D.scene.heatmap.predicted_avg_lx = r.predicted_avg_lx;
    if (r.predicted_u0 != null) ISO3D.scene.heatmap.predicted_u0 = r.predicted_u0;
  }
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
    const autoChecked = _getAutoFurnEnabled() ? ' checked' : '';
    const chk = state.hasIrFurniture
      ? `<label class="ep-chk"><input type="checkbox" id="chk-include-furniture"${autoChecked}> 建房换灯后自动摆入 ${state.irFurnitureCount} 件 3D 家具（内置库优先）</label>`
      : '';
    const furnActs = state.skipFurniture
      ? ''
      : `<button class="btn sm" id="btn-furn-preview" type="button">预演家具匹配</button>`
        + `<button class="btn sm" id="btn-setup-scene" type="button">${state.hasRoom ? '自动装填 3D 家具' : '一键建房装 3D 家具'}</button>`;
    acts = (chk || furnActs) ? `<div class="ep-acts">${chk}${furnActs}</div>` : '';
  }

  const preview = state.previewHtml ? `<div class="ep-msg" style="flex-basis:100%">${state.previewHtml}</div>` : '';
  box.innerHTML = `<span class="ep-msg">${esc(state.message)}</span>${acts}${protoHtml}${preview}`;
  if ($('chk-include-furniture')) {
    $('chk-include-furniture').addEventListener('change', () => {
      const startChk = _getStartFurnCheckbox();
      if (startChk) startChk.checked = $('chk-include-furniture').checked;
    });
  }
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
  const furnN = Number(SUM?.furniture?.count || LAST_FURN_COUNT || 0);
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
  LAST_FURN_COUNT = Number(r.count ?? (Array.isArray(r.items) ? r.items.length : 0) ?? 0);
  if (typeof renderFurnitureTierCard === 'function') renderFurnitureTierCard(r);
  const cats = Object.entries(r.by_category || {}).map(([k, v]) => `${k}:${v}`).join(' · ') || '无';
  const srcLabel = r.catalog_found ? `494 条实测库 (${String(r.catalog_sha256 || '').slice(0, 8)})` : '几何启发式兜底';
  const bt = r.by_tier || r.hit_tiers || {};
  const tierSummaryHtml = (typeof tierBadgeHtml === 'function')
    ? ` ${tierBadgeHtml('B', `B 内置库 ${Number(bt.B || 0)}`)} ${tierBadgeHtml('A', `A .3ds 导入 ${Number(bt.A || 0)}`)} ${tierBadgeHtml('Cuboid', `Cuboid 兜底 ${Number(bt.Cuboid || 0)}`)}`
    : '';
  const box = $('evo-probe');
  if (box && !box.hidden) {
    const sample = (r.items || []).slice(0, 4).map((it) => `${it.category}(${it.height_m}m)`).join('、');
    const prev = box.querySelector('.ep-preview');
    const txt = `已匹配 ${r.count} 件（${cats} · 来源：${srcLabel}${sample ? ' · 示例：' + sample : ''}）`;
    if (prev) prev.innerHTML = esc(txt) + tierSummaryHtml;
    else {
      const div = document.createElement('div');
      div.className = 'ep-msg ep-preview';
      div.style.flexBasis = '100%';
      div.innerHTML = esc(txt) + tierSummaryHtml;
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
  const hasExistingRoomAndLamps = Boolean(
    evo && EVO_PROBE_STATE && Number(EVO_PROBE_STATE.space_count || 0) > 0 && Number(EVO_PROBE_STATE.luminaire_count || 0) > 0
  );
  const bodyMsg = hasExistingRoomAndLamps
    ? '当前 .evo 已有房间与灯具，本次将跳过 STF 建房、保留现有灯具，仅按三级匹配（内置库 B 优先 / .3ds 兜底 / Cuboid 保底）逐件装填 3D 家具。确认 DIALux 已准备就绪。'
    : '若 .evo 内已有房间与灯具将跳过 STF 并保留现有灯具；若已有家具将自动跳过；否则将按需建房并按三级匹配（内置库 B 优先 / .3ds 兜底 / Cuboid 保底）逐件装填 3D 家具到 DIALux。确认 DIALux 已准备就绪。';
  const ok = await askConfirm(
    '装填 3D 家具到 DIALux',
    bodyMsg,
    '开始装填',
  );
  if (!ok) return;
  const payload = {};
  if (rid) payload.run_id = rid;
  if (LAST_IR) payload.ir_path = LAST_IR;
  if (evo) payload.evo = evo;
  await startJob('/real/setup_scene', payload, '正在按三级匹配装填 3D 家具（内置库 B 优先 / .3ds 兜底 / Cuboid 保底）…');
}
window.__gsRenderSummary = renderSummary;
window.__gsRenderEvoProbe = renderEvoProbe;
window.__gsProbeEvoScene = probeEvoScene;
window.__gsGetFurnState = () => ({ sum: SUM, lastFurnCount: LAST_FURN_COUNT });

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

