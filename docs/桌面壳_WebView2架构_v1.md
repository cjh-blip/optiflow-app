# 光枢 · 桌面壳换到 WebView2：实测记录与架构 v1

> 2026-10-30 · Windows 侧 Hanako · 触发：cjh「得换，就你这台机，用先进架构」
> 结论先说：**技术路线已在这台机器上跑通并目视验证。壳 release 首版 0.95 MB，现役 1.03 MB（模块拆开与单实例/回落加进来后）。**

## 一、要解决的是什么

`standalone/app_tk.py` 是 Tkinter 界面，70 KB 源码、约 1400 行，是界面的天花板。换界面这件事本身没有争议，争议在**用什么承载 HTML/CSS**。

前两条路都断了，且都断在这台机器上：

| 路线 | 机制 | 实测结果（10-12 / 10-13 记录） |
|---|---|---|
| pywebview | python 侧 webview 绑定，走 pythonnet → .NET → WebView2 | 开发态就崩 `Failed to resolve Python.Runtime.Loader.Initialize`。三种处方（collect-all / force-reinstall / 降级 3.0.5）同一字错误；coreclr 通道能解析但 `AddReference(Windows.Forms)` 拿不到，winforms 与 edgechromium 两头都堵 |
| Edge `--app=url` | 起一个 Edge 进程，用应用模式当窗口 | 后端收到 `GET /`，说明页面被取走了；但脚本不执行，窗口白屏。`app.py` 里为此写了 15 秒超时 + 兜底开系统浏览器 |
| **Rust + wry + WebView2** | 自己做宿主进程，直接调 WebView2 COM | ✅ 窗口、渲染、JS、fetch 全通，见下 |

差别在于前两条都是**借别人的进程套壳**：pywebview 借 pythonnet 的 .NET 桥，Edge 应用模式借一个不在我们控制下的浏览器进程。第三条我们自己就是宿主，进程模型里只剩两个自己人——壳和后端。失败面从"五个别人机器上的不可控变量"收回到"我们自己的产物"。

## 二、实测证据（2026-10-30）

环境：本机 WebView2 Runtime **156.0.4314.50**（已知装在 `C:\Program Files (x86)\Microsoft\EdgeWebView\Application`），Rust 1.95.0 + MSVC 工具链，cargo 首次全量编译 **51.5 秒**。

**第一步 · 探针**（内嵌 HTML + JS 自报，绕开 HTTP 层）：

```
PROBE_BOOT window+webview created
PROBE_OK ua=Mozilla/5.0 (Windows NT 10.0; Win64; x64) ... Chrome/156.0.0.0 Safari/537.36 Edg/156.
```

`PROBE_OK` 是页面里的 JS 通过 `window.ipc.postMessage` 发出来的——JS 引擎真在跑，IPC 通路真通。这正是前两条路死掉的那一环。

**第二步 · 真壳加载现有页面**（后面挂的是 `standalone/app.py --serve`）：

```
[壳] 后端 Python = D:\dev\anaconda3\python.exe
[backend]   光枢 · 独立版已启动：http://127.0.0.1:24681/
[壳] 后端就绪：http://127.0.0.1:24681/
[壳] 窗口已加载 http://127.0.0.1:24681/
[backend] [req] GET /
[backend] [req] GET /favicon.ico
[page] DIAG readyState=complete demo=true run=true scripts=1 errs=[]
[page] FETCH_OK {"ok":true,"app":"optiflow-plan-import","version":"0.1.0"}
```

- `GET /` = 页面被取走并渲染
- `DIAG ... errs=[]` = 页面加载完成、关键 DOM 元素在位、无 JS 错误
- `FETCH_OK` = 页面里的 `fetch('/api/ping')` 打通回环，后端应答
- 窗口目视验证：标题栏「光枢 · 图纸导入」，无地址栏、无标签页，中文字体与圆角渲染正常

**体积**：`cargo build --release` 首版产 **994,304 字节（0.95 MB）**；加完单实例与回落、骨架屏后现役 **1,082,880 字节（1.03 MB）**。

## 三、架构

```
光枢桌面壳 (Rust, 1.03 MB)          Python 后端 (PyInstaller onedir, 现有)
  ├─ 起后端：--serve --no-open --port 0  ──→  ThreadingHTTPServer / 127.0.0.1:<随机>
  ├─ 从 stdout 抓 "http://127.0.0.1:<port>/"
  ├─ TcpStream 探到端口真的接得上（避免 WebView 先吃 CONNECTION_REFUSED）
  ├─ 开 WebView2 窗口加载该地址 ─────────→  ui.html（动作注册表派发 /api/*）
  └─ 窗口 CloseRequested → taskkill /T ──→  整棵后端进程树收掉
```

壳的职责被刻意压到三件事：**起后端、开窗、收尸**。业务逻辑、动作注册表、HTTP 端点一行没改。换界面不该动后端——这条守住了，以后前端换几版都不碰解析链。

## 四、关键决策与踩到的坑

1. **端口 0（系统分配）**。不用维护端口表，永不撞端口。壳从后端 stdout 抓实际地址。为此给 `app.py` 补了一处：原来 `for p in range(a.port, a.port+6)` 绑成功后 `port` 记的是循环变量而不是真实端口，`--port 0` 会打印 `http://127.0.0.1:0/`。改成绑成功后回读 `srv.server_address[1]`。

2. **`--no-proxy-server` 必须显式给**。本机代理（Clash）会把 `127.0.0.1` 的请求当远程流量吞掉——代理层不豁免回环。`app.py` 起 Edge 时早就加过这个参数，这里漏了第一版，症状是页面渲染正常但所有 `fetch` 静默失败（`.catch()` 吞掉）。wry 里走 `WebViewBuilderExtWindows::with_additional_browser_args`。

3. **URL 解析差点写成 bug**。从日志行里抓地址时，`http://` 自身就带两个斜杠，按"第一个斜杠"截断会得到 `http:/`，WebView2 报 `HRESULT 0x80070057 参数错误`。要跳过 scheme 再找。

4. **不留孤儿后端**。壳的每条早退路径（URL 超时、WebView 建失败）都可能把 python 留在后台。加 `impl Drop for Backend` 兜住——只靠"窗口关闭时收尸"不够。

5. **用户数据目录独立**到 `standalone/work/webview2_profile/`：不污染系统盘，也不和用户日常 Edge 配置打架。

6. **不用 .NET**。`pythonnet` / `Python.Runtime` 是本机已验证的死路，宿主换 Rust 就把整个 .NET 依赖面绕开了。代价是要有 Rust + MSVC 工具链（本机已有）。

## 五、体积账（为什么不是 Electron / .NET）

| 方案 | 壳体积 | 依赖 | 判断 |
|---|---|---|---|
| **Rust + wry + 系统 WebView2** | **1.03 MB** | 系统 WebView2（Win10/11 随 Edge 更新普遍存在） | ← 选它 |
| .NET WinForms + WebView2 自包含 | ≈70 MB | 自带 .NET 运行时 | 体积换省事，不划算 |
| Electron | ≈150 MB+ | 自带 Chromium | 体积口径直接砸"操作部署"评分 |
| WebView2 固定版随包 | +77 MB（77 → 250 MB） | 无需系统 WebView2 | Mac 已否：砸满分项 |

## 六、打包形态（已落地）

`build_exe.ps1` 一条命令产出：先 `cargo build --release`，再 PyInstaller 打后端，最后拼装。

```
dist\光枢图纸导入\
  光枢图纸导入.exe          ← Rust 壳（0.98 MB，双击入口）
  backend\
    GuangshuBackend.exe     ← PyInstaller（原 app.py，--serve 用）
    _internal\...
```

壳的同目录探测顺序：`GUANGSHU_APP_ROOT` → 同目录 `backend\` → 上级找 `standalone/app.py` → 都没有则报人话。

**实测（2026-10-30，打包态）**：

```
[+     4ms] [壳] 后端 = ...\backend\GuangshuBackend.exe
[+ 13647ms] [壳] 后端就绪：127.0.0.1:58549
[+ 14006ms] [壳] 窗口已加载 127.0.0.1（token 开）
[+ 16544ms] [page] FETCH_OK {"ok":true,"app":"optiflow-plan-import","version":"0.1.0"}
[+ 17241ms] [page] DIAG readyState=complete demo=true run=true token=64 errs=[]
[+ 38789ms] [壳] 窗口关闭，收后端
```

整包 **155.5 MB / 2196 文件**（壳 0.98 MB），双击入口可直接跑；关窗后壳与后端进程同时消失，无孤儿。

**一处设计修正**：早先版本从后端 stdout 抓监听地址。打包态后端是 `--noconsole`，**windowless 进程没有 stdout**，壳会一直等不到。改成壳自己分配端口 + 带 token 轮询 `GET /api/ping`。

## 六之二、鉴权（已落地）

壳每次启动生成 256-bit 随机 token（32 字节 → 64 hex），经 `--token` 交给后端。

- 后端非空 token 时，`/`、`/api/*`、`/file/*` 全部要求 `Authorization: Bearer`；首次导航例外用 `?t=`（WebView 导航带不了自定义 header）。
- 页面靠壳的 initialization script 拿 `window.__GS_TOKEN`，再包一层 `fetch` 自动加头，页面其余代码不用关心鉴权。
- 路由本身已经是 if 白名单链，未命中一律 404，不存在目录遍历口子。

**实测（curl `--noproxy "*"`）**：

| 请求 | 结果 |
|---|---|
| 无凭据 `/` | **401** |
| 无凭据 `/api/ping` | **401** `{"ok":false,"error":"unauthorized"}` |
| 错 token | **401** |
| 对 token（header） | **200** `{"ok":true,"app":"optiflow-plan-import"}` |
| 对 token（`?t=`） | **200** |

## 六之三、启动耗时实测与两处真黑洞（2026-10-30）

cjh 的要求是「先量再改，别拿猜测的归因去优化」。分阶段落了 `--boot-trace`，数字如下：

```
spawn → module_enter   1435~1557 ms   PyInstaller bootloader + Python 解释器（硬成本）
module_enter → core     3 ms
core → main           ~2 ms
main → args_parsed     ~1 ms
args_parsed → bound   41 ms   ← 原来是 9065 ms
bound → serving        1 ms
```

**黑洞一：后端的「已有实例探测」。** `--port` 给了具体端口时，启动流程会先对 port..port+5 各发一次 HTTP 探测，每个 timeout 1.5 秒。而**本机连未监听端口不会返回 RST，会挂满超时**（实测 `socket.create_connection` 给 1.5s 就等 1515ms），六次正好 9 秒。

修法：壳传 `--no-probe`（端口本来就是壳刚分配的，不可能有旧实例）；同时把探测超时降到 0.35s 兜开发态。

**黑洞二：壳自己的探活。** 同一病因——轮询时把 6 个候选端口逐个探一遍，每个未监听端口各挂一次 connect 超时。改成先只探第一个，6 秒后才扩到全部，connect 超时 150ms。

**改后：双击到窗口 21~32 ms（骨架屏），到后端就绪 0.9~1.9 秒（热/冷）。**

## 六之四、骨架屏

窗口先出，里面是品牌图 + 「正在启动后端…」+ 进度条；后端在后台线程起，就绪后经 tao 的 user event 导航到真实页面。失败时把错误文字写回骨架屏，不再白屏。

诚实的说：骨架屏的可见窗口期在这台机器热启动时只有约 270 ms（后端 870ms 就绪，而 WebView2 渲染骨架本身要 500ms 左右）。真正需要它的是冷启动和慢机器——那时后端要 2~3 秒。成本只一个 HTML 字符串，留着。

## 六之五、单实例（2026-10-30 已落地）

命名互斥体 `Local\GuangshuShell.SingleInstance`。重复双击：`FindWindowW` 找回已有窗口 → 还原最小化 + `BringWindowToTop` + `SetForegroundWindow` → 自己退出。互斥体拿不到就当没有（宁可多开也不挡启动）。

实测（开发态与打包态各一遍）：第二次启动 **0.0 秒退出**，壳与后端均只有 1 个进程，窗口 FOUND，日志写「已有实例在跑，已把它唤到前台，本次退出」。

## 七、降级路径（已落地并演练）

三层判据，后两层是双保险：

1. **预探测**：`ProgramFiles(x86)` / `ProgramFiles` / `LOCALAPPDATA` 三个安装根里找 `msedgewebview2.exe`
2. **真实初始化失败也算**：预探测通过但 `builder.build()` 报错（运行时装残/策略锁），走同一出口
3. **`--force-fallback`**：本机装着 WebView2 也能强制跑一次回落，专用于演练

回落时壳不建窗，直接 spawn `后端 --window`（Tk 自己的窗口），壳在旁等它退出，期间继续持有单实例互斥体。

**演练证据（2026-10-30，开发态与打包态各一遍）**：

| 项 | 开发态 | 打包态 |
|---|---|---|
| Tk 窗口出现 | 557 ms | 2170 ms |
| 窗口尺寸 | 1196×899 | 1196×899 |
| 界面渲染（PrintWindow 截图） | ✅ 五标签页/按钮齐全 | ✅ 同 |
| 解析器仓库自动填入 | `D:\dev\dialux-compiler` | `...\backend\_internal\parser` |
| 关窗后壳退出 | code=0 | code=0 |

**「能用」不只不白屏**：用 Tk 界面同一套 `App` 类跑了一次完整动作（即「一条龙」按钮背后那条路，`app._parse_steps`）：

```
room_points 17 · area_m2 97.665 · furniture 22 · luminaires 28 · checks 7/7 · 6.0 秒
```

97.665 与历史验收值逐位一致。

**演练时撞到一个真 bug**：`app.py --window` 走 `_run_tk()` → `app_tk.main()`，而 `app_tk.py` 有自己的 argparse，把 `--window` 当未知参数直接 `exit 2`。修法：`_run_tk` 给 `app_tk.main([])` 传空 argv（repo/python/optiflow 已由 `_prescan_env` 写进环境变量）。如果不跑回落演练，这个坑会一直在，直到哪天真缺 WebView2 的机器上才炸。

Tk 反正要留（真机页不重写），降级成本接近零。这也和 Mac 的定案一致：**不随包带 WebView2 固定版，靠系统自带 + 探测不到回退 Tkinter + 设置页给「强制旧界面」开关**（开关未做）。

## 八、还没做 / 风险

| 项 | 说明 |
|---|---|
| 设置页的「强制旧界面」开关 | 与回落配套；目前只有命令行 `--force-fallback` |
| 界面重做 | 本层只解决"网页壳能在这台机上开"；界面设计仍归 Mac（design.md 是视觉真相源），壳侧不加任何样式 |
| 真机页 | 按 Mac 定案保留 Tk，不重写；壳与 Tk 壳并存于同一后端之上 |
| Inno Setup 安装包 | 归 Windows 侧，需与 Mac 对 installer 口径（壳的 `target/` 1.1 GB 已 gitignore，不入库） |

## 八之二、体积账（实测）

- 壳 exe：**1,082,880 字节（1.03 MB）**
- 整包目录：155.5 MB / 2196 文件
- **zip：76,708,195 字节（73.15 MB）**

对照 v0.4 的 77,153,114 字节：多 **872,014 字节（0.83 MB）**，即壳压缩后的体积。**没有其他膨胀。**

顺带修了一个会把缓存当成品发出去的问题：WebView2 的用户数据目录（`EBWebView\Default\Cache`、`GrShaderCache`）原来跟着程序目录走，一次运行就会长出 8 MB 进去，并进 zip。现在打包态改到 `%LOCALAPPDATA%\Guangshu\`（也才对得上 Program Files 只读的情况），不可写时回退程序目录并先写一行说明。

## 九、构建与安装包

**一条命令从源码走到安装包**：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:\homework\optiflow-app\build_all.ps1
```

它依次做三步，任一步失败就停：`build_exe.ps1`（Rust 壳 + PyInstaller 后端 + 拼装）→ `build_installer.ps1`（Inno Setup）→ 绿色版 zip；最后汇总所有产物的字节数并核交付目录是否干净。加 `-SkipZip` 可跳过 zip 快速验壳。

**实测（2026-10-30，一台机器冷启）**：总用时 **117 秒**；壳 exe 1,082,880 字节；绿色版目录 155.5 MB / 2196 文件；绿色版 zip 76,708,195 字节（73.15 MB）；安装包 **57,559,958 字节（54.89 MB）**；目录清单干净。

**安装包**：`dist\安装\光枢图纸导入_v0.6.0_win64_setup.exe`，lzma2/max，比绿色版 zip 小 26%。ISCC 编译 54 秒、零 warning。

设计：`PrivilegesRequired=lowest`（双击即装、不弹 UAC，`{autopf}` 落用户级 Program Files）；AppId 固定（升级认作同一软件，不会装两份）；桌快捷方式默认不勾；卸载只清程序目录，保留 `%LOCALAPPDATA%\Guangshu` 与用户产物。

**简体中文界面**：Inno 6.3 起官方把简体中文从 Unofficial 目录撤了（实测 API 里无 Chinese，`ChineseSimplified.isl` 直接 404），所以自写 `installer/ChineseSimplified.isl`，用**串接覆盖**方式接在 Default.isl 后面：

```
MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"
```

基础消息全来自 Default.isl，自备文件只覆盖已译的（40 条），缺的自动回退英文且不会编译失败。覆盖范围：五个主按钮 + 是否/确定/浏览 + 欢迎页/选目录页/就绪页/完成页/退出确认/卸载。

**两个 Inno 版本坑**：`InstallingDesc` 不存在（正确名 `InstallingLabel`）；`CopyrightFont*` / `TitleFont*` 已废弃；`FinalizingDesc` / `CreatingUninstallerDesc` 本版也不认。不认识的只报 warning 并忽略——但响了就得删，否则你以为翻了实际没翻。

**未签名**：首次运行 SmartScreen 会提示「未知发布者」，产品说明书首页需预先交代。

**没做的验证**：实际安装没跑成——本会话受限令牌下静默安装退出码 1、无日志、目标目录不建，两种包装方式（`Start-Process -Wait`、`cmd /c`）都如此。判断是执行环境权限问题（ISCC 编译本身成功、压缩阶段逐文件列出 backend 内容），实装验收需在交互环境做。

**zip 不是稳定指纹**：同一天两次构建，目录大小与文件数完全相同，zip 从 78,025,128 摆到 76,708,195（差 1.32 MB）——差异在压缩层，不是内容变化。验收口径写成上限（zip ≤ 79 MB），要抳「悄悄变胖」看目录大小与文件数更可靠。

## 十、一句话交接

界面壳这条路，从"我们实测证伪过"变成"我们实测证成了"，而且已经打到能双击的整包里。下一步只剩三件：WebView2 探测降级、单实例、安装包。
