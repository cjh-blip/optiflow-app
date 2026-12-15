# 光枢（OptiFlow Plan Import）踩坑手册与硬约束细则

> 本文件由 `AGENTS.md` 与原全局规则中的光枢专属经验拆出，改打包、真机驱动、灯库、DXF 解析或验收脚本前必读。

---

## 一、产品定位与外部资源边界（2026-12-10 定）

- **不取他人成果**：不向竞品/同学组索要文件、不扒对方的页面或产物；对方能做到的事，靠自己实测与文档推。问「他们为什么行」时，给可验证的假设。
- **不靠堆文件扩能力**：功能增益不能以「把第三方资源打进包里」为代价——包越大越难分发、越难验证。取件一律外置、按需，并留指纹与来源。
- **交付形态由用户定，不进优化选项**：用户已明确「要 exe」。方案里不许把「砍掉 exe / 砍掉安装包 / 只给网页」当提效项；要优化的是体积、启动可靠性与打包可复现，不是交付形态本身。
- **性能结论必须先拆「计算 / 搬运」**：给「提速 N 倍」之前，先量出各阶段真实耗时，并把外部软件（DIALux、打印驱动、浏览器）的硬地板单列。搬运占大头时，先删工作、再谈加速——优化一个走错路的步骤只是把错的事做快。
- **逆向第三方格式（`.rsl` / `.evo` / 私有二进制）先写止损线**：给时长上限与失败后的替代路径；结论只报「有希望 / 可交付」两档，不许用「差不多能用」糊过去。

---

## 二、打包、环境与界面传输细节

### 打包环境与历史对照
- **现役打包环境（2026-12-08 起）**：`D:\dev\guangshu-packenv`（Python 3.11.15，24 个包 / 276 MB），精确版本固化在 `requirements_exe.txt`；`build_exe.ps1` 默认用它，可用 `GUANGSHU_PY` 覆盖。实测产物 **155.9 MB / 2,128 文件 / 63 DLL**（v0.5 是 158 MB / 63 DLL），构建约 1 分 30 秒。
- **别用 anaconda 直接打包**：会顺着把 torch / torchvision / cv2 / tensorflow / transformers 拖进来，实测 2,298 MB / 203 DLL（14.5×），而两仓 `import` 计数全是 0。
- **`.exe-env` 已退役但别删**：2026-12-08 的对照显示，它的 `ctypes` 1114 跟着**路径**走（同样的 `python -m venv` 建在 `D:\dev`/`%TEMP%` 正常、建在 `D:\homework` 下失败），所以「它坏了」没有证据；它也没在 `D:\dev` 下复验过，既不能判好也不能判坏。
- **沙箱写域（旧结论已修正）**：曾记「二进制只能写 `D:\homework`，pip 下载被结构性堵死」。2026-12-08 在 `D:\dev` 建 venv + pip 联网装 24 个包**全部成功**。
- **`D:\homework` 映像加载限制**：这棵树里启动 PyInstaller 产物 / venv 解释器会 `0xC0000142` / `_ctypes` 1114；同一份 10 月打的 v0.5 整目录复制到 `D:\dev\gs_v05_probe` 就正常启动。打包环境与冒烟副本放 `D:\dev`，验收在副本上跑。

### 交付前「换位置」实验（2026-12-08 起）
把 `dist\_交付\…zip` 解到**陌生路径**（带中文和空格，如 `D:\dev\模拟别人的电脑\桌面\新建文件夹`）→ 直接从解压后的 `backend\GuangshuBackend.exe --serve --no-open --port 8797` 起服务 → `GET /api/samples`：
- 返回的 `dxf` / `dxf_lum` 必须**指向解压后的新位置**，且 `Test-Path` 为真；
- `/api/real/status` 要 200。
> 2026-12-08 实测通过（`…\新建文件夹\光枢图纸导入\backend\_internal\samples\会议室_规则8x6_300lx\布局图.dxf`）。示例路径由 `/api/samples` 运行时按 exe 位置算，**不是写死配置**；此实验证明未退化。

### 路径输入与壳通信细节
- **路径输入完整体验（2026-12-08）**：每个路径框 = 原生选择器 + 壳侧拖放。
  - 选择器走 `/api/pick?kind=<dxf|dxf_lum|pdf|ies|evo>`，后端起子进程经 `--tool tools/pick_file.py` 弹 tkinter 对话框（对话框必须独立进程：HTTP handler 是工作线程，线程里建 Tk 有坑）；`GS_PICK_FAKE` 供自动化测试。
  - 拖放必须在 Rust 壳接：WebView 页面拿不到拖入文件路径（Chromium 安全限制），`wry::DragDropEvent::Drop` → `UserEvent::Dropped` → 事件循环里 `evaluate_script` 调页面 `__gsDropFiles(paths)`，按扩展名归位（第 1 个 `.dxf` → 布局、第 2 个 → 灯具，`.pdf`/`.ies`/`.evo` 同理）。
- **已死路线（勿再试）**：`pywebview` 靠 pythonnet/.NET，开发态崩 `Python.Runtime.Loader.Initialize`，已彻底移除；`Edge --app` 页面能取走但脚本不执行，两条 2026-10-30 实测均已死。
- **验 HTTP 接口用 Python `urllib` 脚本**（`build_opener(ProxyHandler({}))`），别用 PowerShell `curl`/`Invoke-RestMethod` 拼中文 JSON——本机代理吃回环 + PS 对中文/反斜杠 body 编码反复失败；探测一律读原始响应体，不靠字段名猜。
- **验证打包产物打后端 exe，不打壳/启动器**：壳只开窗并在随机端口起后端，不转发 `--serve / --port`；拿 `光枢图纸导入.exe --serve` 探接口会 60 秒超时，同一份包 `backend\GuangshuBackend.exe --serve --port N` 立刻 200。

### 合成示例 DXF 与回归夹具铁律
- **合成示例 DXF 两条铁律**：① 必须写 `$INSUNITS`（4=毫米、5=厘米，写错面积差 100 倍，且 4≠cm）；② 墙线必须闭合——留门洞会让房间环拼不上。家具用 `LINE` 拼矩形（别用 `LWPOLYLINE`），灯用 `CIRCLE`（半径落入 `parse_config` 的 `luminaire_circle_radius_range`）。
- **按图纸手工标的名单/白名单必须带图纸指纹门禁**：某张图上的「排除名单」「白名单」编号，到另一张图是另一些事物；同编号碰撞会静默错排。名单必须挂在可识别的图纸指纹上（如主房间 bbox），指纹不匹配一律不套。
- **回归夹具要用真实原始数据**：整数坐标 4/4 全绿不代表真图能过；真实 DXF 的 `218.9999999999999` 在 2 mm 量化下会把准重合点拆开。把真图原始值（含浮点噪声）原样钉进夹具，才是回归。

---

## 三、15 条硬约束与历史事故细则

1. **导入/创建类操作，只认「存盘后的对象计数」**（树里多节点 ≠ 对象真建了）。
2. **层级/上下文切换必须读图确认**（单击树节点 ≠ 切换上下文）。
3. **3D 视图只点工具栏/面板按钮**，不做对象选择、不拖拽。
4. **改造/新建记录必须与能开版本同形**（逐字保留 + 纯追加，绝不重建整条记录）。
5. **DIALux 计算是否成功，只认 `.rsl` 数据文件时间戳**（「点过按钮」≠「算过」）。
   - **跑 DIALux 的固定顺序**（不按会静默失败）：房间版 STF 起手 → 家具走同名替换几何 → 灯位走阵列 → **先点「删除结果」→ 再点「开始计算」▶** → 报表「显示完整报表」→ 打印 → Microsoft Print to PDF。
6. **打包链必须一次跑完，不能拆**（`sync → 打包 → 安装包` 都走 `build_all.ps1`）。平台仓随时推进，中间隔着别的事就会打到旧快照上；2026-10-30 真事：快照停在 10-28，`report.py` 修复 0 命中，但编译成功/目录干净/体积正常/pytest 全绿照旧。
7. **新增任何快照/副本机制，先回答「谁负责把真相源灌进来」**。`build_exe.ps1` 会在 scrub 前从 `D:\dev\OptiFlow`（或 `GUANGSHU_OPTIFLOW`）`/MIR` 重灌快照并打差异摘要（来源仓 + 短 SHA + 增删改 + 前 6 个文件名）；摘要全 0 才是正常的幂等状态。
8. **三份高并发文档改前查最近改动**：`AGENTS.md`、`design.md`、`dev-state.md` 改之前先跑 `git log -1 --format="%h %ar" -- <文件>`，动过先 `git fetch` 再改；改完提交信息写明基于哪个 commit（2026-10-30 现场：`44f355d` 刚把壳体积写成 0.95 MB，半天后过期）。
9. **断言退出码禁止接管道**：`... | tail` 报的是 `tail` 的退出码。读退出码只用 `subprocess`：`Start-Process -Wait` 在 `-WindowStyle Hidden` 或无标志时会挂住不返回（无桌面会话建窗失败）；bash 直接跑 exe 给 `127`。
10. **判活按 `CommandLine` 匹配，不按 `ps -W` PID 列**：`ps -W` 的列是 `PID PPID PGID WINPID …`，第 4 列才是 Windows PID。正确写法：
    `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*PyInstaller*' } | Select-Object ProcessId`。
11. **验收必须看真产物（2026-12-08 九条翻车实录）**：
    当天 9 个会带缺陷发出去的问题有 7 个测试套件看不见：
    - `MOUSEEVENTF_RIGHTUP` 常量等于 `RIGHTDOWN`（`release_all` 按下右键而非抬起）
    - `SendInput` 拒收按值传的 `Structure`
    - hwnd 匹配把错文档报成 `found`
    - `_run` 的 `finally` 把成功翻成失败
    - 取消路径在未跑时报错「DIALux 里是半成品」
    - 模块级 `print` 污染 MCP 协议流
    - 打包 scrub 改写了 `.ies` 光度数据（`825.03`→`800.03`，26 份命中 10 处）
    - 4 页 2259 字的 PDF 被报成「空文档」
    - 验收脚本对只有 1/26 盏灯的包返回 `PASS`
    > **规矩**：声称「从产物验证过」时，验证对象必须是产物本身，且跑不了就跳过的检查比没有更危险。
12. **真机验证必须用户在桌面双击 exe，不能在 Agent 会话起后端**：Agent 会话与用户桌面隔离（EnumWindows 空、`MainWindowHandle=0`），dc 驱动会报 `no-window-process`。正确姿势：交付 exe 用户双击 → Agent 用 `urllib` (`ProxyHandler({})`) 调 `/api/real/*` 指挥。
    - **同期待修两项**：① 导入型号卡死在 File 菜单 UIA 调用（150 s 超时，`lum-clean` 后无 STEP）；② 驱动未把 DIALux 置前，坐标点击会被前面窗口吃掉（纯 UIA 控件不受影响）。
    - **真机调试纪律**：先离线迭代（代码+单测），真机只跑一次干净收尾；每轮拉起的 GUI 进程必须在脚本内回收（`atexit` / 看门狗 / 显式 kill）。
13. **出包验收必须打到界面真实 `/file/` 链接**：`accept_packaged.py` 冒烟只覆盖 `/api/ping`、`/api/samples`、`/api/real/status`（2026-12-09 v0.7.0 报告迁到 `runs/<id>/artifacts/` 后，界面 `/file/report.html` 实测 404）。每次出包补两条：`POST /api/report` 取 `evidence.artifacts.html` 的 `/file/...` 必须 200；`POST /api/all` 取 `overlay.path` 的 `/file/...` 必须 200。`/file/` 只认 `work/` 与 `runs/` 两棵树，别放开 BASE。
14. **灯库与身份链三条契约**：
    - ① 灯库字段名三写法都认（`ies` / `ies_path` / `ies_file`）——随包 26 件用的是 `ies_file`；
    - ② `POST /api/lamps/verify` 与导入前指纹闸不许退让：`ies_sha256` 与现场不一致就拒绝送进 DIALux（`fingerprint_rejected`）；
    - ③ `POST /api/lamps/map` 的 `ask` 是一等结果（歧义/缺类型/类型不符），不许前后端替用户默认选；方案写 `lamp_plan.json`，每条带盏数与指纹。
15. **真机热重启与 STF 换型两条边界（2026-12-11 实测）**：
    - ① dc 仓 `.ps1` / `scripts/real_action.py` 由壳子进程现读，改完不用重启后端；改壳仓 `standalone/app.py` / `app_real.py` 必须重启桌面后端。
    - ② evo 14.1 导入 STF 会把灯具建为「占位符 N（ListItem Name=请替换）」并忽略 `LumN=` 型号名，且换了一半的工程总盏数仍等于方案盏数——驱动按 `source_ordinal` + Name=「请替换」匹配，`_replace_from_plan` 每次换型前总是先重导 STF 回到全占位起点。

---

## 四、近期历史踩坑备忘（防复发索引）

- **暗色主题主按钮对比度（2026-12-10）**：主按钮复用 `var(--fg)` 导致暗色下对琥珀只剩 1.9:1；关键对比度文字必须钉独立语义 token（`--ink` 后 5.65:1）。
- **子进程报错被 `fitz` 警告吞掉（2026-12-14）**：`fitz` 弃用警告将 `report.old_account` 掩盖成 `report.failed`；提取 JSON 必须逆序扫描 `stdout` 再扫 `stderr`。
- **单测环境污染（2026-12-14）**：`test_report_fallback` 无条件写 `GUANGSHU_OPTIFLOW` 污染同会话用例；`test_overlay_viewport` 读共享 `work/ir.json` 撞上 28 盏覆写。夹具一律用 `tmp_path` + `monkeypatch`。
