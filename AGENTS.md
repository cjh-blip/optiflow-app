# AGENTS.md · 光枢（OptiFlow Plan Import）

> 下次会话恢复上下文的入口，不是第二份 README。**只写「不看到就会犯错」的入口骨架。**
>
> 状态、版本口径、待办一律看 `dev-state.md`；**完整 15 条真机/打包/灯库/DXF 踩坑细则与事故档案见 [`docs/pitfalls.md`](docs/pitfalls.md)（改打包、真机驱动、灯库或 UI 前必读）**。

## 这是什么

把**照明平面图纸**变成**可核对的 DIALux 输入**再变成**报告**的一条链，做成软件。
两个壳、一份核心：Hana App（自用/开发）+ 独立版（交付，不依赖 Hana/Node），模仿 **Mrite** + **BetterGI**。

## 开发分工（cjh 2026-10-28 现役口径）

- **Windows 侧（主力＝Hanako＋Code 模式）**：读/改代码、加功能、跑验证、写测试、打 exe、查分支并推 feature 分支。
- **Mac 侧**：`main` 合入权与发布权（Release、公开仓推送、历史重写）。
- **动手前先看**：本仓 `dev-state.md` 顶部、交接区最新一封 `_给Windows_`。涉及对外发布或不可逆操作先问 cjh。
- 适用范围：光枢项目线（本仓 + `OptiFlow` + `dialux-compiler`）。

## 怎么跑

```bash
# 一条命令从源码走到安装包（冷启约 117 秒）
powershell -NoProfile -ExecutionPolicy Bypass -File build_all.ps1   # → 绿色版目录 / 绿色版 zip / 安装包

# 分步打包
powershell -ExecutionPolicy Bypass -File build_exe.ps1            # → dist\光枢图纸导入\光枢图纸导入.exe
powershell -ExecutionPolicy Bypass -File build_installer.ps1       # Inno Setup → dist\安装\
powershell -ExecutionPolicy Bypass -File make_exe_delivery.ps1     # 出交付 zip → dist\_交付\

# 开发态 CLI / GUI
python standalone/app.py --cli --dxf <布局图.dxf> --dxf-lum <灯具图.dxf> [--pdf <报告.pdf>] --out <目录>
python standalone/app.py          # 网页壳；exe 为 Rust + WebView2 封装 ui.html
python standalone/app_tk.py       # tkinter 回落壳（WebView2 不可用时启用）

# 小检验（缺样本会显式 SKIP 而非 0 退出）
node tests/parse_test.mjs && node tests/outputs_test.mjs && node tests/report_test.mjs
```

Hana App 侧：`node <hana-vibecoding>/scripts/check_app.mjs optiflow-plan-import`；改完必须重装才生效。

## 技术栈与核心边界

- **Python 3.11**（`D:\dev\anaconda3\python.exe`）+ `ezdxf` + `PyMuPDF`/`pypdf`。
- **打包环境（2026-12-08 起）**：`D:\dev\guangshu-packenv`（`requirements_exe.txt`），**严禁用 anaconda 直接打包**（会拖进 torch/cv2/tf 致体积 14.5×）。
- **窗口壳**：Rust + wry + WebView2（`shell/src/main.rs`），回落 `app_tk.py`（`pywebview` 与 `Edge --app` 路线已死，勿重试）。
  - 界面源码在 `standalone/ui_src/`，改完必须跑 `python standalone/tools/build_ui.py` 生成 `ui.html`（`build_exe.ps1` 会做 `--check` 校验）。
  - **WebView2 必传 `--no-proxy-server`**，否则本机 Clash 会吞掉 `127.0.0.1` 的 fetch。
  - **exe 鉴权**：Rust 壳随机端口 + 32 字节 Bearer token（首次导航走 `?t=`）。
- **解析器仓库**：`D:\dev\dialux-compiler`（`--repo` / `GUANGSHU_REPO`），三级回退（环境变量 → 包内 `parser/` → 同级/当前目录）。
- **黑框闸**：所有控制台子进程带 `CREATE_NO_WINDOW`，静态测试 `tests/test_no_console_spawn.py`、`tests/test_no_console_window.py` 守护。
- **出包验收**：`scripts/accept_packaged.py <dist> --smoke-port <port>`（静态+冒烟全绿），**且必测界面 `/file/` 真实链接**与陌生中文路径解压后服务启动（详情见 `docs/pitfalls.md`）。

## 目录与约定

| 位置 | 放什么 |
|---|---|
| `standalone/` | `core*.py` + `app*.py`（服务端 `.py` 均 ≤ 800 行，测试守护）、`app_tk.py`、`ui_src/` → `ui.html`、`samples/`、`tools/`、`_pyi_runtime_hook.py` |
| `optiflow-plan-import/` | Hana App（`manifest.json` / `index.js` / `ui/` / `tools/`） |
| `tests/` | 3 个 `.mjs` 端到端 + Python 测试套件（放根部不放 App 目录） |
| `dist/` | 打包产物（`.gitignore`）：`光枢图纸导入\`、`_交付\` |
| `build_exe.ps1` / `make_exe_delivery.ps1` | 打包脚本（必须 **UTF-8 带 BOM**，防 PS 5.1 按 GBK 读炸中文） |
| `*.md` | `逻辑链合同_v0.1.md`、`交付单_v0.1.md`、`dev-state.md`、`docs/pitfalls.md`、`exe_使用说明.txt` |

- **两份 `tools/` 同源**（App 一份、`standalone/` 一份），改一处同步另一处。
- **交付物落桌面**：验收通过后，将绿色版 zip（含 `使用说明.txt`）+ 安装包 exe 复制到 `D:\cjh\桌面\光枢_v<版本>\`，旧版不删。

## 高频硬约束速查（完整 15 条细则见 [`docs/pitfalls.md`](docs/pitfalls.md)）

1. **打包链必须一次跑完**（走 `build_all.ps1`），禁止半途切出去，防把旧快照封进包。
2. **三份高并发文档**（`AGENTS.md`、`design.md`、`dev-state.md`）改前先 `git log -1` 核对最近提交。
3. **验证产物只看真产物**：验收对象必须是包内路径/真实进程；打包冒烟跑 `D:\dev` 副本，探接口打 `backend\GuangshuBackend.exe --serve --port N`（不打壳）。
4. **真机驱动由用户桌面双击启动**：Agent 会话与桌面隔离，dc 驱动在会话内起会 `no-window-process`；Agent 用 `urllib` (`ProxyHandler({})`) 调 `/api/real/*` 指挥。
5. **DIALux 跑法与判成**：只认 `.rsl` 时间戳；操作按「房间版 STF → 家具替换 → 灯位阵列 → 先删结果再开始计算 → 报表打印 PDF」；导入/切换只认存盘计数与读图确认。
6. **灯库与指纹闸**：认 `ies` / `ies_path` / `ies_file` 三种字段；`ies_sha256` 不符坚决拒送；`map` 返回 `ask` 为一等结果不准静默默认选。
7. **热重启与 STF 换型**：改 dc 仓 `.ps1`/`real_action.py` 不用重启后端；改 `standalone/app*.py` 必须重启桌面后端。STF 换型前必重导回全占位起点。
8. **产品交付形态红线**：用户已定要 exe，不许提议砍掉 exe；禁止从竞品索要文件或把第三方资源堆进包。

## 当前状态与下一步

**状态、版本口径与待办一律以 `dev-state.md` 为准。** 三条定性口径：
- 逻辑链五段已全自动闭合，真机链 2026-10-23 全链通。
- **新产物验装前不进交付**；正式 Release 以 `CHANGELOG.md` 与 `dev-state.md` 为准，`dist\_交付` 内 v0.1 老师交付归档冻结不碰。
- **双向自动协同已暂停**（2026-10-24 定）：**新会话不要起巡箱器**；恢复由 cjh 一句话决定。
