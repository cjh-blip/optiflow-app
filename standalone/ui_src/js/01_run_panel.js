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
const _RAW_TECH_RE = /(?:FRAME=|[A-Za-z]:\\[^\s"'<>]+|\/(?:file|runs|Users|home)\/[^\s"'<>]+)/;

function humanizeRunMessage(raw) {
  const s = String(raw || '').trim();
  if (!s) return { plain: '', tech: '' };
  const hasTech = _RAW_TECH_RE.test(s);
  if (!hasTech) return { plain: s, tech: '' };
  const cleaned = s
    .replace(/FRAME=[^\s;，。]+/g, '')
    .replace(/[A-Za-z]:\\[^\s"'<>；，。)]+/g, '（已折叠路径）')
    .replace(/\/file\/[^\s"'<>；，。)]+/g, '（已折叠路径）')
    .replace(/\s{2,}/g, ' ')
    .trim();
  const plain = cleaned && cleaned !== '（已折叠路径）'
    ? cleaned
    : '任务执行中（完整路径与底层帧日志已收起至技术详情）';
  return { plain, tech: s };
}

function recordRunTechLog(raw) {
  const box = $('run-tech-details');
  const pre = $('run-tech-log');
  if (!box || !pre || !raw) return;
  const line = String(raw).trim();
  if (!line) return;
  const prev = pre.textContent ? pre.textContent.split('\n') : [];
  if (prev[prev.length - 1] !== line) {
    prev.push(line);
    if (prev.length > 40) prev.splice(0, prev.length - 40);
    pre.textContent = prev.join('\n');
  }
  box.hidden = false;
}

const runMsg = (t, k = '') => {
  const el = $('run-msg');
  const { plain, tech } = humanizeRunMessage(t);
  el.textContent = plain || '';
  el.title = t || '';
  el.dataset.kind = k;
  if (tech) recordRunTechLog(tech);
};
window.__gsHumanizeRunMessage = humanizeRunMessage;
window.__gsRunMsg = runMsg;

function stepHtml(st, cur) {
  // 真机步骤是另一套形状：{name,title,ok,detail,progress}——没有 adapter/metrics/checks。
  // 硬套流水线那套会显示成「无校验 / （无指标）」，把真机每步的 detail 全吞掉。
  if (st.title !== undefined || st.detail !== undefined) {
    const det = humanizeRunMessage(st.detail || '');
    const detHtml = det.plain
      ? `<div class="fl-metrics" title="${esc(st.detail)}">${esc(det.plain)}</div>`
      : '';
    const rawHtml = det.tech
      ? `<details class="fl-raw"><summary>技术详情（原始路径 / FRAME）</summary><code>${esc(det.tech)}</code></details>`
      : '';
    return `<li class="${cur && st.name === cur ? 'cur' : ''}">`
      + `<div class="fl-head"><span class="fl-name">${esc(st.title || st.name)}</span>`
      + `<span class="fl-ok ${st.ok ? 'pass' : 'fail'}">${st.ok ? '✓' : '✗'}</span></div>`
      + detHtml + rawHtml + '</li>';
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
  if (s.status === 'done' && s.receipt && (s.receipt.furniture_tiers || s.receipt.hit_tiers || s.receipt.by_tier)) {
    if (typeof renderFurnitureTierCard === 'function') renderFurnitureTierCard(s.receipt);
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

