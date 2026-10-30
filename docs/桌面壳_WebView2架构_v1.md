# 光枢 · 桌面壳换到 WebView2：实测记录与架构 v1

> 2026-10-30 · Windows 侧 Hanako · 触发：cjh「得换，就你这台机，用先进架构」
> 结论先说：**技术路线已在这台机器上跑通并目视验证，壳 release 产物 0.95 MB。**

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

**体积**：`cargo build --release` 产 **994,304 字节（0.95 MB）**。

## 三、架构

```
光枢桌面壳 (Rust, 0.95 MB)          Python 后端 (PyInstaller onedir, 现有)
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
| **Rust + wry + 系统 WebView2** | **0.95 MB** | 系统 WebView2（Win10/11 随 Edge 更新普遍存在） | ← 选它 |
| .NET WinForms + WebView2 自包含 | ≈70 MB | 自带 .NET 运行时 | 体积换省事，不划算 |
| Electron | ≈150 MB+ | 自带 Chromium | 体积口径直接砸"操作部署"评分 |
| WebView2 固定版随包 | +77 MB（77 → 250 MB） | 无需系统 WebView2 | Mac 已否：砸满分项 |

## 六、打包形态（未做，设计先定）

现在的产物是 `dist\光枢图纸导入\光枢图纸导入.exe`（PyInstaller onedir）。新形态建议：

```
dist\光枢图纸导入\
  光枢图纸导入.exe          ← Rust 壳（0.95 MB，双击入口）
  backend\
    光枢后端.exe            ← PyInstaller（原 app.py，--serve 用）
    _internal\...
```

壳的同目录探测顺序：`GUANGSHU_APP_ROOT` → 上级找 `standalone/app.py` → 同目录 `backend\*.exe` → 都没有则报人话。

**待定项**：`build_exe.ps1` 要改成先打后端、再编壳、再拼目录；Inno Setup 打包归 Windows 侧（状态板分工），需与 Mac 对 installer 口径。壳不参与 PyInstaller 的 `.exe-env` 约束（那是 python 侧的），但壳的编译产物（`target/`，当前 1.1 GB）**不入库**，已写进 `.gitignore`。

## 七、降级路径

**未实现**但设计已定：壳启动时探测 WebView2 Runtime（注册表 `HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` 的 `pv`，或 `C:\Program Files (x86)\Microsoft\EdgeWebView\Application\` 下有无版本目录）。探不到 → 回落 `app.py --window` 的 Tk 界面。

Tk 反正要留（真机页不重写），降级成本接近零。这也和 Mac 的定案一致：**不随包带 WebView2 固定版，靠系统自带 + 探测不到回退 Tkinter + 设置页给「强制旧界面」开关**。

## 八、还没做 / 风险

| 项 | 说明 |
|---|---|
| 打包形态落地 | 见第六节，改 `build_exe.ps1` + 与 Mac 对 installer 口径 |
| WebView2 探测与降级 | 见第七节 |
| 后端 token 鉴权 | 现在裸 127.0.0.1，本机任何程序都能调 `/api/*`。应在壳生成随机 token，经 `--token` 传给后端，页面首请求带 Authorization |
| 单实例 | 双击两次会起两个后端（各自随机端口，互不干扰但浪费）。可用命名互斥体解决 |
| 界面重做 | 本层只解决"网页壳能在这台机上开"；界面设计仍归 Mac（design.md 是视觉真相源），壳侧不加任何样式 |
| 真机页 | 按 Mac 定案保留 Tk，不重写；壳与 Tk 壳并存于同一后端之上 |

## 九、一句话交接

界面壳这条路，从"我们实测证伪过"变成"我们实测证成了"。要争的不再是能不能，而是**先落地到哪一步**：壳已经能开真窗口，下一步是把打包形态拼出来，让人双击就能用。
