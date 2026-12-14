# 光枢 · OptiFlow Plan Import

把**照明平面图纸**变成**可核对的 DIALux 输入**、再变成**报告**的一条链。

当前正式发布件 **v0.11.0**（2026-12-14，三仓同步 Release）：在 v0.9.0 界面升级与 v0.10.0（内置 26 件 IES 灯库、sha256 身份链、落灯方案）基础上，补齐 D1 按型号批量换型、DIALux 14.1 原生另存为 PDF、多工作面/计算点报告回读、`.evo` 容器毫秒级快检、五步断点续跑与离线 IES/DALI 调光看板；工程与报告格式向后兼容，旧 run 照读。

> **最近一次真机验证（2026-12-14，v0.11.0 正式版）** —— 208 真实工程（`run-b39216a60b`）完成同输入连跑两遍全链真机闭环（`28` 盏 / `2` 原型批量换型、15/15 桌面计算面全达标 `min U₀=0.80`、4/4 计算点 `CP1~CP4`、51 页原生矢量 PDF `7,487,470 B`，交付 `complete=true, missing=[]`），并经 `D:\dev` 双路径冒烟验证通过。

三种用法，一份核心：

| 形态 | 给谁 | 依赖 |
|---|---|---|
| **exe**（`dist\光枢图纸导入\`）| **交付/别人用** | **什么都不用装**：Windows 原生窗口（WebView2 壳，tkinter 为回落），双击即开，不依赖 Python / Node / 联网 |
| 开发态（`standalone/`）| 自己改的时候 | 本机 Python + 解析器仓库 |
| **Hana App**（`optiflow-plan-import/`）| 开发时顺手用 | Hana |

## 它做什么（五段）

```
① 识别      图纸(DXF) → IR（房间轮廓 / 家具 / 灯点坐标）
② 校验      七项完整性检查 + 叠加核对图（生成轮廓压在图纸线条上，一眼看对不对）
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

> 报告 PDF 默认优先走 DIALux 14.1 原生「另存为 → PDF」矢量导出（`mode="auto"`）；若遇非取消类导出异常，自动降级至「Microsoft Print to PDF」打印通道。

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
- exe 当前发布件 **v0.11.0（2026-12-14）**：绿色版 `dist\光枢图纸导入_v0.11.0_win64.zip`（`76,647,884` 字节 / `73.10 MB`，Release 资产名 `guangshu-v0.11.0-win64.zip`）；安装包 `dist\安装\光枢图纸导入_v0.11.0_win64_setup.exe`（`57,596,763` 字节 / `54.93 MB`，Release 资产名 `guangshu-v0.11.0-win64-setup.exe`）；桌面便携副本 `D:\cjh\桌面\光枢_v0.11.0`。历史交付见 `dist\` 与 `dist\_归档\交付历史\`。
- 报表已支持多工作面（`Ē` / `U₀` / `LPD`）与计算点照度回读；**UGR / Ra / CCT 仍无稳定自动回读通道**
- `.evo` 内局部 `RelAggregates` z 坐标与 D1 STF 绝对挂高口径已实证对齐（见 `dev-state.md`）
