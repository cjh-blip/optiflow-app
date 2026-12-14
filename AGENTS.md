# AGENTS.md · 光枢（OptiFlow Plan Import）

> 下次会话恢复上下文的入口，不是第二份 README。**只写「不看到就会犯错」的东西。**
>
> 2026-11-24 精简：状态、版本口径、待办一律移交 `dev-state.md`，本文件不再维护细节；环境事实、打包铁律、硬约束与人的决定全部保留。基准 commit `d5e55f3`。

## 这是什么

把**照明平面图纸**变成**可核对的 DIALux 输入**再变成**报告**的一条链，做成软件。
两个壳、一份核心：Hana App（自用/开发）+ 独立版（交付，不依赖 Hana/Node）。
初衷是模仿 **Mrite**（模板驱动出文档）+ **BetterGI**（识别 → 动作）。

## 开发分工（cjh 2026-10-28 改定，取代 2026-10-17 的红线）

**Windows 侧可开发。主力＝Hanako ＋ Code 模式（Code 模式必须指定项目文件夹才能动手）。**

- **能做的**：读代码、改代码、加功能、跑验证、写测试、打 exe、查分支与提交。
- **仍归 Mac 的**：`main` 的合入权与发布权（Release、公开仓推送、历史重写）。Windows 侧改完推 feature 分支，由 Mac 合。
- **动手前先看的**：本仓 `dev-state.md` 顶部、交接区最新一封 `_给Windows_`。
- **对外动作**（发 Release 附件、改公开仓、写交接信给出对外口径）前三思，涉及不可逆的仍要先问 cjh。
- 适用范围：光枢项目线（本仓 + `optiflow` + `dialux-compiler`）。与本口径不一致的以 cjh 当面为准。
- **历史备注**：2026-10-17 曾定「Windows 只做调试+打包，开发全交 Mac」，10-28 由 cjh 改定为上述口径。

## 怎么跑

```bash
# 一条命令从源码走到安装包（推荐，冷启 117 秒）
powershell -NoProfile -ExecutionPolicy Bypass -File build_all.ps1   # → 绿色版目录 / 绿色版 zip / 安装包

# 分步（排障或只想出其中一件时用）
powershell -ExecutionPolicy Bypass -File build_exe.ps1            # 打包 → dist\光枢图纸导入\光枢图纸导入.exe
powershell -ExecutionPolicy Bypass -File build_installer.ps1       # Inno Setup → dist\安装\
powershell -ExecutionPolicy Bypass -File make_exe_delivery.ps1     # 出交付 zip → dist\_交付\

# 开发态 · 命令行一条龙（判断逻辑有没有跑歪就用这个）
python standalone/app.py --cli --dxf <布局图.dxf> --dxf-lum <灯具图.dxf> [--pdf <报告.pdf>] --out <目录>

# 开发态 · 图形界面（同一份 core，三种跑法）
python standalone/app.py          # 起本地服务；exe 里的 Rust 壳就是把 ui.html 装进 WebView2
python standalone/app_tk.py       # tkinter 壳 —— 现在是 WebView2 不可用时的回落路线

# 小检验（三个，缺样本会显式 SKIP 并非 0 退出）
node tests/parse_test.mjs && node tests/outputs_test.mjs && node tests/report_test.mjs
```

Hana App 侧：`node <hana-vibecoding>/scripts/check_app.mjs optiflow-plan-import`；改完**必须重装**才生效
（`extension_manager install kind=app source={type:"local", path:...}` → 用户在界面确认）。

## 技术栈与依赖

- 核心 **Python 3.11**（本机 `D:\dev\anaconda3\python.exe`）+ `ezdxf`（解析器要）+ `PyMuPDF`/`pypdf`（读报告）
- **打包环境（2026-12-08 起）**：`D:\dev\guangshu-packenv`（Python 3.11.15，24 个包 / 276 MB），精确版本固化在 `requirements_exe.txt`；`build_exe.ps1` 默认用它，可用 `GUANGSHU_PY` 覆盖。实测产物 **155.9 MB / 2,128 文件 / 63 DLL**（v0.5 是 158 MB / 63 DLL），构建约 1 分 30 秒。
  ⚠️ **别用 anaconda 直接打包**（仍然成立）：会顺着它把 torch / torchvision / cv2 / tensorflow / transformers 拖进来，实测 2,298 MB / 203 DLL（14.5×），而两仓 `import` 计数全是 0。
  **`.exe-env` 已退役但别删**：2026-12-08 的对照显示，它的 `ctypes` 1114 跟着**路径**走（同样的 `python -m venv` 建在 `D:\dev`/`%TEMP%` 正常、建在 `D:\homework` 下失败），所以「它坏了」这条**没有证据**；它也没在 `D:\dev` 下复验过，既不能判好也不能判坏。
  **沙箱写域（旧结论已修正）**：曾记「二进制只能写 `D:\homework`，pip 下载被结构性堵死」。2026-12-08 在 `D:\dev` 建 venv + pip 联网装 24 个包**全部成功**——旧结论至少对 `D:\dev` 不成立。真正强的是下一条。
- **`D:\homework` 的映像加载限制（2026-12-08）**：这棵树里启动 PyInstaller 产物 / venv 解释器会 `0xC0000142` / `_ctypes` 1114；同一份 10 月打的 v0.5 整目录复制到 `D:\dev\gs_v05_probe` 就正常启动。**打包环境与冒烟副本都放 `D:\dev`**，验收在副本上跑，不在原地跑。
- **黑框闸（2026-12-08）**：所有控制台子进程带 `**NO_WINDOW`（dc `src/core/env.py`、壳 `standalone/core.py`；Rust `kill_tree` 的 taskkill 也带 `creation_flags`）。`tests/test_no_console_spawn.py`、`tests/test_no_console_window.py` 是静态闸，新增调用绕不过去。
- **出包验收口径**：`scripts/accept_packaged.py <dist> --smoke-port <port>`，**静态 + 冒烟都绿**才算「能跑」；「目录看着对 / 体积正常」不算证据。
- **交付前必做「换位置」实验（2026-12-08 起）**：把 `dist\_交付\…zip` 解到**陌生路径**（带中文和空格，如 `D:\dev\模拟别人的电脑\桌面\新建文件夹`）→ 直接从解压后的 `backend\GuangshuBackend.exe --serve --no-open --port 8797` 起服务 → `GET /api/samples`：
  - 返回的 `dxf` / `dxf_lum` 必须**指向解压后的新位置**，且 `Test-Path` 为真；
  - `/api/real/status` 要 200。
  2026-12-08 实测通过（`…\新建文件夹\光枢图纸导入\backend\_internal\samples\会议室_规则8x6_300lx\布局图.dxf`）。理由是示例路径由 `/api/samples` 运行时按 exe 位置算，**不是写死配置**；这个实验就是证明它没退化成写死。
- **路径输入的完整体验（2026-12-08）**：每个路径框 = 原生选择器 + 壳侧拖放。选择器走 `/api/pick?kind=<dxf|dxf_lum|pdf|ies|evo>`，后端起子进程经 `--tool tools/pick_file.py` 弹 tkinter 对话框（对话框必须独立进程：HTTP handler 是工作线程，线程里建 Tk 有坑）；`GS_PICK_FAKE` 供自动化测试。拖放必须在 Rust 壳接：WebView 页面拿不到拖入文件路径（Chromium 安全限制），`wry::DragDropEvent::Drop` → `UserEvent::Dropped` → 事件循环里 `evaluate_script` 调页面`__gsDropFiles(paths)`，按扩展名归位（第 1 个 .dxf → 布局、第 2 个 → 灯具，.pdf/.ies/.evo 同理）。
- **合成示例 DXF 两条铁律**：① 必须写 `$INSUNITS`（4=毫米、5=厘米，写错面积差 100 倍，且 4≠cm）；② 墙线必须闭合——留门洞会让房间环拼不上。家具用 LINE 拼矩形（别用 LWPOLYLINE），灯用 CIRCLE（半径要落在 parse_config 的 luminaire_circle_radius_range 内）。
- **验 HTTP 接口用 Python urllib 脚本**（`build_opener(ProxyHandler({}))`），别用 PowerShell curl/Invoke-RestMethod 拼中文 JSON——本机代理吃回环 + PS 对中文/反斜杠 body 的编码反复失败（2026-12-08 两次白跑）；探测一律读原始响应体，不靠字段名猜。
- 窗口壳：**Rust + wry + 系统 WebView2**（`shell/src/main.rs`，release 1.03 MB），承载 `standalone/ui.html`。界面源在 `standalone/ui_src/`，`ui.html` 是构建产物；改 UI 必须改源并跑 `python standalone/tools/build_ui.py`，`build_exe.ps1` 会在打包前跑 `--check`，漂移直接失败。
  回落路线：**tkinter**（`app_tk.py`），WebView2 预探测失败或 `builder.build()` 真失败时自动启用，**回落路径已演练过**（不是只看探测返回 false）。核对图在窗口里是 PNG（`tools/overlay_png.py`，几何仍复用 `overlay.py`）。
  ⚠️ **不要再用 pywebview** —— 它靠 pythonnet/.NET，开发态就崩 `Python.Runtime.Loader.Initialize`，已彻底移除。Edge `--app` 同样不行（页面能取走但脚本不执行），这两条 2026-10-30 实测都死了。
- Hana App 外壳：Node（官方 v2 App 脚手架，`manifestVersion: 2`）
- **解析器仓库**：`D:\dev\dialux-compiler`（开发态用 `--repo` / `GUANGSHU_REPO`；`REPO` 已做**三级回退中性化**：环境变量 → 包内 `parser/` → exe 同级 / 当前目录；**打包版已把 `src/` 收进包内 `parser/`**）
- 网页壳零第三方 Web 依赖（Python 自带 `http.server`）；**exe 走 HTTP**：Rust 壳自己 `bind(127.0.0.1:0)` 分配随机端口，每次启动生成 32 字节 token（64 hex），`/`、`/api/*`、`/file/*` 全要 `Authorization: Bearer`，首次导航走 `?t=` 例外。
  ⚠️ **给 WebView2 必须显式传 `--no-proxy-server`**：本机 Clash 会把 `127.0.0.1` 当远程流量吞掉，症状是页面渲染正常但所有 fetch 静默失败（被 `.catch()` 吃掉）。

## 目录与约定

| 位置 | 放什么 |
|---|---|
| `standalone/` | 两种壳共用的那份核心与资源：`core.py` + `core_*.py`（核心逻辑模块化拆分子文件，经顶层重导出兼容）、`app.py` + `app_*.py`（网页壳/CLI/`--tool` 及各领域模块；现役服务端 `.py` 均 `≤ 800` 行，由 `tests/test_v014_engineering_and_ui.py` 守护）、`app_tk.py`（**tkinter 壳，现为 WebView2 不可用时的回落路线**）、`ui.html`（构建产物；源在 `ui_src/`：`index.html` / `app.css` / `app.js`，由 `tools/build_ui.py` 拼回）、`samples/`（示例图纸，随包）、`tools/`（`overlay.py` 出 SVG / `overlay_png.py` 出 PNG / `report.py` / `make_*.py`）、`_pyi_runtime_hook.py`（打包后启动即写日志） |
| `optiflow-plan-import/` | Hana App（`manifest.json` / `index.js` / `ui/` / `tools/`） |
| `tests/` | 3 个 `.mjs` 端到端（解析 / 叠加 / 报告）+ Python 测试套件（`tests/` 与 `standalone/tests/`，实测计数见 `dev-state.md`）；放仓库根，**不放 App 目录** —— 打包器不支持排除 |
| `dist/` | 打包产物（`.gitignore` 内）：`光枢图纸导入\` 原始目录、`_交付\` 交付 zip |
| `build_exe.ps1` / `make_exe_delivery.ps1` | 打包 / 出交付包（均需 UTF-8 **带 BOM**，否则 PowerShell 5.1 按 GBK 读会把中文行解析炸） |
| `*.md` | `逻辑链合同_v0.1.md`（五段契约）、`交付单_v0.1.md`（逐条验收）、`dev-state.md`（状态）、`exe_使用说明.txt`（随交付件给用户） |

**两份 `tools/` 同源**（App 一份、standalone 一份），改一处要同步另一处。

**交付物落桌面（cjh 2026-12-09 定）**：出包验收通过后，把「绿色版 zip（含 `使用说明.txt`）+ 安装包 exe」复制到
`D:\cjh\桌面\光枢_v<版本>\`。旧版本**不自动删**（删除属红线，须先问）；桌面上同时存在多版时以文件夹名区分。

## 硬约束（拿真机崩溃换来的，别重犯）

1. **导入/创建类操作，只认"存盘后的对象计数"**（树里多节点 ≠ 对象真建了）
2. **层级/上下文切换必须读图确认**（单击树节点 ≠ 切换上下文）
3. **3D 视图只点工具栏/面板按钮**，不做对象选择、不拖拽
4. **改造/新建记录必须与能开版本同形**（逐字保留 + 纯追加，绝不重建整条记录）
5. **DIALux 计算是否成功，只认 `.rsl` 数据文件时间戳**（"点过按钮" ≠ "算过"）

**跑 DIALux 的顺序**（不按会静默失败）：房间版 STF 起手 → 家具走同名替换几何 → 灯位走阵列 →
**先点「删除结果」→ 再点「开始计算」▶** → 报表「显示完整报表」→ 打印 → Microsoft Print to PDF。

6. **打包链必须一次跑完，不能拆**（`sync → 打包 → 安装包` 都走 `build_all.ps1`）。平台仓随时在推进，中间隔着别的事情就会打到旧快照上；而旧快照不会报错，只会安静地把旧代码封进包。2026-10-30 真事：快照停在 10-28，包里 `report.py` 的缺陷 2/3 修复全是 0 命中，而编译成功/目录干净/体积正常/pytest 全绿四个绿灯照旧。
7. **新增任何快照/副本机制，先回答「谁负责把真相源灌进来」**。`build_exe.ps1` 现在会在 scrub 之前从 `D:\dev\OptiFlow`（或 `GUANGSHU_OPTIFLOW`）`/MIR` 重灌快照，并打一份差异摘要（来源仓 + 短 SHA + 新增/修改/删除 + 前 6 个文件名）。摘要全 0 才是正常的幂等状态。
8. **三份文档改前先查最近改动**：`AGENTS.md`、`design.md`、`dev-state.md` 是本仓并发写风险最高的三份。改之前先跑 `git log -1 --format="%h %ar" -- <文件>`，动过就先 `git fetch` 再改；改完在提交信息里写明基于哪个 commit。这比事后关键词计数可靠。2026-10-30 现场：`44f355d` 刚把壳体积写成 0.95 MB，半天后就过期了。
9. **断言退出码时禁止接管道**（`... | tail` 报的是 `tail` 的退出码，不是被检命令的）。要拿真实 rc 就单独跑一次，或 `set -o pipefail`。2026-12-08 两次同类翻车：README 的工具数抄错、`accept_packaged.py` 的 `rc=1` 被 `| tail` 显示成 `rc=0`——两次都是"看到了一个数字"就当成结论。**读退出码只用 `subprocess`**：`Start-Process -Wait` 的结果取决于窗口标志——`-NoNewWindow` 会返回进程码，`-WindowStyle Hidden` 或不给标志会**挂住不返回**（不是"还活着"，是在无桌面会话里建窗失败），所以它既不能读退出码也不能判活；bash 直接跑 exe 给 `127`（shell 的"起不来"，不是进程码）。同一天同一个 exe 被这两种方式反向误导过。
10. **判活按 CommandLine 匹配，不按任何 PID 列**。`ps -W` 的列是 `PID PPID PGID WINPID …`，第 4 列是 Windows PID，`Get-Process -Id` 要的也是它——把第 1 列或 WINPID 当 PID 会报出「进程已消失」而实际在跑。正确写法：`Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*PyInstaller*' } | Select-Object ProcessId`。2026-12-08 同一个坑踩了三次（我一次、协调者两次）。
11. **为什么验收必须看真产物：2026-12-08 一天里，九个会带着缺陷发出去的问题，有七个是测试套件看不见的。**
    - `MOUSEEVENTF_RIGHTUP` 常量等于 `RIGHTDOWN`（`release_all` 会**按下**右键而不是抬起）
    - `SendInput` 拒收按值传的 `Structure`
    - hwnd 匹配把**错的文档**报成 `found`
    - `_run` 的 `finally` 能把一次成功变成失败
    - 取消路径在什么都没跑时报「DIALux 里是半成品」
    - 模块级 `print` 污染 MCP 协议流
    - **打包 scrub 改写了 `.ies` 光度数据**（`825.03`→`800.03`，26 份命中 10 处）
    - 一份 4 页 2259 字的 PDF 被报成「空文档」
    - **验收脚本对一个只有 1/26 盏灯的包返回 `PASS`**

    共性：它们都发生在**代码与真实产物的交界处**——测试里一切都被 mock，而边界上没人看。
    所以规矩是：**声称「从产物验证过」时，验证对象必须是产物本身**（包内路径、产物内文件、真实进程），
    而不是源仓；并且**一条跑不了就跳过的检查，比没有这条检查更危险**。
12. **真机验证必须由用户在桌面上双击 exe，不能在 Agent 会话里起后端。** Agent 的运行会话与用户桌面隔开：文件能读写、进程能起、HTTP 能调，但**看不见用户桌面上的窗口**（EnumWindows 空、`MainWindowHandle=0`、UIA 树跨桌面隔离）。Agent 起的后端会继承这个隔离，dc 驱动于是报 `no-window-process` / `main-window-not-found`，而且用户那边 DIALux 明明开着——2026-12-08 晚为此绕了 20 分钟。正确姿势：交付 exe 给用户双击（后端跑在用户桌面）→ Agent 用 urllib（`ProxyHandler({})`）调 `/api/real/*` 指挥。**另两条同期待修**：① 导入型号卡死在 File 菜单 UIA 调用（150 s 超时，`lum-clean` 后无 STEP）；② 驱动没有「把 DIALux 置前」——坐标类点击会被挡在前面的窗口吃掉（纯 UIA 控件操作不受遮挡影响）。

13. **出包验收要打到界面真实链接，不能只跑 `accept_packaged.py`。** 它的冒烟只覆盖 `/api/ping`、`/api/samples`、`/api/real/status`；2026-12-09 v0.7.0 静态+冒烟全 PASS，但报告产物已迁到 `runs/<id>/artifacts/`，界面拼的 `/file/report.html` 实测 404。每次出包至少补两条：`POST /api/report` → 用回执 `evidence.artifacts.html` 取 `/file/...` 必须 200；`POST /api/all` → `overlay.path` 取 `/file/...` 必须 200。`/file/` 只认 `work/` 与 `runs/` 两棵树，别放开 BASE。

14. **灯库与身份链的契约，改之前先看这三条。** ① 灯库字段名三种写法都认（`ies`/`ies_path`/`ies_file`）——随包 26 件用的是 `ies_file`，只认前两种会让灯库「一件都读不出来」；② `POST /api/lamps/verify` 与导入前的指纹闸不许退让：`ies_sha256` 与现场文件不一致就**拒绝送进 DIALux**（`fingerprint_rejected`），宁可不送也不送错灯；③ `POST /api/lamps/map` 的 `ask` 是一等结果（歧义/缺类型/类型不符），不许在界面或后端替用户默认选一个；方案写 `lamp_plan.json`，每条带盏数与指纹。

15. **真机热重启与 STF 换型两条边界（2026-12-11 实测）。** ① dc 仓 `.ps1` / `scripts/real_action.py` 由壳子进程每次现读，改完**不用重启后端**；改壳仓 `standalone/app.py` / `app_real.py` **必须重启桌面后端**。② evo 14.1 导入 STF 会把灯具建为「占位符 N（ListItem Name=请替换）」并忽略 `LumN=` 型号名，且「换了一半」的工程总盏数仍等于方案盏数——因此驱动按 `source_ordinal` + Name=「请替换」匹配，`_replace_from_plan` 每次换型前总是先重导 STF 回到全占位起点。

## 当前状态与下一步

**状态、版本口径、待办与下一步一律以 `dev-state.md` 为准**，本文件不再维护细节（旧详情见 git 历史，基准 `d5e55f3`）。动手前先看 dev-state.md 顶部与交接区最新一封 `_给Windows_`（见「开发分工」）。

这里只留三条不易从 dev-state 看出的定性口径：

- 逻辑链五段已全自动闭合，人不再介入中间步骤；真机链 2026-10-23 全链通
- **新产物验装前不进交付**（cjh 2026-10-30 定）；最新正式 Release 口径以 `CHANGELOG.md` 与 `dev-state.md` 为准（当前 `v1.0.0`），`dist\_交付` 里的历史 v0.1 老师交付归档冻结不碰
- **双向自动协同已暂停**（2026-10-24 cjh 决定）：投箱的信不再自动接收，**新会话不要起巡箱器**；恢复＝cjh 一句话
