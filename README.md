# 光枢 · OptiFlow Plan Import

把**照明平面图纸**变成**可核对的 DIALux 输入**、再变成**报告**的一条链。

当前发布件 **v0.9.0**（2026-12-10）：界面拆成三份源、图纸与参数可收起、核对图可缩放／分层／点灯位看坐标、支持暗色模式。引擎与产物格式未变，旧 run 照读。

> 仓库代码已到 **v0.11.0**（**未发布**，见 `CHANGELOG.md`）：在 v0.10.0（灯具选择面板、IES 身份链、落灯方案）基础上补齐 D1（STF 灯名按型号归并、按方案批量换型、开放 `calc_surfaces` HTTP 入口）。产物格式与 0.9.x 一致。

> **最近一次真机验证（2026-12-11，v0.11.0 开发态）** —— 208 工程 D1 批量换型核心闭环在 DIALux evo 14.1 实测通过（`run-cd64e714ee`：`28` 盏 / `2` 原型，坐标 `28/28` 匹配）；17 桌面计算面闭环与「按型号批量换型」按钮重启后一键复验待跑，桌面发布件仍为 **v0.9.0**（2026-12-10）。

三种用法，一份核心：

| 形态 | 给谁 | 依赖 |
|---|---|---|
| **exe**（`dist\光枢图纸导入\`）| **交付/别人用** | **什么都不用装**：Windows 原生窗口（WebView2 壳，tkinter 为回落），双击即开，不依赖 Python / Node / 联网 |
| 开发态（`standalone/`）| 自己改的时候 | 本机 Python + 解析器仓库 |
| **Hana App**（`optiflow-plan-import/`）| 开发时顺手用 | Hana |

## 它做什么（五段）

```
① 识别      图纸(DXF) → IR（房间轮廓 / 家具 / 灯点坐标）
② 校验      六项完整性检查 + 叠加核对图（生成轮廓压在图纸线条上，一眼看对不对）
③ 生成输入   DIALux 房间文件（STF）+ 家具模型(.3ds) + 家具落位表
④ 计算       DIALux 真机跑（自动化，前置条件与耗时写在界面按钮上）
⑤ 出报告     从 DIALux 报告抽实测指标 → 套模板渲染（Mrite 式）
```

## 怎么用

**交付形态（exe）**：解压 → 双击「光枢图纸导入.exe」→ 填房间布局图路径（灯具图可空）→「一条龙（解析、核对、输入）」。
软件里自带两张示例图纸，点「填入示例路径」即可复现下面的数字。

**从源码跑**（开发态）：

```bash
python standalone/app_tk.py              # tkinter 壳（WebView2 不可用时的回落）
python standalone/app.py                 # 网页壳（exe 装的就是它对应的 WebView2 壳）
python standalone/app.py --cli --dxf 布局图.dxf --dxf-lum 灯具图.dxf --repo <dialux-compiler 路径> --out out/
```

**重新打包**：`build_all.ps1` 一条命令出三件（壳+后端 → 安装包 → 绿色版 zip）；交付包另跑 `make_exe_delivery.ps1` 把绿色版 + 使用说明打成带说明的 zip。打包脚本需 UTF-8 带 BOM（见 `AGENTS.md`）。界面源在 `standalone/ui_src/`（`index.html` / `app.css` / `app.js`）；改 UI 后跑 `python standalone/tools/build_ui.py` 生成 `standalone/ui.html`，不要直接编辑产物。

## 实测基准（用来判断有没有跑歪）

```
实测（示例_小会议室，CLI 实跑 2026-12-09）：7/7 项完整性检查通过，净面积 48.0 m²。旧 97.665 m² / 825 lx 那组基线来自别的样本，历史记录见 `dev-state.md`，别当本机默认样例。
```

### DIALux 真机基线（v0.6.6，2026-12-09）

```
示例·小会议室 8×6 m（48 m²）→ 12 盏 Opple 3500 lm / 30 W
Ē = 516 lx · U₀ = 0.52 · LPD = 7.5 W/m²
四步：启动 → 建房间（STF 11 步）→ 导入型号（catalog got=LEDPanelRc…140063718）→ 落灯 12/12 → 计算 + 导出 PDF
```

> 报告 PDF 走 DIALux 打印通道 →「Microsoft Print to PDF」：报表页没有独立的「导出 PDF」按钮，这是唯一出口。

## 小检验

```bash
node tests/parse_test.mjs      # 摘要与基准值（13 项）
node tests/outputs_test.mjs    # 叠加图与 STF（9 项）
node tests/report_test.mjs     # 输入生成与报告抽数（15 项）
```
缺样本会显式 SKIP 并**非 0 退出**——不让"什么都没跑"看起来是绿的。

## 文档

- `逻辑链合同_v0.1.md` —— 五段契约（每段的输入/输出/判据）
- `交付单_v0.1.md` —— 逐条可判的验收清单
- `dev-state.md` —— 现状、坑与下一步
- `AGENTS.md` —— 给下次会话/接手者的边界与命令

## 已知边界

- 只吃 **DXF**（不吃 DWG）；开发态靠解析器仓库，**exe 已把解析器收进包内**
- **UGR 已计算但报告无带标签值**；价格待选型表
- DIALux 那一段（第④段）**已自动化**（2026-10-23 全链通：`mode→print→printer→save→wait→done` 六步，单跑 16.5 秒）；人只在没装过环境的机器上做一次双击验收
- exe 当前发布件 **v0.9.0（2026-12-10）**：绿色版 `dist\光枢图纸导入_v0.9.0_win64.zip`（76,436,512 字节 / 72.90 MB，2139 文件）；带说明的交付 zip `dist\_交付\光枢图纸导入_v0.9.0_win64.zip`（76,444,171 字节 / 72.90 MB，2165 条目，含 `使用说明.txt`）；安装包 `dist\安装\光枢图纸导入_v0.9.0_win64_setup.exe`（57,425,727 字节 / 54.77 MB）。历史交付见 `dist\` 与 `dist\_归档\交付历史\`。
- 六项指标**只回读平均照度**；U₀ / LPD / UGR / Ra / CCT 仍无稳定回读通道
- 落灯 z 坐标的落盘值未核对（界面回读 4.0，`.evo` 里读到 0）
