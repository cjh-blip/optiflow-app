# 变更记录

> 版本号唯一真相源是 `standalone/version.py`；本文件记录每个版本对外说清楚的变化。
> 版本口径：PATCH 只修 bug，MINOR 加能力（旧产物照读），MAJOR 断兼容。

## v2.1.1 — 2026-12-30

**对抗性审查全面修复：打包态 CLI/MCP 零依赖 stdio、退出码传播、PROPOSE_ONLY 门禁与三仓稳健性加固**：
- **打包态 CLI / MCP 与退出码修复（`standalone/guangshu.cmd`、`standalone/guangshu_cli.py`、`standalone/app.py`、`OptiFlow v1.15.1`）**：
  - 修复 `guangshu.cmd` 在括号 `if (...)` 块内读取 `%ERRORLEVEL%` 吞掉全部非零退出码的缺陷，改为顶层 `goto` 标签分派，真实透传 Python / `GuangshuBackend.exe` 退出码；
  - `OptiFlow/mcp.py` 新增纯标准库 JSON-RPC 2.0 MCP stdio 回落（`initialize` / `ping` / `tools/list` / `tools/call`），独立打包 `GuangshuBackend.exe` 无需安装 `mcp`/`anyio` 即可运行 MCP 服务；
  - `OptiFlow/ai_connect.py` 在打包态自动生成 `guangshu.cmd mcp --transport stdio` 配置（不再输出不可用的 `GuangshuBackend.exe -m optiflow.mcp`）；
  - `guangshu_cli.py` 暴露壳侧 `app_commands` / `app_real`（工具数升至完整闭环，含 `dialux.real.*`），新增 `call`（默认 `PROPOSE_ONLY` 拦截写操作，显式 `--allow-write` 放行）与 `run-pipeline` 一键端到端流水线，移除硬编码开发机路径并兼容冻结态 `--tool parser/scripts/real_action.py`、超时保护、`child_env()`、`project_name` 防穿越、前置 IES 检查与失败诚实回传；
  - `app.py` `--tool` 分发补充参数缺失检查与 `core.BUNDLE` 路径穿越校验。
- **前端 / 审批 / 交付套件与仓库安全加固（`ui_v2.html`、`app_agent.py`、`app_collab.py`、`generate_delivery_kit.py`、`.gitignore`、`build_all.ps1`）**：
  - 修复 `ui_v2.html` `loadMcpInfo()` 读取 `r.data.catalog.count` 与 `r.data.endpoints_hint`（此前恒显 `0` 与 `{}`），并对齐 `FALLBACK_AI_PRESETS` 默认模型名；
  - 收紧 `force_override` 为严格布尔判断（`is True`，修复 `"false"` 字符串误判），修复 `accept_proposal_compat` 失败时原地篡改 `prop` 状态，清理 `_online_llm_plan_hint()` 死代码与纯问答误触发调参；
  - `.gitignore` 忽略本地运行时文件 `standalone/ai_config.json` 与 `build/demo_room.stf`；`generate_delivery_kit.py` 补齐 `CREATE_NO_WINDOW` 与 CLI/数据目录说明；`build_all.ps1` 优先匹配当前版本号安装包；
  - 联动 `dialux-compiler v0.13.3`（DXF `WALL`/`LIGHT` 防误判、家具 `TogglePattern`/旋转归零/批量熔断诚实保存、计算自动保存弹窗保护）与 `OptiFlow v1.15.1`（家具方向/高度/工作台、报告 CCT 防误报与多工作面回退、提案 diff、云端预设密钥守卫）。

## v2.1.0 — 2026-12-30

**暖纸光学工作台升级、多工程项目隔离、6+1 模型预设、409 冲突并排 Diff、`guangshu.cmd` JSON CLI 与离线交付说明套件**：
- **暖纸光学美学与工作台升级（`standalone/ui_v2.html`）**：
  - 升级默认浅色暖纸（`#F6F4EF` / `#1F1E1C` / `#C24824`）与暗夜曜石双主题，并换装定制双凸透镜聚焦内联 SVG 品牌徽标；
  - 左侧栏新增工程项目切换器（`#projectSelect` / `#btnNewProject`），支持新建、切换项目并按项目筛选历史任务；
  - 引擎配置弹出层新增 6+1 一键模型预设卡（Magpie / DeepSeek / 通义千问 / OpenAI / Gemini / Ollama / 自定义）；
  - 新增 `409 STALE_CONFLICT` 并排 Diff 冲突核对弹窗（`#conflictMask` / `#chkForceOverride` / `#btnConfirmOverride`），需人工勾选确认后才允许强制覆盖；
  - `Ctrl+K` 命令面板升级为一键复制动态 `mcpServers` JSON 配置与 `guangshu.cmd` CLI 速查，保留全部既有 DOM 基线 ID 与旧版 `?t=` 令牌透传。
- **多工程项目、6+1 预设、冲突 Diff 与 JSON CLI（`standalone/app_agent.py`、`standalone/app_collab.py`、`standalone/app_routes_ext.py`、`standalone/guangshu_cli.py`、`standalone/guangshu.cmd`）**：
  - 新增 `GET/POST /api/agent/projects` 与 `GET /api/agent/runs?project_id=...`，任务元数据持久化 `project_id` 实现跨工程隔离；
  - 新增 `GET /api/ai/presets` 并在在线对话回合注入光学专业术语上下文，同时维持 100% 离线确定性回退与 `PROPOSE_ONLY` 安全边界；
  - 升级 `POST /api/agent/approve` 与 `POST /api/proposals/{id}/accept`，触发 `409 STALE_CONFLICT` 时返回 `current_state` / `proposal_patch` / `diff_rows` 并支持人类鉴权下显式 `force_override` 覆盖；
  - 新增标准 JSON CLI（`guangshu_cli.py` + `guangshu.cmd`），提供 `describe` / `overview` / `proposals` / `mcp --transport stdio` 命令；`app_http.py` 保持零改动。
- **平台层升级（`OptiFlow v1.15.0`）**：新增 `LLM_PRESETS`、`LIGHTING_GLOSSARY` / `get_lighting_glossary_prompt()`、增强 `StaleConflictError` 差异载荷与 `accept_proposal(..., force_override=...)`，以及统一 MCP 工具错误返回结构化 `ok: false` 与协议级 `isError: true`。
- **离线使用说明与交付校验套件（`standalone/tools/generate_delivery_kit.py`、`build_exe.ps1`、`build_all.ps1`）**：
  - 新增 `generate_delivery_kit.py`，一键生成零外链离线 `光枢使用说明.html`（暖纸风格、光学透镜 SVG、严格 CSP、暗色与打印样式、SHA-256 校验命令）及 `交付校验.json`；
  - `build_exe.ps1` 打包 `guangshu_cli.py` 与 `guangshu.cmd`（并将 `guangshu.cmd` 置入 `backend\` 保持顶层目录仅含 `光枢.exe` + `backend\`）；`build_all.ps1` 在安装包与绿色版 zip 生成后自动产出 `dist\光枢使用说明.html` 与 `dist\交付校验.json`。

## v2.0.1 — 2026-12-30

**修复桌面壳切入经典旧版后无法一键返回 v2.0 的交互死胡同**：
- **动态注入返回入口（`standalone/app_collab.py`）**：在 `/?legacy=1` 与 `/legacy` 响应中动态注入右上角悬浮按钮 `#gs-back-to-v2`（「← 返回 v2.0 智能体」），零改动 `standalone/ui.html` 与 `standalone/ui_src/` 原文件，不破坏旧版 82 个 DOM 基线 ID 与三视口布局测试。
- **WebView2 会话令牌透传（`standalone/ui_v2.html`、`standalone/app_collab.py`）**：v2 首屏底栏 `#linkLegacy`、`Ctrl+K` 跳转旧版及旧版悬浮返回按钮在存在 `?t=` 时均自动保留该令牌。

## v2.0.0 — 2026-12-30

**AI 原生三栏照明设计智能体工作台（默认首屏升级，保留 `/?legacy=1` 兼容旧版）**：
- **智能体编排与上传控制层（`standalone/app_agent.py`、`standalone/app_routes_ext.py`）**：
  - 新增 `POST /api/upload`（base64 上传、扩展名白名单、30 MB 限制、文件名清洗落盘至 `work/uploads/`）；
  - 新增 `GET /api/agent/runs` 与 `GET /api/agent/run/{run_id}`（聚合历史任务、预估/实测分轨指标、产物 URL、候选方案、提案与步骤）；
  - 新增 `POST /api/agent/turn`（零配置 Hybrid Brain）：支持随包/上传 CAD `.dxf` 自动串联解析→`overlay.svg`→家具匹配→Top-3 选灯推荐→IES 等照度热力图→DALI 调光→UGR 校核图→`PROPOSE_ONLY` 提案卡；支持无图纸一句话生成参数化 3D 房间（标准 IR / STF / `overlay.svg` + 嵌入真实 `/room3d/`）；支持 `.evo` 容器快检换灯保家具；支持已有任务自然语言调参/换灯重算/切视图与国标问答；
  - 新增 `POST /api/agent/approve`（强制 `HttpOnly; SameSite=Strict` Cookie + CSRF 人类审批锁与 `409 STALE_CONFLICT` 乐观锁），诚实汇报本机 DIALux 进程状态，绝不伪造实测数据。
- **默认三栏 AI 工作台前端（`standalone/ui_v2.html`、`standalone/app_collab.py`、`build_exe.ps1`）**：
  - 默认 `GET /` / `/index.html` / `/v2` 返回极简零配置首屏 + Manus/Cursor/Claude Artifact 三栏智能体工作台（浅色纸面默认 + 一键暗夜模式、全窗拖拽上传、SSE 实时连接、可折叠工具步骤条、内嵌提案微调与审批卡、6 视图真实产物画布、`Ctrl+K` 全局命令面板与动态 MCP 接入信息）；
  - 保留 `/?legacy=1` 与 `/legacy` 返回经典旧版 `standalone/ui.html`，既有 82 个 DOM 基线 ID 与布局测试零破坏；
  - 打包脚本 `build_exe.ps1` 新增 `--add-data "$SA\ui_v2.html;."` 与 `--hidden-import app_agent`；`standalone/app_http.py` 保持 791 行零改动。

## v1.16.0 — 2026-12-30

**接入协作外壳 Phase 1–3（`OptiFlow v1.14.0`）：SSE 实时流、分槽位提案队列（`rN` 乐观锁 / Undo）、人类审批防伪边界与动态 MCP/CLI 调试抽屉**：
- **后端薄接线（`standalone/app_collab.py`、`standalone/app_routes_ext.py`、`tests/test_collab_shell_wiring.py`）**：
  - 零改动 `standalone/app_http.py`（保持 `<= 800` 行）；在 `GET /` / `/index.html` 下发 `optiflow_human_session` `HttpOnly; SameSite=Strict` Cookie 并注入 CSRF Token；
  - 新增 `GET /api/events`（SSE 实时流）、`GET /api/runs/{run_id}/assets[/{key}]`（运行隔离资产下载，`X-Content-Type-Options: nosniff`，内联 SVG 附 `Content-Security-Policy: sandbox`）、`GET/POST /api/proposals` 与 `accept`/`reject`/`undo`（人类鉴权、`409 STALE_CONFLICT` 乐观锁、按 `room_id`/`slot_key` 分槽位防互踩锁）、`GET /api/collab/settings`（人类鉴权 + 密钥脱敏）、`GET /api/ai-connect`（从 `commands.py` 实时派生，打包态纯标准库兜底）及 `POST /api/commands/call`（非只读命令强制人类鉴权）。
- **右侧「协作外壳」抽屉（`standalone/ui_src/{index.html,js/10_collab_drawer.js}` → `standalone/ui.html`）**：
  - 设置抽屉新增「打开协作面板」入口，默认 `hidden` 零首屏布局漂移；打开时按需连接 SSE，支持提案 diff 查看 / 采用 / 拒绝 / 按槽位撤销、MCP 配置一键复制、CLI 示例、工具检索与直接调用测试及随仓 `SKILL.md` 查看。
- **清理既有死分支**：移除 `standalone/app_routes_ext.py` `dispatch_post` 中误粘贴且引用未定义 `query` 的 `F821` `/room3d` 与 `/api/room3d/scene` 分支。

## v1.15.0 — 2026-12-23

**极简统一 AI 对话与 Gemini Interactions API 多模态审图 + 左右抽屉可拖拽调宽**：
- **左右抽屉拖拽调宽与一键加宽（`standalone/ui_src/{app.css,index.html,js/05_workspace_ai_meta.js,js/08_i18n.js}` → `standalone/ui.html`，`tests/test_v100_llm_workbench.py`）**：
  - 为左右抽屉（AI 助手、决策门、工作区、设置）新增边缘拖拽调宽手柄（`.drawer-resizer`，双击还原默认，支持键盘方向键与 `Home`/`0`）；
  - 顶栏新增「加宽 / 还原」按钮（`#ai-wide` / `#meta-wide`），宽度偏好按抽屉 ID 持久化到 `localStorage`。
- **接入原生 Google Gemini Interactions API 与极简统一 AI 对话（`OptiFlow v1.13.0` + `standalone/{app,app_ai,app_routes_ext}.py` + `standalone/ui_src/**`）**：
  - 新增 `POST /api/ai/chat` 与 `POST /api/ai/vision_review`，支持原生 Google Gemini Interactions API（默认 `gemini-helium`，`thinking_level="low"`，60s 超时，兼容 `google-genai` SDK 与纯标准库 REST 零依赖回落，无模型配置时 100% 离线确定性兜底）；
  - `#ai-drawer` 去掉顶层 5 页签表单，改为开箱即用的极简统一聊天流（自动参考当前运行图与 GB/T 50034-2024 条文，支持 `Enter` 发送 / `Shift+Enter` 换行 / 贴图 / 拖放 / PDF 上传、多轮 `previous_interaction_id` 追问与受控白名单 diff 人审确认卡）；原 4 个单项工具保留在「设置」页默认折叠区 `#ai-advanced-tools` 中，既有 ID 全量兼容。
  - 修复输入框 `Enter` 无响应与 `Ctrl+Enter` 误触「解析并核对」问题，补齐发送中计时、防重入锁、`try/catch/finally` 报错展示及 `run_id` 缺失自动回退最近运行图。

## v1.14.0 — 2026-12-21

**并入离线 Three.js 3D 房间与照明设计器（Room3D），支持零 CAD 建房与解析后 3D 拖拽纠偏，直写标准光枢 IR / STF**：
- **内置离线 3D 编辑器（`standalone/room3d/`）**：零 npm / 零 CDN / 零 React，采用本地 Three.js ES 模块（`three.module.js` + `three.core.js`）；死守光枢/DIALux 右手系 Z-up（米）坐标，仅在渲染边界映射至 Three.js Y-up。
- **171 条实测 DIALux 家具库与物理约束**：基于 `_m3d_geom.py` 与家具清单锁定真实包围盒，计算偏心枢轴原点 `placement_pos_m` 与四向靠墙朝内角；支持 OBB 防穿墙（含 L 型凹房间）、贴墙吸附、SAT 重叠提醒、`Ctrl+Z` / `Ctrl+Y` 不可变快照撤销、`MemoryTracker` 显式 `dispose()` 回收与 `70/50/20` 反射率预估热力图。
- **后端静态托管、鉴权与入库闭环（`standalone/app_room3d.py`、`standalone/app_routes_ext.py`、`standalone/app_http.py`）**：
  - 新增 `/room3d/` 静态 ES 模块路由（含路径穿越防护与准确 MIME）以及 `gs_token` `HttpOnly` Cookie 校验（保证打包态 Bearer 鉴权下 ES 模块子导入正常加载）；
  - 新增 `GET /api/room3d/scene?run_id=...` 读取现有 `ir.json`，以及 `POST /api/room3d/save` 校验并生成标准 `run`（落盘 `ir.json`、`room.stf`、`stf_luminaires.json`、纯标准库 `overlay.svg` 与三级家具匹配计划）。
- **主界面左栏集成与双语同步（`standalone/ui_src/**` → `standalone/ui.html`、`build_exe.ps1`）**：
  - 左栏新增「3D 房间设计」页（`#nav-room3d`），第 1 步菜单与 `2.5D 轴测` 工具栏补直达入口；保存后经 `postMessage` 自动回填 `LAST_RUN`、摘要、核对图与三级家具卡片并切回「图纸与家具」页；
  - `08_i18n.js` 补充中英双语映射，`build_exe.ps1` 新增 `--add-data "$SA\room3d;room3d"`，保留既有基线 ID 与默认 `start` 页布局零漂移。

## v1.13.2 — 2026-12-15

**透传 `placement_pos_m` / `pivot_frac_xy` 并同步 `OptiFlow v1.12.1` + `dialux-compiler v0.13.2`，根治 3D 家具坐标偏移与朝向错误**：
- **后端透传（`standalone/core.py`）**：`FURNITURE_PASSTHROUGH_KEYS` 新增 `placement_pos_m` 与 `pivot_frac_xy`；
- **几何与朝向（`OptiFlow v1.12.1`）**：引入 171 条室内 `.m3d` 经 ACIS `transform` 后的真实局部尺寸与质心偏移表（`_m3d_geom.py`），修正 `Tisch_P4+P1.m3d` 等 3 款桌型的 X/Y 互换、93/171 款偏心模型质心补偿原点 `placement_pos_m`、单面柜 4 向靠墙朝向（北 0° / 西 90° / 南 180° / 东 270°）以及 `039` 办公桌防误判为白板；
- **执行写入（`dialux-compiler v0.13.2`）**：Tier B 优先使用 `placement_pos_m`、Cuboid 保持使用 `center_m` 且不继承目录匹配旋转角，`furniture.ps1` 改为按 `Size → Rotation → Position` 顺序写入。

## v1.13.1 — 2026-12-15

**同步 `dialux-compiler v0.13.1`，修复真机 3D 家具装填 0/25 误判与首件浮窗开关异常**：
- **修复家具尺寸/坐标复读必败根因（`dialux-compiler` `src/executor/uia/furniture.ps1`）**：
  - 修复 `CleanNumStr` 在 PowerShell 5.1 中 `.Replace([char]0x00B0, '')` 触发 `System.Char` 转换异常，导致 `SameNum` 退化为字符串相等而误报 `position-set-unconfirmed` / `cuboid-dimension-set-failed` 的问题；
  - 修复首件回退 Cuboid 或 `.3ds` 导入时对象浮窗已展开却再次点击 `FurnitureCatalog` 反向关闭浮窗（导致 `[1/25]` 报 `cuboid-dimension-control-missing`）的问题；
  - `Set-FieldWithKick` 增加期望值/实读值诊断，`scripts/real_action.py` 在全部层级失败时附带完整 `tier_trace` 降级轨迹。

## v1.13.0 — 2026-12-15

**应用统一更名为「光枢」+ 新增中英双语（中文 / English）实时切换界面**：
- **应用更名（`shell/src/main.rs`、`build_exe.ps1`、`scripts/accept_packaged.py`、`standalone/app.py`、`standalone/ui_src/index.html`）**：
  - 打包目录与可执行入口统一为 `dist\光枢\光枢.exe`（窗口标题、骨架屏标题、网页 `<title>`、品牌栏统一为「光枢」；`accept_packaged.py` 兼容旧目录名 `光枢图纸导入`）。
- **中英双语界面切换（`standalone/ui_src/js/08_i18n.js`、`standalone/ui_src/index.html` → `standalone/ui.html`）**：
  - 状态栏右侧新增语言切换按钮（`#lang-toggle`：`EN` / `中文`），设置抽屉新增「界面语言 / Language」条目（`#settings-lang-btn`），偏好写入 `localStorage` 并支持 `?lang=en|zh`；
  - 基于可逆原文缓存（`WeakMap`）实时切换全界面文案、提示与动态计数（`zh-CN` ↔ `en` 往返无损还原），保留全部基线 ID 与默认中文布局零漂移。

## v1.12.2 — 2026-12-15

**修复 3D 家具装填入口不可见、补齐直接装填按钮并接入 `artifacts/furniture` `.3ds` 兜底目录**：
- **修复家具计数读取导致按钮隐藏（`standalone/ui_src/app.js`、`standalone/ui_src/index.html`、`standalone/ui_src/js/07_sidebar_shell.js` → `standalone/ui.html`）**：
  - `renderSummary()` 同步写入 `SUM.furniture = { count, adopted, excluded }` 与 `LAST_FURN_COUNT`，修复 `probeEvoScene()` 始终读到 `0` 件家具导致 `#chk-include-furniture` 与「仅补摆家具」按钮（`#btn-evo-append-furn`）无法渲染的问题；
  - 建房换灯 `#lamp-batch` 正确联动「开始」页自动装填家具开关，并在「图纸与家具」页新增「装填 3D 家具到 DIALux」直达按钮（`#btn-furn-tier-place`），弹窗文案明确告知三档装填口径及复用已有房间时保留既有灯具。
- **透传 `artifacts/furniture/` 作为 `model_dir`（`standalone/app_scene.py`）**：
  - `_furniture_match()` 与 `_place_furniture_batch()` 在 `artifacts/furniture/` 存在时自动透传 `model_dir` 至 `plan_furniture_from_ir`，使生成的 `T022.3ds` 等 `.3ds` 模型自动写入 `furniture_plan.json` 的 `model_3ds_path` 供运行期 `B → A (.3ds) → Cuboid` 降级链路使用。

## v1.12.1 — 2026-12-15

**固定左栏 4 页布局设为开箱默认界面 + 刷新三视口布局基线**：
- **默认左栏 4 页布局（`standalone/ui_src/index.html`、`standalone/ui_src/js/07_sidebar_shell.js` → `standalone/ui.html`）**：
  - 将固定左栏 4 页模式（`开始` / `图纸与家具` / `选灯与预估` / `真机执行与交付`）设为开箱默认界面（`data-layout="sidebar"`），保留 `#layout-toggle` 与 `?layout=classic` 一键切回经典布局；
  - 从「开始」页点击视图标签（`2.5D 轴测` / `热力图` / `C0` / `UGR` / `核对图`）时自动切换至对应功能页，保持所有回归契约全绿。
- **刷新布局基线（`tests/fixtures/ui_baseline_metrics.json`、`tests/test_v112_ui.py`）**：
  - 经确认后按新默认左栏界面重新采样 `1280×720` / `1366×768` / `1280×880` 三视口基线，并补充默认开箱即进入左栏与布局切换单测（底层同步 `OptiFlow v1.12.0 @ c4b28b0`、`dialux-compiler v0.13.0 @ 02afa03` 不变）。

## v1.12.0 — 2026-12-15

**根治打包态 70% 假超时 + 3D 家具 B 优先/A 兜底/Cuboid 三档装填闭环 + 离线照度与对比口径统一 + 左栏卡片式 4 页界面重构**：
- **根治打包态 70% 假超时（`standalone/core.py` + `dialux-compiler v0.13.0 @ 02afa03`）**：
  - `child_env()` 在 `FROZEN=True` 重写 `USERPROFILE`/`HOME` 至 `BASE` 前，将真实 Windows 用户目录保留至 `GUANGSHU_REAL_USERPROFILE` 并按需回填 `HOMEDRIVE`/`HOMEPATH`；
  - 配合 `dialux-compiler` `clean_launch.py` 按真实用户目录优先定位 WMI 拉起的 `DIALux_Logfile_<pid>.log` 并兼容 UTF-8/UTF-16 BOM 编码。
- **3D 家具三档（`B` 内置库 → `A` `.3ds` 导入 → `Cuboid` 兜底）全链路闭环（`OptiFlow v1.12.0 @ c4b28b0` + `dialux-compiler v0.13.0 @ 02afa03` + `standalone/{core,app_scene,app_real,real_actions}.py`）**：
  - `OptiFlow` 内置 494 条实测 DIALux 家具目录与 `3tier-v1` 规划器，打包态零外置 CSV 依赖；
  - `app_scene.py`、`real_actions.py`、`app_real.py` 完整透传 `3tier-v1` 家具方案至 `dialux.real.place_furniture`（仍仅末件保存）并汇总返回规划 `by_tier`、实测命中 `hit_tiers` 与逐件 `furniture_tiers`；
  - `GET /api/meta/scene3d` 透出 `furniture_by_tier` 与逐件命中档位供界面渲染徽章。
- **离线照度口径统一、对比计数同步与含家具示例暴露（`standalone/{core,app_scene,app,app_http}.py`、`standalone/ui_src/**`）**：
  - `GET /api/meta/scene3d` 与 `POST /api/photometry/evaluate` 统一为同口径网格（`spacing=0.5`、`margin=0.5`、`maintenance_factor=0.80`、`occlusion=True`），预估 `predicted_avg_lx` / `predicted_u0` 完全一致；
  - `/api/samples` 暴露 `case_c_circle_furniture`（`用例C_圆形含家具.dxf`）与 `meeting_208_real_regression`（`208_真实工程回归`）并附 `has_furniture` 标记；CAD 校验徽标改为「图纸检查」并修复对比栏计数同步。
- **左栏卡片式 4 页界面与前端模块化拆分（`standalone/tools/build_ui.py`、`standalone/ui_src/**` → `standalone/ui.html`）**：
  - 将 `app.js` 拆分为入口 + `standalone/ui_src/js/01..07_*.js` 模块并由 `build_ui.py --check` 保证逐字节确定性可复现；
  - 新增固定左栏 4 页布局模式（`开始` / `图纸与家具` / `选灯与预估` / `真机执行与交付`，左下 `DIALux 状态` 与 `设置`、`B`/`A`/`Cuboid` 档位徽章、通俗中文执行状态与折叠技术日志），亮/暗双主题钉死独立高对比语义 token（实测 `>= 4.5:1`），默认视图保持与既有三视口基线兼容。

## v1.11.0 — 2026-12-15

**已有 `.evo` 原地换型（不重导 STF、100% 保留家具）+ 从零建房/换灯/自动摆家具一条龙**：
- **已有 `.evo` 原地换型（`OptiFlow v1.11.0` `evo_container.py` + `app_scene.py` + `POST /api/real/replace_in_evo`）**：
  - `inspect_evo_container()` 通过 `RelDefinesByPrototype` 解析每个 `LuminairePrototype` 的 `element_count`、可读 `display_name` 与 `source_key`（区分 `Placeholder` 与 `RealProduct`）；
  - 第 2 步填入现成 `.evo` 后无需第 1 步 CAD 图纸，直接列出原工程现有灯型与盏数，按「旧灯型 → 新 IES」原地换型，严禁重导 STF、完整保留原有房间与家具并回读前后对比。
- **从零建房 + 换灯 + 自动摆家具统一闭环（`dialux-compiler v0.12.0` + `app_real_plan.py` + `app_scene.py`）**：
  - `.evo` 留空时点击「按型号批量换型」，按 `空白启动 DIALux → import_stf 建房/灯位 → 批量换真 IES → 逐件 place_furniture 摆入家具 Cuboid（仅末件保存） → 回填 room.evo` 连续跑通，结束后自动切换至原地换型模式；
  - 含家具的 `.evo` 触发 STF 覆写时给出明确拦截；`furniture.ps1` 对齐 `luminaire.ps1` 的 WMI 主窗定位策略并支持 `-TargetPid` 与 `-NoSave`。

## v1.10.2 — 2026-12-15

**修复打包版 `--tool` 文件选择器把启动日志当路径 + 补齐空房示例一键入口**：
- **彻底隔离 `--tool` 子进程 `stdout`（`standalone/app.py`）**：`__main__` 入口检测 `--tool` 子任务时跳过 `_tee_to` 与 `===== 启动 ...` 横幅打印，并强制 `stdout`/`stderr` 为 UTF-8；失败 traceback 仅写 `stderr` 且不弹 `MessageBoxW`。
- **文件选择器改单行 UTF-8 JSON 协议（`tools/pick_file.py`、`core.py::run_pick`）**：统一输出 `{"ok": true, "path": "..."}`（取消时 `path=""`），`run_pick` 优先解析含 `path` 的 JSON 行并忽略 `=====` 横幅，根治取消选图时把 `===== ???? ...` 填进路径框的问题及中文路径乱码。
- **一键试用空房示例（`ui_src/`）**：第 1 步欢迎条新增「试用空房示例」、菜单新增「仅填入空房示例（8×6 无家具）」，一键载入 `meeting_regular_300` 无家具空房间。

## v1.10.1 — 2026-12-15

**免预建 `.evo` 工程一键换型闭环 & `win32gui` 打包崩溃修复**：
- **同步 `dialux-compiler v0.11.1` 与 `OptiFlow v1.10.1`**：`cancel_file_dialogs()` 缺 `pywin32` 时降级跳过，彻底修复打包 exe 环境真机换型/导入 0.3 秒报 `No module named 'win32gui'` 崩溃；`dialux.real.launch_dialux` 支持留空 `evo` 启动空白 DIALux。
- **一键闭环免手动建工程（`app_real_plan.py`、`ui_src/`）**：点「按型号批量换型」时若当前 run 刚生成 `lamp_plan.json` 尚未刷新 STF，自动调用 `dialux.inputs` 更新 STF 与回溯表；若 DIALux 未启动且未填 `.evo`，自动空白启动 DIALux 并导入 `room.stf` 新建 `room.evo` 完成批量换型，结束后自动回填 `工程 .evo` 输入框。

## v1.10.0 — 2026-12-14

**对标压缩量化基准与真机前收口（绝不提前升 `v2.0.0`）**：
- **复合故障 HTTP 端到端压缩基准（`tests/test_v1100_compound_api_benchmark.py`）**：串联 `POST /api/meta/diagnose` → `POST /api/meta/self_correct` 对「过照超 LPD + C0 错向 + 暗区 S/Hm 失衡」三故障复合场景实测，在 `<= 3` 轮、`elapsed_ms < 500 ms` 内自动收敛至 `compliant_predicted=true`，落盘 `diagnosis_trace.json` 且保持 `ir.json`/`lamp_plan.json` 逐字节未改。
- **诚实边界留档**：桌面真机坐席 UGR 观察点落点闭环与 `>= 20` 独立房型 DIALux Oracle 盲测校准仍按 B-13 保留在 `BLOCKED.md` 待桌面环境复验，维持 `uncalibrated_relative_ranking_only`。

## v1.9.0 — 2026-12-14

**纯前端零依赖 2.5D/3D 空间轴测预览**：
- **后端空间数据端点（`standalone/app_meta.py`、`standalone/app_routes_ext.py`）**：新增 `GET /api/meta/scene3d?run_id=...`，汇总房间轮廓、分区吊顶挂高 `Z`、门窗开口、家具、含 `c0_deg`/`tilt_deg`/`dimming`/`role` 灯位及 `predicted` 轨热力网格。
- **零外部库 Canvas 轴测视图（`standalone/ui_src/` → `standalone/ui.html`）**：核对图新增 `#view-iso3d`（`2.5D 轴测`）页签与纯原生 Canvas 等轴测投影器，支持鼠标拖拽旋转、图层开关（光锥/热力/墙体）、倾斜光锥渲染与亮/暗双主题自动重绘（零 Three.js / CDN 依赖）。
- **验证门禁**：`build_ui.py --check ok`、Edge headless `1280×720` / `1366×768` / `1280×880` 亮/暗双主题零溢出零遮挡、`test_three_viewport_layout_baseline` 首屏 `±1 px` 零漂移、现役服务端模块全部 `<= 800` 行。

## v1.8.0 — 2026-12-14

**跨角色多品牌混配与倾角 / DALI 联合优化**：
- 同步 `OptiFlow v1.8.0` 竖直倾角 `tilt_deg` 与跨角色混配（`main` / `task_fill` / `wall_wash`）光度内核及 `tilt_role_opt.py`；
- 壳侧 `core_photometry.py`、`app_tune.py`、`app_meta.py` 接入 `tilt_deg` 与 `role` 持久化及透传至 `POST /api/lamps/tune` 与 `POST /api/meta/strategy`（`enable_tilt_opt=true` 返回 `joint_tilt_dali` 候选与 `predicted_wall_avg_lx`），保持所有现役模块 `<= 800` 行。

## v1.7.1 — 2026-12-14

- **补齐 HTTP `DELETE` 路由并清零 B-14（`standalone/app_http.py`）**：为 `Handler` 新增 `do_DELETE`（带 `_authorized()` token 校验、心跳刷新与 JSON 异常兜底）并转发至 `app_routes_ext.dispatch_delete(self, b)`，保持 `app_http.py` `<= 800` 行。
- **端到端单测（`tests/test_v150_lessons_api_and_privacy.py`）**：新增 `test_meta_lessons_http_delete_verb_and_auth`，覆盖真实 HTTP `DELETE /api/meta/lessons?id=...`、`404` 与 `401` 鉴权拦截。

## v1.7.0 — 2026-12-14
- **Oracle 校准误差带两档门禁联动**：同步平台侧 `illuminance_calibration.build_calibration_band()`，在未达 `>= 20` 独立去重房型与 20% 盲测集门槛前，诚实输出 `uncalibrated_relative_ranking_only` 且维持未标定提示。

## v1.6.0 — 2026-12-14

**三大黄金决策门 UI 与四道关**：在 `standalone/ui_src/` 接入 Gate 1/2/3 元认知协同抽屉（`#meta-drawer`）与 `/api/meta/{gates,gate_decide}`，完整守住首屏三档视口基线、暗色 `--ink` 对比度与旧 `run_id` 向下兼容。

### 新增

- **决策门端点与终审硬门禁（`standalone/app_meta.py`、`standalone/app_routes_ext.py`）**：
  - `GET /api/meta/gates` & `POST /api/meta/gate_decide`：持久化 `runs/<run_id>/artifacts/decision_gates.json` 并支持向 `lessons_ledger.json` 沉淀经验；Gate 3 缺失 DIALux 实测时硬拒绝签发 `compliance_verified`（`missing_dialux_measured`），仅允许 `draft_unverified_only`。
- **三门协同前端（`standalone/ui_src/` → `standalone/ui.html`）**：
  - 状态栏新增 `#btn-meta-open` 入口与默认收起的右侧抽屉 `#meta-drawer`（Gate 1 定调 / Gate 2 诊断与自纠偏 / Gate 3 What-If 与终审 / 经验账本 4 页签），并在各步 `▾` 菜单内提供直达快捷项。
  - 经 Edge headless 实测 `1280×720` / `1366×768` / `1280×880` 亮/暗双主题零横向溢出、零底栏遮挡，且 `test_three_viewport_layout_baseline` 保持 `±1 px` 全绿。

## v1.5.0 — 2026-12-14

**跨项目经验账本**：落地 M5 轻量跨项目经验账本（`BASE/memory/lessons_ledger.json`）与 `/api/meta/lessons` 增删改查接口（仅作软提示，绝不入代码仓或打包产物，所有既有 `v1.4.0` 接口与旧产物完全兼容）。

### 新增

- **经验账本端点（`standalone/app_meta.py`、`standalone/app_routes_ext.py`）**：
  - `GET/POST /api/meta/lessons` 与 `dispatch_delete`：支持 `lamp_performance_note` / `user_preference` / `rejection_feedback` 三类经验的增删改、置顶与忽略；恒返回 `advisory_only=true, hard_filter=false`。
  - 打包防泄漏门禁：`tests/test_v150_lessons_api_and_privacy.py` 静态断言 `build_exe.ps1` / `build_all.ps1` 不包含 `memory/`、`ai_config.json`、`runs/`。

## v1.4.0 — 2026-12-14

**有界自纠偏状态机**：落地 M3b `MAX_ROUNDS=3` 有界自纠偏状态机（连续 2 轮改善 `< 2%` 或满 3 轮即触发 L2 跃迁交 Gate 2 人类拍板）及 `/api/meta/self_correct`（100% 离线确定性可跑，所有既有 `v1.3.0` 接口与旧产物完全兼容）。

### 新增

- **有界自纠偏端点（`standalone/app_meta.py`、`standalone/app_routes_ext.py`）**：
  - `POST /api/meta/self_correct`：仅在内存迭代候选参数，自动尝试 L1 调光/C0 旋转90°修正，不可收敛或改善停滞时生成 L2 跃迁方案对比并落盘 `diagnosis_trace.json`，恒带 `applied=false, requires_confirmation=true`，绝不覆写已确认 `ir.json` / `lamp_plan.json`。

### 已知问题与诚实边界

- 进程内自纠偏全量采用 `predicted_` 预估口径，L2 跃迁与终审需人工确认并经 DIALux 复核。

## v1.3.0 — 2026-12-14

**物理归因诊断器**：落地 M3a 确定性物理归因诊断器（6 类故障码与量化证据）及 `/api/meta/diagnose`（100% 离线确定性可跑，所有既有 `v1.2.0` 接口与旧产物完全兼容）。

### 新增

- **物理归因端点（`standalone/app_meta.py`、`standalone/app_routes_ext.py`）**：
  - `POST /api/meta/diagnose`：调用 `optiflow.physics_diagnoser.diagnose_lighting_physics`，输出 6 类确定性故障码（欠照、过照超 LPD、S/Hm 距高比过大、C0 朝向错向、高仰角眩光、实测漂移）及量化物理证据链，落盘 `diagnosis_report.json`。

### 已知问题与诚实边界

- 进程内诊断全量采用 `predicted_` 预估口径，最终规范达标仍以 DIALux 实测为准。

## v1.2.0 — 2026-12-14

**元策略调度与算力分层**：落地 M2 元策略调度器（4 套场景策略画像 + Tier 0/1/2 算力分层路由）与 `/api/meta/strategy`（100% 离线确定性可跑，所有既有 `v1.1.0` 接口与旧产物完全兼容）。

### 新增

- **元策略路由端点（`standalone/app_meta.py`、`standalone/app_routes_ext.py`）**：
  - `POST /api/meta/strategy`：依据空间语义与人工覆盖匹配 `precision_functional` / `general_office` / `accent_commercial` / `energy_strict` 四套策略画像，先跑 Tier 0 流明法预判，再跑 Tier 1 IES + DALI Pareto 非支配前沿排序，落盘 `runs/<run_id>/artifacts/strategy_profile.json`。

### 已知问题与诚实边界

- Tier 2（DIALux 真机终审）仅标记就绪，等待 Gate 1/2 人工确认后执行；进程内算力路由输出维持 `predicted_` 前缀与 `uncalibrated_relative_ranking_only`。

## v1.1.0 — 2026-12-14

**透明假设与反事实推演**：落地 M1 输入假设三态审计器与 M4 What-If 四维敏感性扫描、淘汰账本与防篡改校核闸，并将元认知证据内嵌 `方案报告.html` 与 `交接摘要.md`（100% 离线确定性可跑，所有既有 `v1.0.0` 接口与旧产物完全兼容）。

### 新增

- **壳层元认知路由控制器（`standalone/app_meta.py`、`standalone/app_routes_ext.py`）**：
  - `GET/POST /api/meta/assumptions`：读取/审计/更新 `runs/<run_id>/artifacts/assumptions.json`（三态分类 `known_from_source` / `assumed_with_default` / `must_ask` 与物理误差边界声明），不覆写已确认产物。
  - `POST /api/meta/what_if`：执行 4 维（反射比/MF/挂高 Z/DALI 调光）反事实敏感性扫描与淘汰账本生成，落盘 `runs/<run_id>/artifacts/sensitivity_report.json`（`< 150 ms`）。
  - `GET /api/meta/explain`：生成经 LLM 数值防篡改校核闸验证的可解释设计说明（发现错数自动拦截回退确定性模板）。
- **交付报告内嵌（`standalone/delivery.py`）**：`render_standalone_report_html` 与 `make_delivery` 自动发现并内嵌假设审计声明表、What-If 敏感性表与淘汰对比。

### 已知问题与诚实边界

- 进程内光度预估维持 `uncalibrated_relative_ranking_only`，终审达标仅认 DIALux 实测。

## v1.0.0 — 2026-12-14

**Phase 7 终极大升级 & 全计划收口**：接入大模型受控辅助能力（空间/家具用途识别、对话式改参 diff 预览、GB/T 50034-2024 条文 RAG 页码溯源）并升级多项目工作区、五步主航道流程条与「快速选灯（离线） vs AI 深度优化」双档闭环；无模型配置时保持 100% 离线确定性自足（所有既有 `v0.15.0` 接口与产物完全兼容）。

### 新增

- **受控 AI 助手模块与接口（`standalone/app_ai.py`、`standalone/app_routes_ext.py`）**：
  - `GET/POST /api/ai/config`：可选连接本机 Magpie（`127.0.0.1:3425`）或其它 OpenAI 兼容网关，配置仅存本地运行根 `ai_config.json`（不入代码仓、响应脱敏），支持一键连通探测。
  - `POST /api/ai/infer_purpose`：识别房间国标用途（视频会议室 `750 lx` / 会议室 `300 lx` / 办公等）与 `evaluation_mode=ask` 圆桌用途，带置信度待人工确认。
  - `POST /api/ai/intent`：支持中文自然语言改参/选灯筛选指令，仅返回白名单动作 JSON 与 `before -> after` 参数 diff，人工点击确认后才经既有校验接口生效。
  - `POST /api/ai/gb_search`：检索 GB/T 50034-2024 核验条文与本地 PDF 入库条文，附 PDF 页码与一键套用判据按钮。
  - `POST /api/ai/deep_optimize`：第 2 步「AI 深度优化」双档接口，结合 Top-3 原厂配光与分组 DALI 调光生成结构化优化 diff 预览（无模型配置时自动走确定性最优并如实标注）。
- **多项目工作区与五步主航道（`#wb-drawer` / `#ai-drawer` / `#rail`）**：
  - 状态栏新增「工作区」与「AI 助手 · 离线」入口抽屉，支持 `进行中 / 已归档` 项目筛选与归档管理（`GET /api/workspace/projects`、`POST /api/workspace/archive`）。
  - 顶部 `#rail` 升级为五步流程条：`01 图纸与空间 → 02 选灯与调光 → 03 生成与交接 → 04 真机复算 → 05 验收与交付`。
  - 第 2 步明确拆分为「快速选灯（离线）」与「AI 深度优化」双档按钮，确保离线用户零门槛可用。
- **门禁基线（2026-12-14）**：`build_ui.py --check ok`；裸环境 `pytest tests` 实测 `272 passed, 42 skipped, 0 failed`，完整环境 `pytest tests` 实测 `315 passed, 1 skipped, 0 failed`。

### 已知问题与诚实边界

- 本版经实测接入本机 Magpie `http://127.0.0.1:3425/v1`（`group/deepseek`）可返回结构化用途建议，同时无外部模型配置时全部主流程 100% 离线确定性通过；
- A1 进程内光度预估仍维持 `uncalibrated_relative_ranking_only`，DIALux GUI 真机复算仍待用户在真实桌面运行复核。

## v0.15.0 — 2026-12-14

Phase 6 离线全功能收口：单灯参数微调闭环、逐席位 UGR 棒棒糖图、多方案指标对比看板、GB/T 50034-2024 待核判据核清、界面层四道关归档与 A1 Oracle 校准脚手架上线（向后兼容旧 run 与旧产物格式）。

### 新增

- **单灯参数微调（`standalone/app_tune.py`、`#btn-lamp-tune` / `#lamp-tune-modal`）**：新增 `POST /api/lamps/tune`（`list` / `save` / `reset`），读写 `lamp_plan.json["luminaire_overrides"]`（支持型号、X/Y/Z、C0 朝向、倾角、调光比例、分组），并由 `core_photometry._load_ir_photometry_scene` 实时叠加生效，保存后自动刷新热力图与 C0 预览。
- **逐席位 UGR 棒棒糖图视图（`POST /api/photometry/ugr_svg`、`#view-ugr`）**：核对图视图切换区新增「UGR 图」标签，直接调用 `optiflow.viz.render_ugr_lollipop_svg`；无 DIALux 观察点实测时诚实输出「未布测」空态，有实测点时绘出逐席位棒棒糖图与国标 `UGR ≤ 19` 限值线。
- **多方案并排指标对比看板（`#toggle-compare` / `#panel-compare` / `#btn-save-variant`）**：可在第 3 步一键保存多次预估/调光/实测方案并调用 `POST /api/compare` 并排对比 `ΔĒ / ΔU₀ / ΔUGR / ΔLPD / 节能比`，跨轨混比时显式高亮黄底提示。
- **扩展路由独立模块（`standalone/app_routes_ext.py`）**：将 `handoff` / `photometry` / `compare` / `lamps/tune` 路由迁出 `app_http.py`，保持所有现役服务端模块 `≤ 800` 行。
- **国标判据与四道关文档收口（跨仓协作）**：依据官方扫描版 `GB_T_50034-2024_建筑照明设计标准.pdf` 核清 MF（表 4.1.4 = 0.80）、会议室 300 / 视频会议室 750 lx（表 5.3.2）、UGR ≤ 19（条 5.1.2 + 表 5.3.2）；界面层交接目录下完成 `ux-writer`、`ui-walkthrough`、`review-frontend-production`、`frontend-to-ue` 归档。
- **门禁基线（2026-12-14）**：`build_ui.py --check ok`；裸环境 `pytest tests` 实测 `270 passed, 42 skipped, 0 failed`，完整环境 `pytest tests` 实测 `313 passed, 1 skipped, 0 failed`。

### 已知问题与诚实边界

- 平台 `scripts/calibrate_oracle.py` 已接入 4 份实存真机 `report.json` 对账，因去重房型 `n_distinct_rooms = 1 < 20`，`calibration_status` 仍维持 `uncalibrated_relative_ranking_only`（预估 784.8 lx 直接照度 vs DIALux 互反射 908.0 lx）。
- DIALux GUI 自动化全链需在用户真实桌面运行复验，本轮离线沙箱门禁未驱动真机 DIALux 进程。

## v0.14.0 — 2026-12-14

工程架构治理（全量测试双环境清零、大文件模块化拆分、重复 SDK 去重）与断点续跑 / 双模交接包 / SHA-256 资产核验卡前端闭环（所有后端路由与产物格式向后兼容，旧 run 照读）。

### 新增

- **断点续跑前端接线（`#resume-bar` / `#btn-resume-plan` / `#btn-resume-now`）**：检测到 `interrupted` / `ready` 运行自动展示按磁盘产物断点续跑条；第 3 步「从指定步骤续跑」面板开放 `GET/POST /api/workflows/<run_id>/resume` 检查可跳过步骤与一键执行。
- **双模交接包工作台（`#toggle-handoff` / `#panel-handoff`）**：第 3 步 `▾` 菜单开放标准交接包导出（`POST /api/handoff/export`，含 `room.stf`、图纸/灯具/评估计划、原厂 IES 与 `task.md`）及外部复算 `.evo`/`.pdf` 拖回验收入库（`POST /api/handoff/ingest`）。
- **SHA-256 资产核验卡与迭代台账（`#deliver-assets`）**：打包交付与外部回传入库后展示版本号徽章（`V1` / `V2` / …）、完整度/`QuantityMismatch` 告警及资产字节数与 SHA-256 前 12 位核验表。
- **第 2 步灯具面板展开态视口契约（`design.md §7`）**：补齐 Edge headless 亮/暗双主题 × 三档视口实测记录（`.top=408px`，`overlap=false`，暗色主按钮字色 `rgb(45, 45, 45)`）。

### 改进与修复

- **清零 6 条带环境变量历史测试漂移**：`tests/test_calc_surface_excludes.py`（×1）与 `tests/test_summary_shell.py`（×2）对齐 208 主房 bbox 指纹门禁；`tests/test_cancel_chain.py`（×3）对齐三步取消链事件流 `["input-cancel", "cancel-residual", "cancel-dialogs"]`。
- **现役服务端模块全面 `≤ 800` 行**：拆分 `standalone/app_real.py`（949 行 → `app_real.py` + `real_runtime.py` + `real_actions.py`）与 `standalone/core.py`（1883 行 → `core.py` + `core_ctx.py` + `core_pipeline.py` + `core_stf.py` + `core_report.py` + `core_photometry.py`），通过 `_ar`/`_core` 代理保留 100% monkeypatch 兼容。
- **消除 Hana App 716 KB 重复脚本**：将 `optiflow-plan-import/ui/assets/app-ui.js` 替换为单源转发 shim（`export * from '../../sdk/app-ui.js'`）并纳入 `tests/test_tools_parity.py` 门禁。
- **门禁基线（2026-12-14）**：`build_ui.py --check ok`；裸环境 `pytest` 实测 `269 passed, 42 skipped, 0 failed`，带 `GUANGSHU_OPTIFLOW` + `GUANGSHU_REPO` 完整环境 `pytest` 实测 `312 passed, 1 skipped, 0 failed`。

### 已知限制

- 本轮聚焦工程治理与离线闭环，真机 DIALux 通道（含 `setup_scene` 与 `.rsl`/UGR/GLDF 探针）仍待桌面真机复核；
- 离线光度与快速选灯仍标记 `uncalibrated_relative_ranking_only`，不替代 DIALux 实测。

## v0.13.0 — 2026-12-14

场景智能分流、外置家具库自动装填与 Top-K 一键快速选灯落地（旧产物与既有接口向后兼容，旧 run 照读）。

### 新增

- **`.evo` 场景三态分流与家具计数（平台 `evo_container.py`）**：补齐 `FurnitureElement` / `FurniturePrototype` 计数，输出 `scene_routing` 三态（`reuse_evo_with_furniture` / `reuse_evo_empty_furniture` / `build_from_stf`），供壳侧决定是否重建家具。
- **外置家具库匹配（平台 `furniture_catalog.py`）**：新建家具目录模块，接入 494 条外置家具库 CSV，返回类别与合理高度并留 `catalog_sha256`；缺 CSV 时退回 `geometry_heuristic` 估算。
- **壳侧场景装填端点（`standalone/app_scene.py`）**：新增 `POST /api/furniture/match` 与 `POST /api/real/setup_scene`；有家具的 `.evo` 直接跳过，否则经 STF 建房后逐件 `place_furniture`，并拆包复核家具件数。
- **Top-K 快速选灯（平台 `recommend_lamp_plans()`）**：给出 Top-K 多组灯位推荐；壳侧新增 `POST /api/lamps/recommend`、第 2 步 `#evo-probe` 与 `#lamp-recommend-btn`、Top-3 方案卡，采用后写 `lamp_plan.json` 并刷新热力图。

### 改进与修复

- **门禁基线（2026-12-14）**：平台 `pytest` 实测 `830 passed, 10 skipped`；壳侧 `build_ui.py --check` 返回 `ok`，裸环境 `pytest` 实测 `265 passed, 42 skipped, 0 failed`。

### 已知限制

- 真机 `setup_scene` 尚未实跑，逐件装填与拆包复核目前仅经离线回归覆盖；
- 离线光度仍是未标定的相对排序，用于方案比较与调光趋势，不替代 DIALux 实测。

## v0.12.0 — 2026-12-14

离线光度看板、在线灯具网关（`lampgate`）、光枢专属图标与 `app.py` 模块化收口（前后端接口与既有产物格式向后兼容，旧 run 照读）。

### 新增

- **核对图三视图切换与同色标 DALI 调光看板（`#panel-photo`）**：`.card.plan` 头部新增「核对图 / 等照度热力图 / C0 朝向图」视图切换与「热力图 / 调光」直达入口；热力图/C0 视图复用缩放与拖拽，自动隐藏图层胶囊并固定提示「预估轨 · 未标定相对排序，不替代 DIALux 实测」，切回核对图无损恢复缓存 `overlay.svg`。第 3 步 `#panel-photo` 支持目标照度（默认 `300 lx`）、目标均匀度 `U₀` 与按型号分组调光（默认关闭，支持单灯调光），调光后等照度图按调光前满功率上下限固定色标渲染，并在图上方提供「调光前 / 调光后」一键对比。
- **在线灯具网关 P0 接线（`lampgate`）**：新增 `standalone/app_lampgate.py`、`POST /api/lampgate/search`、`POST /api/lampgate/fetch`，扩展 `POST /api/lamps/verify` 与 `/api/lamps/{select,map}` 支持在线已下载条目通过 `selected_items` 进 `lamp_plan.json`；第 2 步灯具面板新增 `#lamp-source`（`本地灯库` / `在线 ieslibrary`）与行内「下载 IES」按钮，并在在线源自动禁用分类下拉（改由关键词搜索）。
- **光枢专属应用图标**：新增 `scripts/gen_icon.py` 生成深炭圆角底 + 暖琥珀折框多尺寸 `assets/guangshu.ico` 与 `shell/src/icon_64.rgba`，嵌入 Windows 可执行文件 `.rsrc`、窗体标题栏/任务栏、Inno 安装包与网页 favicon。

### 改进与修复

- **离线后端模块化与洁净运行修复**：将 4,739 行 `standalone/app.py` 拆分为 10 个 `≤ 800` 行的领域子模块并保留 `__main__` 单例与 monkeypatch 兼容；修复洁净 `LOCALAPPDATA` 下 `_run_artifact_file(run_id, "ir.json")` 未回查 manifest 登记路径导致的 `missing_ir` 缺陷；修复 `core.extract_report` 被 `fitz` `FutureWarning` 遮盖 JSON 错误码的问题；修复 `kind=point` 筛选漏掉 `panel`/`downlight` 导致返回 0 件的问题；消除 `test_overlay_viewport.py` 与 `test_report_fallback.py` 测试污染。
- **门禁基线（2026-12-14）**：`build_ui.py --check` 返回 `ok`，裸环境全量 `pytest` 实测 `252 passed, 42 skipped, 0 failed`（含三档视口 Edge headless 布局零增高验证）。

### 已知限制

- 离线等照度与 DALI 调光属于「仅直接照度预估轨（`calibration_status = uncalibrated_relative_ranking_only`）」，用于方案相对排序与调光趋势评估，不替代 DIALux 实测；
- 真机 UIA 自动化仅支持 Windows，UGR / Ra / CCT 尚无稳定 UIA 控件回读通道；
- 带 `GUANGSHU_OPTIFLOW` + `GUANGSHU_REPO` 环境变量运行时另有 6 条既有历史测试漂移（`test_calc_surface_excludes.py` ×1、`test_summary_shell.py` ×2、`test_cancel_chain.py` ×3），待单独校准。

## v0.11.1 — 2026-12-14

界面信息架构精简（不改后端接口与既有机理）：按渐进披露原则将原三张操作卡、4 个并发橙色主按钮与平铺的 35+ 个按钮收敛为「**三步工作台 + 分裂按钮 `[主动作 | ▾]` + 嵌入式轻量引导**」。

### 改进

- **顶部三卡合为两列工作台**：左侧 `#card-inputs` 改为「`1. 导图核对` / `2. 选灯进 DIALux` / `3. 读数与交付`」三步页签切换（顶部六步轨道同步可点跳转）；右侧 `#card-run` 专注进度、DIALux 在场状态、结果提示与步骤流。
- **全屏始终仅 1 个橙色主按钮 + 分裂下拉**：
  - 第 1 步主动作 `[ 解析并核对 | ▾ ]`，下拉收纳单步（`仅解析图纸`、`重绘核对图`、`仅生成 DIALux 输入`、`仅填入示例路径`、`清空全部输入`）；净高 / 单灯光通量 / 目标照度合为一行。
  - 第 2 步直接展开灯具选择与 `工程 .evo`，主动作 `[ 按型号批量换型 | ▾ ]`，次按钮 `生成落灯方案`、`启动 DIALux`、`单型号 IES`；`手动选好灯位后继续`、`保存候选清单`、`校验 IES 指纹`、`填入/导入单型号 .ies` 及 `旧方式：按坐标落灯` 均收进 `▾` 下拉菜单。
  - 第 3 步主动作 `[ 算完读数 | ▾ ]` + 次按钮 `打包交付`，下拉收纳 `从已有 PDF 抽实测`、`跑算法估算流水线`、`编辑国标判据`、`从指定步骤续跑`。
- **新手指引改版（不拦首次进入）**：取消首启文字墙大弹窗（保留右下角 `?` 触发「光枢三步速查」），改为未选图时的空态双入口（`选择图纸` / `试用内置示例` 30 秒直跑）与每步完成后的下一步直达条（`去第 2 步` / `去第 3 步`）。
- **布局与交互实测收敛**：`.top` 高度由 `352px` 降至 `276px`（-76px），三档基线视口整页高均降 77px，保持 0 截断与零底栏遮挡。

## v0.11.0 — 2026-12-14

100 倍方案 **D1** 全链路落地并完成两轮真机闭环 + 离线光学看板与断点续跑：落灯不再逐盏点画布，**位置来自补灯图（STF），配光按型号批量换**；新增原生另存为 PDF、多工作面与计算点回读、`.evo` 快检、五步断点续跑及离线 IES/DALI 调光看板。工程/报告格式向后兼容，旧 run 照读；唯一语义变化是 STF 灯名按型号归并。

### 新增

- **STF 灯名按型号复用与批量换型**：`core.lum_name_for` 按型号归并占位名（加 `GS_SRC_` 前缀与 `stf_luminaires.json` 回溯表），`POST /api/real/replace_from_plan` 按型号一次换型（动作数 = 型号数，不是灯数）；有方案时堵死 `/api/real/place_luminaires`（400）；新增 `POST /api/debug/dialux_tree` 与 `dialux_invoke` 诊断端点，以及 `calc_surfaces` / `calc_points` HTTP 入口。
- **DIALux 14.1 原生另存为 PDF 与多面读数闭环**：接入 `report_saveas.ps1`（矢量 PDF ~7.14 MB 替代 150 MB 打印 PDF）；打通每桌独立计算面 + `calc_points` 多工作面/计算点报告回读；两轮真机实测 `run-b39216a60b` 通过（51 页原生 PDF `7,487,470 B`，15/15 桌面 `min U₀=0.80`，4/4 计算点 `CP1~CP4`，`missing=[]`）。
- **评价路由与容器快检（Task 2.1 / 2.2 / 2.3 / 2.4）**：接入 `POST /api/eval_plan`（含坐席 UGR 观察点与全室标准网格）、`.evo` STEP 容器毫秒级快检 `/api/evo/inspect`、三层透明照明评价口径与国标场景分类，以及 `interior.json` 室内语境合并与 STF 分区挂高/反射比导出。
- **工程化续跑与交付核验（Task 3.1 / 3.2 / 3.3 / 5.2 / 5.3）**：新增 `GET/POST /api/workflows/<run_id>/resume` 五步断点续跑、`.server.lock` 单实例防互杀护栏、双模标准交接包 ZIP 导出与外部复算回传验收（`/api/handoff/export` & `ingest`）、双壳 `tools/` SHA-256 一致性门禁、交付包 `manifest_sha256.json` / `revision` 版本台账与纯零外链 `方案报告.html`。
- **离线 IES 光度评估与 DALI 调光看板（Task 6.1 / 6.1B / 6.3）**：新增 `POST /api/photometry/evaluate`、`POST /api/photometry/dimming`（`E = A w` 线性调光求解）、`POST /api/compare`，产出矢量等照度线 SVG、UGR 棒棒糖图与调光节能对比表，严格标定 `source="estimated"` 并隔离实测字段。

### 修复

- **换型全链真机隐患**：修复 `symbol` 二次去序号、`LAST_RUN` 跨 run 丢失、`lamp_plan` 与 `stf_luminaires` 错配/刷新丢失、`GS_SRC_` 占位源按序号 `source_ordinal` 匹配、IES 路径直输优先及半成品重导 STF 校验。
- **竞态与兜底缺陷**：将 `_REAL_ACTIVE` 清零收进 `_REAL_LOCK` 与终态写入同源原子完成，消除 `409 busy` 竞态；修复无 `lamp_plan.json` 时 `/api/photometry/evaluate` 误传 `Lambertian(lumens=...)`（改为 `flux=`）导致的 500 崩溃。

### 已知限制

- **界面操作收敛待续**：当前首屏控件与按钮偏多、引导弹窗偏长，计划在下一小版本 `v0.11.1` 按阶段手风琴与分裂按钮精简重构。
- **平台与回读边界**：真机 UIA 自动化仅支持 Windows；UGR / Ra / CCT 尚无稳定 UIA 控件回读通道；无落灯方案时保留按坐标逐盏落位 fallback；仓库另有 3 条既有 Task 5.1 历史单测待清理。

## v0.10.0 — 2026-12-10

新一轮能力：**灯具从「填一个 .ies 路径」变成「看得见、选得准、可核对」**。工程/报告/产物格式与 0.9.x 一致，旧 run 照读。

### 新增

- **灯库清单**：`GET/POST /api/lamps` 列出随包 26 件（型号 / 厂商 / 类型 / 功率 / 光通量 / 色温 / 光束角 / IES 状态），支持按关键词、类型、色温、功率上限、光通量下限筛选，按光效排序。IES 缺件的条目**照样列出并标红**，不静默隐藏。
- **界面「灯具选择」面板**（在「更多输入」里，默认收起，不改一屏布局契约）：筛选 + 逐行勾选 + 「填入型号 .ies」+「保存候选清单」+「生成落灯方案」。
- **身份链（IES 指纹）**：每条灯带 `ies_sha256` 与来源（`source_url` / `fetched_at` / `source_note`）；新增 `POST /api/lamps/verify`；**导入型号前自动比对**，不一致直接拒（`fingerprint_rejected`，409），不起线程。
- **落灯方案**：`POST /api/lamps/map` 把图纸灯位按「同房间 + 去序号符号 + 类型」分组，与选中型号对应；一组唯一对上一个型号才自动配，歧义或缺类型一律 `ask` 并给候选；用户点选后落 `lamp_plan.json`（每组带盏数与 IES 指纹）。
- **交付可核对**：交付包纳入 `数据/灯具清单.json`，`方案说明.md` 增「灯具身份」表，印型号 / 功率 / 光通量 / **IES 指纹前 8 位** / 来源。

### 修复

- **内置 26 件灯库一件都读不出来**：加载器只认 `ies`/`ies_path`，而随包灯库字段叫 `ies_file`；同时 `samples/lamp_lib.json` 从未随包发过。现三种字段名都认，并补「收编的平台灯库」查找链；`flux_lm` 为空时用 `flux_lm_photometric`（IES 积分）并保留 `flux_source`。
- **产物隔离的读点收口（0.9.0 欠账）**：`/api/overlay` 写点、状态栏 facts、交付打包、组内 `parse/inputs/place` 全部改走 `runs/<run_id>/artifacts/`，没有才退回 `work/`。修前状态栏会一直显示「还没有实测数据」、交付包把已有产物当缺件。
- `_readout_once` 的 `run_id` 改可选（缺省仍落 `work/`），修复 0.9.0 里被写点迁移打破的 2 条动作契约测试。

### 已知限制

- **多选到批量落灯还差最后一步**：`lamp_plan.json` 已带型号/盏数/指纹，但真正送进 DIALux 的批量通道未接，仍需真机验证。
- 灯库只有数值与尺寸，**没有产品图片与 3D 实体**；DIALux 工程里是发光面 + 尺寸的替身（实测 0 个 Box/Cylinder）。
- 界面面板未做浏览器实测（本会话无桌面）。
- 在线取件未接入：只吃用户自己给的 IES / 灯库 JSON。

## v0.9.0 — 2026-12-10

大改窗口：界面结构、布局契约、核对图交互、暗色四块一起动。**引擎、解析、产物格式一律没动**，旧 run 照读。

- **界面拆成三份源，构建时拼回单文件**：`standalone/ui_src/{index.html,app.css,app.js}` 是真相源，`standalone/tools/build_ui.py` 拼成 `standalone/ui.html`；`build_exe.ps1` 打包前跑 `--check`，源与产物不一致直接失败。产物字节与拆分前完全一致（sha256 相同）。
- **图纸与参数可收起**：解析成功自动收；首屏默认展开；手动展开过本次不再自动收。收起是卡内换内容（55px），不是另起一行。`top` 行高 471 → 352（展开）/ 324（收起）。
- **核对图保底**：视口 ≥760 → 300px，600–759 → 200px，<600 → 180px。改前 1280×720 下只有 157px。
- **参数归位**：单灯光通量、目标照度从「运行」卡搬到「图纸与参数」。
- **运行卡瘦身**：长说明移进 `title`、真机四步按钮内边距压一档、步骤流空态收一行。
- **核对图交互**：四枚图层胶囊（底图/房间/家具/灯位）+ 复位；滚轮以光标为锚缩放 0.5×–8×，拖拽平移，双击/空格复位；点灯位浮出序号/坐标/z；点摘要「房间/灯位/家具」联动对应层。后端 `overlay.py` 输出改为四组 `g` 并给灯位加 `data-*`，**颜色/线宽/顺序未动**。
- **暗色模式**：`html[data-theme="dark"]` 换 token，底栏 `☾/☀` 切换并记本机；主按钮仍「琥珀底 + 墨字」（钉 `--ink`）；**图纸区恒白**。
- 布局契约按实测重写（`design.md §7`）：1280×880 核对图 300px、整页 885 / 滚 97；1366×768 200px / 767 / 91；1280×720 200px / 785 / 157。**原「720p 一屏不滚」不再成立**，已从契约删除。

兼容性：工程/报告/产物格式与 0.8.x 完全一致，旧 run 可直接打开；界面源文件位置变了（`ui_src/`），只影响改代码的人。

已知限制：未做干净机双击安装复测；图层开关状态不跨会话记忆；「点未达标指标 → 指示来源」未做（单房间下无对应房间，已明确不做假联动）。

## v0.8.2 — 2026-12-09

修 0.8.1 引入的状态栏遮挡 bug（纯显示层）。

- **状态栏固定贴在窗口最底一条**，始终可见、独立占一条；不再是文档末尾页脚。
- **滚动到底不再遮挡**：把滚动容器从 `body` 移到 `html`，并用 `fitStatusbar()` 把状态栏高度写进 body 的 `padding-bottom`。实测 1280×880 与 1024×768 滚到底，照度结果条与状态栏均无重叠。
- **问号按钮上移**到 `bottom:38px`，与状态栏留 12px 间隔；新手引导弹窗居中，与问号不冲突。
- 代价：1280×880 下出现约 100px 滚动（状态栏占高所致），画布高度不减反增。

兼容性同 v0.8.1。已知限制同上：未做干净机安装与默认参数首跑复测。

## v0.8.1 — 2026-12-09

小改，纯显示层，不动流程与产物格式。

- **底部状态栏（26px）**：常驻显示当前工程（布局图文件名）、DIALux 在场状态（绿点/灰点）、版本号、`Ctrl+Enter` 快捷键提示。工程名随选路径/拖放更新，DIALux 状态复用原 `refreshReal()` 的只读事实，不另起判断。
- **预估 vs 实测偏差徽章**：两轨都有平均照度时在中间显示「偏差 +12 lx / +2.4%」（预估−实测，带符号与百分比）；缺任一侧就隐藏，不染色、不判达标，避免和达标判据混淆。
- 布局：状态栏 `fixed` + body 底部留白 26px；1280×880 视口下 `main` 由 220 变 208px（-12），整页仍无滚动，一屏契约保持。

兼容性同 v0.8.0。已知限制同上：未做干净机安装与默认参数首跑复测。

## v0.8.0 — 2026-12-09

按「顺应认知规律」再修一轮界面，引擎与产物格式没动。

- **记住上次输入**：路径与净高/光通量/目标照度存本机，下次打开自动恢复；新增「清空输入」一键归零。
- **高风险动作加确认**：恢复默认判据、打包交付、按坐标落灯（会写并保存 DIALux 工程）都先弹一次说明后果的确认框；高频可逆操作保持零摩擦。
- **防呆补充**：净高/光通量/目标照度加单位 tooltip；真机四按钮说明前置条件与耗时；「STF」改「DIALux 房间文件（STF）」、「落位计划」改「家具落位表」；型号 IES / 工程 evo 用带扩展名的短标签。
- **新手引导**：加一句「随时按右下角 ? 重看」，确认框也支持 Esc 取消。

兼容性同 v0.7.0。已知限制同上：未做干净机安装与默认参数首跑复测。

## v0.7.0 — 2026-12-09

### 界面（本版只有界面变化，引擎行为没动）

- **页头改成「现在该做什么」**：解析完显示「已解析 97.7 m² · 检查 7/7」，算完显示「DIALux 实测 Ē 825 lx」；数字只取后端回执，不按点过哪些按钮推算。
- **拖放有提示了**：文件拖进窗口时整页给一层「松开即可放入」（图纸 .dxf ／ 报告 .pdf ／ 型号 .ies ／ 工程 .evo）。壳新增 `DragDropEvent::Enter/Leave` 转发，网页不再靠猜。
- **核对图空态可点**：空态里直接放「生成核对图」按钮，不用回头找上面的「叠加核对」。
- **摘要可复制**：摘要卡加「复制」，一键拿「房间 / 面积 / 净高 / 灯位 / 家具 / 检查」几行文本，方便贴进周报。
- **快捷键**：`Ctrl+Enter` 等同点「一条龙」。
- **文案**：「按行动表跑」改为「从这一步开始」（去掉了内部概念）；「填两张 DXF」改为只说必填的布局图；去掉「右上角」这类指路词。
- **读屏**：页头状态与操作提示加 `aria-live`，结果变化能播报。

### 兼容性

- 旧产物（STF / 交付 zip / 报告）格式未变，照常可读；判据与解析结果未动。
- 报告页 / 核对图的产物从本版起按 run 落到 `runs/<id>/artifacts/`；`/file/` 同时认 `work/` 与 `runs/` 两棵树，界面直接用后端回执里的路径（旧 `work/` 口径照用）。

### 已知限制

- 仅 Windows，exe 依赖系统 WebView2；未做代码签名，首次运行 SmartScreen 会提示「未知发布者」。
- 干净机双击安装、默认参数首跑**本轮未复测**；本版不声称「干净机可装可跑」。
- 界面高度仍受「两条流水一屏放下」约束；窄窗（<1100）退单列，左列在矮窗下仍可滚动。

## v0.6.6 — 2026-12-09

真机四步第一次全绿，**照度从错的 1.87 lx 修到对的 516 lx**。0.6.0–0.6.5 的包仍在
`dist/_归档/交付历史/`，本文件从 0.6.6 起逐版记录。

### 打通了什么

- **运行区四步端到端（真机，非模拟）**：启动 DIALux → 建房间（STF，11 步）→ 导入型号 → 落灯 12 盏 → 计算并导出报告 PDF。
  实测 `Ē = 516 lx`、`U₀ = 0.52`、`LPD = 7.5 W/m²`；房间 8×6 m（48 m²），12 盏 Opple 3500 lm / 30 W。
- **型号真导入**：回执实锤 `catalog got=LEDPanelRc…(140063718)`，不再是「走完流程就当成功」。
- **报告 PDF 走 DIALux 打印通道**：报表页没有独立「导出 PDF」按钮，`Microsoft Print to PDF` 是唯一出口；
  保存点击改 `SendMessageTimeout(ABORTIFHUNG)` + 兜底处理「文件已存在」确认框，不再挂死。
- **国标判据可编辑**（0.6.5 起）：内置 GB/T 50034-2024 复核表，「更多输入」里可手改 / 恢复默认 / 从国标 PDF 识别候选（条文切分＋数值抽取，人审）。
- **无灯房间壳干净**：导出 STF 前清空 `space.luminaires`，不再把布局图里画着的灯符号带成占位灯（原来的 3 个红点）。

### 修掉的四个真 bug（都在驱动层）

| 现象 | 根因 | 修法 |
|---|---|---|
| 报表页找不到 | WMI 启动的 DIALux 先冒一个 76×35 隐形小窗，`FindFirst` 把它当主窗 | 改取面积最大的顶层窗 |
| 打印发去实体打印机 | 打印机列表的 MSAA 默认动作是双击，不是选中 | 改 `accSelect(TAKEFOCUS\|TAKESELECTION)` |
| 保存点击挂死 | 「文件已存在」模态框阻塞同步 `SendMessage` | `SendMessageTimeout` + `ABORTIFHUNG` + 兜底点「是」 |
| 切报表偶发失败 | 模式栏被横幅顶低，代码写死「Top>130 才认」全跳过 | 删掉位置阈值，按名字匹配 |

另修一处**假成功**：落灯清单缺型号时原代码静默选目录第一项，实际落的是 20 lm 占位灯（回执照样说 `placed=12`）。
现在缺型号直接人话失败并列出目录清单，不再猜。

### 兼容性

- 旧产物（STF / 交付 zip / 报告）格式未变，照常可读。
- 判据与解析结果未动；本轮只修驱动与执行链。

### 已知限制

- 仅 Windows。未做代码签名，首次运行 SmartScreen 会提示「未知发布者」。
- 干净机双击安装、默认参数首跑**本轮未复测**；本版不声称「干净机可装可跑」。
- 六项指标**只回读平均照度**；U₀ / LPD / UGR / Ra / CCT 仍无稳定回读通道。
- 落灯 z 坐标的落盘值未核对（界面回读 4.0，`.evo` 里读到 0）。

### 包

- 绿色版：`dist/光枢图纸导入_v0.6.6_win64.zip`（74.0 MB）
- 安装包：`dist/安装/光枢图纸导入_v0.6.6_win64_setup.exe`（54.6 MB）

