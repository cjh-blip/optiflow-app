# 光枢 · WebView2 桌面壳

界面的窗口宿主。Rust + [wry](https://github.com/tauri-apps/wry) + 微软 WebView2，**不碰 Python 业务逻辑**。

## 为什么有这层

`app_tk.py` 是 Tkinter 界面，1400 行到头了；换界面的路走了三条，前两条都断在这台机器上：

| 路线 | 结果 |
|---|---|
| pywebview（python 侧 webview 绑定） | 开发态就崩 `Failed to resolve Python.Runtime.Loader.Initialize`，三种处方同一字错误 |
| Edge `--app=url` 应用模式 | 页面能被取走（后端收到 `GET /`），但脚本不执行 —— 白屏 |
| **本壳：Rust 直调 WebView2 COM** | ✅ 窗口、渲染、JS、fetch、鉴权全通 |

pywebview 与 Edge 应用模式都是「借别人的进程套壳」；本壳是**自己成为宿主**，进程模型里只有两个自己人。

## 它只做三件事

1. 拉起 Python 后端（`--serve --no-open --port <分配> --token <随机>`）
2. 用 WebView2 内嵌窗口加载后端页面
3. 窗口关闭时 `taskkill /T` 收掉整棵后端进程树

业务逻辑、动作注册表、HTTP 端点只加了一条鉴权，其余没动。换界面不该动后端。

## 关键决策

- **端口由壳分配**。壳先 `bind("127.0.0.1:0")` 拿一个空闲端口再传给后端（后端被占会往下试 5 个，壳按同样的范围轮询）。**不从 stdout 抓地址**——打包态后端是 `--noconsole`，windowless 进程没有 stdout，这条早先试过，壳会一直等不到。
- **就绪靠 HTTP 探活，不靠进程存活**。壳轮询 `GET /api/ping`（带 token）直到响应里出现 `optiflow-plan-import`，期间若后端退出立刻报人话。
- **256-bit token + 全部路由校验**。壳每次启动随机生成 32 字节（64 个 hex），经 `--token` 交给后端。后端非空 token 时，`/`、`/api/*`、`/file/*` 全部要求 `Authorization: Bearer`，只有带 `?t=` 的首次导航例外（WebView 导航带不了自定义 header）。
- **`--no-proxy-server`**：本机代理（Clash 等）会把 `127.0.0.1` 请求当远程流量吞掉，代理层不豁免回环。症状极具误导性：页面渲染完全正常，所有 fetch 静默失败。`app.py` 起 Edge 时加过同一参数。
- **用户数据目录独立**到 `work/webview2_profile/`（打包态）或 `standalone/work/webview2_profile/`（开发态）。
- **不用 .NET**：`pythonnet`/`Python.Runtime` 那条链是本机已验证的死路；宿主换 Rust 就绕开了整个 .NET 依赖面。

## 体积

release 产物约 **1.0 MB**，依赖系统自带 WebView2 Runtime（本机 156.0.4314.50，Win10/11 随 Edge 更新普遍存在）。

对照：Electron ≈150MB、.NET 自包含 ≈70MB、随包带 WebView2 固定版 +77MB。

整包（壳 + PyInstaller 后端）**155.5 MB / 2196 文件**，比换壳前只多壳这一兆。

## 用法

```powershell
cd D:\homework\optiflow-app\shell
cargo build --release

# 打包态：壳旁边有 backend\ 就自动用它
.\target\release\guangshu-shell.exe

# 直连已有实例（调试用）
.\target\release\guangshu-shell.exe --url http://127.0.0.1:8790/

# 关掉鉴权（调试）
.\target\release\guangshu-shell.exe --no-token

# 强制走 Tk 回落（演练用：本机装着 WebView2 也能试回落路径）
.\target\release\guangshu-shell.exe --force-fallback

# 自定义后端命令（打包态/测 boot-trace 用；后面会自动补 --serve/--no-open/--no-probe/--port/--token）
.\target\release\guangshu-shell.exe --backend-cmd "D:\...\GuangshuBackend.exe --boot-trace D:\tmp\t.txt"

# 只验环境
.\target\release\guangshu-shell.exe --probe
```

环境变量：`GUANGSHU_APP_ROOT`（壳往上找 `standalone/app.py` 的根）、`GUANGSHU_PY`（开发态后端解释器）、`GUANGSHU_REPO`（解析器仓库，透传给后端）。

## 打包形态

```
dist\光枢图纸导入\
  光枢图纸导入.exe          ← 本壳（约 1 MB，双击入口）
  backend\
    GuangshuBackend.exe     ← PyInstaller 后端
    _internal\...
```

由 `build_exe.ps1` 一条命令产出：先 `cargo build --release`，再 PyInstaller 打后端，最后拼装。别看反了——壳在外层，后端在 `backend\`。

## 首屏与启动耗时（2026-10-30 实测）

壳先把窗口和骨架画出来，后端在后台线程起，就绪后再导航过去。分阶段拆开量（`--boot-trace` 落时间戳文件）：

| 阶段 | 耗时 | 说明 |
|---|---|---|
| 壳启动 → 窗口可见 | **21~32 ms** | 骨架屏立刻上屏 |
| spawn → 后端 `module_enter` | **≈1.4~1.6 s** | PyInstaller bootloader + Python 解释器，这块是硬成本 |
| `module_enter` → `core_imported` | 3 ms | |
| `core_imported` → `bound` | **41 ms**（原 9065 ms） | 黑洞在这里，见下 |
| `bound` → `serving` | 1 ms | |
| 壳探到就绪 → 导航 | +0~300 ms | 带 token 轮询 `/api/ping` |

**要改的前后对比**：改前从双击到出窗口 13.6 秒，改后 **0.9~1.9 秒**（热/冷差异）。

黑洞在哪：`--port` 给了具体端口时，后端会先跑「已有实例探测」——对 6 个端口各发一次 HTTP 探测。**本机连未监听端口不会立刻 RST，会挂满超时**（实测 `socket.create_connection` 给 1.5s 就等 1515ms），六次正好 9 秒。修法两层：壳传 `--no-probe` 直接跳过（端口本来就是壳刚分配的），并把探测超时 1.5s 降到 0.35s 兜开发态。

同一个病因在壳这边也有一份：探活逐个端口各挂一次 connect 超时。现在先只探第一个候选端口（6 秒后再扩到全部），connect 超时 150ms。

## 日志

打包态是 GUI 子系统程序，没有控制台，所以壳把日志同时写到文件：

- 打包态：`%LOCALAPPDATA%\Guangshu\shell.log`（程序目录保持干净，可直接 zip 分发，也兼容装到 Program Files）
- 该目录不可写时自动回退到 `<壳目录>\work\shell.log`，并先写一行说明
- 开发态：`standalone\work\shell.log`

```
[+     2ms] [壳] 后端 = ...\backend\GuangshuBackend.exe
[+   342ms] [壳] 窗口已出
[+  1899ms] [壳] 后端就绪：127.0.0.1:6637
[+  1899ms] [壳] 导航到后端页面
[+  4453ms] [page] FETCH_OK {"ok":true,"app":"optiflow-plan-import",...}
[+  5150ms] [page] DIAG readyState=complete demo=true run=true token=64 errs=[]
```

页面侧还有一段一次性诊断（注入 `window.onerror` + 2.5 秒后 `fetch('/api/ping')` + 3.2 秒回报状态），回报落在 `[page]` 行。骨架屏阶段会自动跳过探活（那时还没有 DOM）。

## 体积

- 壳：**1,082,880 字节（1.03 MB）**（`cargo build --release`，随代码演进从首版的 994,304 涨到现在的值）
- 整包目录：155.5 MB / 2196 文件
- **zip：76,708,195 字节（73.15 MB）**——比 v0.4 的 77,153,114 还小，zip 在本量级会摆动（见下），验收看上限不看定值

⚠️ **zip 不是稳定指纹**：同一天两次构建，目录大小与文件数完全相同，zip 从 78,025,128 摆到 76,708,195。历史旧件 v0.2/v0.3/v0.4 分别是 76,548,307 / 76,553,903 / 77,153,114——**76.5~77.2 MB 本来就是这套栈的正常波动**。验收口径写成上限：zip ≤ 79 MB；要抓「悄悄变胖」看目录大小与文件数更可靠。

对照：Electron ≈150MB、.NET 自包含 ≈70MB、随包带 WebView2 固定版 +77MB。

## 单实例

命名互斥体 `Local\GuangshuShell.SingleInstance`。第二次双击时：

1. `CreateMutexW` 拿到 `ERROR_ALREADY_EXISTS` → 说明已有一个在跑
2. `FindWindowW("光枢 · 图纸导入")` 找回它的窗口（最多等 3 秒，它可能还在启动）
3. 还原最小化 + `BringWindowToTop` + `SetForegroundWindow`
4. 自己退出（**0.0 秒**，不起第二个后端）

互斥体拿不到（API 失败）就当没有——宁可多开，也不能把正常启动挡在外面。不引额外依赖，`unsafe extern "system"` 直接声明 kernel32/user32。

## 回落

WebView2 探不到（或 `--force-fallback`）时不建 WebView2 窗口，直接起后端的 Tk 界面，壳在旁等它退出，期间继续持有单实例互斥体。

三层判据：预探测三个安装根 → `builder.build()` 真实失败也算 → `--force-fallback` 演练开关。

演练结果（开发态 557 ms / 打包态 2170 ms 出窗，1196×899，五标签页齐全），并用 Tk 界面同一套 `App` 类跑过完整动作：`17 点 / 97.665 m² / 22 家具 / 28 灯位 / 7-7`。

## 还没做

- 设置页的「强制旧界面」开关（与回落配套，现在只有命令行开关）
- Inno Setup 安装包
