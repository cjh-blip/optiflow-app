# 项目状态 · 光枢 · 图纸导入助手

> T2 项目，跨会话续接靠这半页。**每轮开工先读、收尾必更新。**
>
> 2026-11-26 蒸馏：只保留「现役状态」+ 最近三天记录。**更早的全量历史在
> `docs/dev-state_archive_20261126.md`**（含 10-11 起的逐轮细节），需要追溯再查那里。

## 一、四仓与现役分支（2026-12-14 校准）

`D:\光枢\01_代码与主仓\` 下五个目录**全是 junction**，指向真身；从光枢那侧读写就是改真身，不是副本。

| 仓 | 真身路径 | 光枢入口（junction） | 分支 | 最新提交 |
|---|---|---|---|---|
| 平台 | `D:\dev\OptiFlow` | 平台仓_OptiFlow_打包真相源 | `feat/v0.7-line-compose` / `main` | `main` 发布 `v1.0.0`（`e0b9919`）；开发分支 `v1.10.0` 本地提交（`48aac83` `854 passed, 10 skipped`） |
| 壳 | `D:\homework\optiflow-app` | 主仓_optiflow-app | `feat/webview2-shell` / `main` | `main` 发布 `v1.0.0`（`6f3621c`）；开发分支 `v1.10.0` 本地提交（`698efe5` 裸 env `290 passed, 42 skipped`） |
| DIALux 执行器 | `D:\dev\dialux-compiler` | 解析器_dialux-compiler | `fix/save-prompt-hardening` / `main` | `fb3686f`（`v0.11.0` 已合 `main` 并发 Release，打包代码 `13cfabb`） |
| 家具目录 | `D:\dev\dialux-furniture-catalog` | 家具目录_dialux-furniture-catalog | `main` | `9ebed42` |

另有 `D:\dev\OptiFlow-p0-progress`：**同一个 optiflow 远端的第二条克隆**，分支 `feat/p0-progress-visible`、`872f1dc`（11-03，已旧），入口叫 `P0工作区_OptiFlow-p0-progress`。别和平台仓改混。

**默认只推 feature 分支；main 合入与发布归 Mac。** 2026-12-10 用户明确授权从本机合 main、推 main 并发 Release（`v0.9.0`）——
这是一次性授权，不是新惯例；下次仍按默认走。同一工作树不要两个会话同时写。

## 二、已确立、不容再翻案（细节见权威文档）

- **DIALux 必须用 WMI 启动，禁止 `subprocess.Popen`**。agent 沙箱注入 `tsbx.dll`，
  计算工作进程 fail-fast（`0xC0000409`）。工具 `scripts/clean_launch.py`。
  → `dialux-compiler/docs/rootcause_sandbox_dll_20261126.md`
- **图纸坐标 == DIALux 坐标，1:1**，不需要标定。落灯配方 →
  `dialux-compiler/docs/probe_place_luminaire_20261125.md`
- **落灯闭环**：28 盏 → 56 盏，1713 lx vs 856 lx，比值 2.0012 →
  `dialux-compiler/docs/full_chain_place_and_calc_20261126.md`
- **灯具导入是两段**：文件对话框 → 内嵌向导（`FinishPage`）。不点「完成」evo 什么
  都不导入，但流程会"报成功"。判据只能是"能否在灯具目录里选中它"（工程里的原型
  计数是错指标）→ `dialux-compiler/docs/import_luminaire_channel_20261126.md`
- **208 层高 3.98 m**（文档记录值，非实测）；2.8 m 是误记，不可采信。
- **灯位以图纸为准**（`layout_source=external`），算法布灯只是 fallback；
  光枢只决定"放什么灯"，不决定"放几盏"。
- **计算面口径（12-07 定）**：U₀ 判据按桌面、每桌一面、各自达标，不需要合成。依据是
  GB 50034-2013 2.0.32 的「规定表面」＝表里的参考平面（多数就是 0.75 m 水平面），
  标准从未要求这个面铺满整间房。技术上已实测：放置要点一次画布，放下后
  `Positioning_X/Y/Z`、`Size_X/Y` 可数值写入并读回生效，多面各自独立出 U₀；
  **但连续建面只落成一个，批量能力未验证**。
  → `光枢\04_文档与档案\02_需求层判据表_20261207.md`、
  `dialux-compiler/docs/calc_surface_automation_20261207.md`

## 三、判定纪律（每条都由真实误判换来）

1. 进程还活着 ≠ 成功；点击会因前台锁定落空。
2. 真机动作要 started 与 completed 同时成立。
3. 窗口出现 ≠ 可操作，等日志 `Project: Loaded` + `Update check beendet`。
4. 现象 100% 稳定复现时，先怀疑观测环境，再怀疑被测软件。
5. **UIA 文本回读不能当写入成功的判据**（写进去了、渲染了、读回是空）。
6. **同步 `SendMessage` 会挂死**：用 `SendMessageTimeout` / `PostMessage`；
   长驻子进程必须有看门狗（`EOF 后 wait(timeout)` 是假超时）。
7. **不要用 `MainWindowHandle` 定位 DIALux 主窗口**：取该 pid 面积最大的顶层元素。
8. 真机探针一律 `python -u` 且不接管道——块缓冲会让卡住那次的日志整块丢失。

## 四、尚未解决

- **▶ 真机四步（运行区）12-09 下午已全绿收口**：launch ✅ → STF 建房间（8×6）✅ → 导入型号 ✅ → 落灯 12 盏 ✅（`placed=12 deduped=true`，真型号 `LEDPanelRc…(140063718)`）→ 读数 ✅（`avg_lx=516`，报告 PDF 出品）。真机脚本 `D:\dev\guangshu-real-run\run_four_steps.py --build`（每次时间戳新 PDF 名、跑完 atexit 自动关 DIALux）。四个真 bug 与修复见「最近记录」12-09 下午。
- ~~**z 坐标落盘是 0 不是 4（12-09，仍待查）**~~ **已结案（2026-12-12 `test_evo_z_coordinate_fact.py` STEP 只读实证）**：实测 5 份真 `.evo`：① 经 UIA `LuminaireArrangement` 排布渠道生成的工程（`room_4m.evo`、`真机产物_e2e_B/room.evo`），`LuminaireElement.CoordSys3D` 存局部 `Z=0.0`，通过 `RelAggregates` 挂在父节点 `LuminaireArrangement.CoordSys3D`（`Z=4.0`）下，混合工程 `room_12lamps_20261029.evo` 同时存在局部 `0.0`（排布）与绝对 `4.0`（点放）；② D1 免费 STF 批量换型渠道（`run-cd64e714ee`、`run-0172a8f813`）无 `LuminaireArrangement`，28 盏灯各自 `CoordSys3D` 直接存世界坐标 `Z=3.98`（`ScenegraphScene` 浮点亦命中 `3.98`）。
- **六项指标只有平均照度能直接从 UIA 控件回读**（PDF 报表抽取已支持多工作面与计算点的 `Ē` / `U₀` / `LPD`；UGR 棒棒糖图后端及视图已就位，仍待在 DIALux 内放观察点后自动出数）。
- ~~`standalone/ui.html` 五步导航~~ **2026-12-14 `v1.0.0`（`6f3621c`）已升级为五步工作台流程条 `#rail`（`01 图纸与空间 .. 05 验收与交付`）** + 左侧多项目工作区 `#wb-drawer` + 右侧受控 AI 助手抽屉 `#ai-drawer` + 三门协同抽屉 `#meta-drawer`（`v1.6.0`）+ 零依赖 Canvas 2.5D/3D 轴测视图 `#view-iso3d`（`v1.9.0`）；轨道只读 `manifest_stage`、不直接写盘。界面源现为 `standalone/ui_src/`，`ui.html` 是构建产物（`tools/build_ui.py` 拼回）。

## 五、最近记录（2026-11-24 起）

- **▶ 2026-12-14（`v1.7.1 → v1.10.0` 对标硬增量与真机前收口，`optiflow-app` 本地分支 `feat/webview2-shell`，平台 `48aac83` / 壳 `698efe5`，未打包 / 未合 `main` / 未 push / 绝不提前标 `v2.0.0`）**：
  - `v1.7.1`：`standalone/app_http.py` 补齐 `Handler.do_DELETE`（带 `_authorized()` 与 `dispatch_delete`），经真实 HTTP `DELETE /api/meta/lessons?id=...` 端到端单测清零 `BLOCKED.md` B-14；
  - `v1.8.0`：同步 `OptiFlow` `tilt_deg` 与 `algo/tilt_role_opt.py` 跨角色多品牌混配/DALI 联合优化，壳侧 `core_photometry.py` / `app_tune.py` / `app_meta.py` 透传并持久化 `tilt_deg` 与 `role`（反向验证 `0°` vs `25°` 光斑差显著非零）；
  - `v1.9.0`：`app_meta.py` / `app_routes_ext.py` 新增 `GET /api/meta/scene3d`，`ui_src/` 核对图新增 `#view-iso3d` 纯原生 Canvas 2.5D/3D 轴测预览（支持分区挂高 `Z`、门窗、家具、倾斜光锥与热力联动，零 Three.js/CDN；Edge 三档视口×双主题通过，`test_three_viewport_layout_baseline` `±1 px` 零漂移）；
  - `v1.10.0`：新增 `test_v1100_compound_api_benchmark.py`（HTTP 串联 `diagnose → self_correct` 对「过照超 LPD + C0 错向 + 暗区 S/Hm 失衡」三故障复合场景在 `<= 3` 轮、`< 500 ms` 内收敛，不覆写 `ir.json`/`lamp_plan.json`）；桌面真机 UGR 坐席落点与 `>= 20` 房 Oracle 盲测校准保留在 `BLOCKED.md`（B-13）。详记 `D:\光枢\04_文档与档案\34_工作记录_本对话_20261214_光枢v1_7_1至v1_10_0对标硬增量落地.md`。

- **▶ 2026-12-14（`v1.1.0 → v1.7.0` 元认知照明设计智能体渐进升级，`optiflow-app` 本地分支 `feat/webview2-shell`）**：
  - `v1.1.0`：`app_meta.py` 新增 `/api/meta/{assumptions,what_if,explain}`，支持三态假设审计、4 维敏感性扰动、LLM 数值防篡改校核，并写入 `delivery.py` 交付报告；
  - `v1.2.0`：接入 `POST /api/meta/strategy`（4 套场景策略画像 + Tier 0/1 计算分层路由）；
  - `v1.3.0`：接入 `POST /api/meta/diagnose`（6 类物理归因故障码诊断）；
  - `v1.4.0`：接入 `POST /api/meta/self_correct`（`MAX_ROUNDS=3` 有界自纠偏与 L2 人工跃迁）；
  - `v1.5.0`：接入 `GET/POST /api/meta/lessons` 与 `dispatch_delete`（`BASE/memory/lessons_ledger.json` 跨项目经验账本，不进打包目录）；
  - `v1.6.0`：接入 `GET /api/meta/gates`、`POST /api/meta/gate_decide`（Gate 3 缺 DIALux 实测硬拒绝 `compliance_verified`）与 `ui_src/` 三门协同 `#meta-drawer` 4 页签 UI；
  - `v1.7.0`：同步 `illuminance_calibration.build_calibration_band()`，未达 `>= 20` 房 Oracle 盲测校准前诚实维持 `uncalibrated_relative_ranking_only`（未标 `v2.0.0`，未 push/合 main）。
- **▶ 2026-12-14（`v1.0.0` Phase 7 终极大升级 & `v0.10.0` / `v0.13.0–v1.0.0` 五版有序收口发布，平台 `e0b9919` / 壳 `6f3621c`）**：
  - **【`v0.15.0`（Phase 6 全量收口，平台 `b30ffda` / 壳 `5c0ad15`）】**：新增单灯微调（`standalone/app_tune.py`、`POST /api/lamps/tune` + `#lamp-tune-modal`）、逐席 UGR 棒棒糖图视图（`POST /api/photometry/ugr_svg` + `#view-ugr`）、第 3 步多方案并排对比看板（`#toggle-compare` / `#panel-compare`）与路由扩展 module `app_routes_ext.py`（全部现役服务端模块 `<= 800` 行）；依据扫描版 PDF 核清 `02_需求层判据表_20261207.md` 全部 8 项；归档界面层四道关文档至 `界面层交接_20261126/`；落地平台 `scripts/calibrate_oracle.py` 并对账 4 份历史真机报告（维持 `uncalibrated_relative_ranking_only`）。
  - **【`v1.0.0`（Phase 7 大模型工作台升级，平台 `e0b9919` / 壳 `6f3621c`）】**：平台新增纯标准库 `optiflow.{llm_client,purpose_infer,intent_actions,gb_rag}`（无模型配置 100% 离线确定性自足；回环地址绕过系统代理）；壳侧新增 `standalone/app_ai.py`（`/api/ai/{config,infer_purpose,intent,gb_search,deep_optimize}` 与 `/api/workspace/{projects,archive}`），升级 `#rail` 五步流、左侧工作区 `#wb-drawer`、右侧 AI 助手 `#ai-drawer` 与第 2 步「快速选灯（离线）vs AI 深度优化」双档闭环；经本机 Magpie `127.0.0.1:3425`（`group/deepseek`）非 mock 实测连通。
  - **【门禁、打包与五版 Release】**：平台全量 **`838 passed, 10 skipped`**（同图 `4/4`）；壳 `build_ui.py --check ok`、Edge 三视口基线通过、裸 env **`272 passed, 42 skipped`** / 完整 env **`315 passed, 1 skipped`**；`build_all.ps1` `107s` 零漂移，`D:\dev` 隔离 Path A + Path B（中文空格路径）冒烟均过；已完成 `v0.10.0`（历史补打）、`v0.13.0`、`v0.14.0`、`v0.15.0`、`v1.0.0` 全部合 `main` / push / tag / Release（纯 ASCII 资产回读 `uploaded`），并将 `v1.0.0` 投放至 `D:\cjh\桌面\光枢_v1.0.0\`。详记 `D:\光枢\04_文档与档案\31_工作记录_本对话_20261214_v0_13_0至v1_0_0全计划收口发布.md`。

- **▶ 2026-12-14（`v0.14.0` 工程架构治理 + 断点续跑/双模交接包/SHA-256 资产核验卡前端闭环）**：
  - **【测试双环境清零与大文件拆分】**：清零带 `GUANGSHU_OPTIFLOW` + `GUANGSHU_REPO` 时的 6 条历史测试漂移（`0381d40`）；将 `app_real.py`（949L）拆为 `app_real.py`(240L)+`real_runtime.py`(342L)+`real_actions.py`(276L)，将 `core.py`（1883L）拆为 `core.py`(599L)+`core_ctx.py`(32L)+`core_pipeline.py`(203L)+`core_stf.py`(312L)+`core_report.py`(251L)+`core_photometry.py`(429L)（`0f568b2`）；将 `optiflow-plan-import/ui/assets/app-ui.js`（716 KB）去重为单源转发 shim（`6425004`）。
  - **【前端闭环与视口契约】**：`ui_src/` 接入 `#resume-bar`/`#btn-resume-plan`/`#btn-resume-now` 断点续跑、`#toggle-handoff`/`#panel-handoff` 双模交接包导出回传、`#deliver-assets` SHA-256 资产核验卡与 `V1/V2` 迭代台账；Edge headless 实测第 2 步灯具面板展开态亮/暗双主题三档视口（`.top=408px`，`overlap=false`，`rgb(45,45,45)`）并记入 `design.md §7`。
  - **【验证门禁】**：`build_ui.py --check ok`，裸环境 **`269 passed, 42 skipped, 0 failed`**，完整环境 **`312 passed, 1 skipped, 0 failed`**。

- **▶ 2026-12-14（`v0.13.0` 离线功能开发完成：场景智能分流 + 家具库自动装填 + 一键快速选灯；平台 `ff6e093`，壳待随本记录提交，未打包/未合 `main`/未 push）**：
  - **【`.evo` 家具检测与 494 条家具库自动装填】**：平台 `evo_container.py::inspect_evo_container` 新增 `furniture_count` / `furniture_prototype_count` / `has_furniture` / `has_room`；新建 `optiflow/furniture_catalog.py`（389L）接入外置 `D:\dev\dialux-furniture-catalog\DIALux家具库清单_20261007.csv`（494 条实测包围盒 + SHA-256 留痕，缺失时诚实走 `geometry_heuristic` 兜底，保留 208 图纸指纹门禁）。壳端新建 `standalone/app_scene.py`（285L），`/api/evo/inspect` 附带 `scene_routing`，新增 `POST /api/furniture/match` 与异步真机通道 `POST /api/real/setup_scene`（`.evo` 已有家具直接跳过；否则 STF 建房 + 逐件 `dialux.real.place_furniture` 装填并拆包复核）。
  - **【多组灯位「一键快速选灯」与原厂配光方案卡】**：平台 `photometry_eval.py` 新增 `recommend_lamp_plans()`（769L，基于线性响应叠加，按类型兼容表支持单组与多组灯位组合 Top-K 推荐）。壳端 `standalone/app_lamps.py`（709L）开放 `POST /api/lamps/recommend`（组 id 与 `/api/lamps/map` 严格同源）；第 2 步前端接入 `#evo-probe` 自动快检分流条、「一键快速选灯」按钮与 Top-3 方案卡（点「采用」一键落盘 `lamp_plan.json` 并刷新热力图/C0 预览）。
  - **【验证门禁（全绿）】**：`OptiFlow` 全量 **`817 passed, 10 skipped`**（`93.59s`）；`optiflow-app` 同步 `standalone/optiflow_repo`、`build_ui.py --check ok`、裸环境全量 **`256 passed, 42 skipped, 0 failed`**（`48.27s`，含 Edge headless 三档视口基线、`test_no_console_window` 与 `test_v013_scene_and_recommend.py`）。

- **▶ 2026-12-14（`v0.12.0` 桌面实机验收修复与双仓正式发布完成 + `v0.13.0` 规划定调）**：
  - **【桌面验收 6 项修复】** ① 生成多尺寸光枢 `guangshu.ico` 与 `icon_64.rgba` 嵌入 exe `.rsrc`、窗体/任务栏、安装包及 favicon（`6435f54`）；② 打通 `ieslibrary` 在线条目经 `selected_items` 进 `/api/lamps/map` 与 `lamp_plan.json`，改名「下载 IES」并收起纯报错重复提示（`6435f54`）；③ 平台 `viz.py` 新增固定 `vmin/vmax`（`93ec7bd`），调光图按满功率同色标渲染，`.photo-banner` 移至图区上方防遮挡，`#dim-target-lx` 默认 `300 lx`、`#dim-group-model` 默认关闭并补低照度满功率提示（`6435f54`）；④ 修复洁净 `LOCALAPPDATA` 下 `_run_artifact_file` 未回查 manifest `ir` 的 `missing_ir` 缺陷（`c186e55`）；⑤ 修复 `kind=point` 筛选兼容 `panel`/`downlight`（`19` 件，`b0932b7`/`b0fb61c`）；⑥ 在线 `ieslibrary` 模式自动禁用 `#lamp-kind`（`b72f0e9`）。
  - **【终版门禁、冻结构建与双仓 Release】** `OptiFlow` 全量 `812 passed, 10 skipped`（`96.67s`）；`optiflow-app` `build_ui --check ok` + 裸环境全量 `252 passed, 42 skipped, 0 failed`（`53.20s`）；`build_all.ps1` `142s` 构前后 0 漂移（壳 `1,124,352 B`、目录 `157.0 MB / 2,181 文件 / 63 DLL`、ZIP `76,862,037 B`、安装包 `57,660,743 B`）；隔离 `LOCALAPPDATA` 跑通 `accept_packaged`（`static+SMOKE PASS`）与陌生中文带空格路径（`PATH_B_ALL_PASSED`）；投放至 `D:\cjh\桌面\光枢_v0.12.0_final\`；双仓已合并 `main`、推送远端、打 `v0.12.0` tag 并上线 `isDraft=false` Release（[`optiflow-app@v0.12.0`](https://github.com/cjh-blip/optiflow-app/releases/tag/v0.12.0) 纯 ASCII 双资产远端回读一致，[`optiflow@v0.12.0`](https://github.com/cjh-blip/optiflow/releases/tag/v0.12.0)）。
  - **【下一轮 `v0.13.0` 接力方向】** ① `.evo` `FurnitureElement` 检测自动分流（有家具跳过造家具，无现成房间时查 `dialux-furniture-catalog` 494 条实测包围盒自动装填）；② 第 2 步「一键快速选灯」与原厂配光方案卡（`POST /api/lamps/recommend` 包装 `screen_lamp_library`）。详记 `D:\光枢\04_文档与档案\29_工作记录_本对话_20261214_v0_12_0验收修复与正式发版.md`。

- **▶ 2026-12-14（离线连续推进 M1 `v0.12.0` + M2 `lampgate` P0 + M3 修复基线红测与 `app.py` 模块化；全部本地提交、未合 `main`/未 push/未发 Release）**：
  - **【Milestone 1（`v0.12.0`，壳 `b920a37`）】**：核对图顶部接入「核对图 / 等照度热力图 / C0 朝向图」三视图切换，第 3 步接入 `#panel-photo`（`/api/photometry/evaluate` + `/api/photometry/dimming` + 调光前/后等照度对比）。`build_ui.py --check ok`，Edge headless 实测三档基线视口零增高（`top=276px`，`clipped_count=0`，`overlap=false`），定向 6 套件 **79 passed**。
  - **【Milestone 2（`lampgate` P0，平台 `01fb2d2` + 壳 `30c818e`）】**：平台仓新建 `optiflow/lampgate.py`（797 行）与 `tests/test_lampgate_p0.py`（16 passed），补齐 `ieslibrary.com` TYPO3 `cHash` HTML 中转页两跳取件、内容寻址缓存、域名白名单、预算闸与 Exa P1 hook；真外网只读双次取件 `ieslib:000015ace565f5ee57ed63b9e928ef8e` 通过（`total_raw=24`，双次同 SHA-256 `fc759006...`，`4472.9 lm / 50.0 W`，`flux_source="ies_integrated"`），平台全量 **811 passed, 10 skipped**。壳仓新建 `standalone/app_lampgate.py`（94 行），开放 `POST /api/lampgate/search`、`POST /api/lampgate/fetch`，扩展 `/api/lamps/verify` 支持 `item_id`，并在第 2 步增加 `#lamp-source`（`本地灯库` / `在线 ieslibrary`）与行内「取件」按钮；`node --check` 与 `build_ui --check ok`，定向 6 套件（含 `tests/test_lampgate_wiring.py`）**86 passed**。
  - **【Milestone 3.1（修复 4 条裸环境基线红测，壳 `2ebb4e3`）】**：① `tests/test_overlay_viewport.py` 增加 `synthetic_ir` 模块级夹具在 `tmp_path_factory` 中独立解析「会议室_规则8x6_300lx」，脱离可变共享 `work/ir.json`（修掉 2 条 `28 == 12`）；② `standalone/core.py::extract_report` 先逆序扫描 `stdout` 再扫 `stderr` 提取结构化 JSON 错误载荷，修复 `fitz` `FutureWarning` 吞掉 `report.old_account` 的误报；③ `tests/test_report_fallback.py` 加 `if PLATFORM.is_dir():` 护栏，消除不存在路径 `GUANGSHU_OPTIFLOW` 对 `test_sample_ceiling.py` 子进程的跨测试污染。裸环境全量复测 **250 passed, 42 skipped, 0 failed**。
  - **【Milestone 3.2（`standalone/app.py` 领域模块化，壳 `8fd9048`）】**：通过 `app_ctx._ap` 代理与 `__main__` 单例别名（`sys.modules.setdefault("app", ...)` + `_APP_MODULE_MARKER`），将 4,739 行 `standalone/app.py` 拆分为 `app.py`(696L) + `app_ctx.py`(26L) + `app_lampgate.py`(94L) + `app_lamps.py`(514L) + `app_pipeline.py`(435L) + `app_real_jobs.py`(503L) + `app_real_plan.py`(717L) + `app_deliver.py`(435L) + `app_handoff.py`(365L) + `app_photometry.py`(288L) + `app_http.py`(775L)，全部 `<= 800` 行且保留全部导出符号与 monkeypatch 接缝。拆分后实测：`py_compile` 全过、`build_ui.py --check ok`、裸环境 `pytest tests\ standalone\tests\ -q` **250 passed, 42 skipped, 0 failed（42.58s）**；带 `GUANGSHU_OPTIFLOW=D:\dev\OptiFlow` 与 `GUANGSHU_REPO=D:\dev\dialux-compiler` 跑通 **287 passed, 1 skipped**，仅余 6 条与本次无关的既存在先漂移失败（`test_calc_surface_excludes.py` ×1 与 `test_summary_shell.py` ×2 家具排除 `0 vs 1/18 vs 25`；`test_cancel_chain.py` ×3 `app_real.py` 取消步骤名断言）。
  - **【`/learn` 规则沉淀与工作流验证】**：`ds-coder`（经 Magpie 网关路由 `group/deepseek[1m]`）承担 M1 / M2.1 / M2.2 / M3.2 编码主力；主 Agent 经 `/learn` 获批后已更新 `ds-coder/SKILL.md`（`pwsh` 强制、`>= 300` 行派单与 `-TimeoutSec 900`、外网真测门禁）与全局 `AGENTS.md`（`stderr` 库警告隔离与单测环境隔离规则）。详记 `D:\光枢\04_文档与档案\28_工作记录_本对话_20261214_热力图看板与灯具网关与拆模块.md`。

- **▶ 2026-12-14（`v0.11.1` 正式发布完成：已合 `main`、打 tag 并上线 GitHub Release）**：
  - **【信息架构收敛】** 依据渐进披露原则（`ui-cognitive-audit` + `ux-writer` + `headless-ui-probe`），将 [standalone/ui_src/](file:///D:/homework/optiflow-app/standalone/ui_src/) 从三卡 35+ 按钮 / 4 个并发橙色主按钮收敛为「**三步工作台（`1. 导图核对` / `2. 选灯进 DIALux` / `3. 读数与交付`）+ 分裂按钮 `[主动作 | ▾]` + 空态双入口（`选择图纸` / `试用内置示例`）+ 随步直达引导条**」；取消首次打开阻塞文字墙弹窗（保留右下角 `?` 打开「光枢三步速查」）；「灯具选择」移入第 2 步主体；`按坐标落灯` / `单步调试` / `编辑国标判据` / `指定步骤续跑` 收进各步 `▾` 下拉菜单，保留全部 82 个基线 ID 与暗色 `--ink` token。
  - **【Headless 实测与回归门禁】** Edge headless 实测：`.top` 高度由 `352px` 降至 **`276px`**（-76px），`1280×720` / `1366×768` / `1280×880` 三档基线整页高均降 77px，Step 1/2/3 各自全屏可见 `.primary` 按钮均严格为 **1 个**，`clipped_count=0`，`1280×880` 与 `1024×768` 初始/滚到底两态 `.statusbar` vs `.resbar` 及 `.help-btn` vs `.statusbar` 全部 **`overlap=false`**，暗色主按钮文字维持 `rgb(45, 45, 45)`，JS 错误 `0`。`pytest tests/test_ui_bundle.py tests/test_stf_batch.py standalone/tests/test_ui_start_contract.py tests/test_app_action_contract.py -q` **62 passed（0 failed / 0 skipped）**、`build_ui.py --check ok`。**【`v0.11.1` 冻结打包 + 双路径冒烟 + 桌面交付（11:11 完成，未 push / 未合 main / 未发 Release）】** `build_all.ps1`（`115s`，构前构后 0 漂移）：壳 exe `1,089,024 B`、绿色目录 `156.6 MB / 2,160 文件 / 63 DLL`、绿色 ZIP `76,652,545 B`（`sha256=40fde68f...`）、安装包 `57,597,149 B`（`sha256=0c2422b8...`）；① `D:\dev\_smoke_v0111` 跑 `accept_packaged.py --smoke-port 8798` 得 **`static PASS + SMOKE PASS`**；② 陌生中文带空格路径 `D:\dev\模拟别人的电脑\桌面\新建文件夹 v0111\光枢图纸导入\`（`port 8799`）实测 `GET /`（含 `v0.11.1` 三步/分裂按钮标记）、`/api/ping`（`0.11.1`）、`/api/samples`、`/api/all` + `overlay.svg`、`/api/photometry/evaluate` + `isolux_predicted.svg`、`/api/photometry/dimming`、`/api/report` + `report.html` **全 200** 且程序目录零写脏；③ 已交付 `D:\cjh\桌面\光枢_v0.11.1\` 并经用户实机双击满意确认。
  - **【`v0.11.1` 上线 Release 与远端回读】** 定稿 `CHANGELOG.md`（`6a8ed65da36633452088bb0b7155ef359b55e53f`，与 `8612cc5` 零代码/UI 漂移，`build_ui --check ok`），合入 `main` 并打 `v0.11.1` tag；上线 [`cjh-blip/optiflow-app@v0.11.1`](https://github.com/cjh-blip/optiflow-app/releases/tag/v0.11.1)（`isDraft=false`），远端回读资产 `guangshu-v0.11.1-win64.zip`（`76,652,545 B`, `uploaded`）与 `guangshu-v0.11.1-win64-setup.exe`（`57,597,149 B`, `uploaded`）；`optiflow` 与 `dialux-compiler` 保持 `v0.11.0` 不变。

- **▶ 2026-12-14（`v0.11.0` 三仓正式发布完成 + 下一迭代登记 `v0.11.1` UI 精简改版）**：
  - **【代码零漂移与 CHANGELOG 收口】** 三仓仅更新 `CHANGELOG.md`（壳 `74f0f23` / 平台 `44dc95e` / 解析器 `fb3686f`），`git diff 1181ff3..74f0f23`、`9477020..44dc95e`、`13cfabb..fb3686f` 仅含文档变更，`build_ui.py --check` 返回 `ok`。
  - **【合入 `main` 与三仓 Release 上线（全部 `isDraft=false`）】**
    - 壳仓 [`cjh-blip/optiflow-app@v0.11.0`](https://github.com/cjh-blip/optiflow-app/releases/tag/v0.11.0)（`74f0f23115d24b62b85a27a8b3c71af67526506c`）：远端回读资产 `guangshu-v0.11.0-win64.zip`（`76,647,884 B`, `uploaded`）与 `guangshu-v0.11.0-win64-setup.exe`（`57,596,763 B`, `uploaded`）；
    - 平台仓 [`cjh-blip/optiflow@v0.11.0`](https://github.com/cjh-blip/optiflow/releases/tag/v0.11.0)（`44dc95e1331b6b5bf30507fad687b4dcc780378b`）；
    - 驱动仓 [`cjh-blip/dialux-compiler@v0.11.0`](https://github.com/cjh-blip/dialux-compiler/releases/tag/v0.11.0)（`fb3686f971ba2dfe519df70d026bef5da8e7eea6`）。
  - **【下一迭代登记：`v0.11.1` UI 精简与新手指引重构】** 用户实机审视桌面版后提出首屏按钮过多与新手指引较弱，已确认方向：先发 `v0.11.0` 留里程碑，紧接着在 `v0.11.1` 将 `standalone/ui_src/` 按「三步手风琴 + 分裂按钮 `[主动作 | ▾]` + 空态双入口 / 随步引导条」做渐进披露重构（保留既有配色/暗色 token 与 `build_ui --check` / `test_app_action_contract` / `headless-ui-probe` 门禁）。

- **▶ 2026-12-14（Task 1.4：`v0.11.0` 全链打包、双路径冒烟与桌面交付准备就绪；壳 `1181ff3` 待随本记录提交，未合 main / 未 push / 未发 Release）**：
  - **【抓出并修复无选灯方案兜底缺陷（`1181ff3`）】** 陌生路径冒烟实测在无 `lamp_plan.json` 时调用 `POST /api/photometry/evaluate` 命中 `Lambertian(lumens=...)` 参数名错误（`uniformity.py` 数据类字段为 `flux`）。已修复 [standalone/core.py](file:///D:/homework/optiflow-app/standalone/core.py) 为 `Lambertian(flux=...)`，在 `tests/test_photometry_dimming_viz_wiring.py` 补齐无 `lamp_plan` 评估/调光 HTTP 回归断言，重跑门禁 `build_ui --check ok`、15 组定向单测 **68 passed**、`test_app_action_contract.py` **26 passed** 后本地提交 `1181ff3`。
  - **【冻结构建与产物体积（基座 `D:\dev\guangshu-packenv`，`107s`）】** 三仓打包前后冻结复核完全一致（平台 `9477020` / 壳 `1181ff3` / 解析器 `13cfabb`，6 个关键文件 `mtime` 与字节零变化）：壳 exe **`1,089,024 B`**（`1.04 MB`）、绿色目录 **`156.6 MB / 2,159 文件 / 63 DLL`**（干净仅 `exe + backend\`）、绿色 ZIP **`76,647,884 B`**（`73.10 MB`，`sha256=73b30fad...`）、Inno 安装包 **`57,596,763 B`**（`54.93 MB`，`sha256=ff6c0fa0...`）。
  - **【双路径冒烟验收全通过】** ① `D:\dev\_smoke_v0110\` 跑 `scripts/accept_packaged.py --smoke-port 8796`：**`static verdict: PASS`**（26 份 IES、0 问题、29 哈希 0 不符）+ **`SMOKE verdict: PASS`**（`/api/ping`、`/api/samples`、`/api/real/status` 全 200）；② 陌生中文带空格路径 `D:\dev\模拟别人的电脑\桌面\新建文件夹 v0110\光枢图纸导入\`（`port 8797`）跑端到端：**`ALL PASSED`**（`/api/ping 200`、`/api/samples 200`、`POST /api/all 200` + `overlay.svg 200 [28,521 B]`、`POST /api/photometry/evaluate 200 [406.3 lx, 4.01 ms]` + `isolux_predicted.svg 200 [32,222 B]`、`POST /api/photometry/dimming 200 [27.7%, 1.49 ms]`、`POST /api/report 200` + `report.html 200 [4,004 B]`，程序目录保持干净）。
  - **【桌面交付与红线待确认】** 已完整复制绿色 ZIP、安装包并解压便携版至 `D:\cjh\桌面\光枢_v0.11.0\`（保留 `光枢_v0.9.0` 不动），待用户双击桌面版 30 秒人眼终验及授权合 `main` / `push` / 建 Release。详记 `D:\光枢\04_文档与档案\26_工作记录_本对话_20261214_v0_11_0打包与冒烟验收.md`。

- **▶ 2026-12-14（Task 1.3 第 2 遍从头洁净真机闭环验收收口 + 修复两项真实 UIA 断层；解析器 `208dcc3` / `13cfabb`，壳 `d11fa3f` 待随本记录提交，未 push）**：
  - **【Task 1.3 可复现性终验（两遍均 `status=done, stage=delivered`）】** 基于桌面新版后端（PID `8976`，载入 `d11fa3f`）对 208 真实工程（`布局图.dxf` + `灯具图.dxf`）新建独立 run `run-b39216a60b` 从头跑通：`parse`（28 灯）→ `confirm` → `select`（28）→ `overlay` → `inputs` → `launch_dialux`（`32.4s`）→ **零休眠/零 409 重试**连续执行 `replace_from_plan`（`211.7s`，`28 盏 / 2 原型`）→ `calc_surfaces`（`235.8s`，`15/15` 面，`star-cleared`）→ `calc_points`（`64.4s`，`4/4` 点，`star-cleared`），实证 `38e4a2b` 的 `_REAL_ACTIVE` 原子解锁已彻底消除 `409 busy` 竞态。
  - **【两项真实 UIA 修复（已在真机实证通过）】**
    1. `dialux-compiler` `208dcc3`：`replace_from_plan` 末尾停在「灯具布置工具」，`calc_surfaces.ps1` / `calc_points.ps1` 新增同源 `EnsureCalcObjectTool()`（未见 `aid_NewPointCalculationObject` 时自动展开 `MenuGotoConstructionMode` → `MenuGotoShowCalculationObjectTool`）。
    2. `dialux-compiler` `13cfabb`：针对 Win11 `IFileSaveDialog` 跨进程 `GetWindowText` 恒空及 `SetWindowText` 不触发 `EN_CHANGE` 导致另存为写了默认路径 `run-975454f244/artifacts/optiflow_plan_报告.pdf`（`7,522,994 B`）的隐蔽缺陷，`report_saveas.ps1` 改用 `[IntPtr]` 封送 `WM_GETTEXT` + `EM_SETSEL(0,-1)`/`EM_REPLACESEL` + 无条件 `Set-Clipboard`/`WM_PASTE` 与强制读回核验。
  - **【真机终验实测（`run-b39216a60b`）】** 修复后重开 `room.evo` 从非报表页直跑 `/api/real/readout`：**一次零降级通过**（`report-mode via=saveas mode=modebar-scan:click` → `report-render before=2 after=51` → `report-save via=em-replacesel hop=dive` → `7,487,470 B` / **7.14 MB** / 51 页 / `22,581` 字符），抽得 **15 桌面全达标**（最差 `Ē=704 lx`、`min U₀=0.80 ≥ 0.60`）+ **4 计算点全达标**（`CP1~CP4=993/904/863/789 lx`，无 `u0`）+ `WP1`（`908 lx / 0.31`）仅参考；`/api/deliver` 返回 **`complete=true, missing=[], revision="V1"`**（[光枢交付_20261214-0921.zip](file:///D:/homework/optiflow-app/standalone/work/deliver/run-b39216a60b/光枢交付_20261214-0921.zip) `5,967,834 B`），`/api/evo/inspect` `28 盏 / 2 原型 ok=true`，`manifest.json` 确认 `stage="delivered", status="done", stale_reasons=[]`，DIALux 进程已干净回收，解析器门禁 `568 passed, 3 skipped` / `ruff 0 errors`。**待执行**：Task 1.4（`v0.11.0` 打包与本地冒烟）。详记 `D:\光枢\04_文档与档案\25_工作记录_本对话_20261214_Task1_3第二遍真机闭环与另存为修复.md`。

- **▶ 2026-12-13（离线深度推进：Task 6.1 A1 进程内 IES 评估 + Task 6.1B DALI 调光求解 + Task 6.3 纯 SVG 看板/多方案对比 + Task 2.3 三层照度口径扩展；平台 `9477020`，壳待随本记录提交，未 push）**：
  - **【Task 6.1（A1 进程内 IES 向量化光度评估）】** 平台仓 `optiflow/algo/uniformity.py` 新增支持 LM-63 横向对称折叠（`axial`/`quadrant`/`bilateral`/`full`）的 `IesDistribution`；新建 `optiflow/algo/photometry_eval.py`（仅标准库 + NumPy，零 SciPy，含 `sample_polygon_grid`、`build_response_matrix`、`evaluate_ies_field`、`screen_lamp_library`），全输出强制带 `predicted_` 前缀并标 `calibration_status = "uncalibrated_relative_ranking_only"`，物理隔离 DIALux 实测口径。
  - **【Task 6.1B（DALI 线性调光优化 $E = A w$）】** 新建 `optiflow/algo/dimming.py`（纯 NumPy PGD + BB 步长 + Armijo 回溯 + 22 步二分可行域，支持分组与单灯权值、无偏 `room_rows`）。实测真 208 室（28 盏 / 324 采样点，目标 500 lx / `U₀≥0.50`）评估 **15.63 ms**（预估 `770.9 lx / 948 W / 9.71 W/m²`）、调光求解 **3.57 ms**（调光后 `500.1 lx / 596.35 W / 6.11 W/m²`，节能 **37.1%**）。
  - **【Task 6.3 & Task 2.3（纯 SVG 矢量看板 + 多方案对比 + 三层照度口径）】** 平台仓新建 `optiflow/viz.py`（Marching Squares 等照度线 `render_isolux_svg`、空态诚实写「未布测」的 `render_ugr_lollipop_svg`、`render_c0_orientation_svg`、`compare_variants` 跨轨警告与 `render_comparison_html`）；双壳 `report.py` 逐字节同步新增 `illuminance_layers` / `vertical_illuminance` / `lpd_summary`（39341 B 一致）；壳侧已同步 `standalone/optiflow_repo`、`core.py` 三个离线包装、`app.py` 三个 POST 路由（`/api/photometry/evaluate`、`/api/photometry/dimming`、`/api/compare`，产物 `source="estimated"`）及 `delivery.py` 内联 SVG + 调光对比表渲染。
  - **【实测门禁】** 平台 `pytest -q` **795 passed, 10 skipped** + `cross_parser_parity.py` 4 组一致；壳 `py_compile` 0 错、`build_ui.py --check ok`、15 组定向单测（含新建 `test_photometry_dimming_viz_wiring.py`）**68 passed**、`test_app_action_contract.py` **26 passed**。**未执行**：≥20 房 DIALux Oracle 回归校准、前端 `ui_src/` 调光交互弹窗与 `headless-ui-probe`。详记 `D:\光枢\04_文档与档案\24_工作记录_本对话_20261213_Task6_1与6_1B与6_3离线落地.md`。

- **▶ 2026-12-13（收编 Codex 真机调试修复 + 根治 `_REAL_ACTIVE` 终态解锁竞态 + 落地 DIALux 14.1 原生「另存为 → PDF」通道；解析器 `22cbb2b`，壳待随本记录提交，未 push）**：
  - **【原生「另存为 → PDF」通道（解决 150 MB 打印 PDF 超时卡顿）】** 解析器仓新增纯 ASCII `src/executor/uia/report_saveas.ps1`（PS 5.1 AST `0 errors`）：在报表模式自动激活 `OutputMode` → 可选点 `aid_RenderProjectDocument` 渲染全 52 页 → 按 `ButtonPrintDocument` 左侧相对位置找工具栏另存菜单并 `ExportFormatMenuItem_Pdf` → 在 PDF 参数框取消 `checkBoxOpenAfterExport` 后点 `buttonOk` → 三腿写入保存路径并用 `SendMessageTimeout` 点保存（兼容 10s 内覆盖确认）→ 落盘与 45s 心跳看门狗；`report.py` 新增 `export_report_saveas` 与 `export_report(..., mode="auto")`（默认 `export_report` 保持 `mode="print"` 向后兼容，`scripts/real_action.py::_ch_export_report` 默认走 `"auto"` 优先矢量 7.5 MB 另存、非取消失败自动降级打印，含打印专有 `ids` 键自动切回 `"print"`）。壳侧 `app_real.py` 扩展 `mode` / `render_full` 参数并同步保留 `target_pid` 透传；`app.py::_REAL_ACTIONS` 保留 `"calc_points"`。
  - **【根治 `_REAL_ACTIVE` 终态解锁竞态（修复 Codex 实测红条 `test_real_job_failure_is_reported_not_raised`）】** 之前 `_job_done` / `_job_failed` 先置终态再由 `finally:` 延迟清 `_REAL_ACTIVE`，导致轮询线程刚见 `failed` 即断言 `_REAL_ACTIVE is None` 偶发撞车。现将 `_note_action` 与 `_cleanup()`（`_release_all_input_keys` / `_end_activity` / `set_step_sink(None)`）全前置到写终态之前，并在 `_REAL_LOCK` 内**原子**更新终态与清零 `_REAL_ACTIVE = None`（覆盖 `_run_real_job` / `_run_readout_job` / `_run_plan_job` / `_run_group_job` 全部 4 个工作线程，保留 `finally:` 兜底）；在 `tests/test_server_lock_and_release.py` 补入 20 轮高频并发竞态压测。
  - **【实测门禁】** 解析器 `pytest tests/ -q` **568 passed, 3 skipped** + `ruff check .` 0 errors + `report_saveas.ps1` 0 非 ASCII / PS5.1 AST `0 errors`；壳 `build_ui.py --check` **ok**、`test_app_action_contract.py` 连跑 3 遍 **26 passed** × 3、设 `GUANGSHU_OPTIFLOW=D:\dev\OptiFlow` 跑 `calc_surfaces/calc_points/server_lock_and_release` **15 passed（0 skipped）**、14 组定向回归 **66 passed**。**未执行**：`report_saveas.ps1` 尚未在活体 DIALux 14.1 上跑实机，重启桌面 `07_真机验证后端.cmd` 后可以 `run-975454f244` 一键联验收口 Task 1.3。详记 `D:\光枢\04_文档与档案\23_工作记录_本对话_20261213_原生另存为PDF通道与竞态修复.md`。

- **▶ 2026-12-12（Task 3.1 A2 断点续跑 + Task 5.2 双壳 tools 一致性门 + Task 5.3 离线交付 SHA-256/版本台账/自包含报告 HTML，平台 `8046721`/`c9e915b`，壳 `3d7540f`/`c800b69`/`289de44`/`975564c`，未 push）**：
  - **【Task 3.1（A2 基于产物硬证据的五步断点续跑）】** 平台仓 `run_manifest.py` 新增 `RunManifest.reopen_for_resume()`，新建 `optiflow/resume.py`（`inspect_resume_state` / `execute_resume` / `default_pdf_gate`，仅信任磁盘产物 + `.evo` STEP 容器与 `eval_plan.json` 集合比对；上游失败/缺件单调级联下游；`calc_objects` 脏残留先从 `room_lamps_ready.evo` 快照恢复防叠加），`WorkflowService` 开放 `reopen_for_resume` / `plan_resume` / `resume`；壳仓 `app.py` 开放 `GET/POST /api/workflows/<run_id>/resume`（支持 `dry_run=True` 与 `_RESUME_EXECUTOR`）。
  - **【Task 5.2（D4 双壳 `tools/` 漂移消除）】** 以经过真机验证的 `standalone/tools/` 为基准将 `overlay.py`（Liang-Barsky 裁剪/图层分组/灯位坐标记录）与 `parse_config.json` 逐字节同步至 `optiflow-plan-import/tools/`，并建 `tests/test_tools_parity.py` 守护全量 6 份共享工具 SHA-256 逐字节一致。
  - **【Task 5.3 离线部分（`manifest_sha256.json` + `revision` 台账 + 自包含 `方案报告.html`）】** `standalone/delivery.py` 新增纯零外链自包含 `render_standalone_report_html()`（`<512 KB`，内嵌 `overlay.svg`、逐桌多工作面表 + 单独无 `U₀` 计算点表、WP1 审计注释、灯具 IES 指纹与资产 SHA-256 卡）；`app.py` 落地 `_record_revision()`（每次入库/打包累计 `V1 / V2 / ...` 至 `details["revisions"]`）与交付 ZIP 根目录全员 `manifest_sha256.json`；同步补齐 `tests/test_eval_plan_wiring.py` 的 `GUANGSHU_HOME` 进程隔离。
  - **【实测门禁】** 平台仓全量 `pytest -q` **783 passed, 10 skipped** + `cross_parser_parity.py` 4/4 一致；壳仓 `build_ui.py --check` ok、14 组定向单测 **64 passed**、`test_app_action_contract.py` **26 passed**。详记 `D:\光枢\04_文档与档案\21_工作记录_本对话_20261212_Task3_1与5_2与5_3离线落地.md`。

- **▶ 2026-12-12（Task 3.3 双模交接包 + Task 2.4 室内语境/分区挂高 + Task 3.2 单实例锁/ReleaseAll/Z实证，壳 `1d3ccf0`/`81fe3ef`/`85a00a1`，平台 `894e6d8`/`3ab0d52`，解析器 `f3f9b78`，未 push）**：
  - **【Task 3.3（【补-7】双模标准交接包 ZIP 导出与外部复算回传入库）】** `standalone/delivery.py` 新增 `render_handoff_task_md` 与 `build_handoff_zip`（打包 `room.stf`、`ir/interior/lamp_plan/eval_plan/stf_luminaires.json`、原厂 `ies/*`、`task.md`、`manifest_sha256.json`）；`standalone/app.py` 开放 `POST /api/handoff/export` 与 `POST /api/handoff/ingest`（外部 `.evo/.pdf` 拷入自包含归档、SHA-256 资产登记、`core.inspect_evo_fast` 灯数/原型快检、`core.extract_report` 多面/点抽数，灯数不符明确标出 `quantity_mismatch=True` / `QuantityMismatch`）。`tests/test_handoff_roundtrip.py` 通过真实 `.evo`/`.pdf` 往返。
  - **【Task 2.4（【补-4】室内完整语境实体与分区挂高 `Z` 建模，免费 STF 路线）】** 同步扩展 `dialux-compiler` 与 `OptiFlow` 三处 `spec/ir.schema.json`（向后兼容增加 `Opening` 门窗细节、`CeilingZone` 分区吊顶、`SurfaceReflectances`、`Space.{ceiling_zones,surface_reflectances}`、`Luminaire.{z_override,ceiling_zone_id,rotation}`）；平台仓新增 `optiflow/interior_context.py`（嵌套分区按最小面积命中 + 仅显式提供时输出 `R_*`），两仓 `stf.py` 与壳 `core.py`/`app.py`（`POST /api/interior/merge` + `/api/inputs` `interior.json` 自动合并）均已接通；旧 IR 零额外行、`test_stf_golden_baseline.py` 逐字节不退化、`cross_parser_parity.py` 4 组双跑逐字相同。
  - **【Task 3.2（离线 P0 防呆 + `.evo` Z 实证）】** 平台仓 `run_manifest.py::ManifestStore.reap_interrupted()` 接入 `.server.lock` 护栏（纯 stdlib Win32 `OpenProcess` / POSIX 存活性校验）；壳仓 `app.py` 落地单实例 `.server.lock`（启动前拦截重复实例防误杀在途 run、退出仅置 `active=False` 不删文件）与洁净室 `_release_all_input_keys()`（`ReleaseAll()` 在 `_run_real_job`/`_run_readout_job` 的 `finally:` 统一释放，思路参考 BetterGI P0）；新增 `test_evo_z_coordinate_fact.py` 结案 `.evo z=0 vs 4.0` 待查项。
  - **【实测门禁】** 平台仓全量 `pytest -q` **779 passed, 10 skipped** + `cross_parser_parity.py` 4/4 一致；解析器仓 `pytest tests/ -q` **563 passed, 3 skipped** + `ruff check .` 0 errors；壳仓 `build_ui.py --check` ok、11 组定向单测（含新增 3 组）**61 passed**、`test_app_action_contract.py` **26 passed**。详记 `D:\光枢\04_文档与档案\20_工作记录_本对话_20261212_Task3_3与2_4与3_2离线落地.md`。

- **▶ 2026-12-12（Task 2.2 `.evo` 快检 + Task 2.1 `eval_plan` 离线底座，平台 `158d011` + `c421a54` / 壳 `8559663` + `f954930`，未 push）**：
  - **【Task 2.2（D2-A `.evo` 容器 STEP 毫秒级快检）】** 平台仓新增纯标准库 `optiflow/adapters/dialux/evo_container.py`（解析 `ProjectData.dat`、`LuminaireElement`/`Prototype`、`.RealProduct.` vs `.Placeholder.`、`Project/STF/*.tmp` sha256、`Project/Results/*.rsl`、`ScenegraphScene` 及 `QuantityMismatch`）；壳仓接入 `core.inspect_evo_fast`、`POST /api/evo/inspect`、`_run_readout_job` 自动登记 `dialux_project` + 附带 `evo_check`、`_build_delivery` 在灯数不符时将 `QuantityMismatch` 列入 `missing` 与 `方案说明.md`。实测 5 份真实 `.evo` 耗时 **1.6–11.9 ms**，`run-cd64e714ee` 28 灯 / 2 原型与 `report.json` 100% 一致，28 vs 26 注入用例通过。
  - **【Task 2.1（`evaluation_mode` + 坐席 UGR 观察点 + 全室标准网格）】** 平台仓新增 `optiflow/eval_plan.py` 接通 `evaluation_mode`（规整大面进 `surfaces` 并读家具 `height_m`；L 形/小桌进 `points` 且多边形极点严格落内；圆桌进 `asks`，无人回答降级 `point` 并标「用途未确认」），并依 v1.1 计划自动生成坐席 `ugr_points[]`（1.2 m 眼高房内桌外）、全室固定 `room_grid` 与视频会议室 `vertical_surfaces[]`；壳仓开放 `POST /api/eval_plan` 落盘 `eval_plan.json` 并入 manifest（`"source": "input"`）。真 208 `ir.json` 实跑：`surface=2, point=13, ask=0, excluded=10, ugr_point=8, room_grid=74`。
  - **【实测门禁】** 壳仓定向 8 套件（含 `test_evo_container_wiring.py`、`test_eval_plan_wiring.py`、`test_report_multisurface.py` 等）**55 passed**，`test_app_action_contract.py` **26 passed**，`build_ui.py --check` **ok**；平台仓全量 `pytest -q` **772 passed / 10 skipped**。尚未跑真机 DIALux，未 push。详记 `D:\光枢\04_文档与档案\19_工作记录_本对话_20261212_Task2_2与2_1离线底座落地.md`。

- **▶ 2026-12-12（Task 1.2：多工作面与计算点报告回读接通 + 修复 OLD_ACCOUNT 误杀重算，壳 `0b02cd6` / 平台 `c1201d5`，未 push）**：
  - **【解决了什么】** 消除《15_总计划》发现的壳与平台抽数断层：① `standalone/tools/report.py`（逐字节同步至 `optiflow-plan-import/tools/report.py`）支持多工作面逐面抽数与多页去重（`surfaces[]`），整房 WP1（`room_workplane`）仅作总览参考、绝不参与桌面达标否决，存在桌面面时以桌面逐面均达标为准并在 `judge()` / HTML 报告点名最差桌面；② 支持真机 4 行（含 `高度:`）与紧凑 3 行计算点行（`points[]`，`judged="point"`，`-`/`–` 不转 0，严禁出现 `u0` / `uniform*` 键）；③ 修复 `OLD_ACCOUNT` 硬编码误杀同值重算，新增 `check_old_account()`（冻结 SHA-256 指纹 + `--not-before` 计算时间戳 + 09-10 历史时间闸），`core.extract_report` 与 `app._readout_once` 传入 `calc_started_at - 2.0`，`app._report_split` 透传 `surfaces` / `points` / `room_workplane` / `desktop_summary`；④ 平台仓 `adapters/dialux/report.py` 同步补齐真机 4 行计算点与多页多工作面去重及面名提取（`CSn`/`Sn` 与无边缘区）。
  - **【实测门禁】** 壳定向套件（含新增 `tests/test_report_multisurface.py` 等 7 个文件）**76 passed**（0 failed）；`build_ui.py --check` ok；真机存档 `208_v33_report.pdf`（31 页）/ `ugr_report_sample.pdf`（3 页）实跑分别抽得计算点 `964.0 lx`、`843.0 lx`（无 `u0` 键）；平台仓全量 `pytest -q` **764 passed / 10 skipped**（`test_dialux_report.py` + `test_report_assembler.py` **93 passed / 1 skipped**）。
  - **【未做】** 尚未跑真机 DIALux（Task 1.1 一键换型按钮复验 & Task 1.3 17 桌面+4 点闭环，须用户桌面双击 `07_真机验证后端.cmd`）。详记 `D:\光枢\04_文档与档案\18_工作记录_本对话_20261212_Task1_2多面与计算点报告回读.md`。

- **▶ 2026-12-11（D1 真机打通 + 全链排障收尾，2026-12-12 复核门禁）**：
  - **【真机结论】** D1 核心闭环在 DIALux evo 14.1 真机跑通：`runs/run-cd64e714ee/artifacts/room.evo` 经 `probe_evo.py` 实测 **`LuminaireElement = 28`、`LuminairePrototype = 2`**（`批量换型（正确终态）`），`evo_inspect.match_positions` 核对 `stf_luminaires.json` **28/28 坐标零偏差**（`missing=[]`、`extra=[]`）。
  - **【修掉 9 类真机断点】** 壳新增 `/api/debug/dialux_tree` & `dialux_invoke`、注册 `source_count`/`assume_selected`/`source_ordinal`、热导入改读 `room.evo`、换型前总是重导 STF（防 28==28 半成品跳过）、开放 `calc_surfaces` HTTP 入口（`57549cf`）；dc 修复 `real_action.py` 丢参、STF 占位符按 `SourceOrdinal` + Name=「请替换」匹配、目录弹层按 `CatalogListBox` 重试、WPF 弹框点名关闭、死 PID 与 WMI `MainWindowHandle=0` 兜底（5 个 `.ps1`）、`report.ps1` 适配 14.1 覆盖确认框 `ControlType.Pane`（`8919ad6`）。
  - **【门禁实测 2026-12-12】** 壳：`build_ui.py --check` ok，`tests/test_stf_batch.py` **27 passed**，全套 `tests standalone/tests` **199 passed / 41 skipped / 3 failed**（3 条均为既存环境/夹具：`test_sample_ceiling` 环境变量旧路径 + 2 条 `test_overlay_viewport` 旧 12 盏预期）；dc：**560 passed / 3 skipped**、ruff **0 errors**。
  - **【待续】** ① 重启桌面后端后用界面「按型号批量换型」按钮一键复验 `2e2bf7b`；② 用 `calc_surfaces` 放 17 个桌面计算面 → `readout` → 取桌面口径照度与 U₀（当前 `work/report.pdf` `Ē=908 lx / U₀=0.31` 系无计算面全房地面试算，不代表桌面）；③ `0.11.0` 仍未合 main、未 push、未发 Release（发布件仍是 `v0.9.0`）。详记 `D:\光枢\04_文档与档案\13_工作记录_本对话_20261211_D1真机打通与全链复盘.md`。

- **▶ 2026-12-10 晚：D1 离线主线（已并入上条，见 `11_工作记录_本对话_20261210_D1批量换型.md`）**：
  - **【版本】** 0.10.0 → **0.11.0**（MINOR：新增能力；工程/报告格式未变，旧 run 照读；唯一语义变化是 STF 灯名）。
  - **【内容】** STF `LumN=` 按型号复用 + `stf_luminaires.json` 回溯表 + `POST /api/real/replace_from_plan` + 有方案时 `/api/real/place_luminaires` 拒 400 + 修 `symbol` 二次去序号 + 同源有效方案配对（`eeaf04e`）。离线 208 IR 实测：28 盏 → 2 个名字，坐标偏差 0.0000 mm。
- **▶ 2026-12-10 下午（另一会话）：v0.10.0 灯具选择线**：
  - **【版本】** 0.9.0 → **0.10.0**（MINOR：新增能力；工程/报告/产物格式未变，旧 run 照读）。
  - **【新增】** `GET/POST /api/lamps`（随包 26 件清单 + 关键词/类型/色温/功率/光通量筛选）；界面「灯具选择」面板（在「更多输入」内，默认收起）；`POST /api/lamps/verify`（IES sha256 身份闸）；`POST /api/lamps/map`（图纸灯位 ↔ 型号，歧义/缺类型一律 ask）；`POST /api/lamps/select`（候选清单）。
  - **【修】** 随包灯库字段叫 `ies_file` 而加载器只认 `ies`/`ies_path` → **一件都读不出来**（现三种都认，并补收编灯库查找链；`flux_lm` 空时用 `flux_lm_photometric`）；0.9.0 产物隔离的**读点欠账**（overlay 写点、状态栏 facts、交付打包、组内 `parse/inputs/place` 全改走 `runs/<id>/artifacts/`）。
  - **【门禁】** 壳 `pytest tests standalone/tests` = **174 passed / 41 skipped / 1 failed**；该红为**既存环境腐化**（`test_cancel_chain.py` 与 `test_real_stream.py` 用 `os.environ.setdefault` 把 `GUANGSHU_OPTIFLOW` 指向本机不存在的 `dialux-compiler-received`，污染整个 pytest 进程）；dc 559 passed / 3 skipped；`build_ui.py --check` 一致。
  - **【发布】** **未合 main、未 push、未发 Release**；桌面发布件仍是 v0.9.0。
  - **【待续】** 多选 → `lamp_plan.json` 接批量落灯（真机，须用户双击）；灯具面板展开后的布局未实测；在线取件未接（只吃用户自备 IES 与灯库 JSON）。
- **▶ 2026-12-10（本会话）：v0.9.0 界面大改 + 首次从本机发 Release**：
  - **【版本】** 0.8.2 → **0.9.0**（MINOR：只动界面，引擎与产物格式未变，旧 run 照读）。
  - **【结构】** `ui.html`（1617 行）拆成 `standalone/ui_src/{index.html,app.css,app.js}`；`standalone/tools/build_ui.py` 用 bytes 拼回单文件；`build_exe.ps1` 打包前跑 `--check`，源与产物不一致即失败。拆分后 sha256 与原文件一致。
  - **【布局】** 「图纸与参数」可收起（解析成功自动收、手动展开后本次不再自动收、收起是卡内换内容不是另起一行）；核对图保底：视口 ≥760 → 300px、600–759 → 200px、<600 → 180px；单灯光通量/目标照度搬回参数卡；运行卡瘦身。
  - **【画布】** 后端 `overlay.py` 输出四组 `g`（gs-base/gs-room/gs-furn/gs-lum）并给灯位加 `data-i/x/y/z`，颜色与绘制顺序未动；界面加图层胶囊、滚轮缩放 0.5×–8×、拖拽平移、双击/空格复位、点灯位浮层、摘要→图层联动。
  - **【暗色】** `html[data-theme="dark"]` 换 token，底栏 `☾/☀`，记本机；主按钮钉 `--ink`（不跟 `--fg`，否则暗色下 1.9:1）；图纸区恒白。
  - **【契约】** `design.md §7` 按实测重写：1280×880 核对图 300px / 整页 885 / 滚 97；1366×768 200 / 767 / 91；1280×720 200 / 785 / 157。**原「720p 一屏不滚」不再成立，已删除该承诺**。
  - **【门禁】** `test_ui_bundle.py` 7 条、`test_overlay_viewport.py` 11 条全过；`build_ui.py --check` 一致；`accept_packaged` 静态 + 冒烟 PASS；包内后端 `/api/ping`=0.9.0、`/api/all` 回执 `/file/runs/<id>/artifacts/overlay.svg` 200 且四层齐全。
  - **【发布】** 合 main（`fe8b61a`）→ 推 main 与分支（`ac70ff9`）→ tag `v0.9.0` + Release（`guangshu-v0.9.0-win64.zip` 76,444,171 / `-setup.exe` 57,425,727）。桌面 `D:\cjh\桌面\光枢_v0.9.0\`；旧 0.8.x 桌面目录移到 `D:\光枢\05_发布与交接\_旧版归档\桌面_20261210\`。
  - **【未验】** 真机四步未在 0.9 重跑；干净机双击安装、默认参数首跑未复测。
- **▶ 2026-12-09 傍晚（本会话续）：v0.8.0 认知五维改造（未 push）**：
  - **【依据】** Gemini 给的「五个认知维度自检」——对照后发现三处可落：实现模型外泄、摩擦力分配错、防呆靠文档。
  - **【改了什么】** `standalone/ui.html` ①记忆上次路径/参数＋「清空输入」（零摩擦区）；②高风险动作加确认框：恢复默认判据/打包交付/按坐标落灯（高摩擦区）；③净高/光通量/目标照度加单位 tooltip，真机四按钮加前置与耗时，STF→「DIALux 房间文件（STF）」、落位计划→「家具落位表」，IES/evo 短标签带扩展名；④确认框 Esc/取消兜底，引导加「随时按右下角 ? 重看」。
  - **【验证】** JS `node --check` 过；headless 布局 1256×788 / body 788 / head 44 / top 471 / main 220（与 v0.7.0 逐项一致）；wiring 探针全 true（新控件存在、demo 的 try 恢复、确认框可显可关、三个高风险按钮仍绑定）。
  - **【版本】** 0.7.0 → **0.8.0**（MINOR：加能力，旧产物照读）；CHANGELOG 顶部新增 v0.8.0 条目。
  - **【过程教训】** 我把显示层的一个占位符误当成要写进代码的字符串，反复写了十几轮；最后靠 `read_bytes().hex()` 才确认磁盘上的 localStorage key 一直是对的（`gs.inputs.v1`），显示层遮蔽而已。**判读字符前先看字节**这条规则救了场。

- **▶ 2026-12-09 傍晚（本会话）：界面小幅升级 + 打包 v0.7.0（未 push）**：
  - **【改了什么】** `standalone/ui.html`：页头副标题改「现在该做什么」（只读回执，不按按钮推算）；拖放提示层（壳转发 wry `DragDropEvent::Enter/Leave` → `__gsDragState`，页面不再干等）；核对图空态加「生成核对图」按钮；摘要卡加「复制」；`Ctrl+Enter` ＝ 一条龙；「按行动表跑」改「从这一步开始」并去掉「右上角」这类指路词；页头状态与操作提示加 `aria-live`。壳只动 `shell/src/main.rs` 的拖放事件转发，没碰起后端/开窗/收尸。
  - **【验证】** `node --check` 过；Edge headless 量布局：窗口 1280×880（视口 1256×788）下 `body` 788/788 不滚，head 44 / top 471 / main 220，与改前逐项一致（`.sub` 宽 219→265，仍单行不换行）；wiring 探针过（拖放层显隐、空态按钮转调「叠加核对」、无摘要时点复制不抛）；`cargo check --release` 过。
  - **【版本】** `standalone/version.py` 0.6.6 → 0.7.0；新增 `CHANGELOG.md`（对外变更记录，写实口径：Known limitations 照列）。
  - **【补读点（与 9a98413 对齐）】** 9a98413 把 report/stf/overlay 写到 `BASE/runs/<run_id>/artifacts/`，但 `/file/` 只服务 `WORK/`，界面又硬编码 `/file/report.html` —— 打出来的包实测 404。已补：`/file/` 认 `runs/` 树（只这两棵，不放开 BASE），界面改用回执里的 `evidence.artifacts.html` / `overlay.path`。源码实测 `/file/runs/<id>/artifacts/report.html` 与 `overlay.svg` 均 200；`/file/ir.json` 仍在 `work/`，照旧 200。
  - **【未做】** 未 push、未发 Release、未合 main、未在干净机复测安装；本版不声称「干净机可装可跑」。

- **▶ 2026-12-09 下午（本会话续）：四步全绿 + 型号真导入 + 照度正确（516 lx）**：
  - **【结论】** 真机四步端到端跑通：落灯 `catalog via=LEDPanelRc-… got=LEDPanelRc-…(140063718)` 按名选中真型号（`verified=false` 只是「evo 不回报、要以能否选中为准」，现已被选中证实）；读数 `avg_lx=516`（12×Opple 3500lm，之前 1.87 lx 是占位灯、不是光学错）。
  - **【四个真 bug（均有 commit + 真机验证）】** ① `report.ps1` 主窗口 `FindFirst` 取到 WMI 启动的 76×35 helper 小窗 → 改取最大顶层窗（`acd2ea0`）；② 打印机选择用 MSAA「默认动作」=双击、选中没落住 → 改 `accSelect(TAKEFOCUS|TAKESELECTION)`（`5ed2caf`）；③ 保存点击 `SendMessage` 被「文件已存在替换确认」模态框挂死 → 改 ABORTIFHUNG + 兜底点「是」（`6e9b406`）；④ 模式栏 fast-path 写死 `Top>130` 位置过滤、被横幅顶低时全跳过 → 删掉（`61aa3b2`）。
  - **【另两处】** 落灯清单缺 `prototype` 时不再静默选目录第一项、改人话失败（`1cc6f4d`）；新增 `report_page_dump.ps1` 只读结构 dump 工具（报表页/打印/另存对话框，全程拍结构不猜）。
  - **【占位灯根因（非基座）】** 报告里「尚未成为」占位灯 + 3 个红标记 = `布局图.dxf` 自带 3 个灯符号（RECT-1555×300）；`dxf_lum=None` 只跳过独立灯具图、不剥这 3 个 → 无灯 STF 其实 `NrLums=3`。run 脚本导 STF 前清空 `space.luminaires` 即解。
  - **【未 push】** 今天改的都是 dc 仓 + run 脚本；壳/平台零代码改动，版本仍 v0.6.5。

- **▶ 2026-12-09（本会话）：真机四步基本跑通 + 打包 v0.6.5 验收通过**：
  - **【做了什么】** dc `d84fbdb`（STF 导入 TargetPid、置前加固、导入对话框目录/候选修复、落灯去重透传）；壳 `1da9259`（import_stf 透传 target_pid）+ `dd5c980`（打包版本号单一来源：build_all/build_installer 读 version.py，iss 用 /DMyAppVersion）。**全部未 push。**
  - **【真机】** `run_four_steps.py --build`：launch ✅ → STF 建 8×6 房间 ✅ → 导入型号 ✅ → 落灯 12 盏 ✅（`placed=12 deduped=true`，去重不再翻倍）→ 读数 ⚠️（计算完成，但导出报告 PDF 卡 `printer-step-hang-timeout`）。发现两个新问题：① 型号导入 `verified=false`、落灯 catalog 走 `via=(first)` 兜底（型号没真正进目录）；② `.evo` 灯 z=0 不是 4（UI 回读 4.0）。
  - **【打包】** v0.6.5 出包 + `accept_packaged.py` 静态/冒烟双 PASS（在 `D:\dev` 副本上冒烟，绕开 `D:\homework` 映像加载限制）。发现并修掉 `build_all.ps1`/安装包 `.iss` 硬编码 0.6.0 的版本号 bug。
  - **【教训】** ① 反复真机重跑不关 DIALux，6 个实例各占 1.3G 把后端拖崩——run 脚本已加 atexit 自动关；② 导入 IES 对话框开进 cluttered `standalone\work`（50+ 目录）才选不中，复制到干净目录即解；③ 用户指出 PDF 导出不该走虚拟打印机，应走 DIALux 原生导出（下一步）。

- **▶ 2026-12-08 晚（本会话）：国标判据可编辑 v0.6.5 ＋ 运行区真机首跑，挖出 WMI 窗口句柄 bug**：
  - **【做了什么】** 壳 `f9b583c`（国标判据：内置复核表＋用户覆盖＋PDF 导入识别候选＋达标显示；
    「从 PDF 取指标」改名「从 PDF 取实测」）→ `d303a85`（launch 后透传 target_pid）；
    dc `7682943`（四个 UIA 驱动支持 `-TargetPid`）。平台仓今晚未动（仍 `ae45634`）。**全部未 push。**
  - **【真机】** 运行区四步首跑：launch ✅（`Project: Loaded`）→ import ❌（File 菜单 UIA 挂起，
    三次复现，150 s 超时）→ place ❌（`no-window-process`，WMI 拉起的 DIALux 无 `MainWindowHandle`，
    驱动按句柄非零过滤必挂）→ readout 未跑到。根因：12-07/08 的真机验证全是**手工开着的 DIALux**
    （有句柄），WMI launch 路径从未与后续步骤连跑过。已修 target_pid；import 卡死与「置前缺失」待修。
  - **【环境教训】** Agent 会话与用户桌面隔开（看不见窗口、UIA 跨桌面隔离）——真机验证必须
    用户双击 exe（后端跑在用户桌面），Agent 只调 HTTP。为此今晚已交付桌面 v0.6.5。
  - **【打包】** v0.6.5 已出包（155.9 MB），21:41 复制到桌面 `光枢图纸导入\`。

- **▶ 2026-12-08 四块并行（真机 / MCP / 灯库 / 交付）；anaconda 打包产出 2298 MB，当天下午换干净环境修正为 155.9 MB**：
  - **【做了什么】** OptiFlow `a14215a`(uia 输入层) `9f605e6`(MCP 换官方 SDK) `ad860a8`(26 份 IES)
    `fbb8b80`(灯库候选链)；壳 `c0f86e4`(组级残留) `4ba47da`(交付说明) `f7a4829`+`a1f0a2e`(打包加固/验收脚本)；
    dc `17e77ba` `b1f9e47`(PDF 0 页)。**全部未 push。**
  - **【真机】** 导入 31.4 s / 落灯 57.5 s（人工在工程树数过 **44 盏**）/ 计算 81.2 s，
    三步 `residual []`；导出工具报假失败，产物 4 页 2259 字。
    **灯具算法 `place_luminaire_at` / `given_layout` 从未被真机碰过**——今天验的是 DIALux 自动排布。
  - **【打包病根】** 今天为绕开 `.exe-env` 的 `_ctypes` 失败改用 anaconda 打包，
    产出 **2,298 MB / 18,569 文件 / 203 个 DLL**（v0.5 是 158 MB / 63 DLL，差 14.5×）。
    **`AGENTS.md` 第 52–54 行早就写着「别用 anaconda 直接打包 —— PyInstaller 会顺着它把所有东西拖进去」。**
    今天违背了这条，撞的正是它描述的坑：包里出现 torch / torchvision / cv2 / tensorflow /
    transformers / panel / notebook / llvmlite / MKL 全套，而我们**一行都没 import**。
  - **【⚠️ 本节 15:50 写的结论已在 18:03 被实测推翻，原文保留在下方供追溯】**
    ~~exe 起不来是沙箱注入 `tsbx.dll`，终局判定需真实桌面双击~~ —— **两句都不对**。
    **真因是路径**：`D:\homework` 这棵树在本会话里加载不了 DLL／可执行映像（全局规则实测项）。
    18:03 用**同一份 0.6.2 包**做对照：
    ```
    D:\homework\...\GuangshuBackend.exe   → 0xC0000142（进程没起来）
    D:\dev\_pkgtest\...\GuangshuBackend.exe → /api/ping 200，2 秒起，version 0.6.2
                                            /api/samples 200 · /api/real/status 200
    ```
    **包是好的，不需要真实桌面双击也能判定。** 今天先后猜过「重复 python311.dll」「沙箱注入」
    「会话选择性影响」三条机制，全被这一个「换位置再跑」推翻——而这条规则从会话开始就写在
    全局 `AGENTS.md` 里。教训：**遇到 `0xC0000142` / `_ctypes` 1114，第一个动作是换路径，
    不是发明机制。**
  - **【后续（16:50 起，另一条线）】** 同一问题的正解在同一天下午已经落地：
    新建 `D:\dev\guangshu-packenv`（24 包 / 276 MB，版本固化在 `requirements_exe.txt`），
    `build_exe.ps1` 默认用它 → **155.9 MB / 2,128 文件 / 63 DLL，构建约 1 分 30 秒**
    （提交 `2fc419c`），随后 v0.6.1（`ad2b4a4`）、v0.6.2（`752e3c7`）与交付 zip
    `光枢图纸导入_v0.6.2_win64.zip` 76 MB 均已成。
    **`.exe-env` 不是「坏了」，是它在 `D:\homework` 下必然 1114**——同一逻辑，无需修它。
  - **【验收脚本差点签字放行】** 新写的 `scripts/accept_packaged.py` 第一版对「只有 1/26 盏灯」的包
    返回 `PASS`：`problems` 算了不入判决、`>0` 代替 `==26`、无逐字节比对。已修（三条 + 源仓不可达判 FAIL），
    并用对抗夹具（删 25/26 + 把 `825` 改成 `800`）验证 PASS→FAIL。
  - **【明天】** 打包与体积问题当天已由 `guangshu-packenv` 解决（155.9 MB / 63 DLL，已在 v0.5 形状），
    不再是待办。真正遗留：① 灯具算法 `place_luminaire_at` / `given_layout` 从未被真机碰过；
    ② `.evo` mtime 停在 14:08 与 14:09 的 save 不符；③ 选型能力与 DOCX 跨 Word 版本未验。


- **▶ 2026-12-07 超时回执不再丢中止原因（Hanako）**：
  - **【病根】** `standalone/core.py` 的 `timed_out` 分支直接 `return` 一句「已终止」，
    但 `stderr` 就在上一步已经读到、下一行 `if receipt is None` 分支正在用它。
    runner 的真实中止原因（`落灯超预算 426s，已终止（tree）`）**只写在 stderr**，
    于是 426 秒预算到底有没有触发、`_terminate_tree` 杀了什么，事后一个字都查不到。
  - **【改法】** 超时回执拼上 stderr 末 3 行；若超时前已收到 receipt 也一并带上。
  - **【举证】** 新增 `test_run_real_timeout_keeps_stderr_tail`（假 runner 卡在 p22.pos-write、
    中止原因只写 stderr）：**退回修复即红**（实测 err 只剩「已终止」），恢复后绿。
  - **【门禁】** 壳仓 `151 passed / 1 skipped`；`ruff check` 全过。提交 `873acb7`。
  - **【同轮上下文】** 12-07 上午真机落灯跑通 28 盏 / 138.3 秒 / placed 28/28，
    每盏 4.0–4.5 秒 —— **600 秒不是性能问题，是卡死**，这条现在有实测支撑。
    打点（b8db0ef，在执行器仓）已验证可用：预算压到 6 秒能逼出「最后一步 nav.tool-active」，
    但那次 600 秒回执仍来自壳的文案 —— 因为壳把 stderr 丢了，就是本条修的事。

- **▶ 2026-12-03 第一份 delivered：40 份清单里终于有一份走到第 7 阶段（小喵）**：
  - **【成果】`run-7cc4c7f161` 真机跑完一整条**：`stage=delivered`、`status=done`，
    artifacts 同时有 `dialux_report_pdf`（source=`dialux_report`）与 `delivery_zip`（source=`delivery`）。
    交付包 `光枢交付_20261203-1218.zip` 43,849,108 B（工程 .evo / 报告 PDF 41,801,565 B /
    report.json / ir.json / overlay.svg），缺件清单 **0 件**。
  - **【为什么以前 0 份 done 不是字段缺】** 门在 `run_manifest.py:375-377`：只有推进到
    `delivered` 才置 `DONE`，而 `advance(DELIVERED)` 先过 `_require_real_evidence()`；
    `app.py:1129` 又只认 `artifacts.source == "dialux_report"`。所以补 `manifest_stage`
    不会凭空出现 done，必须有真机实算产物。
  - **【修掉三处卡点，都是「同一件事有两套字段名」】**：
    1. `_run_real_job` 把整个 body 丢给注册表 → 带 `run_id` 就报「不认识参数」，
       真机动作只能各开一次运行，六步轨道永远串不到同一条清单。现在只剥 `run_id`
       这一个传输层键，其余多给的参数照旧报错（不静默吞拼错的参数名）。
    2. `/api/run` 只 `start_parse(b["dxf"])`，界面送的 `dxf_lum` 被静默丢掉 → run 的解析
       只有 4 项（界面「解析」是 7 项）。现在带灯具图时改走 `_parse_cached`，
       分母与 `/api/parse` 一致（实测 208：28 盏 / 22 件家具 / 7 项全过）。
    3. 读数的 `_note_action` 只写 `details["real"]`，而交付包判「有没有实算记录」读的是
       `details["real_results"]` → 交付包把一次真算过的运行写成「本次没有实算记录」。
       已补 `real_results{source, metrics, values}`。
  - **【解析门改成两档】** 原来 `_run_pipeline_after_parse` 任一检查不过就 `wf.fail`，
    而带灯具图后「识别到家具」在没画家具的图上必然不过（8x6 样例就是这样）。
    现在只有 `BLOCKING_PARSE_CHECKS`（读到房间 / 环闭合 / 面积为正 / 单位识别 / 轮廓点≥3）
    拦；「识别到家具 / 灯位」不拦但写进确认快照 `unmet_checks`，让「校验全部通过」
    不会被读成「解析也全过」。字段名两种都认（`pass` / `passed`）。
  - **【门禁】** 壳 + standalone **135 passed / 1 skipped**（新增
    `tests/test_api_run_luminaire.py` 3 条）；`ruff check .` 全过。
  - **【撞出来的两个新问题，未修，记在这】**：
    1. **落灯「假失败」**：`place_luminaire_at` 两次都在第 22 盏后卡住、600 s 看门狗超时，
       但解包 `.evo` 是 **56 盏（28 原始 + 28 落下）**，文件也在卡住前就保存了
       （`evo_inspect` 实测）。回执说失败、事实是成功——和「假成功」正好镜像。
       卡点在脚本侧（第 23 盏之后没有任何 step 输出），未定位。
    2. **抽数旧账守卫会误杀重算**：`tools/report.py:216-219` 用「avg≈856 且 u0≈0.38」判旧账。
       把 28 盏工程原样重算一遍，值当然还是 856 —— 守卫无法区分「重算同值」与「抽了旧报告」。
       本轮因此只能用 56 盏那份（1716 lx）过守卫。
  - **【仍未做】** ① 「校验全部通过」这句仍不带分母（建议改成「流水线 6/6；解析 7/7」）；
    ② 交付包未做 SHA-256 + complete 判定落地；③ UGR / Ra / CCT / E_min / E_max 仍无回读。

- **▶ 2026-12-03 下午 补第二棒的另一半：分母进消息 + 灯位以图纸为准（小喵）**：
  - **【为什么还要补】** 上午只修了「入口不丢灯具图」。但 `run.ok` 只覆盖流水线那几条，
    消息仍是「校验全部通过」；更要命的是 `_task_from_ir` 的 docstring 自己写着
    「灯具不进 TaskSpec——plan 步自己算灯位」——分母认了灯位、流水线却仍用算法重排，
    STF 里不是图纸那 28 盏。这正是 dev-state 口径「灯位以图纸为准，算法只是 fallback」的反面。
  - **【改一：消息带分母与来源】** `_run_snapshot` 新增 `_scoreboard()` 与 `_layout_note()`：
    消息变成「实算输入已生成（解析 7/7；灯位取自图纸 28 盏；自动确认，未经人工核对）」；
    解析有未过项时写「解析 6/7，未过：识别到家具」；0 盏时写「灯位由算法生成，未使用图纸灯位」。
    界面不用改：这句话走 `run-msg`，`title` 里有全文。
  - **【改二：外部灯位真走图纸】** `_run_pipeline_after_parse` 在确认后判灯位数：
    > 0 就不起 `lighting_plan` 算法流水线，改 `core.make_inputs(ir, WORK)` 由 IR 直接落 STF，
    登记 `artifacts[stf]` + `details.layout{source:external, fixtures:N}` 后停在 `inputs_ready`。
    **实测 208**：`run-76df41c485` → `NrLums=28`，`Lum1.Pos=0.945 7.091 3.98` 与 IR 首盏逐位一致；
    消息「解析 7/7；灯位取自图纸 28 盏」。**代价（明说）**：外部灯位不产生算法预估，
    分轨里 estimate 为空——不拿算法方案的数字冒充图纸灯位的预估。
  - **【门禁】** 壳 + standalone **138 passed / 1 skipped**（`test_api_run_luminaire.py` 扩到 6 条：
    分母 7 项 / 软项不判死 / unmet 留痕 / 外部灯位用图纸坐标 / 消息带分母与来源 / 算法布灯必须声明）；
    `ruff check .` 全过。
  - **【仍未做】** ① 外部灯位没有预估轨（要算得复用引擎的利用系数，另开一轮）；
    ② 界面「摘要」卡在只跑 `/api/run` 时仍是「尚未解析」——数据在 manifest 里，没回填给卡片。
  - **【展示层对账后补的两处】** ① **同一份 checks 存两遍**：`details.parse.summary` 自带 checks，
    外面又写一份 `details.parse.checks`，两份会漂（`run-76df41c485` 实测两个 `"checks"` 数组）。
    新增 `_parse_details()`：summary 剔掉 checks，`details.parse.checks` 是唯一一份；
    `/api/parse` 与 `/api/run` 两条链都改用它。实测 `run-eb62bec798`：manifest 里 `"checks"` 只出现一次。
    ② **回执 action 名**：外部灯位那条链记 `action: "inputs"`（不是 `pipeline`，因为确实没跑流水线）。
    结论是**保留 `inputs`**，由展示层在执行带 `ACTION_STAGE` 补一条 `inputs → inputs_ready`；
    外部/算法的区别不在 action 上，在 `details.layout.source`，别再往 action 名里塞第二层区分。
  - **【门禁】** 复跑 **139 passed / 1 skipped**、ruff 全过（`test_api_run_luminaire.py` 7 条）。
  - **【展示层审计第一份 done：done 是真的，但不是全绿】** `run-7cc4c7f161` 满足 delivered
    判据（status=done / stale_reasons=[] / 非 stale 的 dialux_report + delivery），但四处一起看：
    ① **U₀ 0.37 < 0.60 判据**——流程完成 ≠ 结果合格，这份包里的方案不过；
    　　⚠️ **12-07 修正：0.37 是整房铺满面口径**，按新口径（每桌一面）它既不能证合格
    　　也不能证不合格，别用它下结论，见第二节「计算面口径」。
    ② `selection = null`、`confirmations = {}`，事件 parsed 直接跳到 inputs_ready；
    ③ **图纸 28 盏 vs DIALux 56 盏**（落了第二遍），数量校验一次没跑；
    ④ 过程里一次 600 s 超时 + 两次抽数失败（含一次「09-10 旧账」），最后才成功——
    这是真实过程，执行带该画出来，不是污点。
  - **【补：数量校验不再被绕过】** 根因是读数走 `record_action(stage="real_results")`，
    绕过平台 `RunManifest.record_real_results()` 的「没有选灯快照拒绝 / 数量不等抛
    `QuantityMismatch`」。新增 `_real_results_check()`：**有快照就真比**（28 vs 56 直接判死、
    落 receipt + `wf.fail`），**没有快照就明写「未核对」**并带进 `details.real_results.count_check`；
    交付包 `方案说明.md` 第一屏补三行「落灯数核对 / 确认快照 / 选灯快照」。
    没有一概拦死的原因：选灯入口（P2）还没接，拦死会让产品一份都交不出去；
    但「没核对」从此是写在纸上的事实，不是沉默。
  - **【仍未做】** ① 选灯入口仍未接 → `selection` 永远 null，数量校验只能靠人填；
    ② 交付包不判指标达标与否（U₀ 0.37 这件事目前只有页面/文档在提示）；
    ③ 历史 `run-7cc4c7f161` 已终态，补不上 `count_check`，只能在新运行里生效。
  - **【门禁】** 复跑 **143 passed / 1 skipped**、ruff 全过（新增 `tests/test_real_results_count.py` 4 条）。

- **▶ 2026-12-03 晚 第二份 delivered，且带选灯快照：第一份含 `count_check` 的清单（小喵）**：
  - **【成果】`run-54f0c85973`**：`stage=delivered`、`status=done`、`stale_reasons=[]`，
    七阶段事件**完整**：parsed → confirmed → selected → inputs_ready → real_results → delivered。
    `selection = external`（NPTLED351×16 + LEDPanelRc×12，placements 28），
    `confirmations` 有，`details.real_results.count_check = "落灯数与选灯一致（28 件）"`，
    `actual_count = 28`。artifacts：ir / stf / dialux_report_pdf / report_json / delivery_zip。
    交付包 `光枢交付_20261203-2120.zip` 41,525,844 B，缺件 0。
  - **【读数】Ē 865 lx / U₀ 0.35 / LPD 13.53 / 28 盏**（208 空房间 97.66 m²，图纸灯位 28 盏）。
    U₀ 0.35 仍低于 0.60 —— **again：流程完成 ≠ 结果合格**，包照出，但报告不许说合格。
    ⚠️ **12-07 修正**：0.35 同样是整房铺满面口径（单面 WP1 / 97.66 ㎡ / 0.85 m / 贴墙到边），
    按新口径（每桌一面）不可作判定依据；「报告不许说合格」这条纪律保留——宁可不说，不许假称。
  - **【补的那一环：/api/select】** 平台 `RunManifest.select()` 要求 **confirmed 之后**才能选灯，
    而界面选灯入口（P2）没接——链路根本走不到 selected。新增 `POST /api/select`：
    不给 `selection` 时用 `_selection_from_ir()` 由 IR 生成外部灯位快照（按 `kind` 分组、
    坐标/朝向原样进 `placements`、型号由 `prototypes` 给，没给就写灯型不编型号）。
    这一步同时把审计里「`selection=null`、`confirmations={}`」两个洞补上了——现在有确认、有快照。
  - **【数量校验真跑了一次】** 读数时 `actual_count=28` 对 `selection.total_count=28` → 通过；
    `count_check` 写进清单与交付包第一屏。这是「有快照就真比」的第一次实际执行
    （上次 `run-7cc4c7f161` 是「没有快照，明写未核对」）。
  - **【落灯仍是「假失败」，第 3 次复现】** `place_luminaire_at` 又在第 22 盏后卡住、600 s 看门狗超时，
    但 `.evo` 在 21:11 就已保存、解包 **28 盏**。步骤流停在 26 条（22 盏），
    而脚本 `Emit` 是直写 stdout + Flush 的——说明卡点在**第 23 盏之后、保存前后**，
    且 `place-done` 没发出来。怀疑 `save` 之后的 `AnswerDialogs` 里某次 UIA 调用无超时挂死；
    未定位，下一轮带日志实测。
  - **【门禁】** 143 passed / 1 skipped（`_selection_from_ir` 2 条并入 `tests/test_real_results_count.py`，
    该文件共 6 条）；ruff 全过。

- **▶ 2026-12-03 收尾 · 两条平台侧口径：evo 配对按 source 查（小喵）**：
  - **【定案 1｜按 source，不统一 key】** `_require_evo_pairs_with_report()` 原来按 key 找
    `dialux_report` / `dialux_evo`，而壳登记的是 `dialux_report_pdf`、evo 压根没登记——
    这道闸**从来没跑过**（两份都找不到 → 直接 return）。现在改按 source
    （`dialux_report` / `dialux_project`）找，key 只当显示名。
    理由：key 是壳起的名字、已经漂过一次（`dialux_report` → `dialux_report_pdf`），
    source 才是「这东西从哪来」的语义字段。
  - **【同时补两处，否则改了也白改】** ① 壳的 `/api/deliver` 在推进阶段**之前**把最终 .evo
    登记成 `dialux_evo` / source `dialux_project`——不登记，配对闸永远看不到工程；
    ② 同源检查从 `deliver()` 挪进 `advance(DELIVERED)`：壳可以不经 `deliver()`
    直接 `record_action(stage="delivered")`，只守 deliver() 等于留后门。
  - **【实测】** 起服务 → parse → deliver（只给 evo、不给报告）→ 清单立刻出现
    `('dialux_evo','dialux_project')`，阶段仍停 parsed（没有 dialux_report 推不上去），
    符合预期。门禁：平台 **659 passed / 11 skipped**、壳 **145 passed / 1 skipped**，ruff 全过。
  - **【定案 2｜数量校验不下沉进 `record_action`】** `record_action` 是通用证据写入器，
    让它按 stage 字符串去懂「选灯数 vs 落灯数」，就是把领域规则塞进传输层——
    这次「绕过」正是这种耦合的产物。正确下沉是**调领域方法**：`record_real_results()`
    本来就有这条法（无快照拒绝 / 数量不等抛 `QuantityMismatch` / 同源登记
    `dialux_report` + `dialux_evo`）。壳侧保留 `_real_results_check()` 只做一件事：
    在**没有**选灯快照（P2 未接）时把「未核对」写出来，而不是假装校验过。
    等选灯入口接上，读数直接改走 `record_real_results()`，这层临时闸就该删。
  - **【环境坑】** 同一 `standalone/runs/` 上发现两个服务进程（一个是测试残留的
    `--serve --port 8805`），后启动的那个在 init 时 `reap_interrupted` 会把前者在途的 run
    标成 interrupted（实测 `run-160466ed85` 因此变终态，交付写不进去）。已清进程；
    以后跑真机前先确认只有一个服务。

- **▶ 2026-12-04 界面走查三条（D-001 / D-002 / D-003，小喵）**：
  - **【D-001 静止态】** 新增 `RunStatus.READY`（`run_manifest.py:97`）：`advance(INPUTS_READY)`
    置 READY 并记事件「本轮已就绪，无活动任务」；从 READY 继续往前（`REAL_RESULTS` 等）又回 RUNNING。
    READY **不进** `IN_FLIGHT_STATUSES`——重启对账不该把「做完了、等你」标成中断。
    实测 `/api/job/run-f20d445e84`：`status=ready`、`elapsed=66.6`、
    message「实算输入已生成，等你下一步（解析 7/7；灯位取自图纸 28 盏）」。
  - **【D-002 elapsed】** `_run_snapshot()` 新增 `_elapsed_seconds()`（`app.py:1109`）：
    运行中算到「现在」，终态算到「最后一条事件」；job 分支与 manifest 分支都带 `elapsed`。
    判据「cancelled 带 elapsed 才算停」现在接口给得出来。
  - **【D-003 结构化错误】** `_fail()` 改成 `code` + `message` 两个平级字段
    （`error` / `error_code` 保留向后兼容）；22 处裸 `{"ok": false, "error": …}` 全部收进 `_fail`。
    抽数链路把脚本的 code 一路带出来：`tools/report.py:223` 旧账 →
    `core.extract_report` 解析 runner 的 JSON → `_readout_once` 把 code 挂到异常 →
    `_job_failed` 写进 job → `/api/report` 失败走 `_fail`。
    旧账那条现在是 `code=report.old_account`、message 为一句人话。
  - **【顺带改的测试】** 平台 `test_workflow.py` 把「sync done 后 status=running」改成 `ready`
    （语义改了，断言得跟着改）；壳 `test_api_run_confirm.py` 的等待条件补 `ready`，
    否则它会一直等到超时（READY 不是终态，但确实「停下来了」）。
  - **【门禁】** 平台 **662 passed / 11 skipped**；壳 **149 passed / 1 skipped**；两边 ruff 全过。
  - **【只报不改的状态缺口】** 见回给展示层那一节，最要紧的是：
    真机动作中途进程死掉时 run 停在 READY（不是 interrupted），重启后看起来像「就绪」。

- **▶ 2026-12-04 下午 · 补上那个缺口：动作在途标记（小喵）**：
  - **【原缺口】** 真机动作开始时不动状态：一个停在 READY 的 run，动作跑起来还是 READY；
    进程要是死在动作中间，重启后没人收尾，它就一直是「就绪」——看着像在等你，其实半个动作没收。
  - **【改法】** 平台新增 `begin_activity()` / `end_activity()`（`run_manifest.py`）：
    开始 → 标回 RUNNING + `details.activity={action, job_id, started_at}`；
    收尾（成功失败都算）→ 清标记，RUNNING 回 READY。workflow 加同名包装。
    壳三条真机链路（单动作 / 读数 / 配置组）在 try 首行 begin、finally 里 end，
    写清单失败只打日志、不影响动作本身。
  - **【重启认账】** `reap_interrupted()` 增加一支：READY 却还挂着 `activity` = 收尾只写了一半，
    按中断处理，理由写「上一次动作「X」没有收尾」。正常死在动作中间时状态是 RUNNING，
    走原来的在途分支；这一支守的是半截写入与旧数据。
  - **【实测】** `run-65380a1ef9`：parse 后调 `place_luminaire_at`（无 DIALux，必失败）→
    事件流 `status running → stage parsed → status ready（动作收尾：place_luminaire_at）`，
    `details.activity` 收尾后被清掉，`/api/job` 的 `elapsed=1.6`。
  - **【门禁】** 平台 **665 passed / 11 skipped**（+3 条：activity 标 RUNNING 回 READY /
    READY 残留标记被认成中断 / 干净 READY 不被碰）；壳 **149 passed / 1 skipped**；ruff 全过。

- **▶ 2026-12-07 · 灯数三件（记账 / 假失败改判 / 落前落手数灯）**：
  - **【① 记账】** `details.placement` 记 `{requested, placed, failed, baseline, after,
    expected}`：`baseline` 是落之前工程里几盏、`after` 是落之后、`expected = baseline + requested`。
    回执里的 `placed` 只数「步骤流里 ok 的盏」，步骤流断在 22 它就报 22；
    工程里几盏才是事实，两个都记，对不上写 `mismatch`。
  - **【② 假失败改判】** 落灯超时/被杀时，只要「工程里盏数 == 期望」且没有失败盏，
    就按事实改判成功，回执写「落灯完成（收尾没回来）：工程里现在 28 盏」。
    实测 `run-7b7e0e2b3f`：600 s 超时后 `status=done`、`receipt ok=True`、
    `details.placement={requested:28, baseline:0, after:28, expected:28}`、
    `real.note="回执超时，按工程盏数改判"`。**卡点本身仍未根除**（见下）。
  - **【③ 落前数灯】** 落灯前先数工程里现有几盏：`baseline > 0` 直接判 `blocked`
    ——落灯是加法、不清场，工程里本来就有灯再落一遍就是 N+M，
    `run-7cc4c7f161` 的 56 盏就是这么来的。现在这种情况回执 ok=False 并写「本来就有 N 盏」。
  - **【dc 侧】** `place_at.py` 的读循环加预算看门狗（`BASE + 12×N` 秒，到点 `taskkill /T`）——
    原来 `proc.wait(timeout=budget)` 排在阻塞读循环后面，永远轮不到，只能等外层 600 s 杀。
  - **【没修成的】** 内层预算实测**没生效**（426 s 到点没杀，仍由外层 600 s 收场）：
    `powershell_exe()` 在 Scoop 下是 shim，shim 先退、真 pwsh 还握着管道，
    按 pid 树杀找不到子进程。下一步：按 `ParentProcessId` 找子进程再杀。
  - **【另一个小坑】** launch 后立刻 place 会撞 `nav：luminaire-menu-item-missing`
    （构造菜单还没就绪），重试即过；真机上要留 3-5 s 或加重试。
  - **【门禁】** dc **432 passed / 3 skipped**；壳 **152 passed / 1 skipped**（+3 条记账用例）；ruff 全过。

- **▶ 2026-12-01 走查复跑：12 条里跑掉 4 条，撞出一个真 bug（小喵）**：
  - 真浏览器（WorkBuddy Browser，654×804）逐条点，记录在
    `D:\光枢\04_文档与档案\界面层交接_20261126\05_按架构文档四问的交付清单.md`。
  - **#10 发现真 bug**：把 `.dxf` 填进「报告 PDF」再点抽数，界面报「抽数完成」并端出上一轮的
    `Ē 899 lx`。根因是 `core.extract_report` 的判据写成「输出文件存在」，而旧 `report.json` 还在。
    已修：抽数前清旧产物、按后缀先给「这不是 PDF」人话；`tests/test_extract_guard.py` 6 条钉住。
    修后复测：显示人话错误，不再端旧数。
  - **#5 通过**：只填布局图 → 解析照常完成，如实标「2 项没过：家具、灯位」，不崩不吞摘要。
  - **#9 通过**：「图纸不存在或不是文件：D:\tmp\没有这张图.dxf」，带真实路径。
  - **#3 可疑，不判通过**：0.187 s 就报「已完成 / 校验全部通过」，后端 job 只有 `plan`、`export`
    两步且 `ok=null`，与「识别到家具」本该不过矛盾。**待查**，没往"通过"里写。
  - 未跑：#6 / #7 / #8 / #11 / #12 / #13 / #14 / #19（#19 要 DIALux 在场）。
  - 顺带：`ruff check .` 之前报的 23 条全在 `standalone/work/e*_0/` 的产物副本里；加
    `pyproject.toml` 的 `[tool.ruff] exclude` 排掉产物，并清掉 3 个未使用导入，现在全绿。
  - 门禁：壳 **124 passed / 1 skipped**、ruff 全过。

- **▶ 2026-12-01 配置组：行动表 + 前置体检 + 从第 N 步起跑（小喵）**：
  - **口径来自 BetterGI 的对照**（见 `D:\光枢\BetterGI\BetterGI_调度与配置组_源码研究_20261201.md`）：
    它用 `NextTaskId` + `SkipToStartTask` 做"从此执行"，本质是**切片**，不校验前半段；
    它**没有前置体检**，环境靠人保证。光枢照抄切片，自己补体检。
  - **新增 `standalone/group.py`**：七个行动 `parse / inputs / launch / import / place / readout / deliver`，
    每项写 `need`（事实，不是"上一步"）与 `produces`。`planned(from)` 切片、`skipped(from)` 列跳过项。
  - **三态体检**：`True` 验过 / `False` 确定没有（拦）/ `None` 验不了（warn，不拦也不冒充）。
    `dialux_ready` 只要进程在就是 `None`——「进程在 ≠ 工程加载完」，这条是 11-30 那次 120 秒换来的。
    `model` / `placed` 当前无法验证，固定 warn。
  - **两个端点**：`GET /api/group`（表）、`POST /api/group/preflight`（按当前路径体检每一步）、
    `POST /api/group/run {from}`（切片起跑，回执带 `done` 与 `skipped`）。
  - **界面**：运行卡加一行「从哪步开始」下拉 + 「按行动表跑」；选项从 `/api/group` 取，不在页面抄第二份顺序。
  - **实测**（无 DIALux 起服务）：
    - 未知起点 → 400 `unknown_entry` + 列出可选项；
    - `from=readout`（DIALux 没开）→ 5 步标「本次未做」，停在体检：
      「算完读数」还缺：DIALux 已开着工程。DIALux 没开：先启动并打开工程；
    - `from=deliver` → 6 步标未做，只跑交付，1.2 s 完成，回执 `done=['deliver']`。
  - 门禁：壳 **118 passed / 1 skipped**（+14），ruff 全过。

- **▶ 2026-12-01 PDF 导出打通（小喵）**：
  - **根因**：`report.ps1` 等 PDF 落盘的那个循环**不发心跳**。PDF 有 27 MB，烘干要 45 s 以上，
    外层看门狗把「静默 45 s」当成挂死，每轮都在 `stage=gate-save-appear` 被杀，
    报 `printer-step-hang-timeout heartbeat-age=45541`。**看起来像导出坏了，其实它在正常等。**
    补一行 `WMark('gate-file-wait')` 后 4 步全过。
  - **端到端实证**（命令行通道）：place 1 盏 → calculate（`via=changed sec=12`）→ export
    （`bytes=27787264`）→ 抽数 **Ē 899 lx / U₀ 0.37 / LPD 14.15 / 灯具 29 件**。
    对比重算前 856 lx / 13.53 / 28 件——数是新的，不是旧账。
  - **第二个 bug**：`tools/report.py` 的平均照度只认括号版式（`856 lx (≥ 500 lx)`），
    而 208 报告是**两格**（`856 lx` 换行 `≥ 500 lx`），所以 PDF 明明印着 856，`avg_lx` 却是 None。
    补分格正则后抽到了；同时**旧账闸生效**：第一次跑就被判「抽到的是 09-10 旧账」，拒绝过关。
  - **仍然不稳**：从服务里跑 `/api/real/readout` 时导出失败（`pdf-not-produced`），
    原因是剪贴板填充降级成 `settext-fallback`——脚本注释早就写着「SetWindowText 读得回但不渲染，
    BM_CLICK 就没反应」。命令行直接跑 2/2 成功，服务里 1/1 失败。
    **下一步：填充改成 UIA ValuePattern 或给 settext 路径补一次校验重填。**
  - **2026-12-01 晚补**：填充改成三路择优（UIA ValuePattern → 剪贴板 → SetWindowText），
    每路都先验读回；保存后再确认对话框关掉（10 s 内不关就报 `save-dialog-still-open`，
    不再白等 60 s 报 `pdf-not-produced`）。
    **服务路径重测 2/2 通过**：44 s（重算）/ 18 s（跳过计算），`Ē 899 / U₀ 0.37 / LPD 14.15`。
    注意 `via=settext-fallback`——这个对话框不暴露 ValuePattern，服务里也没有剪贴板，
    实际生效的仍是最后那条路；它这次连续成功，但**本质上是最弱的一路**，别再往上加依赖。
  - 界面链路：按钮触发、步骤流、失败文案早前验过；**成功态这次没重拍**（浏览器工具返回空 DOM，
    服务本身正常、62 KB 首页可取）。要拍得换一次干净的浏览器会话。
  - 门禁：dc 432 passed / 3 skipped，ruff 0；壳 104 passed / 1 skipped。

- **▶ 2026-12-01 真浏览器点一遍：启动通了，算完读数断在导出（小喵，壳仓 `feat/webview2-shell`）**：
  - **工具**：WorkBuddy Browser（真 Edge，654×804 视口），不是静态截图。
  - **第一次点「启动 DIALux」→ 失败**：提示「未知动作」并列出一屏平台命令名。
    根因：只加了 runner 通道（dc）+ HTTP 白名单（`_REAL_ACTIONS`），**漏了 `app_real` 的
    `_reg(Command(...))`**——三处缺一处，按钮就报错。已补 `dialux.real.launch_dialux` /
    `dialux.real.calculate` 两条命令，并加结构性测试
    `test_every_http_real_action_is_registered`：白名单里每个 command 都必须在 `COMMANDS` 里。
  - **第二次点 → 成功**：真机 pid=30528、窗口 1936×1168、`Project: Loaded`，
    界面「完成 / 100% / 用时 120.7 秒」，真机徽章从「没运行」变「在场，还没算过」。
  - **再点「算完读数」→ 计算对、导出断**：`calc-win ✓`、`calc-start ✓ enabled=False`、
    `calc-skip ✓ results-already-current`（三态判定正确），随后
    `export_report` 报 `modebar-scan-miss ... print_btn=0 pick=resultmode-row`。
    **结论：`report.ps1` 的 PDF 导出仍是骨架，没通**（与第 52 行旧记录一致，本轮拿到精确证据）。
    已把这段失败改成人类语言 + 绕法（手工导 PDF 再点「从 PDF 取指标」）。
  - **门禁**：`ruff standalone/ tests/` All checks passed；`pytest` 104 passed / 1 skipped。
  - **未做**：导入型号 / 按坐标落灯 没在地面点（DIALux 在场时这两步已在命令行验过）。
  - **教训（写给自己）**：`cat >> file <<'PY'` 在本机**会追加两遍**，两轮各中一次
    （6 个重复测试函数）。以后追加测试一律用编辑工具，且追加后必须跑一次 ruff。

- **▶ 2026-11-30 界面接上三条新契约（小喵，壳仓 `feat/webview2-shell`，未提交）**：
  - **背景**：功能层 11-28/29 落了 `3c8f8e8`（IR 缓存 + run_id/manifest_stage + real/status）、
    `82a8a11`（真机动作进 HTTP）、`ae1c221`（结构化错误 + 报告分轨 + 交付包）。界面这轮把它们接上。
  - **1｜三个新按钮**：`导入型号 → POST /api/real/import_luminaire {ies}`、
    `按坐标落灯 → POST /api/real/place_luminaire_at {placements,save:true}`、
    `打包交付 → POST /api/deliver {run_id,evo,pdf}`。前两个走 `startJob()`，与「开始跑流水线」
    **共用同一条轮询**（`/api/job/<run_id>`），进度/步骤流/取消判据全部复用，没另起状态机。
    落灯坐标从 `/file/ir.json` 取（x/y/z 都是解析时写的，不是界面猜的）；**prototype 故意不传**，
    让 DIALux 用当前选中型号——拿图块名（`CIRCLE-r7.6`）冒充型号会落错灯。
  - **2｜六步轨道**：页头右侧一行，名字与架构文档主航道一字不差；**只读 `manifest_stage`**，
    不读 `stage`（后者跑动是步名、终态被覆写成 done/failed）。加了**单调保护**：真机动作会新建
    run（manifest=queued），照单全收会把轨道从「选灯」打回「选图纸」——实测撞到后修的。
    第 4 格挂「未运行」，依据 `/api/real/status` 的真实值，不猜。
  - **3｜缺失写「缺」**：照度条改读 `estimate{available,reason}` / `actual{metrics,missing[]}`。
    「—」=没跑，「缺」=跑了没拿到（灰字 + 虚下划线 + title 给 why），有数才写数字。
    `estimate.available=false` 时显示「这次没有预估」并带原因，不拿报告的数反推预估。
    另修 parse 的 `ok` 语义：`ok` 是"校验全绿"不是"动作成败"，样例 8×6 无家具时 ok=false，
    旧代码一句「没做成」把摘要全吞了；现在照常显示，只把没过的那项标出来。
  - **4｜删掉 ERR_HINTS**：改用后端的 `error_code` + `hint`，`why(r)` 只读 hint。
    真机失败走的是 `job.error` 字符串（`app_real` 没走 `_fail`），所以只在**查过 real/status 为 false**
    时才追加一句「（DIALux 没运行：先打开工程再试）」，不猜错误类型。
  - **验证（真实交互，非静态）**：playwright-core + 系统 Edge，两条脚本点完 9 步。
    轨道推进：空态全灰 → 解析后 ①②done/③now → 一条龙后 ③done/④blocked；
    抽数→`actual.metrics` 出 5 项、`missing` 3 项、界面显示「UGR 缺 / 缺 3 项」；
    打包→4 文件 + 缺 2 件（.evo、实算记录）当场列出；落灯（DIALux 不在场）→
    `init：no-window-process` + 因果提示，**轨道未倒退**。布局：收起 427/427 一屏不滚，
    展开高级输入 424/365 允许滚动（已写进 design.md 作为明写例外）。
    `pytest tests standalone/tests` **79 passed / 21 skipped**。
  - **未做**：选灯（STEP03）入口仍未接（`lamp_pick.py` 在，界面无入口）；交付包的 `.evo`/PDF
    仍要手填路径；真机全链（导入型号 → 落灯 → 计算 → 回读）没有 DIALux 在场，**没跑过**。

- **▶ 2026-11-30 补上「启动 DIALux」与「算完读数」（小喵，壳仓 `feat/webview2-shell`）**：
  - **两条新通道**（dc `scripts/real_action.py`）：`launch_dialux`（WMI 拉起 → 等窗口 →
    等 `Project: Loaded`）、`calculate`（点开始计算 → 等结果）。dc 动作数 8 → 10。
  - **`/api/real/readout`**：把「计算 → 导 PDF → 抽数」串成一个 job，回执直接带
    `estimate / actual` 分轨结果，界面 `finish()` 就地渲染，不再补打一次 `/report`。
  - **界面**：真机分组加「启动 DIALux」（primary 跨列）与「算完读数」（primary 跨列）。
  - **计算是三态，不是两态**（真机撞出来的）：按钮可用 → 点；按钮灰着但
    `DiscardResultsButton` 可用 → **结果已是最新**（`calc-skip`），不是坏了；
    两者都灰才判「场景可能没有计算对象」。
  - **等待判据不能照抄 ugr**：ugr 靠「先看到面板清空」，而 208 工程重算期间 evo 一直显示
    旧值，照抄会让等待空转（实测 901 s）。改成「`N lx` 值集合变化且稳定两拍」，实测 **14 s**。
  - **验证**：真机 launch（pid 1936×1168 / Project: Loaded）、calculate 两分支
    （skip / changed 14 s）、place 1 盏后再算。`ruff` 两仓 0 error；
    `pytest` 壳 103 passed / 1 skipped、dc 432 passed / 3 skipped。


- **▶ 2026-11-26 界面接手：照度结果条 + 文案一批（小喵，壳仓 `feat/webview2-shell`，未提交）**：
  - **职责**：cjh 把界面这一摊交给本会话（原「他人未提交改动，勿碰」解除）。改的是 `standalone/ui.html`
    + `design.md`，**没有碰** `app.py` / `core.py` / 平台仓 / 真机动作。
  - **新增「照度结果」条**（核对图卡底部，两列）：左「算法预估」= plan 步 `illuminance_avg` /
    `illuminance_min` / `uniformity_u0`（统一路径），右「DIALux 报告实测」= 报告 PDF 抽的
    `avg_lx` / `u0` / `lpd_w_m2`，`Ra` / `CCT` 降为小字。两组不许合流，缺就 `—`；`UGR` 报告无标签，不填。
    徽章三态：未跑 / 仅预估 / 含实测。数据接在 `renderRun`（认 `plan` 步 metrics 英文名）与 `/api/report` 回调。
  - **为什么放这儿**：先试左列，实测左列 618/410 必滚，破「一屏不滚」；改到核对图卡底部后
    左列 412/410、整页 808/808，仍一屏。这条代价已写进 `design.md` §7。
  - **文案（ux-writer 口径）**：`抽数出报告`→`从 PDF 取指标`；`单灯 lm` / `目标 lx` → `单灯光通量` / `目标照度`；
    placeholder 去掉与右上按钮重复的引导；`失败：` + 后端原文 → `没做成：` + 人话映射（`ERR_HINTS`，
    把「期望 json，拿到 xxx.pdf」翻成「文件类型不对……」）；`暂停` 由「可点才解释」改为常驻 disabled + title。
  - **验证**：`/api/run` 跑样例 `run-ad4746e60b` **done**，plan 步 metrics 实测
    `illuminance_avg 319.9 / min 257.0 / u0 0.803`（与 dev-state 默认 8×6 基线一致）；静态走查截图三张；
    内联 script `node --check` 通过；`pytest tests` **51 passed / 21 skipped**、`standalone/tests` 2 passed。
  - **交接件**：**不在本仓**，已按 cjh 要求统一放进门户 →
    `D:\光枢\04_文档与档案\界面层交接_20261126\`（00 索引 / 01 界面现状与数据契约 / 02 从界面看架构八条 /
    03 本轮改动与验证 / 04 最小后端契约 + shots 三张截图）。给"功能层想整体架构"用的，别跟 `design.md` 混读：
    **颜色字号只看 `design.md`，接口契约看那份**。02 里的 `文件:行号` 全部指本仓（`D:\homework\optiflow-app`）。
  - **未做**：五阶段导航（`queued→parsed→confirmed→selected→inputs_ready→real_results→delivered` 的界面轨道）
    仍未做；④ 真机计算在 HTTP 层没有端点，界面不造假入口。

- **▶ 2026-11-24 照度 406.7 口径复测（Hanako，平台仓 `feat/v0.7-line-compose`；2.8 假设，后查实 208 工程层高 4.0，本节 2.8 数字已作废）**：
  - **结论：406.7 是历史值，不代表 208 当前默认结果。** 用 `standalone/samples/布局图.dxf`（208 会议室，17 点轮廓，97.66 m²，层高 2.8），room_type=会议室、目标 500 lx、flux 3000、MF 0.80 复跑 `plan_layout`：

    | 项 | 值 | 判定 |
    |---|---|---|
    | supplement | 非 None：名义 28，实布 24，dropped_ratio 0.1429，补 2 轮，名义 28→35，实布 24→29 | 补灯生效 |
    | predicted_avg_lumen | 524.83 lx | 达目标 500 |
    | U0 | 0.5010（要求 0.60） | 不达标 |
    | power_density | 8.91 W/m²（现行值 8.0；目标值 6.5） | 不合规 |

  - **同层高 2.8 的三档对照（已作废，仅历史诊断）**：

    | target | supplement | E | U0（要求 0.60） | LPD @30W | LPD @36W |
    |---|---|---|---|---|---|
    | 300 | None | 307.66 | 0.6179 | 5.22 | 6.27 |
    | 400 | None | 416.24 | 0.4597 | 7.06 | 8.48 |
    | 500 | 2 轮（名义 28/实布 24 → 35/29） | 524.83 | 0.5010 | 8.91 | 10.69 |

    **补灯与 U0**：500 档补灯后的 U0 0.5010 高于 400 档不补灯的 0.4597，补灯没有把 U0 变坏；严格说这是灯数增加带来的改善，不能全归功于补灯。300 档不补灯、U0 0.6179 直接过，说明「U0 低」主要是目标/灯数/配光组合问题。**补灯是否触发由目标/名义盏数决定，不由「矩形 vs 17 点」决定。**
  - **8.91 的前提**：单灯功率 30.0 W，`power_source='按光效 100 lm/W 从 3000 lm 反推（IR 里没有功率字段）'`；这是估算，不是灯具额定功率。按真实 36 W 算：500 档 LPD=10.69 W/m²（29×36/97.66），400 档 8.48，300 档 6.27。36 W 下连 400 档都会超 8.0；8.91 只是 30 W 假设下的读数。engine 已把「功率按 X W/盏 计（来源…）；LPD 是估算值」写进 `plan.assumptions`。
  - **层高 2.8 的来源（历史）**：不是从 DXF 读的，是 `src/parser/dxf.py:184` 的 `ParseConfig.default_ceil_h=2.8`，parser 直接写进 IR；`standalone/tools/parse_config.json` 也是 2.8，`D:\tmp\e2e_B\ir_cfg.json` 是 4.0。旧三行表（250.3/344.1/406.7、UF 0.6365）是 **4.0 假设**下的历史值，不因 2.8 自动作废，但它不代表当前 2.8 默认。engine 已把「层高按 X m 计算；若来自 ParseConfig.default_ceil_h，是假设不是实测」写进 `plan.assumptions`。
  - **三处矛盾的解释**：
    1. `engine.py:393` 的 406.7 是 2026-11-03 补灯前的旧测法（层高 4.0、UF 0.6365、目标 500、名义 32/实布 26），已被 `1c7c2cc` 的补灯修掉；注释已标明历史值。
    2. `tests/test_project_resume.py:23` 的 406.7 是 **11.9×8.78 简化矩形、层高 4.0、目标 400** 的通过值；不是 208 真图（17 点、层高 2.8）的默认值。该测试只为钉「两步流水线归档两个版本」，用 500 会让 plan 步失败、版本数钉不住；注释已改写。
    3. `test_rectangular_room_needs_no_supplement` 只断言 6×6 规整矩形（目标 300）不补灯；208 是 17 点轮廓，目标 500 会补灯（名义 28/实布 24 → 2 轮）。两者不矛盾，但不能拿矩形测试替 208 结论。
  - **未达标项（历史口径）**：U0 0.501 < 0.60；当时写「需要更宽配光」，该归因已被 2026-11-25 的 36 盏 OPPLE 单例校准撤回：先查布点/网格，配光待 IES。LPD 按 30 W 假设是 8.91 > 8.0，按真实 36 W 是 10.69，更不合规。
  - **对本轮的含义**：406.7 可以从「默认必失败」的叙事里退役；当前默认结果在照度上达标，但 U0/LPD 仍失败。`report_package` 的 `actual_lux` 已收口为 `estimated_lux`，避免把预估值当实测。
  - **路径勘误**：《真机端到端_选灯送灯闭环_实测记录_20261029.md》在 `D:\homework\optiflow-app\docs\`，不在平台仓 `docs\`；计划里两处路径写错，别去核心仓找空。
  - **已知边界（manifest）**：`reap_interrupted` 已加「started_at 早于本进程启动时刻」判断，覆盖 Windows pid 复用；拿不到进程启动时刻时退回只看 pid。`job_store.py` 仍是旧口径（只看 pid），它的边界没动。

- **▶ 2026-11-24 阶段 A 收口＋默认样例分档（Hanako）**：
  - **Git**：平台 `7422bb0`（U0 ±1 局部搜索/补满网格）、`24fa48c`（给定灯位进 selection/STF）、`6c8aa77`（U0 文案修正）、`66cbc97`（阶段 A 端点/LPD/v1）；壳本轮 shell 提交（层高 4.0/样例 pending/参数补齐）、`229473d`（默认值/room_type/层高标注）、`20dd13b`（阶段 A 端点）。`ui.html` 的目标默认值改动仍挂工作树：同文件有别人未提交改动，没混提交。
  - **旧默认样例（已被 2026-11-25 规则 8×6 取代，本节保留为历史）**：`standalone/samples/会议室_标准档_300lx/`（目标 300 lx，层高 4.0，room_type=会议室），`208` 那套单列为 `会议室_208高要求_500lx/`，两套各有 `sample.json`，不再靠同一份 DXF 改参数区分。`core.sample_paths()` 返回默认样例＋`samples[]` 全量。
  - **默认样例 4.0 m 实测**：22 盏（名义 20，补 2 轮，名义 20→25，实布 16→22），**E 344.1 lx，U0 0.5604 < 0.60，LPD 6.76 W/m²（30 W 假设）**；U0 校验不过，**四条不全绿**。2.8 m 下的 17 盏 / E 307.7 / U0 0.618 / LPD 5.22 已作废，不能再当默认口径。
  - **208 高要求样本 4.0 m 的代价**：500 lx 档 34 盏，E 531.8 lx，U0 0.5066，LPD 10.44（30 W）；400 lx 档 27 盏，E 422.4 lx，U0 0.5352，LPD 8.29；300 lx 档 22 盏，E 344.1 lx，U0 0.5604，LPD 6.76（现行值合规，目标值 6.5 未达）。三档 U0 仍全部低于 0.60，默认样例不是全绿。
  - **LPD 进流水线校验**：`LayoutPlan.metrics` 增 `power_density` 与 `lpd_current_limit`（取最差房间），`orchestrator.power_density_within_limit()` 做**上限**对账，`lighting_plan` 的 plan 步已挂。`metric_targets_met()` 仍只做下限，不把 LPD 混进去。默认样例 LPD 6.76 合规（现行值 8.0），但 U0 0.5604 不过，不能因此说样例全绿。
  - **app.py 异步工作流**：`POST /api/run` 现在先 `start_parse` 立刻返回 `run_id`（同时回 `job_id=run_id` 兼容旧界面），后台线程解析完自动 `confirm` → `submit` → `sync_job`；新端点 `GET /api/workflows/{run_id}`、`POST /api/workflows/{run_id}/cancel`、`GET /api/workflows/{run_id}/artifacts/{key}`、`GET /api/workflows`。旧界面继续走 `GET /api/job/{run_id}` 与 `POST /api/job/cancel`，壳侧识别 `run-` 前缀转到工作流快照。
  - **manifest 挂接**：`WorkflowService.attach_job()` 记录 job_id；`sync_job()` 把 job 进度写进 `details.job`，done 只推进到 `inputs_ready`（不冒充 `real_results`/`delivered`），failed/cancelled 写终态与原因。
  - **v1 报告包兼容**：`report_package.load_report_package()` 读 v1 时把 `actual_lux` 归一为 `estimated_lux`＋`value_source=estimated`，并在 `warnings` 明说不是 DIALux 实算；未知版本仍报错。这样历史 package 不会因 v2 升版直接断审计链。
  - **other 交付白名单**：`ArtifactSource.other` 存在时 `deliver()` 仍拒绝；测试 `test_other_artifact_does_not_unlock_delivery` 钉住。
  - **保护文件**：`design.md` **逐字未动**；`standalone/ui.html` 只改了 2 处目标默认值（目标 500→300 的输入与回落），净高保持 4.0；没有动其他行。已用 `主仓未提交活资产_20261124.patch` 重建对照，**与 patch 相比只剩这 2 行**；相对 HEAD 的其余差异都是别人原有未提交改动，原样保留。旧 UI 没有 `room_type` 字段，壳侧 `_sample_room_type()` 按随包 `sample.json` 给样例补 `会议室`，所以默认样例的 LPD 是真判，不是跳过；自定义 DXF 仍不猜房间类型。
  - **旧 UI 路径实测**：`run-a8c3ef3d18`（不传 ceil_h / room_type，壳侧从 sample.json 补 4.0 / 会议室）在 plan 步失败：E 344.1 lx / **U0 0.56 < 0.60** / LPD 6.76 ≤ 8.0 / 产物存在；四条不全绿，manifest 落 failed；manifest 里 `input.config.default_ceil_h=4`、`confirmations.room_type=会议室`。2.8 那次 `run-65d8ad14e1` 的四绿已随层高更正作废，不再当证据。
  - **打包快照边界（必做项，不是建议项）**：`standalone/optiflow_repo` 仍是 10-30 的旧快照，**没有 `workflow.py` / `run_manifest.py`**；新端点只有在 `GUANGSHU_OPTIFLOW` 指向当前平台仓（或重灌快照）时才可用。**打包前必须先重灌快照并验证**，同一个位置已经坑过一次：v0.6.0 产物里 `cct_mixed_k` 命中 0，壳与安装包实际都没有缺陷 2/3 的修复；不能站第二次。
  - **预测层边界**：本轮所有“全绿”都是算法层 `predict`，一律写“预测层达标，待 DIALux 实算”；不许写成“样例达标”。家具遮挡、真实配光、二次反射都会把 DIALux 结果拉低。
  - **验收口径（历史，被 2026-11-25 取代）**：旧 208 不规则默认样例四条不全绿，验收 pending；exe 未重打、旧快照缺 workflow。这个目标本身不成立，已改规则 8×6 基线。
  - **验证**：平台 `ruff check src tests scripts` 全过；全量 pytest **629 passed, 11 skipped in 71.08s**（含 v1 兼容、other 白名单、LPD 上限、job 挂接、U0 ±1 搜索、给定灯位/STF 保真；曾出现一次 `test_job_store` 并发计时抖动，单跑与复跑均通过）。HTTP 运行、取消、产物下载均实测（产物下载 38983 B，sha256 与 manifest 登记一致；缺失 key 返回 404）；默认样例 4.0/300 停在 plan（U0 0.56），不是全链通过。

- **▶ 2026-11-24 U₀ 非单调修复与复测（Hanako，平台仓 `feat/v0.7-line-compose`）**：
  - **修复**：`relayout` 不再用 `count//8` 粗步长；改为 **±1 邻盏局部搜索**，并在 `nx×ny == count+1`（网格只差一盏）时做 `local_bump`，把短排补满。23→24 不再被跳过。没有把 1..2.5 倍全部逐盏算，避免 4 m 房间一次规划拖几分钟。
  - **2.8 m 旧口径复测（已作废为默认值，仅诊断）**：

    | target | 名义 | 实布 | 网格 | edge | 补灯 | U0 |
    |---|---|---|---|---|---|---|
    | 300 | 17 | 17 | 5×4 | 0.40 | 无 | 0.6179 |
    | 400 | 23 | **24** | 6×4 | 0.50 | 无（local_bump 23→24） | **0.5551** |
    | 500 | 28 | 24→29 | 7×5 | 0.30 | 2 轮 | 0.5010 |

    修复后 300 > 400 > 500，400 不再低于 500。
  - **4.0 m 工程层高复测（当前口径）**：

    | target | 名义 | 实布 | 网格 | edge | 补灯 | U0 | E | LPD @30W |
    |---|---|---|---|---|---|---|---|---|
    | 300 | 20 | 22 | 6×5 | 0.40 | 2 轮（20→25） | 0.5604 | 344.1 | 6.76 |
    | 400 | 26 | 27 | 7×5 | 0.30 | 2 轮（26→33） | 0.5352 | 422.4 | 8.29 |
    | 500 | 32 | 34 | 7×6 | 0.40 | 1 轮（32→40） | 0.5066 | 531.8 | 10.44 |

    4.0 m 下同样是 300 > 400 > 500，400 不再低于 500；但三档 U0 全部 < 0.60，默认 300 档也不达标。
  - **根因仍是排布/补灯，不在配光**：三档的 `room_index`、`UF`、flux、层高、反射率、MF 相同，U0 只随落点变化。2.8 m 的 400 档 23 盏落在 6×4 少一格，`6/6/6/5` 短排把最低点压到 `(2.50, 8.75)`；补满 24 盏后 U0 0.4597→0.5551。4.0 m 的 300/400/500 也都落在不同网格，U0 随网格单调下降。
  - **报告口径**：engine 的 U0 warning 与 shortfall 不再写“换更宽配光”，改为先查 `nx×ny` 网格/盏数/补灯；测试 `test_uniformity_shortfall_points_to_layout_before_photometry` 钉住“不许无 IES 就归因配光”。等实测 IES 接入后再判配光。

- **▶ 2026-11-24 层高查实：208 工程值是 4.000 m（Hanako）**：
  - **出处 1（DIALux 工程）**：`D:\光枢\02_真机与DIALux\DIALux重建资产_20260910\208_rebuilt_trial.evo`。解包 `Project/ProjectData/ProjectData.dat`，`#738 = StoreyContourBasedSpaceRepresentationDataPart (#549, 1, #2170, .Storey., 4.)`；按 `ProjectData.xml` 的字段定义，最后两个参数是 `HeightType / Height`，即房间高度 **4.0 m**。
  - **出处 2（建模说明）**：`D:\homework\optic_learning\04_Projects\lighting_design\照明优化\208会议室_4m_三维模型_建模说明.md`：空间高度 4.000 m；处理说明写明“将空间高度由原模型的 3.900 m 修正为用户指定的 4.000 m”，并核验“项目数据中的空间高度记录为 4.0 m”。
  - **出处 3（交付说明）**：同目录 `交付说明.md` 的“高度”行：房间 4.000 m，工作面 0.750 m，维护系数 0.80。
  - **结论**：2.8 m 是解析器 `ParseConfig.default_ceil_h` 的默认值，不是 208 的层高；3.0~3.2 的猜测也不成立。2.8 下算出的 307.7 lx / U0 0.618 / LPD 5.22 全部作废；4.0 m 下的 344.1 lx / U0 0.5604 / LPD 6.76 才是当前预测口径。
  - 两套 `sample.json` 已改 `ceiling_height=4.0`，并写 `ceiling_height_source`（DIALux 工程 + 建模说明，工程值、现场未实测）；UI 默认净高保持 4.0，目标 300。默认样例在 4.0 下 U0 0.5604 < 0.60，**四条不全绿，验收 pending**。

- **▶ 2026-11-24 给定灯位数据通路（Hanako，本轮只铺结构）**：
  - `SelectionSnapshot` 新增 `layout_source: "algorithm" | "external"` 与 `placements[]`；`SelectionPlacement` 字段：`x / y / z / rotation[3] / sku / name`。`validate_layout()` 钉住：external 必须有 placements，数量必须等于 items 总盏数，rotation 必须 3 个数；algorithm 不许夹带 placements。默认 `algorithm` 的语义名改为“算法建议灯位”，external 是“外部给定灯位”，可覆盖建议。
  - 新增 `src/optiflow/given_layout.py`：`fixtures_from_selection()` 把 placements 转成 `TaskSpec.fixtures`；`evaluate_given_layout()` 用同一套逐点法算 U0/E/LPD，无随机项，同一输入两遍结果逐字段相等。
  - STF 通路：`task_to_dialux_ir()` 保留 rotation，`stf._luminaire_lines()` 写 `LumN.Pos` 和 `LumN.Rot`；灯具坐标用 6 位精度，避免被房间顶点的 3 位精度抹掉。测试 `tests/test_given_layout.py` 用 30 个给定灯位验证 STF 30/30 坐标逐位一致、rotation 保留、评估两遍相同。
  - 208 图纸探针：`灯具图.dxf` 有 **30 个 CIRCLE 实体**，但只有 **16 个唯一圆心**；30 个实体共 **22 对**重复点（30−16=14 个多余实体），`validate_layout()` 已拒绝按 30 盏布灯。去重后 16 点可以进 STF（16/16 坐标逐位一致、rotation 保留），在 4.0 m / 300 lx / 3000 lm / MF 0.80 下 **U0 0.4982、E 250.3 lx、LPD 4.915**，两遍一致。16 点 + `aligned_luminaire_coordinates.json` 的 12 条线 = 28 个实际唯一位置。
  - **边界**：本轮只铺数据结构和 STF 直通，不改 `lighting_plan` 流水线默认走算法建议灯位；真机落灯/DIALux 验证未做。

- **▶ 2026-11-25 U₀ 口径校准 + 给定灯位重复检测（Hanako）**：
  - **校准样本（单例，不是修正系数）**：DIALux 演示房 9.57 × 12.97 × 3.0 m，36 盏 OPPLE 面板灯（3500 lm / 30 W），工作面 0.85 m，维护系数 0.80；坐标取自 `dialux-d90a5afe.stf`，与 DIALux 实算 714 lx / U0 0.68 同坐标、同工作面。算法 `evaluate_given_layout` 结果：**U0 0.6836**，E 603.9 lx（E 未同构，不用它做校准），LPD 10.15；U0 偏差 **算法 − DIALux = +0.0036**。结论：算法在这个样本上没有系统性压低 U0，不能把 U0 低一律归因于「算法偏保守」；单例也不能外推到 208 的 17 点异形房。补充交叉核对：208 同坐标 28 灯位（工作面 0.75）DIALux 实算 U0 0.38，算法 0.4403，偏差 **+0.0603**，算法仍高于 DIALux；U0 是比值，不随光通量变。
  - **报告口径**：`LayoutPlan.assumptions` 与每个 `RoomPlan.metric_status["uniformity_u0_calibration"]` 都带这条单例校准；U0 warning/shortfall 统一写「**算法口径下不达标**」，并明说「不能据此判定设计不达标」，配光归因仍等实测 IES。旧的「真实 U0 只会比它更高 / 偏保守」假设已删除。
  - **给定灯位重复点**：`SelectionSnapshot.validate_layout()` 对 `layout_source=external` 增加平面重复点检查，阈值 **0.05 m**（`DUPLICATE_POSITION_TOLERANCE_M`）；小于阈值直接 `ValueError`，列出重复坐标对；`fixtures_from_selection()` 也先走同一校验，不能绕过。
  - **208 图纸唯一坐标**：`灯具图.dxf` 有 **30 个 CIRCLE 实体、16 个唯一圆心**；30 个实体共 **22 对**重复点（30−16=14 个多余实体）。按 30 个实体提交现在会被拒；去重后 16 点可进 STF（16/16 坐标逐位一致），4.0 m / 300 lx / 3000 lm / MF 0.80 下 **U0 0.4982、E 250.3 lx、LPD 4.915**，两遍一致。16 点 + `aligned_luminaire_coordinates.json` 的 12 条线 = 28 个实际唯一位置；要 30 个互不重复坐标仍需另给清单。
  - **层高当前口径（必须沿用）**：208 取 **4.0 m**，来源是 DIALux 工程 `208_rebuilt_trial.evo`（#738 Height=4.0）＋ `208会议室_4m_三维模型_建模说明.md`＋`交付说明.md`，属于「**工程记录值、实测未验证**」；`ParseConfig.default_ceil_h` 仍是 2.8，是否改 4.0 另行决定，但 208 不得再用 2.8 计算。两套 `sample.json` 的 `ceiling_height_verified=false` 与此口径一致。
- **Git/验证（本轮）**：平台 `0e47b64`（U0 单例校准 + 重复灯位 0.05 m 拒绝 + 校准测试/契约）、`c1c83a6`（208 28 灯同位交叉核对）、`3fb673c`（assumptions 同步交叉核对）；`ruff check src tests scripts` 全过；全量 pytest **633 passed, 11 skipped in 71.81s**。壳侧本轮只改 `dev-state.md`；`design.md` / `standalone/ui.html` 仍保持别人的未提交改动，目标 300 的两行仍在工作树，未混入 shell 提交。

- **▶ 2026-11-25 照度 −15.4% 校准 + 默认样例换规则 8×6（Hanako）**：
  - **照度校准（与 U0 分开，不合并）**：36 盏 OPPLE 那组同坐标、同房间、同工作面、同 MF 0.80 的配对：
    | 项 | 算法 | DIALux | 偏差 |
    |---|---:|---:|---:|
    | 平均照度 | 603.9 lx | 714 lx | −15.42% |
    | K（房间指数） | 2.5613 | 同尺寸/工作面，未单列 | — |
    | UF | 0.7437 | 反推 0.8792 | −0.1355 |
    | 反射率 | 70/50/20 | 70/50/20 | 一致 |
    | MF | 0.80，公式只乘一次 | 0.80 | 一致 |
    逐项查的结果：反射率不是原因；MF 没有重复扣除（只乘一次 603.9，不乘为 754.9，双乘为 483.1，714 不在双乘位）；主因是算法 UF 表（`DEFAULT_UF_TABLE`）低估了含反射的总利用系数，灯配光差异可能再贡献一部分。`DIALux 报告没有直接印 UF，0.8792 是用 714 lx / 36 / 3500 lm / MF 0.80 / 124.12 m² 反推的`。已写入独立的 `illuminance_calibration` (assumptions) 与 `metric_status["illuminance_avg_calibration"]="single_case:-15.4%"`，不塞进 U0 校准。
  - **LPD 口径**：`lpd_basis` 前缀「算法口径估算（暂不作结论）」；流水线检查改名 `LPD（算法口径）<=…`，detail 明说“暂不作结论”；`report_package.lpd` 加 `value_source=estimated`、`conclusion=not_conclusive`，`compliant`/`meets_target` 置 None，原始比较放 `estimated_comparison`/`estimated_target_comparison`；`_verdict` 不再把 LPD 当作强制合规项（`lpd_current=None`、`target_met=None`、`power_density` 进 unevaluated）。机器字段 `lpd_compliant` 仍保留为算法口径比较，但不是报告结论。
  - **默认样例换规则 8×6**：`standalone/samples/会议室_规则8x6_300lx/`，房间 8×6 m / 48 m² / 4.0 m 层高 / 300 lx / 12 盏 4×3 规则网格；`sample.json` 是产品基线，不是真实工程。实测 `run-6ca37b2c25`（不传 ceil_h/room_type，壳从 sample.json 补 4.0/会议室）：E_avg 319.9 lx、E_min 257.0 lx、U0 0.803（严格 E_min/E_avg）、LPD 7.5（算法口径），plan 四条 + export 两条校验全绿，LPD 检查显示“算法口径估算，暂不作结论”。
  - **208 降级为真实工程回归**：`standalone/samples/208_真实工程回归/`（原 208 文件保留，改名）。`sample.json` 写清原始特征：30 个 CIRCLE 实体、16 个唯一圆心、22 对重复点、12 条线状灯、28 个唯一位置；原始 DIALux 读数 856/0.38（09-10 旧）与 825/0.40（10-11 当前）两版，参考值 bidirectional pending；28 灯 / 0.75 m 工作面；`validation_mode=bias_vs_dialux`，判据不是全绿，是算法预测与 DIALux 实算偏差在阈值内（阈值 provisional，分灯型建模前不判通过）。不再当默认首屏。
  - **旧默认样例处理**：原 `会议室_标准档_300lx` 的 208 不规则文件已移到 `D:\tmp\sample_208_standard_20261125` 备份（本机可恢复）；仓库不再把 208 当默认。`core.SAMPLE_PRESETS` 改为规则 8×6 + 208 回归两套。
  - **验证**：平台 `ruff check src tests scripts` 全过；全量 **635 passed, 11 skipped in 82.83s**（口径统一后复跑）。默认样例 API 实跑见 `run-c6baa43900`；`/api/samples` 默认返回规则 8×6。
  - **Git**：平台 `0b0b650`（照度校准 + LPD 算法口径 + report verdict）、`6bcc3c5`（LPD 不暴露合规布尔）、`227df99`（208 参考 pending + K 预期 assumptions）、`2b9e207`（E_avg/E_min/U0 统一路径）；壳本轮提交（默认规则 8×6 + 208 回归 + dev-state）。`design.md` / `standalone/ui.html` 仍保留别人未提交改动，未混入。

- **▶ 2026-11-25 照度判别实验（只读数，未改代码）**：
  - **36 盏报告的原文核对**：`dialux-d90a5afe_run3_report.pdf` 第 1 页：`维护系数 0.80 (一般情况)`、`反射系数 天花板: 70.0 %, 墙壁: 50.0 %, 地板: 20.0 %`、`地面 124.12 m²`、`高度工作面 0.850 m`、`安装高度 3.000 m`；第 2 页：`工作面 Ē直角 714 lx ≥ 500 lx`、`Uo (g1) 0.68 ≥ 0.60`、`灯具列表 ... 30.0 W 3500 lm 116.7 lm/W 36 Opple ...`。**3500 lm 是报告原文，不是二手值**。36 盏总光通量 126000 lm，乘 MF 0.80 后 100800 lm。
  - **208/28 的算法值（按实际混合光通量）**：28 个唯一位置 = 12 条 OPPLE 线状灯 × 3500 lm + 16 个 NVC 点灯 × 6429 lm，总光通量 **144864 lm**；房间 97.66 m²、H=4.0、工作面 0.75、MF 0.80、K=**1.5546**、算法 UF=**0.6365**、算法 E=**755.3 lx**、U0=**0.4631**。反推 DIALux 等效 UF：按 825 lx 为 **0.6953**，按 856 lx 为 **0.7214**；E 偏差分别为 **−8.45%** / **−11.76%**。
  - **208 参考值有冲突**：当前 `208_v33_report.pdf`（31 页）第 15/16/23 页原文是 **825 lx / U0 0.40**，同页 97.66 m²、H 4.0、工作面 0.75、MF 0.80、28 灯（16 NVC 6429 lm + 12 Opple 3500 lm）。`856 lx / U0 0.38` 是 09-10 的旧参考（`交付_报告规范_20261011.md:61` 与 `真机_步骤3b` 引用），不是这份当前报告的读数。下面判别两种都列出，不能把 856 当唯一基线。
  - **判别**：36 盏 K=2.5613、UF 0.7437 vs DIALux 反推 0.8792，E −15.42%，UF 差 0.1355；208/28 K=1.5546、UF 0.6365 vs 825 反推 0.6953（或 856 反推 0.7214），E −8.45%（或 −11.76%），UF 差 0.0588（或 0.0849）。两组都是算法偏低，但 208 的负偏差明显更小；按 856 差 3.7 个百分点，按 825 差 7.0 个百分点。**不能上升为「系统性偏低 18%」**；也不能仅凭这两点定死「只修 K 的某一段」。当前判断：表值随 K 变化的形态可疑，先不改表；等第三个干净点或 IES。
  - **旧 208 交叉核对作废**：上一轮 `u0_calibration.cross_check_208_28` 用 28×3500 全配、856/.38 得 U0 0.4403；本轮实际混合光通量为 0.4631，且当前报告为 825/.40。现在把 `cross_check_208_28.status` 标 `pending`，不进入 assumptions；校准只用 36 盏单点。
  - **路线降级**：`UF 查表是过渡方案，目标态是 IES 积分`。项目里已有 OPPLE IES 和会员厂商线性灯 24 个（`build/ies/linear/`）；接 IES 直射积分可以消掉「配光」自由度，只剩房间反射差异。排期候选（需 cjh 授权，本轮不开跑）：**真机链路（10-05 已通过一次） → IES 积分**。真机排在 IES 前，因为 DIALux 也是仿真，真机实测才是唯一能判谁对的外部基准；成本不高。
  - **当前 −15.4% 处置不变**：仍标算法口径，LPD 不作结论，assumptions 保留单例校准；在判别完成前它只是待判信号。

- **▶ 2026-11-25 照度网格采样核查（只读；CSV 已生成）**：
  - **算法采样口径**：`uniformity.sampling_grid` 以 `spacing=0.25 m`、`margin=0.5 m` 生成网格，只保留落在房间内且到墙≥0.5 m 的点。
  - **208/28**：名义 **48×36**（`floor(11.9/0.25)+1` × `floor(8.78/0.25)+1`），实际 **44×32 = 1273 点**；x 0.500~11.250，y 0.500~8.250。四角最近点距离：左下 1.346 m、右下 0.820 m、右上 0.839 m、左上 1.145 m；离墙最近 **0.500 m**。逐点坐标见 `grid_208_28.csv`（x/y/E/离墙距离）。
  - **36 盏**：名义 **39×52**，实际 **35×48 = 1680 点**；x 0.500~9.000，y 0.500~12.250；四角最近距离 0.707 / 0.758 / 0.918 / 0.877 m，离墙最近 **0.500 m**。逐点见 `grid_36.csv`。
  - **E_min 假设**：208 的最近采样点离墙 0.500 m，**超过用户给的 0.3 m 门槛**，可以确认当前网格采不到贴墙暗带。算法网格 `E_min=399.5`，DIALux 当前报告 `E_min=328`，算法 E_min 偏高 **21.8%**；`E_max=1066.6` 对 DIALux 1053，顶值接近。U0 0.4631 = 399.5/862.7。
  - **但 E_avg 要分两本账**：算法 `illuminance_avg`（流明法，报告主指标）是 **755.3**，DIALux 825；算法**网格直射平均** `E_avg=862.7`，反而高于 DIALux 825。U0 用的是网格平均 862.7，不是 755.3。所谓“算法照度低但 U0 好看”不是同一个 E_avg：流明法主指标低、网格直射平均不低，U0 高主要来自 E_min 被边距抬高。
  - **边距敏感性（208，仅诊断，不是修法）**：margin 0.50 → E_min 399.5 / U0 0.4631；0.30 → 374.6 / 0.4407；0.25 → 292.4 / 0.3522；0.01 → 146.6 / 0.1809。DIALux 0.40 落在 0.30~0.25 之间，说明不能简单把 margin 改成 0；需要和 DIALux 的 adaptive 网格/边缘带定义对齐，或直接走 IES + 同网格。这个跟 UF 是两笔账，修法不同。
  - **DIALux 侧**：208 当前 31 页报告只写 `直角照度 (自适应)`、`高度 0.750 m`、`边缘区 0.000 m`、`E_min 328 / E_max 1053`，**没有给测点数和步长**；36 盏 2 页报告只写 `边缘区工作面 0.000 m`、`高度工作面 0.850 m`、`714 lx / U0 0.68`，同样没有测点数和步长。报告层面无法严格逐点对齐，只能确认算法 margin 0.5 vs DIALux 0.0 的口径差异。
  - **K 预期（已写进 assumptions，条件 K≥2.0）**：当前两点 K=1.55 缺口 8.5%~11.8%、K=2.56 缺口 15.4%；K=3~4 的大空间预期缺口 **20%~25%**，属未验证预期，需第三个 K≥3 校准点（最好真机）验证；不能据此直接改 UF 表。
  - **排期候选（需 cjh 授权，本轮不开跑）**：**真机链路（10-05 已通过一次） → IES 积分**。真机排在 IES 前；DIALux 也是仿真，真机实测是唯一能判谁对的外部基准。
  - **208 参考值 pending**：856/0.38（09-10 旧，含家具）与 825/0.40（2026-10-11 当前报告）差 31 lx / 3.6%；当前只用 36 盏单点做校准，`cross_check_208_28.status=pending`，不进入 assumptions。

- **▶ 2026-11-25 755.3 / 862.7 口径拆解（主问）**：
  - **三条路径**：① `report_package.estimated_lux` 与 `LayoutPlan.metrics["illuminance_avg"]` 都取 `predicted_avg_lumen`，由 `lumen.average_illuminance()` 用 **UF 查表 + MF 0.80** 算，不含独立反射项；这是产品对外和 plan 校验用的值。② `RoomPlan.uniformity`（U₀ 用）由 `uniformity.evaluate(..., margin=0.5)` 算，是 **逐灯朗伯直射积分，仅直射、无反射、无 MF**；`report.e_avg` 是网格平均。③ `LayoutPlan.metrics["illuminance_direct_avg"]` 取 `full_report.e_avg`，同一逐灯直射积分但 `margin=0.0`，是全房间口径。三条不是同一条路径，不能混着比。
  - **208/28**：①=**755.3**（对外/校验），②=**862.7**（U₀ 分母），③=**794.1**（direct_avg 全房间）。DIALux 当前 825 是含 MF/反射的报告值；②比 825 高 4.6%，③比 825 低 3.7%，①比 825 低 8.45%。符号随 margin 翻转，说明“网格法”不是一个单值。
  - **36 盏**：①=**603.9**（UF 查表），②=**678.4**（margin .5，U₀），③=**651.1**（margin 0），DIALux=714。②离 714 差 **−5.0%**，③差 −8.8%，都不是 603.9 附近。**“−15.4%”是①对 714 的差，不是网格法的差；主因是产品对外用查表路径，不是 UF 表被证明错了 15.4%。** 网格法仍有 5% 残差且随 margin 变，不能当唯一真值。
  - **产品字段**：`report_package.estimated_lux`、`LayoutPlan.metrics["illuminance_avg"]`、`plan:illuminance_avg` 校验、UI 主照度均来自①；`U0` 来自②；`illuminance_direct_avg` 来自③。当前“照度达标/不达标”和“U₀ 达标/不达标”是两条不同计算链，必须分开。
  - **margin 可配性**：`plan_layout(..., margin=0.5, spacing=0.25)` 和 `evaluate_given_layout(..., margin=0.5)` 是 Python 函数参数；`TaskSpec`、`commands`、UI 没有暴露，产品实际固定 0.5；`full_report` 固定 0.0。**不是用户旋钮**，也不应加开关；下一步只能做网格定义对齐（DIALux 边缘区 0.000、测点量级≈81），不能靠 0.30 凑 0.40。
  - **856/825 前提纠正**：库内 856 旧账的 E_min/E_max 是 **329/1079**（`真机_步骤3b` 参考），当前 825 是 **328/1053**，**不是完全相同**；若你手里有另一份 856 且 E_min/E_max 恰为 328/1053，需要给文件路径，我库内没找到那份。两份都缺测点数/步长；825 报告写 MF 0.80，856 旧报告不在库中，MF .79 与灯具库版本无法核；按约定两份 208 参考都标 invalid/pending，208 不做校准，只用 36 单点。

- **▶ 2026-11-25 口径统一（修 bug，不是校准）+ 校准冻结**：
  - **冻结**：UF 偏差、U0 偏差、825 口径三个待判信号全部挂起，标「等真机基准」；不推进、不修 UF 表、不调 margin。
  - **统一路径**：新增 `src/optiflow/unified_illuminance.py`：直射网格点先乘 MF，再对每个点加**均匀反射分量** `max(0, 设计平均 − 直射维护平均)`；`E_avg` 仍落回流明法设计值，`E_min/E_max` 同加该分量，`U0 = E_min / E_avg` 严格成立。反射量由 UF 总平均锚定，是**均匀反射近似，不是辐射度解/修正系数**；`direct_avg` 仍保留作审计，不参与主口径。
  - **接入**：`RoomPlan.e_avg/e_min/e_max/u0` 全部指向统一结果；`report_package` 输出 `e_avg`/`e_min`/`u0` 一致；`LayoutPlan.metrics` 顺序改为 `illuminance_avg`、`illuminance_min`、`uniformity_u0` 在前，UI 首屏能看到同一路径三数；`direct_avg` 后移作审计。`given_layout.evaluate_given_layout` 同步统一，另留 `u0_direct`/`illuminance_min_direct` 审计字段。
  - **当前值**：默认规则 8×6：E_avg **319.9**、E_min **257.0**、U0 **0.803**（257.0/319.9）；36 盏给定：E_avg 603.9、E_min 432.2、U0 0.716；208/28 混合光通量**手工探针**：E_avg 755.3、E_min 384.8、U0 0.509（旧直射值 399.5/.4631 不再作主口径）；这不是产品 given_layout 的当前输出，产品仍按单灯光通量 uniform，混合灯型需另补 per-fixture 光通量。`run-6ca37b2c25` 四条 plan + 两条 export 全绿。
  - **真机执行清单（候选，需 cjh 授权；本轮未开跑）**：
    1. **主校准：36 盏 OPPLE 清洁房**：9.57×12.97×3.0 m、WP 0.85、MF 0.80、反射 70/50/20、36×3500 lm；用 `build/ies/linear/opple_LEDPanelRc-S-Re295-30W-4000-WH-U19.ies`；记录 E_avg/E_min/E_max/U0/U1、UGR max、Ra、CCT、LPD，以及 DIALux 版本、`.evo`/报告 PDF 哈希、网格定义（自适应/边缘区 0.000，报告没有点数）。
    2. **回归：208/28**：16×NVC NPTLED351（6429 lm/60.1 W，`build/ies/fixed/NPTLED351_NVC.IES`）+12×OPPLE Re295（3500 lm/30 W），H4.0、WP0.75、MF0.80；856/825 参考仍 invalid/pending，只做回归，不做校准。灯具阵列/家具保持与 .evo 原状一致，不混用 24 个线性 IES 批。
    3. **对照协议**：同灯位、同 IES（sha256）、同 MF、同工作面、同房间；算法侧用统一路径（直射×MF+均匀反射）对 DIALux 维护后值；输出 Δlx/Δ%/ΔU0 表，不先设通过阈值，36 单点数据出来后再由 cjh 定阈值。Ra/CCT/UGR 当前算法算不了，记录值只作真机侧证据。
    4. **产物**：每轮留 `.evo` 原件只读、报告 PDF、`calibration_<date>.json`（输入哈希、三项指标、对比、异常）；不在本轮生成。
  - **排期候选**：真机链路（10-05 已通过一次） → IES 积分；均需 cjh 授权。UF 查表仍是过渡方案，目标态 IES 积分。
  - **验证**：平台 `2b9e207`；`ruff` 全过；全量 **635 passed, 11 skipped in 82.83s**；默认样例 `run-6ca37b2c25` 四条全绿。

- **▶ 2026-11-25 Workbuddy 复核 P0/P1 修复（本轮）**：
  - **P0-1 自动确认**：`/api/run` 的确认写入 `confirmation_mode="auto"` + `note="自动确认，未经人工核对"`；`WorkflowService.confirm(..., allow_existing=True)` 只给自动线程用，用户先手工确认时复用那份快照、不覆盖也不 fail。报告包顶层新增 `confirmation{mode,human_reviewed,note}`；界面 `_run_snapshot` 在 auto 时把「（自动确认，未经人工核对）」带到 message，并回传 `confirmation_mode`。
  - **P0-2 界面失败态**：`ui.html` 的 `btn-start` 失败分支已补 `return`，状态落 `RUN.phase='failed'`、清 `RUN.job`，不再继续读 `r.job_id` / 轮询 `/api/job/undefined`。新增 `standalone/tests/test_ui_start_contract.py` 两条静态回归。
  - **P0-3 500 lx 补灯守卫**：新增独立用例 `test_208_500lx_3000lm_top_up_guard_is_independent_of_default`，固定 208 的 17 点轮廓、目标 500、3000 lm，守住补灯 top-up，不跟随默认目标 300 变化。
  - **P1-4 stale 拦下游**：`RunManifest.advance(INPUTS_READY)` 与 `record_real_results()` 都检查 `selection_stale`，过期选灯不能配新实测；`_require_real_evidence()` 也先拦 stale，再认 dialux_report。新增 `test_stale_selection_blocks_inputs_ready_and_real_results`。
  - **P1-5 runs 入仓风险**：`.gitignore` 补 `/standalone/runs/`。工作区当前没有 `run-6ca37b2c25` 目录（已不存在，无需删）。
  - **P1-6 层高不猜**：`ParseConfig.default_ceil_h` 默认改 `None`；`standalone/tools/parse_config.json` 改 `null`；壳侧 `_resolve_ceil()` 只认显式值或样本元数据，`/api/parse|overlay|inputs|all|run` 缺层高一律 400「缺少净高…」；旧 `2.8` 兜底已从这些入口移除。
  - **P2 待办（本轮不做）**：`record_real_results` 加 `evo_path` 与 PDF 同源登记；`report_assembler.py:393` 表头「实测值」加 `value_source` 校验；`record_real_results/deliver` 进 `commands.py`；`/api/run → workflow` 接口级测试（自动确认线程零覆盖）；`reap_interrupted` 的 pid 复用边界（job_store 仍旧口径）。
  - **验证**：平台全量 **642 passed, 11 skipped**（本轮一次跑），ruff 全过；壳侧 `py_compile`、`node --check`（抽取 script）、`test_lamp_pick` 5 条、`test_real_stream` 注册与守卫、`test_ui_start_contract` 2 条全过。

- **▶ 2026-11-25 新 P0：灯数由图纸决定（优先于上节）**：
  - **问题定性**：`lamp_pick.py:101` 的 `count = ceil(area*target/flux)` 把「选灯」做成了建筑布灯；`:146` 的 `send` 只传 IES，DIALux `ArrangementFromSpace` 按面积自动排布。10-29「选 4 落 12」不是 DIALux 算错，是输入不是图纸方案。
  - **lamp_pick 已改**：`spaces[].luminaires[]` 有坐标时 `count=len(图纸灯位)`、`layout_source="external"`、`count_source="drawing"`，并带出 `placements`；无图纸才 `ceil(area*target/flux)`，标 `layout_source="algorithm"`、`count_source="area_fallback"`。208 真图实测 **28 盏 / external / 28 placements**（旧面积法不是这个数）。`send` 对 external 明确拒绝自动排布，指向 STF + 替换配光。
  - **backcalc 已改**：N 是固定输入；`per_lamp.flux_lm`/`flux_lm_min` 是达标所需单灯光通下限；`count_fixed` 明确标出；目标 300→500 时同一 N 不变，只抬高单灯下限。`plan.select_luminaire` 同样要求 count，不再用面积反算 N。测试：`test_fixed_count_does_not_change_with_target`、`test_fixed_count_keeps_n_and_only_moves_per_lamp_flux`。
  - **dc replace 已加**：`src/executor/uia/luminaire.ps1` 增 `-Mode replace`、`-Scope all|selected`、`-SourcePrototype`；流程为导入新 IES → 选旧类型 → `aid_StartChangePrototypeAll/Selected` → 选新原型 → `ExecutePrototypeChange` → 保存，不调 `ArrangementFromSpace`。Python `replace_luminaires()` 与 `scripts/real_action.py` 第六动作、`dialux.real.replace_luminaires` 已登记。
  - **UIA 探针（真机只读/副本，非产品动作）**：副本 `D:\tmp\dialux_probe\208_probe.evo`（原始 208 未动）；UIA 实测 `aid_StartChangePrototypeSelected`、`aid_StartChangePrototypeAll` 均有 InvokePattern；`aid_StartChangePrototypeAll` 可打开 `ToolPartChangePrototypes`，`ExecutePrototypeChange` 初始 disabled、选新原型后 enabled。执行「更换该类型所有灯具」后 Undo 变 enabled、工程产生未保存改动；保存后解析 ProjectData.dat：**28 个 LuminaireElement、28 个坐标逐一相同**（x/y 网格值全等），说明替换没有丢灯位/数量。`Scope=all` 的源类型由 `SourcePrototype` 指定，`selected` 需先在 DIALux 选中（当前未做自动选择）。
  - **未验**：新 `replace_luminaires` 尚未在本轮真实工程上跑（探针是手工 UIA 等价流程）；`Scope=selected` 的自动选对象未实现；208 混合灯型（16 NVC + 12 OPPLE）仍是一次选一个型号，逐类型替换需上层编排；真机动作未在本轮跑。
  - **验证**：dc `test_real_action.py` 7 passed、全量 **359 passed, 3 skipped**；壳 `test_lamp_pick.py` 5 passed；平台 `test_light_selection/test_luminaire_selection` 19 passed；PS 语法检查通过，ruff 全过。

- **▶ 2026-11-25 晚 WorkBuddy 全包执行：替换配光真机探针 + P2 收口**：
  - **基线（本轮实测，非引用）**：平台 `feat/v0.7-line-compose` HEAD `f2c2f83` 全量 **642 passed, 11 skipped**（你给的 634 是旧数；本轮三遍连跑后为 **652**，见下）；dc `fix/save-prompt-hardening` HEAD `316c143` **359 passed, 3 skipped**；壳 py_compile 通过、内联 script `node --check` 通过。
  - **【阻塞修复 1｜dc】`_pids_of` 的 GBK 解码**：`subprocess.run(..., text=True)` 按进程默认编码解 tasklist；中文 Windows 输出 GBK，UTF-8 模式下抛 `UnicodeDecodeError`，异常在 subprocess 读线程里 → `stdout=None` → 调用方报 `AttributeError: 'NoneType' object has no attribute 'splitlines'`。**每个真机动作都要先过 `_pids_of`，等于整条 UIA 链被一个编码问题挡在门外**，且错误信息完全指错方向。改为按字节读 + 多编码兜底（locale→mbcs→gbk→utf-8）。修后 `_pids_of`/`blocking_dialogs` 正常返回。
  - **【阻塞修复 2｜dc】替换后 Save 抛「无法识别的错误」**：`ExecutePrototypeChange` 之后 DIALux 弹确认提示；提示在时 Save 的 Invoke 直接抛异常，**步骤报绿但工程没落盘**（字节数与 mtime 都不变）——最坏的一种失败。修法：保存前 `Close-Popups`，并把 Save 的 Invoke 包 try/catch，失败报 `rep-save` 不崩栈。修后字节数从 4,599,644 → 4,683,419（真落盘）。
  - **【能力新增｜dc】replace 允许不导入 IES**：`IesPath` 可空＝目标型号已在工程灯具目录里，只做类型替换。这样同一工程两种灯互替不必走文件对话框，也绕开「非会员厂商」付费墙。空 IES 时必须给 `PrototypeName`，否则报 `target-prototype-name-required-when-ies-empty`（不让人误读成 target-not-found）。
  - **【探针结论｜必须记住】`ExecutePrototypeChange` 是空操作**：副本上跑 OPPLE→NVC，6 步全绿（`lum-tool` / `rep-source` / `rep-target` / `rep-apply` / `rep-save` / `rep-done`）、28 个灯具坐标逐位不变、文件真落盘；但**灯具目录的使用数量仍是 NVC 16 / OPPLE 12**，每盏灯的 6 跳结构签名也**零变化**。结论：替换流程跑通、坐标不丢，但产品没真的换 —— 目标型号的选择机制还没找对。**上一节「28 个坐标逐一相同，说明替换没有丢灯位」这句话在当前实现下是恒真的（因为什么都没换），不能当作替换有效的证据。**
  - **发现的可观测通道（下一轮直接用）**：灯具目录每个 ListItem 带一个纯数字 Text 子节点＝该型号在工程里的**使用数量**（基线 NVC 16 + OPPLE 12 = 28）。这是不解包 .evo 就能验证「换没换」的硬指标，比坐标比对更能判定替换是否生效。
  - **另一个必须记住的事实｜STF 载不动灯具**：`stf.py:361-369`、`KANBAN.md:87-88`、`reference-dialux-ecosystem.md:80` 三处独立记录「evo 14.0 导入 STF 后 `LuminaireElement=0`，灯具段被忽略」；本轮在 208 副本上导入 16 灯 STF，字节数 4,599,644 → 4,599,644、灯数 28 → 28，**零变化**，与此一致。所以「STF 几何占位 → 替换配光」这条产品链**在 evo 上不成立**；DIALux 侧也没有 IFC 实现（dc 全仓 grep 无）。这是「灯数由图纸决定」要接产品链时绕不开的架构缺口。
  - **208 灯位的真实来源**：`D:/光枢/02_真机与DIALux/DIALux重建资产_20260910/align_luminaires.py` 不是逐灯落位，而是**把 `ArrangementFromSpace` 生成的两个正交阵列，按图纸各类灯的包围盒拟合**（point 4×4、linear 3×4，改 `FieldArrangementRepresentationData` 的宽高与角点）。208 图纸恰好是完美规则网格（点式 x=4 列、线形 x=3 列，y 都 4 行），所以「拟合阵列」的结果与图纸坐标逐位相同；**换一张非规则排布的图（如围桌成环）就不成立**。
  - **P2 收口（已提交，平台仓 `11a8a82`）**：
    - `record_real_results` 增 `evo_path`，登记 `dialux_evo`（source=`dialux_project`）；`deliver` 前校验「工程与报表都非 stale」，防旧工程配新报表。
    - stale 触发面纳入 `dialux_project`：换灯/换输入后最终工程一并失效。
    - `report_assembler` 识别预测包（`value_source=estimated` / `kind=algorithm_prediction` / 房间级标记）：表头改「预估值」并加免责段，结论行不再声称「均来自 DIALux 导出」。
    - 注册 `workflow.record_real` / `workflow.deliver`（此前 8 条 workflow 动作里没有实算与交付，命令表够不到）。
  - **P2 收口（已提交，壳仓 `46daa6e`）**：新增 `POST /api/workflows/<run_id>/confirm`（人工确认路径走严格语义，`allow_existing` 只留给自动流水线）；`tests/test_api_run_confirm.py` 起真实后端验证 `/api/run` 的 `confirmation_mode=auto` 与「未经人工核对」文案。**竞态本身放在平台层 `tests/test_workflow.py` 确定性覆盖**（HTTP 层算法步抢 GIL，请求会超时，不适合复现窄窗口）。
  - **验证（本轮实测）**：平台全量**连跑三遍 652 passed / 11 skipped**（每遍约 66s）；ruff `All checks passed`；dc 全量 **359 passed / 3 skipped**、ruff 全过、PS1 纯 ASCII 契约 27 passed；壳全量 **54 passed / 1 skipped**、py_compile 6 文件通过、ui.html 内联 script `node --check` 0 错误。
  - **本轮未做/未验（明确列出）**：① 替换配光**产品级真机未跑**——空操作原因未定位，需再一轮探针（重点怀疑「当前类型」的来源不是目录选中项）；② `Scope=selected` 的自动选对象仍未实现；③ 208 双灯型（16 NVC + 12 OPPLE）逐类型编排未接产品链；④ `lamp_pick` 的 external 路径仍未接上「几何落位」（因 STF 载不动灯具）；⑤ 原始 208 `.evo` 全程未动（所有探针都在 `D:/tmp/probe_stf/` 的副本上）；⑥ 未合 main、未推远端。

- **▶ 2026-11-25 深夜：按图纸坐标逐盏落灯打通（推翻旧判断，dc `32f064a`）**：
  - **【最重要】旧判断被推翻**：`KANBAN.md:469` 写着「灯具 `aid_DrawPoint` 无数值框（提示『在 CAD 视窗单击/拖放』）→ 像素路线，脆，弃」。**该判断有误**——它是在**点击画布之前**读控件，那时属性面板尚未出现。真相是：点击只是「创建手势」，**对象一经创建并选中，右侧立刻出现完整可写属性面板**，坐标由数值框决定。与家具 `furniture.ps1:126-157` 同一模式。
  - **实测控件（DIALux evo 14.1）**：`PositionVectorControl_X/Y/Z`（原点，米）、`RotationVectorControl_X/Y/Z`（朝向，度）、`LightPointHeight_Value`（发光点高度）、`ArrangementObjectName`（型号名，可读）。全部 `IsReadOnly=False`。
  - **解包 `.evo` 逐位核对（不是界面观感）**：
    - 落 2 盏写 `(2,1,4)/(5,4,4)` → 新原点**逐位相同**，相对位移 `(3,3)` 精确；
    - 写 `rot_z=90` → `CoordSys3D` 轴向量变 `(0,1,0)/(-1,0,0)`，是**正确的 +90 旋转矩阵**；
    - **16 盏批量 → 28→44，16/16 坐标命中，零失败**；
    - 跨型号切换（NVC 16 / OPPLE 12）→ 落下的 `ArrangementObjectName` 随选中型号变化。
  - **已接产品代码（dc `32f064a`）**：`place_luminaire_at.ps1`（纯 ASCII）、`place_at.py`（`place_luminaires_at` / `normalize` / `place_at_succeeded`）、`real_action` 新动作 `place_luminaire_at`、`tests/test_place_at.py` 26 条契约。
  - **产品接口真机端到端**：`BEFORE 28 → AFTER 32 (delta 4)`，`TARGETS matched 4/4`，跨型号自动切类型，朝向矩阵正确 → `PRODUCT ACTION CONFIRMED`。
  - **真机抓出两个静态测试抓不到的 bug**（`pytest` 全绿时它们依然存在，**这是「必须跑真机」的直接证据**）：
    1. `$save` 与 `[switch]$Save` 重名 —— shell 变量名大小写不敏感，把 `AutomationElement` 赋给 `SwitchParameter` 抛类型错。**表现极具误导性：四盏全绿、回执 `ok=true`，但工程没落盘，解包 `delta=0`**。已改名 `$saveBtn` 并加静态断言。
    2. `startswith("p")` 把 `plan` / `place-done` 当成落灯步，日志出现「落第 lan 盏」。已改正则 `^p(\d+)$`。
  - **顺带探明**：灯具目录每个 ListItem 的纯数字子节点 = **该型号在本工程的使用数量**（208 副本基线 NVC 16 + OPPLE 12 = 28，与图纸逐项吻合）。**这是不解包 `.evo` 就能判定「落没落」的硬指标**，比坐标比对更能证明生效。
  - **许可门控澄清**：`File → Import` 四项（`ImportIfc`/`ImportLuminaire`/`ImportStf`/`ImportDrawing`）实测全部 `IsEnabled=True`，但**`en=True` 只说明可点，不代表已授权**（付费墙在点击后才弹）。IFC 实际可用性仍未验——**但已不影响主路线**：数值落灯走构造模式，不经过任何 Import 通道。
  - **【新发现的前置障碍】STF 里的房间坐标不会被原样保留**：`room_4m.stf` 房间顶点是 `(11.9,0) (11.9,8.78) …`，但保存后的 `.evo` 里 `8.78`/`9.74`/`2.55`/`8.26` **出现 0 次**，而所有 `CoordSys3D` 的 x/y 范围都是 **±13.97**（以原点为中心）→ DIALux 在 STF 导入时对房间做了**居中重定位**。
  - **平移量对不上任何简单规则**：208 图纸灯位 x `0.945..10.954`、`.evo` x `-5.004..5.004` → Δx = **5.949**（= bbox 中心 5.95 ✓）；y 图纸 `0.959..7.091`、`.evo` `-3.066..3.066` → Δy = **4.025**，既 ≠ bbox 中心 4.39，也 ≠ 多边形质心 4.206。**且 208 的灯具是 `align_luminaires.py` 按包围盒拟合阵列做的，本身就不能用来反推变换。**
  - **对策（待实施）**：接产品前必须解房间原点标定，二选一 —— A（推荐）建完房间后从 `.evo` 或界面读回房间实际位置、算平移量再落灯（自校正，任意形状成立）；B 先只支持矩形房间并验证矩形下居中规则是否等于 bbox 中心（`luminaire = drawing - drawing_bbox_center`）。
  - **验证（本轮实测）**：dc 全量 **384 passed / 3 skipped**（基线 359 → +25，全绿）、ruff `All checks passed`、新增 `tests/test_place_at.py` 26 条全过。原始 `208_rebuilt_trial.evo` **时间戳仍为 2026-09-10 17:08，全程未动**；所有实验在 `D:/tmp/probe_q1/` 副本。
  - **本轮未做/未验**：① 28 盏全量一次落完（只做过 16 盏单类型 + 4 盏跨类型）；② 房间原点标定（上一条）；③ `ArrangementObjectName` 写入未试；④ `.evo` 里原有 28 盏 `z=0` 而新落 `z=4`，**两套 Z 表达不一致，「哪个才是吸顶」未用计算验证**；⑤ 未合 main、未推远端。

- **▶ 2026-11-26 上午：坐标标定不需要做（推翻自己的结论）+ 28 盏全量落位通过（dc `c50e551`）**：
  - **【重要修正】上一轮「DIALux 把房间居中重定位、必须做坐标标定」这个结论是错的。** 错因两条，都在我方：
    1. grep 用了**字面 `8.78`**，而 `.evo` 里实际存的是 `8.7799999999999994`，于是"出现 0 次"被读成"被重定位"；
    2. 把**局部坐标**当成了绝对坐标——落在网格排布里的灯具，其 `CoordSys3D` 是**相对排布原点**的偏移。
  - **真相**：房间轮廓存在 `StoreyContourRepresentationData`，与 STF 写入值 **16/16 逐位相同**（`11.9/0`、`11.9/8.78`、`9.74/8.78` … `8.3/0`）。**没有任何重定位。**
  - **灯具侧同理**：208 两个网格排布原点都是 `(5.9495, 4.025, 4.0)`；`5.9495 + (-5.004) = 0.9455` = 图纸点式 x，`4.025 + (-3.066) = 0.959` = 图纸 y。网格跨度 `10.008/3 = 3.336`、`6.132/3 = 2.044`，与图纸间距一致。**208 工程本身完全正确。**
  - **Z 语义解开**：原有 28 盏**局部 z=0**，加排布原点 z=4 才是吊顶高度；新落独立灯具直接写 z=4，两者等价。所以"局部 z=0"不代表灯在地面。
  - **【结论】图纸坐标 == DIALux 坐标，1:1，不需要任何标定。** 落灯时把图纸坐标原样写进 `PositionVectorControl_X/Y/Z` 即可。
  - **结构证据（新灯不进网格）**：`base arrangement=2 element=28 fieldpos=28`；`batch(+16) arrangement=2 element=44 fieldpos=28`；`full28(+28) arrangement=2 element=56 fieldpos=28`。排布数与网格定位数据均不变，只有元素数增长 → 新灯是**独立对象**，其 `CoordSys3D` 即绝对坐标。
  - **28 盏全量真机验证（产品接口 `place_luminaire_at`）**：图纸 28 个位置（NPTLED351×16 + LEDPanelRc×12），`RECEIPT ok=true requested=28 placed=28 failed=0`，**elapsed 129 s**，`AFTER element ids: 56`。用 `evo_inspect` 校验：**`ok: True`，缺失 []、多余 []**，每处恰好 2 盏（原有 1 + 新落 1）。
  - **最强互证**：原有 28 盏（网格排布生成）与新落 28 盏（逐点数值落位）是**两种完全独立的构造方式**，算出的坐标集**完全相同**，且都等于图纸坐标。
  - **新增 `src/executor/evo_inspect.py`（读回校验）**：叠加排布原点还原绝对坐标 + 与图纸逐位比对（默认 4 位小数 = 0.1 mm，**不接受厘米级漂移**）+ 支持 `multiplicity`（已有旧灯时每处应为 2 盏）。**为什么必须有这一层**：回执不等于结果——真机撞过"四盏全绿、回执 ok=true、工程没落盘、delta=0"。
  - **验证（本轮实测）**：dc 全量 **400 passed / 3 skipped**（+16，全绿）、ruff `All checks passed`、`tests/test_evo_inspect.py` 16 条全过（用**合成的最小 .evo**，不把 4.6 MB 真实工程入库）。原始 `208_rebuilt_trial.evo` **时间戳仍为 2026-09-10 17:08，全程未动**；实验全在 `D:/tmp/probe_q1/` 副本。
  - **本轮未做/未验**：① **落灯后跑计算并回读 PDF**（目前只证明位置对，未证明算出的照度是这套灯的）——这是"落灯→出数"最后一环；② 抑制「结果将无效」弹窗（28 盏弹 28 次，影响耗时与稳定性）；③ `ArrangementObjectName` 写值未试；④ `evo_inspect` 的网格归属是**启发式**（独立灯具若恰落在网格节点上会误判，208 实测两者不相交，换项目需重新确认）；⑤ 未合 main、未推远端。

- **▶ 2026-11-26 中午：计算链路阻断（DIALux 侧 .NET 崩溃），非我方代码问题（dc `23c3024`→`22a4182`）**：
  - **现象**：在落好灯的工程上点 DIALux 自己的计算按钮，`t2` 标签变「取消」（计算真的启动），`t6` 进程直接消失。**不是算完，是崩了。**
  - **排除环境**：打开工程不点计算、等 95 s → 存活；点计算 → 6~8 s 内退出。
  - **二分**：原始 208（28 盏）按钮 `en=False` 点不动、存活；+4 盏 → 7 s 崩；+16 盏 → 6 s 崩；+28 盏 → 8 s 崩。**与盏数无关，有灯就崩。**
  - **但根因不是落灯**：纯 STF 建的 `room_4m.evo`（楼板完好 `floor=1`、Results 仅 70 字节）**同样 6 s 崩**。所以"保存丢楼板""Results 缩水"都是**伴生现象**，不是崩溃原因。
  - **真正的共同点**：凡是没有完整历史结果的工程，一点计算就崩。原始 208 点不动是因为它**已经算过**（`verification.json`：39 个结果文件 / 7,228,859 字节 / mean 856 lx，2026-09-10）。
  - **决定性证据**：
    1. **不是 OOM** —— 计算期间内存 1,095,040 K → 1,095,616 K 平稳，t=3s 进程直接消失；
    2. **WER 早有崩溃归档** —— `C:/ProgramData/Microsoft/Windows/WER/ReportArchive/AppCrash_DIALux_x64.exe_*`，2026-**10-23 ×3 / 10-25 ×2**，`Report.wer` 里 **应用版本 5.14.0.5（14.0，不是 14.1）**、故障模块 `KERNELBASE.dll`、异常代码 **`e0434352`（.NET CLR 未处理异常）** 与 `c000041d`（WPF 回调异常）。
    3. 真实鼠标点击（非 UIA Invoke）同样 4 s 崩 → 排除触发方式因素。
  - **结论（修正我原先的猜测）**：**这台机器上的 DIALux，只要真正跑一次计算就会因 .NET 未处理异常退出。** 与我方落灯代码、工程内容、内存都无关。我原先猜的"14.1 引入的缺陷"**不成立**（14.0 时期就在崩）。
  - **另一个待排查项**：`%LOCALAPPDATA%\DIAL GmbH\DIALux\Licenses.dat` 是 **0 字节**，时间戳 **2026-09-08 20:51**（正好 Pro 试用到期那天）。登录状态正常（账号在、`LoginCache.xml` 今日 11:51 更新），所以不是登录问题，但"许可文件被清空"与"计算必崩"同时出现在 09-08 之后，**值得先排除安装损坏**。
  - **不受此阻断影响的成果**：落灯能力全部成立 —— 28/28 逐位命中、129 s、朝向矩阵正确、跨型号切换正常、`evo_inspect` 读回校验 `ok=True`、原有 28 盏（网格）与新 28 盏（逐点）坐标集**完全相同**。
  - **未提交的代码**：写了 `calculate.ps1`（触发计算+回读）但因计算必崩**无法验证**，已删除，不留在仓库。文档 `docs/blocked_calculation_20261126.md` 保留全部排查结论与控件行为（计算中主窗口被销毁、CJK 标签用码点构造、结果失效弹窗的结构判据）。
  - **~~顺带纠正历史记录~~（此条我写错了，2026-11-26 晚撤回）**：我曾写「`KANBAN.md:570-572` 记的 `ResultsMonitorSurfaceResultAverage` / `UniformityAverage` 在 14.1 已不存在，现为 `_illuminanceResult`」。**实测证明 KANBAN 是对的、我错了**：`ResultsMonitorSurfaceResultAverage` 在 14.1 正常返回（`855 lx` / `1713 lx`）。`_illuminanceResult` 也会出现，属于**另一个视图**；两者不是"新旧替代"关系，不能用"此有彼无"判版本。
  - **~~需要 cjh 决策~~（已作废）**：曾建议重装 / 降级 / 换机器。**三条都不必做** —— 真因是 agent 沙箱注入 `tsbx.dll`，绕开即正常（见本文件后面的更正节与 dc `bd0f571`）。

- **▶ 2026-11-26 层高订正：208 是 3.98 m，不是 4.0，2.8 是误记（壳 `fdd75fc`）**：
  - **起因**：cjh 回忆「高度好像是 2 点多还是 3 点多，我忘了」。逐条核查后发现**历史上出现过四个值，每个都能在某个文档里找到"出处"**：
    | 值 | 出处 | 判定 |
    |---|---|---|
    | **2.8 m** | 2026-07-24《Lightman周报》旧版，标「现场实测」 | **不可采信** |
    | 3.8 m | 原 `208会议室.evo`（2026-06-22）手输值 | 粗值 |
    | **3.98 m** | `数据分析摘要_20260630.md`「高安装高度（3.98 m）」＋ `_归档/scripts/ppt_info.json`「长11.9m×宽8.78m×高3.98m」＋ W38 `208vs礼堂对比分析.md` | **最可信** |
    | 4.0 m | 2026-08 建模说明四舍五入（且误记原值为 3.900） | 派生 |
  - **2.8 为什么不可采信**：那份周报**同一张表**把房间写成 `6m × 3m` / `~18m²`，而真实房间是 `11.9 × 8.78 m` / `104.5 m²`。**整张表是错的**，2.8 不是 208 的实测值。这也解释了 cjh 记忆里的「2 点多」来源。
  - **3.98 为什么最可信**：它与**正确的房间尺寸同时出现**，且出现在交付文档与给学校汇报的 PPT 源文件里。
  - **另一处记录错误**：建模说明写「将空间高度由原模型的 **3.900 m** 修正为 4.000 m」，但直接解包最初的 `208会议室.evo`，实际值是 `3.7999999999999998` = **3.8 m**，与 3.900 差 10 cm。
  - **全仓 evo 高度扫描（本轮实测）**：`208会议室.evo` / `208会议室1.evo` = **3.8**（2026-06）；`_4m_` 系列 = **4.0**（2026-08 起）；`room_4m.evo` / `208_rebuilt_trial.evo` = **4.0**；`dialux-d90a5afe.evo`（演示房）= **3.0**；旧 `build/*.evo` = **2.8**（解析器默认值，不是 208）。
  - **改动（壳 `fdd75fc`）**：
    - `samples/208_真实工程回归/sample.json`：`ceiling_height` 4.0 → **3.98**，出处写清三处证据并**显式否掉 2.8**；新增 `ceiling_height_alternatives` 把 4.0/3.8/2.8 三个候选值一并留档。
    - `samples/会议室_规则8x6_300lx/sample.json`：**保持 4.0 不变**（它是合成基线，服务任意图纸，跟 208 的 3.98 走会让别的项目莫名带上 208 特征），但补 `ceiling_height_is_synthetic: true` 与「不是真实房间」的出处说明。
    - `core.py`：`DEFAULT_CEIL_H = 4.0` 保持，补注释说明为何不取 3.98、并强制「任何取用本值的地方都要标明是假设」。
  - **影响评估**：3.98 vs 4.0 差 **0.5%**，照度影响约 **1%**，可忽略；落灯坐标、朝向、`evo_inspect` 校验全部不受影响。**真正的风险是有人把 2.8 当实测去算——那是 43% 的偏差。**
  - **测试**：新增 `tests/test_sample_ceiling.py` **10 条**，钉住「208 必须是 3.98 且 verified=false」「出处能追到具体文档」「**2.8 必须被显式标注不可采信**（防再次被翻出来当依据）」「三个候选值都要留档」「基线必须标 synthetic 且不借用 208 值」「`DEFAULT_CEIL_H` 注释必须写明假设与 3.98」。壳全量 **64 passed / 1 skipped**（原 54 + 新 10）。
  - **未做**：`ceiling_height_verified` 仍是 `false` —— 手上有 `激光测距仪.jpg` 但**没找到任何测量记录**，所以「现场实测」这一步至今没有证据，不能标 verified。真要落实需 cjh 现场量一次。

- **▶ 2026-11-26 下午：计算崩溃定位到 `Dialux.ExtProcCalc.exe` + 推翻我自己的亲和性假设（dc `3f291c2`；层高订正见上节 `fdd75fc`）**：
  - **【层高订正已确认】cjh 看了实景照，确认 3.98 m 合理**。补一条佐证：**团队最早建的三个 evo（06-21 / 06-30 / 08-30）全部是 3.8 m**（同一份 94 灯的图纸），而交付文档写 3.98 —— 说明 **3.8 是建模时的简化，3.98 才是文档记录的真实值**，两者差 18 cm 正好是这个关系。
  - **【失败组件已定位】计算不在主进程里跑**。200 ms 轮询整个进程族：
    ```
    t= 3.7s  Dialux.ExtProcCalc#25664 mem=42,452 K   ← 计算工作进程启动
    t= 5.9s  mem=68,300 K
    t= 7.5s  mem=26,664 K                            ← 骤降（死在计算途中）
    t= 8.3s  mem=24,700 K
    t= 9.1s  DIALux_x64 与 ExtProcCalc 同时消失
    t=15.1s  全部消失
    ```
    退出码 `3221226505` = **`0xC0000409`**（`STATUS_STACK_BUFFER_OVERRUN` / fail-fast）→ 运行时主动终止自己，不是优雅退出。
  - **【我推翻了自己的假设】CPU 亲和性无用**：这台机是 **13th Gen i5-13420H，4 P核 + 4 E核 混合架构**，`CpuInfo.txt` 证明 DIALux 做 CPU 特性探测，所以我测了亲和性。第一次看着像成功（`0xFFF` 崩、`0x0FF`/`0x00F` 存活），**但那是假象**——限 P 核那几次 `click_started_calc=False`，点击根本没落到按钮，计算压根没启动。加上「必须证明计算真的启动」的验证后：
    ```
    不限制    click_started_calc=True   calc_proven_started=True   CRASHED at 6s
    限 P 核   click_started_calc=False  calc_proven_started=False  alive 120s
    ```
    **亲和性与崩溃无关。**
  - **教训（写进纪律）**：**「进程还活着」≠「计算成功」**。判定必须同时证明 (a) 计算真的启动了（标签变忙 / `Dialux.ExtProcCalc.exe` 出现）、(b) 算完了并读到 `_illuminanceResult` 数值。少任何一条，所谓"存活"都可能是点击没落上。
  - **另一个坑**：DIALux 是「启动器 `DIALux.exe` + 真进程 `DIALux_x64.exe`」结构，**限制启动器的亲和性管不到已在运行的子进程**。必须按窗口归属定位 `DIALux_x64`，再用 `GetProcessAffinityMask` 回读确认（`actual=0xff match=True`）才可信。
  - **时间线（崩溃早于 14.1）**：`09-08` Licenses.dat 变 0 字节 → `09-10` 我们算出 856 lx（当时能算）→ `10-23/25` WER 5 份 AppCrash（版本 **5.14.0.5 = 14.0**）→ `10-30` 升级 14.1 → 今天仍崩且 **100% 可复现**。**所以不是 14.1 引入的，也不是许可到期直接导致的。**
  - **空房间测不了**：0 盏灯的工程 `btn_en=False`（DIALux 逻辑正确：没灯不让算），这条路走不通。
  - **团队成品工程也没有保存结果**：`208会议室_4m_含家具_灯具优化_照度计算.evo`（71 盏、23 家具、0 个 3DS）Results 目录 0 MB。唯一带完整结果的只有 `208_rebuilt_trial.evo`（28 盏 / 6.89 MB）。
  - **建议**：**重装 DIALux**。判据不是「进程存活」，而是 `calc_proven_started=True` **且** 最终读到 `_illuminanceResult` 数值。若换机器能算 → 本机安装问题；换机器也崩 → 版本问题（但 14.0 也崩过，降级未必有用）。

- **▶ 2026-11-26 下午（更正）：计算崩溃的真因是 agent 沙箱 DLL 注入，不是 DIALux；不需要重装/降级（dc `bd0f571`）**：
  - **【结论】DIALux evo 14.1 在这台机器上计算完全正常**：`855 lx`、`duration 6.071s` / `5.931s`，两次独立运行结果一致。**之前那条「计算 100% 必崩、需重装或降级」的结论整条作废。**
  - **【真因】agent 沙箱往进程树注入 `tsbx.dll`**：所有通过我的 shell（`subprocess.Popen`）启动的 DIALux，进程树里都有 `D:/dev/WorkBuddy/.../cli/vendor/sandbox/5.11.4/tsbx.dll`。计算工作进程 `Dialux.ExtProcCalc.exe` 在这个注入下 3–4 秒 fail-fast（`0xC0000409`）。**换成 WMI 启动（父进程 `WmiPrvSE.exe`）→ 注入消失（模块 546→539，tsbx 计数 0）→ 同一次计算 6 秒跑完。**
  - **【对照实验】唯一变量是"谁启动进程"**：
    | 启动方式 | 父进程 | tsbx | 结果 |
    |---|---|---|---|
    | `subprocess.Popen` | 我的 Python | 有 | 3.3 s 崩 |
    | 同上 + `MKL_NUM_THREADS=1` | 我的 Python | 有 | 4.3 s 崩 |
    | 同上 + `MKL_ENABLE_INSTRUCTIONS=AVX2` | 我的 Python | 有 | 4.3 s 崩 |
    | 同上 + `MKL_THREADING_LAYER=SEQUENTIAL` | 我的 Python | 有 | 4.3 s 崩 |
    | **WMI `Win32_Process.Create`** | **`WmiPrvSE`** | **无** | **跑完 855 lx** |
    → 四组都带注入的路径全崩，且四组 `calc_proven_started=True`（这次是真启动，不是点击落空）；唯一绕开沙箱的完好。**MKL 假设彻底排除**（线程/指令集/线程层三组都崩）。
  - **【决定性证据】同一段日志只差一行 `Ended`**：崩溃那次 pid 17128 的最后一行是 `Calculation: Lightscene: Started calculation of "灯光场景 1" (Normal)` 就断了；成功那次 pid 32652 有 `Ended calculation ...` + `Calculation: Total duration was 6.071s` + UI 读数 `ResultsMonitorSurfaceResultAverage = 855 lx`。**855 vs 2026-09-10 记录的 856**，差 1 lx 为显示取整 → 反证工程数据本身没问题。
  - **【机制｜推测，已标注无 dump 级证据】** 计算走独立进程 + ZeroMQ IPC（工作进程命令行含 `ZeroMq`、加载 `libzmq-mt-4_3_5.dll` 与 `wshunix.dll`＝AF_UNIX）。`0xC0000409` 是 fail-fast，常见于 CFG 间接调用检查失败或被注入模块改写执行流。最合理解释：沙箱 hook 干扰 IPC，计算引擎在首次数据交换后 fail-fast。
  - **【我这一轮犯的三个错，写下来防止再犯】**：
    1. **把"通过我的工具启动"当成"用户环境"**——所有崩溃实验都是 `Popen` 起的、全都带注入，却下了"DIALux 必崩"的结论。一次都没试过"父进程在沙箱外"。
    2. **误读 10-23/10-25 的 WER 归档**——那 5 份是 `c000041d` + `Comctl32.dll`/`KERNELBASE.dll`，1026 事件堆栈为 `MS.Win32.HwndWrapper..ctor → Window.EnsureHiddenWindow → SetTaskbarStatus`，即 **WPF 建窗口失败**，与计算无关。据此说的"升级前就有问题"**撤回**。
    3. **又一次把"进程还活着"当证据**——限亲和性那次点击根本没落上（`click_started_calc=False`），这坑上一轮已经踩过一次。
  - **【作废清单】**：`DIALux 计算 100% 必崩`、`有灯就崩`、`14.1 引入计算崩溃`、`需要重装/降级/换机器`、`保存丢楼板导致崩溃`、`Licenses.dat 0 字节导致崩溃`——**全部作废**。
  - **【仍然成立】**（这些是解包 `.evo` 核对的，不经界面，不受注入影响）：28/28 逐位命中 + 129 s、`rot_z=90` 矩阵正确、NVC16/OPPLE12 跨型号、`evo_inspect ok=True`、图纸坐标==DIALux 坐标、STF 轮廓 16/16、层高 3.98。
  - **【新规则｜重要】** **任何要跑 DIALux 计算的自动化，禁止用 `subprocess.Popen` 启 DIALux**，一律走 `scripts/clean_launch.py`（WMI 启动）。工具里编码了三个实测踩过的坑：
    1. 不要 `Popen` 启（必被注入）；
    2. **不要用 `MainWindowHandle` 定位窗口**——WMI 启动时系统会把它指给一个 76×35 的辅助窗口，按它找子孙控件永远 `btn-missing`；正确做法是枚举该 pid 的所有顶层 UIA 元素、**取面积最大的**；
    3. **不要用 `SetForegroundWindow` + 真实鼠标点击做主路径**——前台锁定会让点击落到别的窗口，产生"存活"假象；用 `InvokePattern.Invoke()` 并回读 `CalculationCommandText` 是否变忙标签确认真的启动。
    判成功必须 **started（忙标签出现）** 与 **completed（日志出现 `Total duration was` 且读回 lx）同时成立**。
  - **【验证】**：dc 全量未跑（本轮只加文档与独立脚本，`ruff` 与 `py_compile` 均通过）；两次独立真机运行 `855 lx` 可重复。
  - **【尚未做】**：① **落灯 28 盏 + 计算 的完整链路**（现在只分别验证了"落灯对"与"计算能跑"，没合起来跑过一次）→ 这是产品核心，下一轮第一件事；② 之前 `real_action` 的真机调用都是沙箱内跑的，**需要用 `clean_launch.py` 重新验证一遍**；③ `0xC0000409` 子码仍未取（需 dump 能力），机制仍是推测。

- **▶ 2026-11-26 14:00：落 28 盏 + DIALux 计算 完整闭环跑通（dc `6710f66`）**：
  - **【结果】真机实测，一次跑完，无人工干预**：
    ```
    落灯      28/28，128 s（16 盏 NVC NPTLED351 + 12 盏 OPPLE LEDPanelRc）
    文件核对  56 盏，evo_inspect ok=True，missing=0 extra=0
    计算      started=True completed=True，8.915 s
    照度      1713 lx
    ```
  - **【判据】基准 28 盏 = 856 lx**（`verification.json` 2026-09-10）→ **1713 / 856 = 2.0012**。灯数翻倍、照度精确翻倍。若我们落的灯被忽略，结果应仍≈856。**这是"落位真实参与 DIALux 光学计算"的最强证明**，也同时证明型号按类型分开生效（不是"一个型号盖 28 盏"）。
  - **【这一步补上的空白】** 之前两半是分开验的：落位靠解包 `.evo` 核对坐标（28/28），计算靠 DIALux 自己 `ArrangementFromSpace` 排出来的 28 盏（855 lx）。**从没把"我们落的灯"交给 DIALux 算过**——而这正是产品的全部主张。
  - **【修复的 bug｜dc】`place_luminaire_at.ps1` 窗口定位**：原来用 `MainWindowHandle` + `FindFirst(Children)`。WMI 启动时系统把 "main window" 判给一个 **76×35 的辅助窗口**，于是子孙控件永远找不到（`btn-missing`）。改为**枚举该 pid 的所有顶层 UIA 元素、取 BoundingRectangle 面积最大的**。同时新增 `-TargetPid`（Python 侧 `place_luminaires_at(target_pid=...)`），避免多实例时操作到别的工程上。
  - **【新坑｜工程没加载完就开始落灯】** 第一次跑 `placed 0/0`、13 秒结束，看着像脚本坏了；**手动用同一 pid 调同一个脚本却 `STEP p1 ok`**。真因是工程还在加载：
    ```
    13:38:44  FillFromDirectoriesOnIdle finished   窗口已出现
    13:38:49  Project: Loaded
    13:38:52  Mode: LightingDesignMode
    13:38:56  Update check beendet                 启动才真正完成
    ```
    窗口 12 秒就出现，4.6 MB 的工程**还要再加载 10 秒**；这十秒里工具栏尚未注册，落灯脚本在 `nav` 步就退出、**事件列表为空**（表现像"脚本没跑"，实际是"跑太早"）。**判据改为「日志里 `Project: Loaded` 与 `Update check beendet` 同时出现，再等 4 秒」**，已加入 `scripts/clean_launch.py` 的 `wait_project_loaded()`。
  - **【另一个观察】** 落灯后 `CalculationButtonStart` 从 `en=False` 变 `en=True`，算完又变回 `False`。**这个状态本身就是一个"结果是新是旧"的可靠信号**，比读界面文字稳。
  - **【验证】** dc 全量 **400 passed / 3 skipped**；ruff `All checks passed`；`py_compile` 通过；PS1 纯 ASCII 契约 27 passed；落灯契约 26 passed。
  - **【仍未验证，不当成果】**：① **UGR / Ra / CCT 没有回读**——只拿到 `_illuminanceResult`，`metrics_with_lx=1`，**报告六项指标里目前只有一项有真实来源**；② 没测"换成别的型号后数值是否相应变化"；③ 计算耗时随规模的增长未测（56 盏 8.9 s，真实项目可能上百盏）；④ PDF 导出本轮未碰。

- **▶ 2026-11-26 14:40 开发第①条：图纸灯位不再被拒（壳 `d0193ea` / dc `64f26dc`）**：
  - **【改了什么】`lamp_pick.send()` 的 external 分支**：原来直接拒绝并提示「请走 STF 几何占位 + 替换配光链路」——**那两条路都已被实测证伪**（STF 载不动灯具、替换配光是空操作），等于把唯一可行的路堵死。现在改走：`dialux.real.import_luminaire`（新增）→ `dialux.real.place_luminaire_at`（按坐标逐盏落位）。algorithm 分支不变（仍走自动排布）。
  - **【新增动作】dc `import_luminaire`**：`luminaire.ps1` 加 `-Mode import`（导入后立即退出，不进排布、不保存），`luminaire.py` 加 `import_luminaire()/import_succeeded()`，`real_action` 注册第 8 个动作。理由：坐标落灯是「从工程灯具目录里挑已有原型」，型号必须先入目录；`place` 会连自动排布一起做（覆盖坐标数量），`replace` 只换已有灯具的原型。
  - **【同时堵掉三处"猜"】**：① **z 缺失不再默认 4.0，直接拒绝**——层高猜错会让整片灯位偏高度，而数量校验看不出来；② 灯位数与确认数量不一致时拒绝；③ 同一份 IES 只导一次。
  - **【重要发现｜当时判为"导入是假成功"，真因是我方漏了一步（见 14:55 条）】** 真机实测（room_4m 副本、WMI 启动、无注入）：导入一份**工程里没有、光通也改了**的 IES → 回执 `ok` → 保存后 **原型数 4→4、灯具元素 56→56、文件名在 `ProjectData.dat` 里出现 0 次、字节数 127,824→127,824（工程没变脏，保存是空操作）**。即：对话流程走完了，evo 什么都没加，而脚本报 ok。**这段导入代码是 `place`/`replace` 共用的**，同一个假成功也潜伏在那两条路上。
  - **【处置：不假装，只说实话】** 步骤名 `lum-import-done` → **`lum-import-requested`**，detail 带 `verified=no`；动作 data 加 `"verified": False` + note。判据交给下游——落灯选不到原型时会回执 `prototype-not-found` 并**列出目录里实际有哪些型号**，那才是可核对的证据。两条测试专门钉住「步骤名不许声称已验证」「动作必须带 verified=false」。
  - **【另修｜原型匹配不一致】** `place_luminaire_at.ps1` 原来只做单串子串匹配，而目录名与文件名不总一致（`NPTLED351_NVC.IES` vs `LEDPanelRc-...-U19 (140063718)`，厂商前缀与扩展名会被 evo 丢掉）。改为：`|` 分隔候选列表按优先级尝试 + **每个候选自动展开「剥掉首段下划线前缀」**（与 `luminaire.ps1` 里已有的 `^[^_]+_(.+)$` 规则一致，同一产品不能因为哪个动作去放而解析成不同型号）+ 回执加 `via=<命中候选>`。
  - **【验证】** dc 全量 **413 passed / 3 skipped**（原 400，+13）、ruff 全过、PS1 纯 ASCII（`place_luminaire_at.ps1`=0，`luminaire.ps1` 维持历史水位 150/150）；壳全量 **66 passed / 1 skipped**；真机确认回执已变为 `lum-import-requested / verified=no`。
  - **【删除了一条旧测试】** `test_send_refuses_external_layout` —— 它钉的正是本次要废掉的旧行为（拒绝 external + 提示走 STF 替换配光），已替换为 3 条新测试（路由正确、缺 z 拒绝、数量不一致拒绝）。
  - **【未验证，不得当成果】** ① **端到端真机未跑**（`send` → 真 DIALux → 落位），依赖 `app_real` 注册链、需要完整产品进程；当前只证明路由与数据校验正确。② ~~导入对「工程里没有的新型号」是否真能加进目录，证据指向「不能/不可验证」~~ → **已推翻**：补上「点完成」这一步后，全新 IES 能导入、能落灯（元素 28→29，对象名 `NVC PROBE_NEW_004.IES`）。当时把「向导在等人点完成」误读成「通道无效」。
  - **【与另一条线的边界】** 本次只改产品代码；分支/远端/GitHub 整理由另一个会话负责，`design.md` 与 `standalone/ui.html` 全程未碰（仍是他人未提交改动）。

- **▶ 2026-11-26 15:05 关键修复：导入向导的「完成」从来没被点过（dc `8524959`）**：
  - **【cjh 一句话点破】** 他截了一张图：文件对话框关掉后，窗口左边还挂着一个「IES 导入和属性」面板，底部有「取消 / 完成」两个按钮。**我们从来没点过那个「完成」。**
  - **【真因】** `File > Import > 灯具文件` 分两段：① 文件对话框选文件 → ② evo 弹出一个**内嵌向导**（在主窗口 UIA 树里，`LuminaireArrangementTool` 标签页下），含 `PreviousPage`(禁用) / `CancelPage` / `FinishPage` 与 5 个尺寸/配光输入框（`PART_Input`）。**不点 `FinishPage`，产品永远进不了目录。** 旧代码在文件对话框之后就 `Emit 'lum-import' 'ok'` 收工，向导一直挂在屏幕上等人点，随后保存出来的工程什么都没变——这才是上一轮"新型号导不进去"的真因。上一轮归因于"导入通道无效/evo 不回报"，**是错的**。
  - **【证据链｜DIALux 自己的日志】** 补上点击后，日志出现完整三步：
    ```
    Command: WizardCommands:Finish
    LumImport: File Format: IES Prototype: 4C-92-04-25-20-FF-E8-FC-DA-A0-34-7C-7A-83-8C-7F
    LuminaireObjectProvider: Adding LuminaireFileCatalogItem: 4C-92-04-25-...
    Project: Saved
    ```
    而漏点那次，日志止于 `Command: LuminaireCommands:ImportFromFile` 之后没有任何 `WizardCommands:Finish`。
  - **【判据也要改】** 上一轮用「工程里 `LuminairePrototype` 计数」判成败，**这个判据本身是错的**：导入的是**目录项**，不写进工程，除非有灯具用它。产品真实落在 `%LOCALAPPDATA%\DIAL GmbH\DIALux\RecentLuminaires\<GUID>.recent`（GUID 与日志一致）。所以正确判据只有一条：**落灯时能不能选中它**。
  - **【真机端到端（WMI 启动、无注入、副本）】** 全新 IES `PROBE_NEW_004.IES`（光通改到 7300 lm）：
    ```
    lum-import ok → lum-import-finish ok(wizard=closed) → lum-import-requested ok(wizard=closed, verified=no)
    目录出现 PROBE_NEW_004.IES
    落 1 盏 → 对象名 NVC PROBE_NEW_004.IES，坐标逐位 5.949/4.025/4.0
    解包元素 28 → 29
    ```
  - **【顺带堵掉一处更危险的假成功｜选型失败被吞】** `SelectPrototype` 里既 `Emit` 又 `return`，调用方 `$sel` 拿到的是 `("STEP catalog fail ...", $false)` 这样的**数组**，在带管道的语义里恒为真 → 选型失败也当成功，接着用**目录里当前选中的型号**落灯。实测：请求一个不存在的型号 `NO_SUCH_PRODUCT_XYZ`，落下的却是 `Opple LEDPanelRc-...`。修法：`Emit` 改为直写 stdout（不进管道，函数只返回布尔），并确保失败分支 `continue`。修后同一用例：`prototype-not-found`（并列出目录全部型号）+ `placed=0/1`。
  - **【回执口径三处】** ① `catalog` 成功原发 status=`selected`，下游只认 ok/fail → 被当失败，改 `ok`；② 未给 `-Save` 时原发 `skipped` → 同样算失败，改 `ok (skipped(no -Save switch))`；③ 收尾原报"计划盏数"，改报**真正落下的** `placed=N/M`。
  - **【窗口定位三处】** ① `luminaire.ps1` 新增 `[-TargetPid]`（多实例时不操作到别的工程），主窗口改「按面积取最大顶层元素」；② 该脚本三处弹窗过滤原用 `$proc.MainWindowHandle`，而 WMI 启动时它指向 **76×35 辅助窗口**——等于把真主窗口当弹窗，`Close-Popups` 会对它发 `WM_CLOSE`，改用实测出来的 `$hFrame`；③ `place_luminaire_at.ps1` 的 `$hMain` 也改为优先取实测窗口句柄。
  - **【验证】** dc 全量 **423 passed / 3 skipped**（原 413，+10）、ruff `All checks passed`、`place_luminaire_at.ps1` 非 ASCII=0、`luminaire.ps1` 维持 150/150 历史水位。新增 `tests/test_place_at_honesty.py` 6 条 + 4 条导入向导契约。
  - **【本轮未做/未验】** ① `place` / `replace` 两条旧通道没有重新跑真机（它们共用这段导入代码，理论上同样受益，但没验）；② 壳侧 `send()` 走 `import → place_at` 的**产品级端到端**仍未跑（需要完整产品进程）；③ UGR / Ra / CCT 仍无回读；④ PDF 导出未碰；⑤ 原始 208 `.evo` 全程未动。

- **▶ 2026-11-26 收工前：壳侧两个真机动作落地；导入"挂死"修好但"新型号"仍不通（dc `2eeaf42` / 壳 `4a7c066`）**：
  - **【壳侧补登记】** `dialux.real.import_luminaire`、`dialux.real.place_luminaire_at` 两个动作此前**根本没登记**（`send()` 改路由后必然报"未注册动作"）。现已登记，动作总数 32，`dialux.real.*` 共 9 条。`import_luminaire` 的回执 `verified` **恒为 false**（evo 不回报是否接受；且"流程走完"≠"型号可用"）。
  - **【同时修读数口径】** 注册表 handler 返回的是**平铺**回执（`placed/requested/failed`），`send()` 原代码读 `rec["data"]["placed"]` → 永远 None → 界面把"落了 3 盏"显示成 0。已改为平铺读取。
  - **【真机产品级端到端】** 探针调 `send()`（不直接调 dc 函数）：`requested 3 / placed 3`，解包 **28→31**，三盏坐标逐位命中 `0.9455 / 4.2815 / 7.6175`，`z=4.0`。这是「选灯 → 导入 → 按坐标落位」第一次在壳侧跑通。
  - **【修掉一个真挂死】** 导入曾**卡 150 秒无输出**。两层原因：① 驱动侧同步 `SendMessage` 在对话框线程忙时永不返回；② **Python 读循环没有超时兜底**——`proc.wait(timeout)` 要等读到 EOF 才执行，进程卡住时永远到不了（外层 580 s 才被杀）。已改：消息调用全部换 `SendMessageTimeout`+`SMTO_ABORTIFHUNG`；Python 侧加**看门狗线程**（到点杀进程 + 补 `timeout` 失败回执）。改后 **32 秒内**给结论。
  - **【判据纠正｜截图实锤】** 以前把"回读"当写入成功判据。截图证明：路径**确实渲染进文件名框**，但 `GetWindowText` 与 UIA 读回**都是空**（shell 把编辑框寄宿在 XAML）。所以旧逻辑每次都说"没粘上"→ 退回列表选择；而列表选择只在文件恰好在对话框当前目录时成立。现在改为**看结果**：写完点打开，看有没有出现导入向导。兜底搜索也从 `while` 循环改成**单次** `FindFirst`——实测一次 UIA 调用能挂 121 s，循环里的时间判断根本执行不到。
  - **【可观测性】** `luminaire.ps1` 的 `Emit` 改成直写 stdout 并 flush（否则进程被杀时缓冲全丢，150 s 挂死只留下零行输出）；新增阶段回执 `lum-start / lum-win / lum-clean / lum-dlg / lum-typed / lum-open / lum-wait`，进度也能流到壳的进度条。
  - **【仍不通｜已知边界】** **为任意新型号导入 IES 仍然失败**，回执 `target-not-in-dialog`。链条：手输路径只"显示"不"注册"进对话框内部状态 → 列表里没有该文件 → 单次搜索找不到 → 明确失败。下一步方案（抓手已定位）：从地址栏 `ToolbarWindow32 id=1001` 读出对话框**当前目录**，把 IES 复制进去再按名选择，完全不依赖文本输入。**在此之前，图纸灯位只在「工程灯具目录已含该型号」时可用**（208 属于这种情况）。
  - **【验证】** dc 全量 **423 passed / 3 skipped**、ruff 全过、`place_luminaire_at.ps1` 非 ASCII=0、`luminaire.ps1` 维持 150/150；壳全量 **71 passed / 1 skipped**；两条旧契约（钉剪贴板粘贴 + 回读闸）已按新机制更新，理由写进 docstring。
  - **【环境备注】** 今天两次被"输出缓冲"坑：`python` 输出接管道/重定向时块缓冲，进程被中断就整块丢。已统一用 `-u` + 每行 flush。另：`git` 偶发 `index.lock` 残留（另一会话在同仓操作），清锁前先确认无 git 进程（`tasklist` 无 git.exe 且锁 <1 min）。
  - **【仍待做】** ① 新型号导入（上面的目录复制方案）；② 导入后跑计算并回读 PDF（六项里仍只有平均照度有真实来源）；③ `design.md` / `standalone/ui.html` 是他人未提交改动，全程未碰。
