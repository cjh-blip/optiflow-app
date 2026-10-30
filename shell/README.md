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

## 日志

打包态是 GUI 子系统程序，没有控制台，所以壳把日志同时写到文件：

- 打包态：`dist\光枢图纸导入\work\shell.log`
- 开发态：`standalone\work\shell.log`

```
[+     4ms] [壳] 后端 = ...\backend\GuangshuBackend.exe
[+ 13647ms] [壳] 后端就绪：127.0.0.1:58549
[+ 14006ms] [壳] 窗口已加载 127.0.0.1（token 开）
[+ 16544ms] [page] FETCH_OK {"ok":true,"app":"optiflow-plan-import",...}
[+ 17241ms] [page] DIAG readyState=complete demo=true run=true token=64 errs=[]
```

页面侧还有一段一次性诊断（注入 `window.onerror` + 2.5 秒后 `fetch('/api/ping')` + 3.2 秒回报状态），回报落在 `[page]` 行。`FETCH_OK` + `errs=[]` 同时出现即证明 JS 与回环通路都在。

## 还没做

- WebView2 Runtime 缺失时的降级（回落 `app.py --window` 的 Tk 界面）
- 单实例（双击两次会起两个后端，各自随机端口，互不干扰但浪费）
- 设置页的「强制旧界面」开关（与降级配套）
