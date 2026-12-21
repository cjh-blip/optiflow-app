# 光枢 · OptiFlow Plan Import (`v1.14.0`)

<p align="center">
  <strong>把照明平面图纸与三维空间布局，变成可核对的 DIALux 输入、可验证的国标合规算例与可追溯的交付包</strong><br/>
  <em>Turn architectural DXF drawings &amp; 3D room scenes into verifiable DIALux inputs, GB/T 50034-2024 compliance checks, and auditable delivery packages.</em>
</p>

<p align="center">
  <a href="#中文版">中文</a> | <a href="#english">English</a> ·
  <a href="https://cjh-blip.github.io/optiflow-app/">在线互动官网 &amp; 3D 沙盒 / Live Showcase &amp; 3D Sandbox</a>
</p>

<p align="center">
  <img alt="Version v1.14.0" src="https://img.shields.io/badge/version-v1.14.0-e8923c?style=flat-square"/>
  <img alt="Tests 1,819 passed" src="https://img.shields.io/badge/tests-1%2C819%20passed%20(370%2B863%2B586)-2f7a4f?style=flat-square"/>
  <img alt="Platform Windows x64 Offline" src="https://img.shields.io/badge/Windows%20x64-%E7%A6%BB%E7%BA%BF%E9%9B%B6%E4%BE%9D%E8%B5%96%20exe-444444?style=flat-square"/>
  <img alt="License MIT" src="https://img.shields.io/badge/license-MIT-c9741f?style=flat-square"/>
</p>

<p align="center">
  <img src="assets/showcase/demo_v114.gif" alt="光枢 v1.14.0 主流程演示 / Guangshu v1.14.0 Workflow Demo" width="900"/>
</p>

---

[中文](#中文版) | [English](#english)

---

## 中文版

> **互动官网与零后端在线 3D 沙盒**：[https://cjh-blip.github.io/optiflow-app/](https://cjh-blip.github.io/optiflow-app/)  
> **当前工程基线**：`v1.14.0`（三仓全量单测 **`1,819 passed, 14 skipped, 0 failed`**；`optiflow-app @ 64611d5` + `OptiFlow v1.12.2 @ b147ea8` + `dialux-compiler v0.13.2 @ 2f3104e`；已完成 `D:\dev` 双路径隔离打包冒烟，待统一合入 `main` 与发布 Release）。

### 1. 光枢解决什么问题

传统室内照明仿真从 CAD 图纸到 DIALux 交付存在四道高摩擦断点：图纸单位与重复图块识别失真、逐盏手工放灯与换型耗时、家具几何尺寸与朝向靠人工猜、预估结果与真机 DIALux 报告口径混用。

**光枢（Guangshu / OptiFlow Plan Import）** 通过一条可追溯、可中断续跑、且在代码层强制区分「离线预估」与「真机实测」的工程管线，打通五段主航道：

1. **图纸识别与 3D 交互建模**：支持 DXF（`layouts + luminaires`）自动解析为标准 `ir.json`，或直接通过 `v1.14.0` 内置离线 **Room3D**（Three.js ES 模块）零 CAD 拖拽建房、摆放 171 款实测 `.m3d` 家具与布灯。
2. **七项完整性检查与叠加核对**：生成轮廓、家具、灯位压在原图纸线条上的 `overlay.svg` 与三级家具命中徽章（`B` 内置库 → `A` `.3ds` → `Cuboid`）。
3. **选灯、IES 指纹链与生成输入**：按「同房间 + 去序号符号 + 类型」生成 `lamp_plan.json`（锁定 `ies_sha256` 身份链），导出对齐 DIALux 的 `room.stf` 与 `stf_luminaires.json`。
4. **DIALux 真机自动化与原地换型**：基于 Win32/UIA 自动启动空白 DIALux（或打开既有 `.evo` 保留家具原地换型），执行 `B→A→Cuboid` 三级 3D 家具装填、按原型批量换型（`D1` 动作数 = 型号数而非灯数）、计算工作面/计算点并导出原生矢量 PDF。
5. **同 run 对账与国标交付包**：coord-aware 解析 51 页矢量 PDF 抽数，对照 `GB/T 50034-2024` 判据输出 `方案报告.html`、`report.json` 与带 `manifest_sha256.json` 的交付包。

---

### 2. 界面与功能四宫格预览

| 图纸核对与三级家具识别 | `v1.14.0` Room3D 离线三维房间设计器 |
| :---: | :---: |
| <img src="assets/showcase/01_cad_overlay.png" alt="208 室 CAD 叠加核对与家具识别" width="440"/> | <img src="assets/showcase/02_room3d_editor.png" alt="v1.14.0 Room3D 离线三维房间照明设计器" width="440"/> |
| 208 真实会议室 CAD 叠加核对图（`97.665 m²` / `28` 灯位 / `16/25` 家具）与 7 项完整性检查 | 纯离线 Three.js ES 模块，右手系 Z-up + 171 款实测 `.m3d` 偏心枢轴 + OBB 防穿墙与实时热力图 |

| 满功率 vs DALI 调光对比热力图 | 元认知三门 / 国标 RAG 与中英双语切换 |
| :---: | :---: |
| <img src="assets/showcase/03_dali_isolux.png" alt="208 室满功率与 DALI 调光同色标热力图对比" width="440"/> | <img src="assets/showcase/04_meta_bilingual.png" alt="元认知三门诊断与中英双语切换" width="440"/> |
| 同色标对比：满功率 `9.71 W/m²` → DALI 调光 `6.11 W/m²`（预估节能 `37.1%`） | 元认知三门防伪签闸门 / `GB/T 50034-2024` 条文检索 + 实时 `zh-CN / EN` 双语界面切换 |

---

### 3. 核心亮点（截至 `v1.14.0`）

- **`v1.14.0` 离线 Room3D 三维设计器（`standalone/room3d/`）**：零 npm / 零 CDN / 零 React；死守光枢/DIALux 右手系 Z-up（米），锁定 171 款室内 `.m3d` 包围盒与偏心枢轴 `placement_pos_m`；支持 OBB 防穿墙（含 L 型凹房间）、贴墙吸附、SAT 重叠提醒、`80` 步撤销栈与实时预估热力图，并双向读写 `ir.json` 与 `.stf`。
- **同 run 灯具身份链闭环（P0）**：以同 run `lamp_plan.json` 为唯一权威，`verify_evo_against_plan` 逐原型校对型号、盏数与配光文件名；坐标感知 PDF 解析消除制造商 `Opple` 顶替型号的历史失真。
- **D1 按原型批量换型与 Win11 原生矢量 PDF**：28 盏灯归并为 2 个原型，STF 导入后按型号一次替换，大幅压缩 UIA 动作数；`WM_GETTEXT` + `EM_REPLACESEL` 跨进程读回硬门禁打通 DIALux 14.1 原生「另存为 → PDF」导出。
- **LM-63 `< 20 ms` 光度预估与 PGD DALI 调光求解**：纯 NumPy 支持横向对称折叠与遮挡，208 室（28 盏 / 324 点）评估仅 `15.63 ms`、PGD 调光求解 `3.57 ms`（`9.71 → 6.11 W/m²`，预估节能 `37.1%`）。
- **494 条内置家具库与三级 `B → A (.3ds) → Cuboid` 装填**：内置实测目录（SHA-256 留痕），`v1.13.2` 引入 `_m3d_geom.py` ACIS 旋转修正、质心补偿 `placement_pos_m` 与四向靠墙朝向，世界包围盒误差 `0.0000 m`。
- **三道工程诚实护城河**：IES `sha256` 进场即验（拒伪造）、Gate 3 缺真机 PDF 硬拒绝签发 `compliance_verified`、未满 `20` 房 DIALux 盲测校准前预估强制标 `uncalibrated_relative_ranking_only`。

---

### 4. 四仓解耦架构

```mermaid
flowchart LR
    APP["optiflow-app (v1.14.0 @ 64611d5)<br/>WebView2/HTTP 桌面壳 · Room3D · 交付与双语 UI"]
    OF["OptiFlow (v1.12.2 @ b147ea8)<br/>LM-63 光度/DALI · 元认知三门 · 494 家具库 · .evo 检验"]
    DC["dialux-compiler (v0.13.2 @ 2f3104e)<br/>DXF 解析 · STF 编译 · Win32/UIA 真机执行器"]
    CAT["dialux-furniture-catalog<br/>494 条实测 DIALux 家具清单与 .m3d 几何基准"]

    APP -->|"JSON / HTTP / run manifest"| OF
    APP -->|"ir.json / room.stf / UIA Action"| DC
    OF -->|"内置 494 条目 + 171 .m3d 偏心几何"| CAT
    OF -->|"调用 / 对账 .evo & PDF 报告"| DC
```

---

### 5. 三步极简上手与开发态命令

#### 交付形态（Windows x64 离线零依赖，无需 Python / Node / 联网）

1. **下载安装**：获取 `guangshu-v1.14.0-win64-setup.exe`（`55.53 MB`）或绿色免安装版 `guangshu-v1.14.0-win64.zip`（`75.21 MB`），解压或安装到非中文受限沙箱路径外即可。
2. **启动与载入**：双击 `光枢.exe`，在「开始」页点击 **「208 真实工程回归」** / **「试用空房示例」**，或切换至 **「3D 房间设计」** 直接拖拽建房与布灯。
3. **核对、预估与真机交付**：查看 CAD 叠加核对与 DALI 调光预估；如需真机出图，连接本机 DIALux evo 14.1 执行换型、计算、原生矢量 PDF 回读与交付包导出。

#### 开发态命令

```powershell
# 1. 启动网页工作台（含内置 Room3D 3D 设计器）
python standalone/app.py

# 2. 启动 tkinter 回落壳 或 离线 CLI 管线
python standalone/app_tk.py
python standalone/app.py --cli --dxf standalone/samples/208_真实工程回归/布局图.dxf --dxf-lum standalone/samples/208_真实工程回归/灯具图.dxf --repo D:\dev\dialux-compiler --out out/

# 3. 修改 standalone/ui_src/ 后确定性重建与一致性检查
python standalone/tools/build_ui.py
python standalone/tools/build_ui.py --check

# 4. 冻结打包（壳 + 绿色 ZIP + 安装包）与隔离冒烟
powershell -ExecutionPolicy Bypass -File build_all.ps1
python scripts/accept_packaged.py D:\dev\_smoke_v1140 --smoke-port 8796
```

#### 三仓门禁与测试基线（`回执_第一段收口与冒烟.md` 实测）

| 仓库 | 分支 | HEAD SHA | 全量单测结果 | 静态门禁 |
|---|---|---|---|---|
| `optiflow-app` | `feat/webview2-shell` | `64611d5b6ffd1f5f6dd8820fb243fcc4eb2901c7` | **`370 passed, 1 skipped, 0 failed`** (`106.26s`) | `build_ui.py --check ok` |
| `OptiFlow` | `feat/v0.7-line-compose` | `b147ea829c46e6bf9a9405a4faa21df6023c4f64` | **`863 passed, 10 skipped, 0 failed`** (`87.13s`) | `ruff check src tests` clean |
| `dialux-compiler` | `fix/save-prompt-hardening` | `2f3104e0133eff0770ca3fc0bf08f566c6b788cc` | **`586 passed, 3 skipped, 0 failed`** (`11.49s`) | `ruff check src scripts tests` clean |
| **三仓合计** | — | — | **`1,819 passed, 14 skipped, 0 failed`** | — |

冻结产物基线（`build_all.ps1` `174s`）：壳 `dist\光枢\光枢.exe` `1,123,840 B`（`1.07 MB`）、绿色目录 `dist\光枢\` `159.8 MB / 2,222 文件 / 63 DLL`、绿色版 `guangshu-v1.14.0-win64.zip` `78,861,137 B`（`75.21 MB`）、安装版 `guangshu-v1.14.0-win64-setup.exe` `58,222,941 B`（`55.53 MB`）。

---

### 6. 208 真实会议室工程基准（`run-b39216a60b`）

| 轨道口径 | 关键实测 / 预估数据 | 约束与状态说明 |
|---|---|---|
| **真机 DIALux 全链实测**<br/>(`run-b39216a60b`, `11.9×8.78 m`, 层高 `3.98 m`) | • `28` 盏 / `2` 原型批量换型（`16` 盏点式面板灯 + `12` 盏线性条灯）<br/>• **`15/15` 独立桌面全达标**：`min Ē = 704 lx`（最差面 `45`），`min U₀ = 0.80`（最差面 `52`）<br/>• **`4/4` 异形桌计算点全达标**：`CP1~CP4 = 993 / 904 / 863 / 789 lx`<br/>• 整室参考工作面 `WP1`：`908 lx / U₀ 0.31`（仅审计参考，不参与桌面否决）<br/>• 交付产物：`51` 页原生矢量 PDF（`7,487,470 B` / `7.14 MB`），`complete=true, missing=[]` | 沿用 `run-b39216a60b` 双遍洁净真机闭环实测基准 |
| **离线光度预估 & PGD DALI 对比**<br/>(28 盏 / 324 网格采样点) | • 满功率预估：`9.71 W/m²`（总功率 `948 W`，预估均照 `770.9 lx`，计算 `15.63 ms`）<br/>• DALI 调光求解（目标 `500 lx / U₀ ≥ 0.50`）：**`6.11 W/m²`**（`596.35 W`，预估均照 `500.1 lx`，求解 `3.57 ms`）<br/>• 相对节能潜力：**`37.1%`** | 代码强制标为 `uncalibrated_relative_ranking_only`，严禁替代真机终审 |

---

### 7. 诚实已知边界

1. **真机全链基准定位**：DIALux GUI 真机全链基准沿用 `run-b39216a60b`；`v1.14.0` 已完成离线回归与 `D:\dev` 双路径隔离打包冒烟（Path A `8796` & Path B `8797`），真实桌面点击与真机 DIALux 复算待桌面环境复核。
2. **色温差异风险（Open）**：`run-b39216a60b` 实测 PDF 摘要回读 `cct_k = 3000 K`，而 `lamp_plan.json` 目标型号标称 `4000 K`，该差异作为独立 open 风险保留核查。
3. **预估校准边界**：尚未完成 `>= 20` 间独立房型的 DIALux Oracle 盲测校准，离线预估照度维持 `uncalibrated_relative_ranking_only`（仅作相对选型与调光排序参考）。
4. **PDF 指标回读边界**：`UGR`、部分型号 `Ra`/`CCT` 尚无稳定的自动化报告回读通道，缺项在界面与 `report.json` 中显式留空或标 `missing`。
5. **输入格式边界**：CAD 输入仅支持 **DXF**（不支持直接读取原生 DWG）。

---

## English

> **Interactive Showcase & Zero-Backend 3D Sandbox**: [https://cjh-blip.github.io/optiflow-app/](https://cjh-blip.github.io/optiflow-app/)  
> **Baseline (`v1.14.0`)**: **`1,819 passed, 14 skipped, 0 failed`** across 3 repositories (`optiflow-app @ 64611d5`: `370 passed`; `OptiFlow v1.12.2 @ b147ea8`: `863 passed`; `dialux-compiler v0.13.2 @ 2f3104e`: `586 passed`). Dual-path isolated packaging smoke tests passed; currently staged on local branch `feat/webview2-shell` pending merge to `main` and Release publishing.

### Overview

**Guangshu (`optiflow-app`)** bridges architectural CAD drawings / 3D room layouts and auditable DIALux evo simulations:

1. **DXF Parsing & Offline Room3D Modeling (`v1.14.0`)**: Parse DXF floor/luminaire plans into `ir.json`, or author/adjust rooms directly in the built-in zero-CDN Three.js **Room3D** designer (`standalone/room3d/`, right-handed Z-up meters, 171 measured `.m3d` furniture presets with eccentric pivot offsets, OBB wall-collision guard, SAT overlap alerts, and real-time preview heatmap).
2. **7-Check Integrity & Visual Overlay**: Generate `overlay.svg` over original CAD geometry and resolve 3-tier furniture placement (`B` built-in 494 catalog → `A` `.3ds` import → `Cuboid` fallback).
3. **IES Fingerprint Chain & STF Export**: Group luminaires into `lamp_plan.json` locked by `ies_sha256` and compile DIALux-ready `room.stf` + `stf_luminaires.json`.
4. **DIALux Automation & In-Place Retrofit**: Launch clean DIALux via WMI or inspect existing `.evo` containers (`RelDefinesByPrototype`) to replace luminaires by prototype (`D1` batch replacement), place 3D furniture, run surface/point calculations, and export native 51-page vector PDFs (`WM_GETTEXT` + `EM_REPLACESEL`).
5. **Same-Run Closure & Compliance Packaging**: Coordinate-aware PDF parsing against `GB/T 50034-2024`, dual-track `estimate` vs `actual` reporting, and SHA-256 verified delivery bundles.

### 4-Repository Architecture

```mermaid
flowchart LR
    APP["optiflow-app (v1.14.0 @ 64611d5)<br/>WebView2/HTTP Shell · Room3D · Delivery & Bilingual UI"]
    OF["OptiFlow (v1.12.2 @ b147ea8)<br/>LM-63 Photometry & PGD DALI · Metacognitive Gates · 494 Catalog"]
    DC["dialux-compiler (v0.13.2 @ 2f3104e)<br/>DXF Parser · STF Compiler · Win32/UIA Automation"]
    CAT["dialux-furniture-catalog<br/>494 Built-in DIALux Furniture Specs & .m3d Geometry"]

    APP --> OF
    APP --> DC
    OF --> CAT
    OF --> DC
```

### Quickstart (3 Steps)

1. **Install / Extract**: Download `guangshu-v1.14.0-win64-setup.exe` (`55.53 MB`) or portable `guangshu-v1.14.0-win64.zip` (`75.21 MB`) — zero Python/Node/internet dependencies required at runtime.
2. **Load or Design**: Launch `光枢.exe`, load the built-in `208_真实工程回归` sample on the Start page, or switch to **Room3D** to design a room and export `ir.json` / `.stf`.
3. **Evaluate & Run DIALux**: Inspect CAD overlay checks and PGD DALI dimming estimates (`< 20 ms`), or connect local DIALux evo 14.1 for batch luminaire replacement, calculation, native vector PDF readout, and ZIP delivery.

```powershell
# Development run & checks
python standalone/app.py
python standalone/tools/build_ui.py --check
powershell -ExecutionPolicy Bypass -File build_all.ps1
```

### 208 Real Meeting Room Benchmark (`run-b39216a60b`)

- **Real DIALux GUI Run (`11.9 × 8.78 m`, `3.98 m` ceiling)**: `28` luminaires / `2` prototypes (`16` point panels + `12` linear trunking); **`15/15` desk workplanes compliant** (`min Ē = 704 lx`, `min U₀ = 0.80`); **`4/4` calculation points compliant** (`CP1–CP4: 993 / 904 / 863 / 789 lx`); `WP1` (`908 lx / 0.31`) audit-only; **`51`-page native vector PDF** (`7,487,470 B` / `7.14 MB`), `complete=true, missing=[]`.
- **Offline LM-63 + PGD DALI Dimming (`uncalibrated_relative_ranking_only`)**: Full power `9.71 W/m²` (`948 W` / `770.9 lx`, `15.63 ms`) → DALI dimmed `6.11 W/m²` (`596.35 W` / `500.1 lx`, `3.57 ms`), **`37.1%` estimated power reduction**.

### Known Honest Boundaries

- **Real-machine DIALux baseline**: Continues to reference verified run `run-b39216a60b` (`v1.14.0` passed offline regression + dual-path isolated smoke tests in `D:\dev`; interactive desktop DIALux re-verification pending user desktop run).
- **CCT discrepancy (`3000K` vs `4000K`)**: Observed in `run-b39216a60b` PDF readout vs `lamp_plan.json`; tracked as an open verification item.
- **Oracle calibration**: `< 20` independent rooms blind-tested against DIALux so far; all offline photometric estimates strictly carry `uncalibrated_relative_ranking_only`.
- **PDF readout & CAD format**: UGR and some `Ra`/`CCT` fields lack a reliable automated PDF extraction channel (`missing` reported explicitly); CAD parser supports `.dxf` only (no native `.dwg`).

### License

[MIT](LICENSE)
