// ── v1.13.0 中英双语切换（zh-CN 默认 / en 英文，基于可逆原文缓存） ──────────
const LANG_KEY = 'gs_lang';
const ORIG_TEXT = new WeakMap();
const ORIG_ATTR = new WeakMap();
const ATTRS = ['placeholder', 'title', 'aria-label'];
const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'CODE']);

const ZH_TO_EN = {
  '光枢': 'Guangshu',
  '光枢 · 独立版': 'Guangshu',
  '光枢 · 图纸导入': 'Guangshu',
  '开始': 'Start',
  '图纸与家具': 'Drawing & Furniture',
  '3D 房间设计': '3D Room Designer',
  '3D 编辑': 'Edit in 3D',
  '3D 房间设计器（新建 / 纠偏）': '3D Room Designer (New / Edit)',
  '选灯与预估': 'Lighting & Estimate',
  '真机执行与交付': 'DIALux Run & Delivery',
  '设置': 'Settings',
  '关闭': 'Close',
  '视觉审图': 'Visual Review',
  '新对话': 'New Chat',
  '发送': 'Send',
  '返回对话': 'Back to Chat',
  '附当前图': 'Attach View',
  '有什么可以帮你？': 'How can I help?',
  '当前未载入图纸': 'No drawing loaded yet',
  '直接问我任何问题，或粘贴/拖入图纸与照片…': 'Ask anything, or paste/drop a drawing or photo…',
  '上传图片或 PDF': 'Upload image or PDF',
  '高级单项工具（改参 / 用途 / 审图 / 国标）': 'Advanced Tools (Params / Purpose / Vision / GB)',
  '不用先选功能，直接打字、贴图或上传 PDF。不知道从哪开始也没关系，点下面任一句试试。': 'Just ask, paste an image, or drop a PDF—no need to pick a mode first.',
  '服务提供商': 'Provider',
  'Google Gemini（Interactions API）': 'Google Gemini (Interactions API)',
  'OpenAI 兼容网关（Magpie / DeepSeek）': 'OpenAI-Compatible Gateway (Magpie / DeepSeek)',
  '当前核对图 (overlay.svg)': 'Current Overlay (overlay.svg)',
  '当前等照度热力图': 'Current Isolux Heatmap',
  '当前 C0 朝向图': 'Current C0 Orientation Map',
  '当前 UGR 眩光图': 'Current UGR Glare Chart',
  '上传现场照片 / 截图 / PDF': 'Upload Site Photo / Screenshot / PDF',
  '可选提问：如「暗区在哪？哪些灯位需要调整？」': 'Optional question, e.g. "Where are dark zones? Which lamps need changes?"',
  '确认应用建议变更': 'Apply Suggested Changes',
  '审图来源': 'Review Source',
  '取消': 'Cancel',
  '继续': 'Continue',
  '确认': 'Confirm',
  '刷新': 'Refresh',
  '复制': 'Copy',
  '停止': 'Stop',
  '展开': 'Expand',
  '收起': 'Collapse',
  '经典视图': 'Classic View',
  '左栏视图': 'Sidebar View',
  '切回经典视图': 'Switch to Classic',
  '切到左栏视图': 'Switch to Sidebar',
  '切回经典': 'Switch to Classic',
  '切换深色': 'Dark Theme',
  '切到深色': 'Dark Theme',
  '切回浅色': 'Light Theme',
  'DIALux 状态：检测中': 'DIALux: Checking',
  'DIALux 状态：在场': 'DIALux: Online',
  'DIALux 状态：离线': 'DIALux: Offline',
  'DIALux 未检测': 'DIALux Idle',
  'DIALux 在场': 'DIALux Online',
  'DIALux 离线': 'DIALux Offline',
  '检测中…': 'Checking…',
  '在场': 'Online',
  '离线': 'Offline',
  '选择已有工程原地换灯保家具，或从 CAD 图纸建房并自动装填 3D 家具': 'Replace luminaires in an existing .evo keeping furniture, or build a room from CAD with 3D furniture',
  '选择工作路径': 'Choose Workflow',
  '已有 .evo 工程 · 换灯保家具': 'Existing .evo Project · Keep Furniture',
  '跳过 CAD 建房，直接读取原工程灯型清单，原地替换 IES 配光并 100% 保留原有房间与家具': 'Skip CAD build, read luminaire prototypes directly, and replace IES photometry in-place without touching rooms or furniture',
  '选 .evo 原地换灯': 'Open .evo (Keep Furniture)',
  '从 CAD 图纸建房 · 含 3D 家具': 'Build from CAD · With 3D Furniture',
  '导入布局图 / 灯具图 .dxf，识别空间、灯位与家具，按 B 内置库 → A .3ds → Cuboid 三级装填 3D 家具': 'Import layout/luminaire .dxf, parse rooms, lamps & furniture, and place 3D models via Catalog -> .3ds -> Cuboid',
  '选 CAD 建房': 'Build from CAD',
  '执行选项': 'Options',
  '自动启动 DIALux': 'Auto-launch DIALux',
  '未检测到 DIALux 运行时自动拉起软件与目标工程，无需手动预先打开': 'Automatically launch DIALux and open the target project when no active instance is detected',
  '建房后自动装填 3D 家具': 'Auto-place 3D Furniture after Build',
  '从 CAD 新建房间并换灯完成后，按三级命中计划自动摆入 3D 家具': 'Automatically place 3D furniture using the 3-tier plan after CAD room creation and lamp replacement',
  '含家具一键示例': 'Quick Samples with Furniture',
  '用例C_圆形含家具.dxf': 'Case C · Circular Room with Furniture (.dxf)',
  '5 m 圆形房间含家具 · 验证非矩形墙体与 3D 家具三级匹配': '5 m circular room with furniture · non-rectangular walls & 3-tier furniture',
  '208_真实工程回归': '208 Real Meeting Room Regression',
  '真实会议室 28 灯位 + 异形家具回归工程样本': 'Real meeting room with 28 luminaires and custom furniture layout',
  '示例 · 小会议室（8×6 含家具灯位）': 'Sample · Small Meeting Room (8x6m)',
  '规则会议室 + 9 件家具 + 12 盏灯位新手示例': 'Standard 8x6m meeting room with 9 furniture items & 12 luminaires',
  '立即试跑': 'Run Sample',
  '图纸': 'Drawing',
  '未选图纸': 'No file',
  '净高': 'Ceiling',
  '光通量': 'Flux',
  '目标': 'Target',
  '1': '1',
  '2': '2',
  '3': '3',
  '导图核对': 'Parse & Inspect',
  '选灯进 DIALux': 'Lamps & DIALux',
  '读数与交付': 'Readout & Delivery',
  '选布局图，或试跑含家具示例': 'Pick a layout DXF or run a sample with furniture',
  '选房间布局图，或点「试用内置示例」': 'Select a room layout DXF or try a built-in sample',
  '选择图纸': 'Browse DXF',
  '小会议室': 'Small Meeting',
  '圆形含家具': 'Circle + Furn',
  '208 工程': '208 Project',
  '空房示例': 'Empty Room',
  '房间布局': 'Room Layout',
  '布局图.dxf（必填，支持直接拖入窗口）': 'Layout .dxf (required, drag & drop supported)',
  '灯具布置': 'Luminaires',
  '灯具图.dxf（选填；不填则从布局图里找灯）': 'Luminaire .dxf (optional; extracted from layout if omitted)',
  '净高 m': 'Ceiling (m)',
  '单灯光通量': 'Lamp Flux',
  '目标照度': 'Target E (lx)',
  '目标照度 lx': 'Target E (lx)',
  '目标均匀度 U₀': 'Target U0',
  '按型号分组调光': 'Group by Model',
  '解析并核对': 'Parse & Inspect',
  '仅解析图纸': 'Parse Only',
  '重绘核对图': 'Redraw Overlay',
  '仅生成 DIALux 输入': 'Export DIALux Inputs',
  '仅填入示例路径（小会议室含家具）': 'Fill Sample Path (Small Meeting)',
  '仅填入圆形含家具示例（用例C_圆形含家具.dxf）': 'Fill Sample (Case C Circle + Furn)',
  '仅填入 208 真实工程回归（208_真实工程回归）': 'Fill Sample (208 Real Project)',
  '仅填入空房示例（8×6 无家具）': 'Fill Empty Room Sample (8x6)',
  '清空全部输入': 'Clear All Inputs',
  'Gate 1 · 假设审计与策略定调': 'Gate 1 · Assumptions & Strategy',
  '已识别房间轮廓与灯位': 'Room & luminaires detected',
  '去第 2 步：选灯': 'Next: Select Lamps',
  '灯具选择': 'Luminaire Catalog',
  '本地灯库': 'Local Library',
  '在线 ieslibrary': 'Online ieslibrary',
  '还没读灯库': 'Catalog not loaded',
  '快速选灯（离线）': 'Quick Recommend (Offline)',
  'AI 深度优化': 'AI Optimize',
  '刷新灯库': 'Refresh Catalog',
  '搜型号 / 厂商（如 opple、panelrc）': 'Search model / brand (e.g. opple, panelrc)',
  '全部类型': 'All Types',
  '点式（面板/筒灯）': 'Point (Panel/Downlight)',
  '面板灯': 'Panel',
  '筒灯': 'Downlight',
  '线性': 'Linear',
  '色温 K': 'CCT (K)',
  '功率上限 W': 'Max Power (W)',
  '光通量下限 lm': 'Min Flux (lm)',
  '灯库清单只读：IES 就绪的条目才能送进 DIALux；缺件条目会标红。': 'Read-only catalog: only IES-ready entries can be sent to DIALux.',
  '工程 .evo': 'Project .evo',
  '可留空：换型时自动启动 DIALux 并由图纸新建 room.evo（有现成 .evo 也可填）': 'Optional: leave blank to auto-launch DIALux & build room.evo from CAD',
  '型号 .ies': 'Model .ies',
  '单型号 .ies 文件路径': 'Single luminaire .ies file path',
  '按型号批量换型': 'Batch Replace by Model',
  '手动选好灯位后继续': 'Continue (Manual Selection)',
  '保存候选清单': 'Save Candidate List',
  '校验 IES 指纹': 'Verify IES Checksum',
  '填入单型号 .ies': 'Fill Single .ies',
  '导入单型号 .ies': 'Import Single .ies',
  '旧方式：按坐标落灯': 'Legacy: Place by Coordinates',
  '仅无落灯方案时使用': 'Use only when no lamp plan exists',
  'Gate 2 · 物理诊断与自纠偏': 'Gate 2 · Physics Diagnosis',
  '生成落灯方案': 'Build Lamp Plan',
  '单灯微调': 'Tune Lamps',
  '启动 DIALux': 'Launch DIALux',
  '单型号 IES': 'Single IES',
  '换型已完成，可开始算完读数': 'Replacement done, ready for calculation',
  '去第 3 步：算完读数': 'Next: Calculate & Readout',
  '在原工程原地换型（保留家具）': 'Replace In-Place (Keep Furniture)',
  '套用上方已勾型号': 'Apply Selected Model',
  '仅补摆家具': 'Place Furniture Only',
  '预演家具匹配': 'Preview Match',
  '装填 3D 家具到 DIALux': 'Place 3D Furniture in DIALux',
  '自动装填家具': 'Auto-place Furniture',
  '一键建房装家具': 'Build Room & Place Furniture',
  '报告 PDF': 'Report PDF',
  '自动算完导出时可留空，或选已有报告 PDF': 'Optional when auto-exporting, or select an existing report PDF',
  '算完读数': 'Calculate & Readout',
  '从已有 PDF 抽实测': 'Extract from Existing PDF',
  '跑算法估算流水线': 'Run Offline Estimation',
  '离线热力图与 DALI 调光': 'Offline Heatmap & DALI Dimming',
  '多方案指标对比': 'Multi-Variant Comparison',
  '双模交接包（导出 / 回传）': 'Handoff Package (Export / Ingest)',
  '编辑国标判据': 'Edit GB Criteria',
  '从指定步骤续跑': 'Resume from Step',
  'Gate 3 · What-If 与终审签发': 'Gate 3 · What-If & Sign-off',
  '打包交付': 'Package Delivery',
  '估算热力图': 'Estimate Heatmap',
  'DALI 调光优化': 'DALI Dimming',
  '加入对比方案': 'Save Variant',
  '生成对比表': 'Compare Variants',
  '清空方案': 'Clear Variants',
  '已保存 0 个对比方案（至少 2 个可并排对比）': '0 variants saved (min 2 to compare)',
  '从哪步开始': 'Start From Step',
  '一条龙（从解析开始）': 'Full Pipeline (from Parse)',
  '从这一步开始': 'Run From Here',
  '检查可续跑步骤': 'Check Resumable Steps',
  '国标 PDF': 'GB Standard PDF',
  '识别判据': 'Detect Criteria',
  '保存判据': 'Save Criteria',
  '恢复默认': 'Reset Defaults',
  '运行状态': 'Run Status',
  '未开始': 'Idle',
  '等待开始': 'Waiting to start',
  '技术详情（原始路径与 FRAME 日志）': 'Technical Details (Raw Paths & FRAME Logs)',
  '检测到中断任务，可按磁盘产物断点续跑': 'Interrupted task detected; resume from disk artifacts',
  '按产物续跑': 'Resume',
  '运行后在此列出各步状态与校验': 'Step progress and checks will appear here',
  '摘要': 'Summary',
  '尚未解析': 'Not parsed',
  '房间轮廓': 'Room Vertices',
  '净面积': 'Net Area',
  '灯位': 'Luminaires',
  '家具': 'Furniture',
  '外包尺寸': 'Bounding Box',
  '净高': 'Ceiling Height',
  '解析后显示房间、灯位与家具统计': 'Room, luminaire, and furniture counts appear after parsing',
  '解析后逐项列出': 'Drawing checks appear after parsing',
  '3D 家具命中分级': '3D Furniture Placement Tiers',
  '解析含家具图纸后点击「预演家具匹配」，逐件显示 B 内置库 / A .3ds 导入 / Cuboid 兜底命中结果。': 'Parse a drawing with furniture and click "Preview Match" to inspect Tier B Catalog / Tier A .3ds / Cuboid fallback per item.',
  '当前图纸未检测到家具实体（0 件）。': 'No furniture entities detected in this drawing (0 items).',
  '核对图': 'Overlay',
  '等照度热力图': 'Isolux Heatmap',
  'C0 朝向图': 'C0 Orientation',
  'UGR 图': 'UGR Plot',
  '2.5D 轴测': '2.5D View',
  '未跑': 'Idle',
  '热力图 / 调光': 'Heatmap / Dimming',
  '预估轨 · 未标定相对排序，不替代 DIALux 实测': 'Estimated track · relative ranking only, does not replace DIALux measurement',
  '核对图还没生成': 'Overlay not generated yet',
  '生成核对图': 'Generate Overlay',
  '底图': 'Base',
  '房间': 'Room',
  '灯位 ': 'Lamps',
  '复位': 'Reset',
  '光锥': 'Cones',
  '热力': 'Heatmap',
  '墙体': 'Walls',
  '蓝＝房间 ／ 橙＝家具 ／ 黑点＝灯位，压在图纸线条上，重合即对': 'Blue = Room / Orange = Furniture / Dots = Luminaires',
  '算法预估 · 直射×MF + 均匀反射': 'Estimated · Direct x MF + Inter-reflection',
  '跑流水线后出数': 'Run pipeline to estimate',
  'DIALux 报告实测 · 从 PDF 抽': 'DIALux Measured · From PDF Report',
  '取了 PDF 后出数': 'Run DIALux & extract PDF',
  '工作区': 'Workspace',
  '工程：': 'Project: ',
  '决策门 · 元认知': 'Decision Gates',
  'AI 助手 · 离线': 'AI Assistant · Offline',
  ' 解析并核对': ' Parse & Inspect',
  '外观主题': 'Appearance Theme',
  '浅色 / 深色双主题，高对比度语义色自动保底': 'Light & Dark themes with enforced >= 4.5:1 semantic contrast',
  '界面语言': 'Language',
  '中文 / English 实时切换，自动记住偏好': 'Switch between Chinese and English immediately (saved locally)',
  'Switch to English': '切换为中文',
  '界面布局': 'Layout Mode',
  '左栏 4 页卡片视图 / 经典工作台视图': 'Left-sidebar 4-page cards / Classic single-page workbench',
  '多项目工作区': 'Multi-Project Workspace',
  '查看进行中与已归档的历史运行项目': 'Browse active and archived runs',
  '打开工作区': 'Open Workspace',
  'AI 模型与国标检索': 'AI Model & GB Search',
  '配置本机 Magpie 网关或离线使用': 'Configure local Magpie gateway or run 100% offline',
  'AI 设置': 'AI Settings',
  '决策门与经验账本': 'Decision Gates & Memory',
  '打开 Gate 1–3 与跨项目经验账本': 'Open Gates 1-3 and cross-project notes',
  '决策门': 'Decision Gates',
  '快速使用指引': 'Quick Tour',
  '随时查看三步操作速查说明': 'View the 3-step quick guide anytime',
  '查看速查': 'Open Guide',
  '项目工作区': 'Project Workspace',
  '进行中': 'Active',
  '已归档': 'Archived',
  '光枢三步速查': 'Guangshu 3-Step Guide',
  '不再提示': "Don't show again",
  '松开即可放入': 'Drop file to load',
  '单灯参数微调': 'Per-Luminaire Tuning',
  '重置全部微调': 'Reset All',
  '保存微调': 'Save Overrides',
  '预估平均照度': 'Est. Avg E',
  'B 内置库': 'Tier B Catalog',
  'A .3ds 导入': 'Tier A .3ds',
  'Cuboid 兜底': 'Cuboid Fallback',
  '加宽': 'Widen',
  '还原': 'Default',
  '切换宽屏/默认宽度': 'Toggle wide / default width',
  '拖动边缘调整宽度（双击还原默认）': 'Drag edge to resize (double-click to reset)',
};

const REGEX_EN = [
  [/^B 内置库 (\d+)$/, 'Tier B Catalog $1'],
  [/^A \.3ds 导入 (\d+)$/, 'Tier A .3ds $1'],
  [/^Cuboid 兜底 (\d+)$/, 'Cuboid Fallback $1'],
  [/^DIALux 状态：在场.*$/, 'DIALux: Online'],
  [/^DIALux 状态：离线.*$/, 'DIALux: Offline'],
  [/^DIALux 状态：检测中.*$/, 'DIALux: Checking'],
  [/^已保存 (\d+) 个对比方案（至少 2 个可并排对比）$/, '$1 variants saved (min 2 to compare)'],
  [/^已保存 (\d+) 个对比方案.*$/, '$1 variant(s) saved'],
  [/^原工程：(\d+) 间房 · (\d+) 盏灯 · (\d+) 件家具.*$/, 'Project: $1 room(s) · $2 lamps · $3 furniture (in-place mode)'],
  [/^建房换灯后自动摆入 (\d+) 件 3D 家具.*$/, 'Auto-place $1 3D furniture items after build (Catalog first)'],
  [/^已识别 ([0-9.]+) m²、(\d+) 个灯位$/, 'Detected $1 m², $2 luminaires'],
  [/^家具匹配完成：共 (\d+) 件（(.+)）$/, 'Furniture matched: $1 items ($2)'],
  [/^预估平均照度\s*/, 'Est. Avg E '],
  [/^预估 E=([0-9.]+) lx · U₀=([0-9.]+)/, 'Est. E=$1 lx · U0=$2'],
];

let CURRENT_LANG = 'zh';
let _i18nObserver = null;
let _i18nApplying = false;

function _translateTextToEn(raw) {
  const s = String(raw || '');
  const trimmed = s.trim();
  if (!trimmed) return s;
  let out = ZH_TO_EN[s] ?? ZH_TO_EN[trimmed];
  if (out !== undefined) {
    const lead = s.match(/^\s*/)[0];
    const trail = s.match(/\s*$/)[0];
    return (ZH_TO_EN[s] !== undefined) ? out : (lead + out + trail);
  }
  for (let i = 0; i < REGEX_EN.length; i++) {
    const [re, rep] = REGEX_EN[i];
    if (re.test(trimmed)) {
      const lead = s.match(/^\s*/)[0];
      const trail = s.match(/\s*$/)[0];
      return lead + trimmed.replace(re, rep) + trail;
    }
  }
  return s;
}

function _applyLangToSubtree(rootEl, lang) {
  if (!rootEl) return;
  const walker = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT, null);
  let node;
  while ((node = walker.nextNode())) {
    const parent = node.parentElement;
    if (!parent || SKIP_TAGS.has(parent.tagName) || parent.closest('.run-tech-log')) continue;
    if (parent.id === 'lang-toggle' || parent.id === 'settings-lang-btn') continue;
    if (!ORIG_TEXT.has(node)) ORIG_TEXT.set(node, node.nodeValue);
    const orig = ORIG_TEXT.get(node);
    if (lang === 'en') {
      const next = _translateTextToEn(orig);
      if (node.nodeValue !== next) node.nodeValue = next;
    } else if (node.nodeValue !== orig) {
      node.nodeValue = orig;
    }
  }
  const allEls = [rootEl, ...rootEl.querySelectorAll('*')];
  allEls.forEach((el) => {
    if (!el || SKIP_TAGS.has(el.tagName)) return;
    let map = ORIG_ATTR.get(el);
    if (!map) {
      map = {};
      ATTRS.forEach((a) => {
        if (el.hasAttribute(a)) map[a] = el.getAttribute(a);
      });
      ORIG_ATTR.set(el, map);
    }
    ATTRS.forEach((a) => {
      if (!(a in map)) return;
      const origVal = map[a];
      const targetVal = lang === 'en' ? _translateTextToEn(origVal) : origVal;
      if (el.getAttribute(a) !== targetVal) el.setAttribute(a, targetVal);
    });
  });
}

function syncLangControls() {
  const isEn = CURRENT_LANG === 'en';
  if ($('lang-toggle')) {
    $('lang-toggle').textContent = isEn ? '中文' : 'EN';
  }
  if ($('settings-lang-btn')) {
    $('settings-lang-btn').textContent = isEn ? '切换为中文' : 'Switch to English';
  }
  document.title = isEn ? 'Guangshu' : '光枢';
  document.documentElement.lang = isEn ? 'en' : 'zh-CN';
  document.documentElement.dataset.lang = isEn ? 'en' : 'zh';
}

function setLanguage(lang, persist = true) {
  const next = lang === 'en' ? 'en' : 'zh';
  CURRENT_LANG = next;
  _i18nApplying = true;
  try {
    if (document.body) _applyLangToSubtree(document.body, next);
    syncLangControls();
  } finally {
    _i18nApplying = false;
  }
  if (persist) {
    try { localStorage.setItem(LANG_KEY, next); } catch (e) {}
  }
  if (next === 'en') _ensureI18nObserver();
  else if (_i18nObserver) { _i18nObserver.disconnect(); _i18nObserver = null; }
  if (typeof fitStatusbar === 'function') fitStatusbar();
}

function _ensureI18nObserver() {
  if (_i18nObserver || !document.body) return;
  let timer = null;
  _i18nObserver = new MutationObserver(() => {
    if (_i18nApplying || CURRENT_LANG !== 'en') return;
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      if (CURRENT_LANG !== 'en') return;
      _i18nApplying = true;
      try {
        _applyLangToSubtree(document.body, 'en');
        syncLangControls();
      } finally {
        _i18nApplying = false;
      }
    }, 30);
  });
  _i18nObserver.observe(document.body, { childList: true, subtree: true, characterData: true });
}

window.__gsSetLang = (l) => setLanguage(l, false);
window.__gsGetLang = () => CURRENT_LANG;

(function initI18n() {
  if ($('lang-toggle')) {
    $('lang-toggle').onclick = () => setLanguage(CURRENT_LANG === 'en' ? 'zh' : 'en', true);
  }
  if ($('settings-lang-btn')) {
    $('settings-lang-btn').onclick = () => setLanguage(CURRENT_LANG === 'en' ? 'zh' : 'en', true);
  }
  try {
    const qp = new URLSearchParams(location.search);
    const qLang = qp.get('lang');
    const saved = localStorage.getItem(LANG_KEY);
    const init = (qLang === 'en' || qLang === 'zh') ? qLang : (saved === 'en' ? 'en' : 'zh');
    if (init === 'en') setLanguage('en', false);
    else syncLangControls();
  } catch (e) {
    syncLangControls();
  }
})();
