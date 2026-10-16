# 项目状态 · 光枢 · 图纸导入助手

> T2 项目，跨会话续接全靠这半页。每轮开工先读、收尾必更新。

- **目标（一句话）**：把「CAD 图纸 → 可核对的建模输入」从"多脚本 + 人盯"变成一个**能装、能点、AI 也能调**的工具；只做这条链的第一环，DIALux 那一段仍走已有脚本。
- **当前步骤**：**已交付**（2026-10-12，邮件已发）；交付形态 = **原生窗口 exe**；仓库有未提交改动（本地已提交，**未推送**）

## 2026-10-14 · 对岸 10-13 四封回信处理（Hanako）

- 回件已投 → `交接区/_给Mac_20261014_回件_配方三点确认与清单审阅包.md`：解析配方三点确认逐条答（命令原样 ✓，唯生产覆盖 `default_ceil_h=4.0`；DWG 实际先转 DXF，自动转未依赖；config 壳内固定一份，`room_layers ["0"]` 会漏别层墙线 —— 机制有、项目级实践无）。
- 15/35 提交清单已交 → `_给Mac_20261014_提交清单.md`（fetch 后：optiflow 领先 15 / 落后 27；dc 领先 35 / 落后 9；附 cherry＋subject 判重线索与双向漏报提示）。
- dc 11 项未提交：审阅包已投 → `_给Mac_20261014_未提交11项_审阅用/`（patch＋7 新文件＋README，基线 `ddebcdb`）。不推分支：两道闸（未审/脱敏门）＋ pre-push 钩子无条件拦一切 push —— 钩子与 10-13「可推 feature 分支」规矩**冲突，开推前须对齐**（已在回件里挑明）。
- **remote 已配**：`origin → https://github.com/cjh-blip/optiflow-app.git`；**推送仍按队列：脱敏 → Mac 复扫 → 推送（需 cjh 点头）** —— 首推选项已摆给 cjh，未拍不推。
- M3 Tk 合并方案收到无异议；第二刀（1 天）等 Mac 第一刀落地知会后开工。

## 2026-10-12 · 交付收尾（exe 路线定案）

- **交付物**：`dist\_交付\光枢图纸导入_v0.1_win64.zip`（66.0 MB）→ 已收发件；同时给了老师说明书 / 报告关键页 / 界面截图，共 4 件。
- **形态改了**：网页壳（pywebview → Edge 应用模式）在冻结产物里接连失败，经三省六部制裁定走**原生窗口（tkinter）**；无 HTTP、无端口、无浏览器、无代理。
- **冻结产物真机验收**（cjh 亲手跑，截图留档）：房间 17 点 / 97.665 m² / 高 4.0 m｜家具候选 22（采用 13）｜灯位 28｜完整性 6/6 ✓；叠加核对图渲染正确。
- **新增文件**：`standalone/app_tk.py`（原生窗口壳）、`standalone/tools/overlay_png.py`（核对图 PNG 版，几何复用 overlay.py）、`standalone/_pyi_runtime_hook.py`（启动即写日志）、`build_exe.ps1`、`make_exe_delivery.ps1`、`exe_使用说明.txt`、`standalone/samples/`（示例图纸随包）。
- **新增硬约束**（拿一天时间换的，见 AGENTS.md）：打包必须用 `.exe-env` 精简环境；不要再用 pywebview；不要用 anaconda 直接打包；ps1 必须带 BOM。
- **清场已完成（2026-10-12）**：删 `.pyi-build`（50.7 MB）、`dist\光枢图纸导入\`（141.1 MB）、`dist\_交付\光枢图纸导入\`（140.9 MB），共回收 ~333 MB；保留 `dist\_交付\光枢图纸导入_v0.1_win64.zip`（66.0 MB，交付件）与 `.exe-env`（273 MB，重建要用）。git status 干净。
- **分工变化（2026-10-12）**：**Mac 侧已在做进一步开发**，Windows 侧到此收尾 —— 脱敏 / 复扫 / 开仓推送 / 报表目标值一致化 / 眩光页**移交 Mac 侧推进**，本仓不再排。本仓职责回到：开发态源与打包源（`standalone/` + `build_exe.ps1`）。
- **上次做到**：本轮洁癖收尾 —— 补 `LICENSE`（MIT / cjh-blip）✓；清可再生残留 82 个文件（`.test-out/`、`standalone/work/`、各处 `__pycache__/`）✓；仓库 status 干净 ✓。
  ➜ **交接区产物（不动）**：给 Mac 的信与材料 11 份 + 给老师的三份（软件说明书 v0.1 / 结果页轻版·图片 347 KB / 结果页轻版·可搜索 40 MB）+ 脱敏平面图 SVG/PNG + 映射表 v2 + 同源报表 301.8 MB。
- **遗留**：
  1. ✅ **交付邮件（2026-10-12 已发）**：材料备齐并发出（说明书 + 结果页关键页 347 KB + 界面截图 + 软件 zip）
  2. **交付后队列（2026-10-13 更新）**：脱敏（原清单 7 排除 / 6 路径 / 4 标识 / README 数值，**新增两件** `app_tk.py`、`tools/overlay_png.py`）→ **Mac 复扫**（最后一道闸）→ 开仓 `optiflow-plan-import` → 推送（需 cjh 点头）。⚠️ 原队列里的“打包 exe”**已完成**（2026-10-12，方案改为 exe 自带 `--tool` 分发，**非进程内 import**，见上方收尾段）；**本仓无 remote** ✗ —— 推送这件事排在开仓之后，不是现在。
  3. **报表目标值 ≥500→≥750 一致化 ＋ 加眩光页 → 已由 Mac 接走 ✓**（2026-10-12，我方队列划掉）。
  4. **C（契约层统一）已批（2026-10-13 cjh 同意）**：第一刀 = 单一口径 + 跨语言断言 + `action-contract.md`，**Mac 开工，我方 0 工时**；第二刀 = 我方 1 天（Tk/CLI 改查表 0.5 + 回执补 state/evidence 0.5），**等 Mac 第一刀落地知会后同步开工**。
  5. **仍待 cjh 单独点头（“大部分同意”不覆盖）**：`dialux-compiler` 9 个未提交文件（UGR/报表，等**审**）；置顶瘦身判级（隔壁窗口的线，要逐项拍，不在本仓）。
- **上次做到**：`b62459c` —— **独立版做成并实测**（`standalone/`：`core.py` 迁 Python + 零依赖本地网页壳）
  - CLI 一条龙 ✓：房间 17 点 / 97.665 m² / 高 4.0｜家具候选 22（采用 13）｜灯位 28｜完整性 6/6；叠加图 218 线/22 块；STF + 13 件模型 + 落位计划
  - HTTP API ✓：`/api/parse`、`/api/overlay` 均返回正确；界面 200 · 10 KB（已截图看过）
  - **不依赖 Hana、不依赖 Node**；与 Hana App **共用同一份核心逻辑**（`core.py`）
- **本次洁癖收尾（neat-freak）**：
  - 补 **`AGENTS.md`**（原先没有规则文件）+ 项目级 **`README.md`**（原先只有 App 内的 README）
  - 事实面：代码 `changed-and-verified`｜运行态 **独立版 verified-current / Hana App `pending`（重装后 RPC 断，需界面重载）**｜文档 `changed-and-verified`｜规则 `changed-and-verified`｜工作区 `pending`（残留待确认，见下）
  - 删除候选（**未确认前不删**）：`standalone/work/`（测试产物）、各 `__pycache__/`、`.test-out/`（测试输出）；均已在 `.gitignore`
  - ③ `tools/make_all_furniture.py` + `make_combined_mesh.py`（**直接收编**本链已跑出 13 件模型的生成器，不重写）→ App 新增 `/inputs` 路由
  - ⑤ `tools/report.py`（fitz 抽 DIALux 报告文本层 → 10 项数值 + 对标国标 + 渲染 HTML）→ App 新增 `/report` 路由
  - 新增小检验 `tests/report_test.mjs`：**15 项全绿**（含“把旧账数字喂给抽数器也要能读出来”的反证）
  - 人工看过报告 HTML：照度达标/均匀度未达标/LPD与UGR待核，**还顺手暴露了色温矛盾**（CCT 3000K 不达 3300–5300K）
- **无偏审查结论（需记住）**：
  - 它抓到一个**真 bug**：面板导出 STF 漏传 `dxf_lum` → 灯位算不出来；而测试当时绕过了产品路径，绿灯照不出来。→ 已修（三个动作共用 `planBody()`；STF 改走与测试**同一个函数** `buildStfFromIrPath`）。
  - 另四条实伤均已修：`hana.resources.pick` 入参形状不符、`overlay.py` 段过滤是死代码（BLOCKS 图元混进底图，已修：底图线条 348→218）、主题变量名与宿主注入清单不符、测试缺样本时静默绿灯（现显式 SKIP + 非 0 退出）。
  - 它判「标准 1 的家具 13 件」**当时不达标**（代码只能产出 22，且交付方单方面改了考卷）→ 已修为**双口径**：候选 22 / 采用 13 / 排除 9，三项都有断言。
  - 它列出的「未验到」仍成立：**运行时、宿主 API 行为、子进程是否越 dataDir、布局图单独解析的灯位数、叠加“重合”的几何比对**——一律真机定。
- **遗留**：
  0. ✅ **真机 bug 已修（`b418584` + 本次）**：App 运行时调解析器报 `ModuleNotFoundError: No module named 'ezdxf'`。根因经完整复现钉死：**`ezdxf` 只装在 user-site**（`%APPDATA%\Python\Python311\site-packages`），而**宿主做了 Python 隔离**（等效 `PYTHONNOUSERSITE=1`）把它挡掉。修法：子进程环境**不再继承，显式构造** —— 剥掉代理与 `PYTHON*` 污染，把解释器 site-packages、**user-site（双候选扫，容忍 APPDATA 不对）**、仓库与 `src` 都写进 `PYTHONPATH`。已用“带毒素跑测试”验证：`PYTHONNOUSERSITE=1` 与错 `APPDATA` 两种 hostile 下均 PASS ✓。
  1. ⚠️ **App 运行时只差最后一步复验** —— 需 cjh 再确认一次安装（新暂存单）；装完我直接调 `plan_parse` 就能定论。
  2. **四瓣桌**：解析器 IR 只抓到四分之一（叠加图会露出这一块），建模时已用 DXF 四段弧补全 —— 已知局限，不掩盖。
  3. v0.1 **只吃 DXF**（不吃 DWG）；`REPO`/`PY` 路径硬编码本机；未做设置项。
  4. 房间净高默认 4.0 —— 故意覆盖 ParseConfig 里的 2.8。
- **下一步**：cjh 在界面确认安装 → 打开卡片 → 按《交付单》下半的验收清单逐条走一遍（重点是第 1、2、3 条功能项与三条边界项）。
- **验收墙记录**：0 次连续不过（尚未进入运行时验收）。
- **Git**：仓库 `D:\homework\optiflow-app`（独立仓库）；`39023cc` 骨架 → `f0350fa` 功能。**未推送**（skill 纪律：上传前需用户点头）。
