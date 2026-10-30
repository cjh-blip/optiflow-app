# 光枢 · WebView2 桌面壳

界面的窗口宿主。Rust + [wry](https://github.com/tauri-apps/wry) + 微软 WebView2，**不碰 Python 业务逻辑**。

## 为什么有这层

`app_tk.py` 是 Tkinter 界面，1400 行到头了；换界面的路走了三条，前两条都断在这台机器上：

| 路线 | 结果 |
|---|---|
| pywebview（python 侧 webview 绑定） | 开发态就崩 `Failed to resolve Python.Runtime.Loader.Initialize`，三种处方同一字错误 |
| Edge `--app=url` 应用模式 | 页面能被取走（后端收到 `GET /`），但脚本不执行 —— 白屏 |
| **本壳：Rust 直调 WebView2 COM** | ✅ 窗口、渲染、JS、fetch 全通 |

pywebview 与 Edge 应用模式都是「借别人的进程套壳」；本壳是**自己成为宿主**，进程模型里只有两个自己人。

## 它只做三件事

1. 拉起 Python 后端（`standalone/app.py --serve --no-open --port 0`）
2. 用 WebView2 内嵌窗口加载后端页面
3. 窗口关闭时 `taskkill /T` 收掉整棵后端进程树

业务逻辑、动作注册表、HTTP 端点**一行没改**。换界面不该动后端。

## 关键决策

- **端口 0**：由系统分配，永不撞端口，也不用维护端口表。壳从后端 stdout 抓实际地址。
- **`--no-proxy-server`**：本机代理（Clash 等）会把 `127.0.0.1` 请求当远程流量吞掉，代理层不豁免回环。`app.py` 起 Edge 时加过同一参数——那里丢了它，表现就是「后端明明在本机，页面却拿不到」。
- **用户数据目录独立**到 `standalone/work/webview2_profile/`：不污染系统盘，也不和用户日常 Edge 配置打架。
- **不用 .NET**：`pythonnet`/`Python.Runtime` 那条链是本机已验证的死路；宿主换 Rust 就绕开了整个 .NET 依赖面。

## 体积

release 产物 **0.95 MB**（994,304 字节），依赖系统自带 WebView2 Runtime（本机 156.0.4314.50，Win10/11 随 Edge 更新普遍存在）。

对照：Electron ≈150MB、.NET 自包含 ≈70MB、随包带 WebView2 固定版 +77MB。

## 用法

```powershell
cd D:\homework\optiflow-app\shell
cargo build --release

# 开发态：自动探测仓库与 Python（GUANGSHU_APP_ROOT / GUANGSHU_PY 可覆盖）
.\target\release\guangshu-shell.exe

# 直连已有实例（调试用）
.\target\release\guangshu-shell.exe --url http://127.0.0.1:8790/

# 自定义后端命令（打包态用）
.\target\release\guangshu-shell.exe --backend-cmd '"C:\path\光枢图纸导入.exe" --serve --no-open --port 0'
```

环境变量：`GUANGSHU_APP_ROOT`（壳往上找 `standalone/app.py` 的根）、`GUANGSHU_PY`（后端解释器）、`GUANGSHU_REPO`（解析器仓库，透传给后端）。

## 自检

壳启动后 stdout 会打三段，出错时先看这三段：

```
[壳] 后端 Python = ...
[壳] 后端就绪：http://127.0.0.1:<port>/
[壳] 窗口已加载 http://127.0.0.1:<port>/
```

页面侧另有一次性诊断脚本（注入 `window.onerror` + 3 秒后回报 readyState / DOM 元素 / 4 秒后发一次 `fetch('/api/ping')`），回报走 IPC，落在 stdout 的 `[page]` 行。`FETCH_OK` 出现即证明 JS 与回环通路都在。

## 还没做

- 打包形态（壳 exe 与 PyInstaller 后端怎么拼成一个可双击的目录）——见 `docs/桌面壳_WebView2架构_v1.md`
- WebView2 Runtime 缺失时的降级（回落 `app.py --window` 的 Tk 界面）
- 后端 token 鉴权（现在是裸 127.0.0.1，本机任何程序都能调 `/api/*`）
- 单实例（双击两次会起两个后端）
