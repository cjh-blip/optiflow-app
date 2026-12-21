(function () {
  const I18N = {
    zh: {
      'brand.name': '光枢 Guangshu',
      'nav.sandbox': '3D 沙盒试玩',
      'nav.benchmark': '208 实测看板',
      'nav.arch': '架构与护城河',
      'nav.quickstart': '快速上手',
      'hero.badgeTests': '1,819 项单测全绿 (0 failed)',
      'hero.badgeLicense': 'MIT 开源 · Windows x64 离线零依赖',
      'hero.title': '从 CAD 图纸到 DIALux evo 交付，全链可溯源的照明工程工作台',
      'hero.lead': '集成 DXF 解析与家具三级落位、离线 Three.js Room3D 房间设计器、LM-63 毫秒级光度预估与 PGD DALI 调光优化，以及 IES SHA-256 指纹锁定的真机合规交付。',
      'hero.dlSetup': '下载安装版 Setup (.exe · 55.5 MB)',
      'hero.dlZip': '下载绿色便携版 (.zip · 75.2 MB)',
      'hero.trySandbox': '在线试玩 3D 设计器 ↓',
      'hero.meta1': '· 免安装纯静态 Room3D 沙盒',
      'hero.meta2': '· 208 真实会议室 51 页矢量 PDF 实测',
      'hero.meta3': '· 严守预估/实测双轨分离',
      'hero.gifCap': '全自动录屏演示：208 室解析 → Room3D 编辑 → DALI 调光 37.1% → 元认知诊断与双语切换',
      'sandbox.title': '在线 Room3D 交互试玩沙盒',
      'sandbox.subtitle': '纯本地 Three.js ES 模块 + 171 款 DIALux 实测家具库，零后端直运行于浏览器，支持导入/导出 ir.json 与 .stf。',
      'sandbox.fullscreen': '全屏打开沙盒 ↗',
      'sandbox.tips': '操作提示：左键拖拽物体或旋转视角 · 滚轮缩放 · Shift+拖拽平移 · R 旋转 90° · 贴墙自动吸附 · 切换热力图与深浅主题',
      'sandbox.presetHint': '内置 3 套预设：8×6 会议室 / L 型办公室 / 6×5 空房',
      'sandbox.honestNote': '口径说明：沙盒内工作面照度热力图来自浏览器朗伯余弦简化预估，仅用于设计阶段实时交互参考；合规终审必须导出 ir.json / .stf 并在本地桌面端导入 DIALux evo 计算。',
      'bench.title': '208 真实会议室端到端实测看板（run-b39216a60b）',
      'bench.subtitle': '严格区分「DIALux 真机实测轨」与「进程内离线预估轨」，杜绝单轨混报与虚标。',
      'bench.trackReal': 'DIALux 真机实测',
      'bench.trackEst': '离线预估（未标定相对排序）',
      'bench.kpi1': '28 盏灯位 / 2 原型批量换型（16 点式 + 12 线性）',
      'bench.kpi2': '15/15 桌面 min Ē = 704 lx；4/4 计算点达标 (789–993 lx)',
      'bench.kpi3': 'Win11 原生矢量 PDF（complete=true, missing=[]）',
      'bench.kpi4': 'PGD DALI 调光 948W/770.9 lx → 596.35W/500.1 lx',
      'bench.tab1': '01 · CAD 叠加与三级家具识别',
      'bench.tab2': '02 · Room3D 三维设计器',
      'bench.tab3': '03 · DALI 同色标调光热力图',
      'bench.tab4': '04 · 元认知三门与中英双语',
      'bench.cap1': '左栏「图纸与家具」页：208 室 97.665 m² 轮廓、28 灯位与 25 家具识别，7 项图纸检查全绿，B 内置库 / A .3ds / Cuboid 三级命中就绪。',
      'bench.cap2': 'v1.14.0 Room3D 三维房间设计器：171 款 DIALux 家具库、实时工作面热力图与「同步到光枢主流程」双向桥接。',
      'bench.cap3': '208 室满功率 vs PGD DALI 调光对比（opple_ledpanelrc ×16 + opple_ledtrunking ×12）：9.71 → 6.11 W/m²，预估节能 37.1%。',
      'bench.cap4': 'Gate 2 物理归因诊断与有界自纠偏抽屉（#meta-drawer）及一键中英双语实时切换态（#lang-toggle）。',
      'arch.title': '四仓解耦架构与工程诚实护城河',
      'arch.subtitle': '1,819 项单测全绿（optiflow-app 370 + OptiFlow 863 + dialux-compiler 586），只靠不可伪造的数据契约衔接。',
      'arch.guardTitle': '三道工程诚实护城河',
      'arch.g1': '<b>IES SHA-256 指纹链</b>：选型与导入真机前逐字节校验 <code>ies_sha256</code>，文件被替换立即阻断，绝不静默送错灯。',
      'arch.g2': '<b>Gate 3 缺真机 PDF 拒签合规章</b>：未拿到 DIALux 实测 <code>.evo</code> 与报告 PDF 前仅允许存为未实测草稿，严禁预估冒充合规。',
      'arch.g3': '<b>未满 20 房盲测不虚标绝对校准</b>：离线 LM-63 预估与 DALI 调光严格标记 <code>uncalibrated_relative_ranking_only</code>。',
      'arch.boundTitle': '已知诚实边界（v1.14.0 公开透明）',
      'arch.b1': '<b>色温差异</b>：<code>3000K vs 4000K</code> 色温语义差异仍为 open 风险项，需人工终核灯具参数。',
      'arch.b2': '<b>跨房标定</b>：尚未集齐 <code>&gt;= 20</code> 间多样房间 DIALux Oracle 盲测样本，离线预估只做相对方案排序。',
      'arch.b3': '<b>自动回读项</b>：UGR / Ra / CCT 尚无稳定全自动 PDF 回读通道，报告缺项时 UI 诚实标「缺」不编假数。',
      'qs.title': '三步快速上手',
      'qs.subtitle': '开箱即用 Windows x64 独立安装包 / 绿色版，或直接运行 Python 开发态。',
      'qs.s1Title': '获取并启动光枢',
      'qs.s1Desc': '下载 v1.14.0 安装包或绿色便携 ZIP 解压即跑（零 Python / Node 环境依赖）；或运行 <code>python standalone/app.py</code>。',
      'qs.s2Title': 'CAD 导图或 Room3D 建房',
      'qs.s2Desc': '拖入布局图/灯具图 <code>.dxf</code> 一键识别轮廓与家具三级落位，或在 Room3D 3D 房间设计器内直观微调并同步主流程。',
      'qs.s3Title': '选灯、调光与 DIALux 交付',
      'qs.s3Desc': '勾选 26 款内置 IES 或 ieslibrary 灯具，毫秒级预览 DALI 调光热力图，一键驱动 DIALux evo 换型、复算并输出 51 页矢量报告包。',
      'footer.copy': '光枢 Guangshu (optiflow-app) · v1.14.0 · MIT License · Copyright (c) 2026 cjh-blip',
      'footer.sandbox': 'Room3D 独立沙盒',
    },
    en: {
      'brand.name': 'Guangshu',
      'nav.sandbox': '3D Sandbox',
      'nav.benchmark': '208 Benchmark',
      'nav.arch': 'Architecture',
      'nav.quickstart': 'Quick Start',
      'hero.badgeTests': '1,819 Unit Tests Passing (0 failed)',
      'hero.badgeLicense': 'MIT Open Source · Windows x64 Offline',
      'hero.title': 'End-to-End Traceable Lighting Engineering from CAD to DIALux evo',
      'hero.lead': 'Combines DXF parsing & 3-tier furniture placement, an offline Three.js Room3D designer, sub-20ms LM-63 photometry & PGD DALI dimming, and SHA-256 verified DIALux evo delivery.',
      'hero.dlSetup': 'Download Setup (.exe · 55.5 MB)',
      'hero.dlZip': 'Download Portable (.zip · 75.2 MB)',
      'hero.trySandbox': 'Try 3D Designer Online ↓',
      'hero.meta1': '· Zero-install static Room3D sandbox',
      'hero.meta2': '· 208 Real Meeting Room 51-page vector PDF',
      'hero.meta3': '· Strict Estimated vs Measured track separation',
      'hero.gifCap': 'Automated showcase: 208 CAD Parse → Room3D Editor → DALI 37.1% Savings → Meta Gates & Bilingual UI',
      'sandbox.title': 'Interactive Room3D Online Sandbox',
      'sandbox.subtitle': 'Pure local Three.js ES modules + 171 DIALux .m3d furniture presets running 100% client-side with ir.json & .stf export.',
      'sandbox.fullscreen': 'Open Fullscreen Sandbox ↗',
      'sandbox.tips': 'Controls: Left-drag object/orbit · Wheel zoom · Shift+drag pan · R rotate 90° · Wall snap · Toggle heatmap & theme',
      'sandbox.presetHint': '3 Built-in Presets: 8×6 Meeting / L-Shaped Office / 6×5 Empty',
      'sandbox.honestNote': 'Honesty Note: Browser workplane heatmaps use simplified Lambertian cosine estimation for interactive preview only. Final compliance verification must import ir.json / .stf into desktop DIALux evo.',
      'bench.title': '208 Real Meeting Room Benchmark (run-b39216a60b)',
      'bench.subtitle': 'Measured DIALux evo metrics and uncalibrated offline pre-calculation estimates are strictly separated.',
      'bench.trackReal': 'DIALux Measured',
      'bench.trackEst': 'Offline Estimate (Uncalibrated)',
      'bench.kpi1': '28 luminaires / 2 prototypes batch-replaced (16 point + 12 linear)',
      'bench.kpi2': '15/15 desks min Ē = 704 lx; 4/4 calc points passed (789–993 lx)',
      'bench.kpi3': 'Win11 native vector PDF (complete=true, missing=[])',
      'bench.kpi4': 'PGD DALI dimming: 948W/770.9 lx → 596.35W/500.1 lx',
      'bench.tab1': '01 · CAD Overlay & 3-Tier Furniture',
      'bench.tab2': '02 · Room3D Designer',
      'bench.tab3': '03 · DALI Same-Scale Isolux',
      'bench.tab4': '04 · Meta Gates & Bilingual UI',
      'bench.cap1': 'Drawing & Furniture page: 97.665 m² contour, 28 luminaires, 25 furniture items, 7/7 checks passed, and B/A/Cuboid 3-tier placement preview.',
      'bench.cap2': 'v1.14.0 Room3D Editor: 171 DIALux furniture presets, real-time workplane heatmap, and one-click sync back to Guangshu workflow.',
      'bench.cap3': '208 full power vs PGD DALI dimming (opple_ledpanelrc ×16 + opple_ledtrunking ×12): 9.71 → 6.11 W/m², 37.1% estimated power savings.',
      'bench.cap4': 'Metacognitive Gate 2 physics diagnosis & bounded self-correction (#meta-drawer) alongside instant zh/en UI switching (#lang-toggle).',
      'arch.title': '4-Repo Decoupled Architecture & Honesty Guardrails',
      'arch.subtitle': '1,819 unit tests passing (optiflow-app 370 + OptiFlow 863 + dialux-compiler 586), bound by verifiable file contracts.',
      'arch.guardTitle': 'Three Engineering Honesty Guardrails',
      'arch.g1': '<b>IES SHA-256 Identity Chain</b>: Verifies <code>ies_sha256</code> before DIALux execution; any file swap is blocked rather than silently importing the wrong luminaire.',
      'arch.g2': '<b>Gate 3 Real PDF Compliance Lock</b>: Refuses to stamp compliance without real DIALux <code>.evo</code> and PDF outputs; offline estimates can only save as drafts.',
      'arch.g3': '<b>Uncalibrated Ranking Guard</b>: Until &gt;=20 diverse rooms are blind-tested against DIALux Oracle, offline estimates remain labeled <code>uncalibrated_relative_ranking_only</code>.',
      'arch.boundTitle': 'Known Honest Boundaries (v1.14.0)',
      'arch.b1': '<b>CCT Semantic Gap</b>: <code>3000K vs 4000K</code> mismatch remains an open risk requiring human luminaire review.',
      'arch.b2': '<b>Cross-Room Calibration</b>: Full <code>&gt;= 20</code>-room DIALux Oracle blind calibration is pending; offline engine serves relative ranking only.',
      'arch.b3': '<b>Auto Readout Channels</b>: UGR / Ra / CCT lack stable automatic PDF readout channels; missing fields are honestly marked missing without fabrication.',
      'qs.title': '3-Step Quick Start',
      'qs.subtitle': 'Zero-dependency Windows x64 installer / portable ZIP, or run directly from Python source.',
      'qs.s1Title': 'Launch Guangshu',
      'qs.s1Desc': 'Download the v1.14.0 Setup .exe or Portable .zip and launch immediately (no Python/Node required), or run <code>python standalone/app.py</code>.',
      'qs.s2Title': 'Import CAD or Design in Room3D',
      'qs.s2Desc': 'Drop layout &amp; luminaire <code>.dxf</code> files for 3-tier furniture matching, or design interactively in Room3D and sync into the workflow.',
      'qs.s3Title': 'Select Lamps, Dim & Deliver',
      'qs.s3Desc': 'Pick from 26 built-in IES or ieslibrary models, preview DALI dimming isolux heatmaps, and drive DIALux evo to export a 51-page vector PDF package.',
      'footer.copy': 'Guangshu (optiflow-app) · v1.14.0 · MIT License · Copyright (c) 2026 cjh-blip',
      'footer.sandbox': 'Room3D Standalone Sandbox',
    },
  };

  const SHOTS = {
    cad: {
      src: './assets/01_cad_overlay.png',
      alt: '208 meeting room CAD overlay and 3-tier furniture matching',
      file: '01_cad_overlay.png · 1440×900',
      capKey: 'bench.cap1',
    },
    room3d: {
      src: './assets/02_room3d_editor.png',
      alt: 'Guangshu v1.14.0 Room3D Three.js editor with heatmap',
      file: '02_room3d_editor.png · 1440×900',
      capKey: 'bench.cap2',
    },
    dali: {
      src: './assets/03_dali_isolux.png',
      alt: '208 DALI dimming same-scale isolux comparison 37.1% savings',
      file: '03_dali_isolux.png · 1440×900',
      capKey: 'bench.cap3',
    },
    meta: {
      src: './assets/04_meta_bilingual.png',
      alt: 'Metacognitive Gate 2 diagnosis and bilingual zh/en switch',
      file: '04_meta_bilingual.png · 1440×900',
      capKey: 'bench.cap4',
    },
  };

  let curLang = 'zh';
  let curShot = 'cad';

  function applyLang(lang) {
    curLang = lang === 'en' ? 'en' : 'zh';
    const dict = I18N[curLang];
    document.documentElement.lang = curLang === 'en' ? 'en' : 'zh-CN';
    document.documentElement.dataset.lang = curLang;
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const k = el.getAttribute('data-i18n');
      if (!dict[k]) return;
      if (k.startsWith('arch.g') || k.startsWith('arch.b') || k.startsWith('qs.s')) {
        el.innerHTML = dict[k];
      } else {
        el.textContent = dict[k];
      }
    });
    const toggle = document.getElementById('lang-toggle');
    if (toggle) toggle.textContent = curLang === 'en' ? '中文' : 'EN';
    applyShot(curShot);
  }

  function applyShot(key) {
    if (!SHOTS[key]) return;
    curShot = key;
    const s = SHOTS[key];
    const img = document.getElementById('showcase-img');
    const cap = document.getElementById('showcase-caption');
    const file = document.getElementById('showcase-file');
    if (img) {
      img.src = s.src;
      img.alt = s.alt;
    }
    if (cap) cap.textContent = I18N[curLang][s.capKey] || '';
    if (file) file.textContent = s.file;
    document.querySelectorAll('.tab-btn[data-shot]').forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute('data-shot') === key);
    });
  }

  document.querySelectorAll('.tab-btn[data-shot]').forEach((btn) => {
    btn.addEventListener('click', () => applyShot(btn.getAttribute('data-shot')));
  });

  const toggle = document.getElementById('lang-toggle');
  if (toggle) {
    toggle.addEventListener('click', () => applyLang(curLang === 'en' ? 'zh' : 'en'));
  }

  const qp = new URLSearchParams(window.location.search);
  const qLang = qp.get('lang');
  applyLang(qLang === 'en' ? 'en' : 'zh');
})();
