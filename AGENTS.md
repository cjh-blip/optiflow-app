# AGENTS.md · 光枢（OptiFlow Plan Import）

> 下次会话恢复上下文的入口，不是第二份 README。**只写「不看到就会犯错」的东西。**

## 这是什么

把**照明平面图纸**变成**可核对的 DIALux 输入**再变成**报告**的一条链，做成软件。
两个壳、一份核心：Hana App（自用/开发）+ 独立版（交付，不依赖 Hana/Node）。
初衷是模仿 **Mrite**（模板驱动出文档）+ **BetterGI**（识别 → 动作）。

## 开发分工（cjh 2026-10-28 改定，取代 2026-10-17 的红线）

**Windows 侧可开发。主力＝Hanako ＋ Code 模式（Code 模式必须指定项目文件夹才能动手）。**

- **能做的**：读代码、改代码、加功能、跑验证、写测试、打 exe、查分支与提交。改完必须跑验证，收尾写明「跑了什么、没跑什么」。
- **仍归 Mac 的**：`main` 的合入权与发布权（Release、公开仓推送、历史重写）。Windows 侧改完推 feature 分支，由 Mac 合。
- **动手前先看的**：本仓 `dev-state.md` 顶部、交接区最新一封 `_给Windows_`。
- **对外动作**（发 Release 附件、改公开仓、写交接信给出对外口径）前三思，涉及不可逆的仍要先问 cjh。
- 适用范围：光枢项目线（本仓 + `optiflow` + `dialux-compiler`）。与本口径不一致的以 cjh 当面为准。
- **历史备注**：2026-10-17 曾定「Windows 只做调试+打包，开发全交 Mac」，2026-10-28 由 cjh 改定为本节；10-17 至 10-28 期间按旧口径执行，不回退已完成的工作。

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
- **打包环境**：`.exe-env\`（独立 venv，只装必需包：pymupdf / pypdf / ezdxf / pandas / openpyxl / jsonschema / shapely / **pillow** / pyinstaller；**2026-10-19 M5 起另加 pydantic 2.12.5 五件**：pydantic / pydantic_core / annotated_types / typing_inspection / typing_extensions —— 包内 `optiflow_repo` 的 `plan_summary` 要用，重建 env 漏装会打破冻结冒烟 7/7）。
  ⚠️ **别用 anaconda 直接打包** —— PyInstaller 会顺着它把所有东西拖进去（连 torch/dask 都试），且 PyQt6/PySide6 互斥会直接中止。
  ⚠️ **给 `.exe-env` 补装依赖别走 pip 下载**（2026-10-19 五次实测全败）：沙箱把二进制写域限死 `D:\homework`（冻结 exe / venv 解释器写到域外 = EACCES），下载器 pip 路结构性堵死（子进程 TEMP 在写域外 + `env` 字段被静默忽略），改入参绕不过 → 用**本地复制法**：同 ABI 源 `D:\dev\anaconda3`（CPython 3.11.15 win_amd64）整份复制包目录 + `.dist-info` 进 site-packages，再 `import <pkg>` 验版本。全文见 `D:\homework\个人事务\技术笔记\PyInstaller打包实录_20261012.md` 第五节。
- 窗口壳：**Rust + wry + 系统 WebView2**（`shell/src/main.rs`，release 1.03 MB），承载 `standalone/ui.html`。
  回落路线：**tkinter**（`app_tk.py`），WebView2 预探测失败或 `builder.build()` 真失败时自动启用，**回落路径已演练过**（不是只看探测返回 false）。核对图在窗口里是 PNG（`tools/overlay_png.py`，几何仍复用 `overlay.py`）。
  ⚠️ **不要再用 pywebview** —— 它靠 pythonnet/.NET，开发态就崩 `Python.Runtime.Loader.Initialize`，已彻底移除。Edge `--app` 同样不行（页面能取走但脚本不执行），这两条 2026-10-30 实测都死了。
- Hana App 外壳：Node（官方 v2 App 脚手架，`manifestVersion: 2`）
- **解析器仓库**：`D:\dev\dialux-compiler`（开发态用 `--repo` / `GUANGSHU_REPO`；`REPO` 已做**三级回退中性化**：环境变量 → 包内 `parser/` → exe 同级 / 当前目录；**打包版已把 `src/` 收进包内 `parser/`**）
- 网页壳零第三方 Web 依赖（Python 自带 `http.server`）；**exe 走 HTTP**：Rust 壳自己 `bind(127.0.0.1:0)` 分配随机端口，每次启动生成 32 字节 token（64 hex），`/`、`/api/*`、`/file/*` 全要 `Authorization: Bearer`，首次导航走 `?t=` 例外。
  ⚠️ **给 WebView2 必须显式传 `--no-proxy-server`**：本机 Clash 会把 `127.0.0.1` 当远程流量吞掉，症状是页面渲染正常但所有 fetch 静默失败（被 `.catch()` 吃掉）。

## 目录与约定

| 位置 | 放什么 |
|---|---|
| `standalone/` | 两种壳共用的那份核心与资源：`core.py`（**唯一一份核心逻辑**）、`app.py`（网页壳 + CLI + `--tool` 子任务分发）、`app_tk.py`（**tkinter 壳，现为 WebView2 不可用时的回落路线**）、`ui.html`、`samples/`（示例图纸，随包）、`tools/`（`overlay.py` 出 SVG / `overlay_png.py` 出 PNG / `report.py` / `make_*.py`）、`_pyi_runtime_hook.py`（打包后启动即写日志） |
| `optiflow-plan-import/` | Hana App（`manifest.json` / `index.js` / `ui/` / `tools/`） |
| `tests/` | 三个小检验（放仓库根，**不放 App 目录** —— 打包器不支持排除） |
| `dist/` | 打包产物（`.gitignore` 内）：`光枢图纸导入\` 原始目录、`_交付\` 交付 zip |
| `build_exe.ps1` / `make_exe_delivery.ps1` | 打包 / 出交付包（均需 UTF-8 **带 BOM**，否则 PowerShell 5.1 按 GBK 读会把中文行解析炸） |
| `*.md` | `逻辑链合同_v0.1.md`（五段契约）、`交付单_v0.1.md`（逐条验收）、`dev-state.md`（状态）、`exe_使用说明.txt`（随交付件给用户） |

**两份 `tools/` 同源**（App 一份、standalone 一份），改一处要同步另一处。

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

## 当前状态与下一步

- 逻辑链**全自动闭合**：① 识别 ② 校验 ③ 生成输入 ④ DIALux 真机跑（**已自动化**）⑤ 抽数出报告 —— 五段全在软件里，人不再介入中间步骤
- **真机链全链通（2026-10-23）**：六步 `report-mode → print → printer → save → wait → done` 单跑 16.5 秒，PDF 41.58 MB / 4 页，磁盘字节数与日志计数逐字节一致
- **当前构建产物 v0.6.0（2026-10-30，已重打两次）**：`build_all.ps1` 一条命令出三件 —— 绿色版目录（155.6 MB / 2201 文件）、绿色版 zip（76,738,603 B / 73.18 MB）、安装包 `dist\安装\光枢图纸导入_v0.6.0_win64_setup.exe`（**57,581,934 B / 54.91 MB**）。形态 = **Rust 壳 + WebView2**，双击 → 窗口 21~32 ms，后端就绪 0.9~1.9 秒。
  - **⚠️ 新产物先不发**（cjh 2026-10-30 定）：57,581,934 这个数记为**新口径**，但**实装验过之前不进交付**。上一版真发布件仍是 v0.4。
  - **未做代码签名**：首次运行 SmartScreen 提示「未知发布者」。向导已中文化（自备 `installer/ChineseSimplified.isl`，40 条串接覆盖）。
  - **实装验收仍缺**：安装包编译成功（零 warning）但没在真机装过，等 cjh 干净机双击 —— 这是唯一的产品级探针。
  - **上一发布件 v0.4（2026-10-24）**：`dist\光枢图纸导入_v0.4_win64.zip`（77,153,114 B），形态为 tkinter 壳。v0.1（2026-10-12，66.0 MB）是已交付老师那份。
  - **真机验收（cjh 亲手跑通，冻结产物）**：房间 17 点 / 97.665 m² / 高 4.0 m｜家具候选 22（采用 13，排除 9）｜灯位 28（线 12 + 点 16）｜完整性 6/6 ✓ + 叠加核对图渲染正确
- **v0.4 收官（2026-10-24，提交 `e000982`，已推 `origin/main`）**：五判据全绿 ＋ 判据三冻结审计 `RESULT_PASS=True`（1 处 E8 豁免已由 Mac 认定）；发布件 `dist\光枢图纸导入_v0.4_win64.zip` **77,153,114B**（2026-10-26 脱敏重打；包内 exe 18,453,191B 与原包同字节，`direct_url.json` 0 条，四份 sample dxf 的 `C:\Users\24414\` 已全数替换为 `C:\Users\Public\`）。**v0.4 是当前最新发布件；`dist\_交付` 里的 v0.1 才是已交付老师那份（冻结区零碰）**。脱敏前的原包（77,147,699B）留在 `dist\_归档\`。
- 待办：① **cjh 干净机双击验收**（v0.3/v0.4 一并，唯一产品级探针，尚未完成）；② 平台套件环境红 `test_dxf_cli_entry_still_prints_ir`（ezdxf 缺失 skipif 守卫）——**2026-10-25 核明须在 Windows 侧修，Mac 已无 optiflow／dialux-compiler 现役仓**。
- **双向自动协同已暂停（2026-10-24，cjh 决定）**：投箱的信不再被自动接收，**新会话不要起巡箱器**；恢复＝cjh 一句话。详见 dev-state.md 顶部同名条与「暂停补记」。
- 下一步：① **阵列布灯**（DIALux 有参数化对话框，目前最明显的功能缺口）；② M5 打包链已被 v0.4 取代（历史见 dev-state《四件收尾总账》）；③ 开发类缺口（刀A/B 收编、真跑闭环、灯具选型、标准入口）归 Mac 排期；④ 推分支从 `origin/main` 拉、过门禁（详见 dev-state.md 顶部）
- 未决：价格（等选型表）、UGR 的值（DIALux 算了但报告无标签）、DWG→DXF
