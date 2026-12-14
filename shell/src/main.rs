// 光枢 · WebView2 桌面壳
//
// 职责（只做三件事）：
//   1. 拉起 Python 后端（复用现有 standalone/app.py --serve，业务逻辑零改动）
//   2. 用 WebView2 内嵌窗口加载后端页面（不用浏览器、不用 Edge --app、不用 pywebview）
//   3. 窗口关闭时把后端进程树一起收掉
//
// 首屏：先把窗口和骨架画出来，后端在后台线程里起，就绪后再导航过去。
//       后端起来要一秒多（PyInstaller bootloader 占大头），干等就是白屏。
//
// 安全：每次启动生成 256-bit 随机 token，经 --token 交给后端；后端对所有路由校验
//       Bearer（壳自己探活也带）。页面靠 initialization script 拿到 token，
//       再包一层 fetch 自动加头。裸 127.0.0.1 上不再是谁都能调 /api/*。
//
// 用法：
//   guangshu-shell.exe                       打包态/开发态自动探测后端
//   guangshu-shell.exe --url http://...      直接加载给定地址（调试/已有实例）
//   guangshu-shell.exe --backend-cmd "..."   自定义后端命令（不带下文的默认参数）
//   guangshu-shell.exe --no-token            关掉鉴权（调试）
//   guangshu-shell.exe --probe               只验环境，不开窗
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

use std::fs::File;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::window::{Icon, WindowBuilder};
use wry::{WebContext, WebViewBuilder, WebViewBuilderExtWindows};

const TITLE: &str = "光枢 · 图纸导入";
const WIN_W: f64 = 1280.0;
const WIN_H: f64 = 880.0;
const BOOT_TIMEOUT: Duration = Duration::from_secs(90);
const PORT_TRIES: u16 = 6; // 与 app.py 的「端口占就往下试 6 个」对齐

fn load_window_icon() -> Option<Icon> {
    const ICON_RGBA: &[u8] = include_bytes!("icon_64.rgba");
    Icon::from_rgba(ICON_RGBA.to_vec(), 64, 64).ok()
}

static LOG_FILE: Mutex<Option<File>> = Mutex::new(None);
static START: OnceLock<Instant> = OnceLock::new();

fn log(msg: &str) {
    println!("{msg}");
    let _ = std::io::stdout().flush();
    let ms = START
        .get()
        .map(|t| t.elapsed().as_millis() as u64)
        .unwrap_or(0);
    if let Ok(mut g) = LOG_FILE.lock() {
        if let Some(f) = g.as_mut() {
            let _ = writeln!(f, "[+{ms:>6}ms] {msg}");
            let _ = f.flush();
        }
    }
}

fn log_init(path: &Path) -> bool {
    let _ = START.set(Instant::now());
    if let Some(d) = path.parent() {
        let _ = std::fs::create_dir_all(d);
    }
    if let Ok(f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
        if let Ok(mut g) = LOG_FILE.lock() {
            *g = Some(f);
        }
        log(&format!("=== 启动 pid={} ===", std::process::id()));
        return true;
    }
    false
}

/// 256-bit 随机 token（64 个十六进制字符）
fn rand_token() -> String {
    let mut buf = [0u8; 32];
    if getrandom::fill(&mut buf).is_err() {
        log("[壳] 警告：系统熵源不可用，token 退化为固定值");
        return "0".repeat(64);
    }
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

/// 墙钟毫秒数（跨进程对比启动耗时用）
fn epoch_ms() -> u128 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0)
}

/// 找一个当前空闲的本地端口（先绑再放，交给后端立即使用）
fn pick_port() -> u16 {
    TcpListener::bind(("127.0.0.1", 0))
        .and_then(|l| l.local_addr())
        .map(|a| a.port())
        .unwrap_or(0)
}

/// 带 token 的探活：GET /api/ping，看响应里有没有我们的 app id。
/// 注意本机连未监听端口不会立刻 RST，会挂满 connect 超时，所以超时要给得短。
fn http_probe(port: u16, token: &str) -> bool {
    let addr: SocketAddr = ([127, 0, 0, 1], port).into();
    let mut s = match TcpStream::connect_timeout(&addr, Duration::from_millis(150)) {
        Ok(s) => s,
        Err(_) => return false,
    };
    let _ = s.set_read_timeout(Some(Duration::from_millis(700)));
    let req = format!(
        "GET /api/ping HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\nConnection: close\r\n\r\n"
    );
    if s.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = String::new();
    let _ = s.read_to_string(&mut buf);
    buf.contains("optiflow-plan-import")
}

fn child_spawn_traced(cmd: &mut Command) -> std::io::Result<Child> {
    // 后端中文输出默认是 GBK，Rust 按 UTF-8 读会碰 InvalidData 提前结束 lines()，
    // 日志就只剩第一行空串。让 Python 改吐 UTF-8。
    cmd.env("PYTHONIOENCODING", "utf-8");
    // 记下 spawn 瞬间的墙钟：后端的 --boot-trace 第一行是它自己模块开始执行时的
    // 墙钟，两者相减就是「PyInstaller bootloader + Python 解释器」那段。
    log(&format!("[壳] spawn 后端 t={}", epoch_ms()));
    cmd.spawn()
}

/// 后端进程的看护：窗口一走就把树杀掉，不留孤儿
struct Backend {
    child: Mutex<Option<Child>>,
}

impl Backend {
    fn spawn(mut cmd: Command, ports: Vec<u16>, token: &str) -> Result<(Self, u16), String> {
        cmd.stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        let mut child = child_spawn_traced(&mut cmd).map_err(|e| format!("起不来：{e}"))?;

        // 两条流都转到日志。就绪判据不靠它（打包态是 --noconsole，输出未必可靠），
        // 靠下面的轮询探活。
        for (name, pipe) in [
            ("out", child.stdout.take().map(|s| Box::new(s) as Box<dyn Read + Send>)),
            ("err", child.stderr.take().map(|s| Box::new(s) as Box<dyn Read + Send>)),
        ] {
            if let Some(p) = pipe {
                let tag = name.to_string();
                std::thread::spawn(move || {
                    for line in BufReader::new(p).lines().map_while(Result::ok) {
                        log(&format!("[backend:{tag}] {line}"));
                    }
                });
            }
        }

        let t0 = Instant::now();
        loop {
            if let Ok(Some(st)) = child.try_wait() {
                return Err(format!("后端立即退出（exit {:?}），详见 [backend:err] 行", st.code()));
            }
            // 正常情况后端就绑在第一个候选端口上；只有被抢才会往后挪。
            // 先只探第一个，否则每轮把 6 个端口各挂一次 connect 超时，白白多等一秒多。
            let expand = t0.elapsed() > Duration::from_secs(6);
            let candidates: &[u16] = if expand || ports.is_empty() { &ports } else { &ports[..1] };
            for &p in candidates {
                if http_probe(p, token) {
                    return Ok((Self { child: Mutex::new(Some(child)) }, p));
                }
            }
            if t0.elapsed() > BOOT_TIMEOUT {
                let _ = kill_tree(&mut child);
                return Err(format!("后端 {} 秒内没有就绪", BOOT_TIMEOUT.as_secs()));
            }
            std::thread::sleep(Duration::from_millis(120));
        }
    }

    fn shutdown(&self) {
        if let Some(mut c) = self.child.lock().unwrap().take() {
            let _ = kill_tree(&mut c);
        }
    }
}

impl Drop for Backend {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn kill_tree(child: &mut Child) -> std::io::Result<()> {
    #[cfg(windows)]
    {
        // taskkill /T 才能把 PyInstaller 自己再拉起的子进程一起收掉
        // CREATE_NO_WINDOW：壳是 windows 子系统程序，起 taskkill 不给标志会闪一个黑框
        let mut c = Command::new("taskkill");
        c.args(["/T", "/F", "/PID", &child.id().to_string()])
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        {
            use std::os::windows::process::CommandExt;
            c.creation_flags(0x0800_0000);
        }
        let _ = c.status();
    }
    let _ = child.kill();
    let _ = child.wait();
    Ok(())
}

/// 打包态判定：壳旁边有 backend\ 子目录且里面有 exe
fn find_packaged_backend(dir: &Path) -> Option<PathBuf> {
    let backend_dir = dir.join("backend");
    if !backend_dir.is_dir() {
        return None;
    }
    for name in ["GuangshuBackend.exe", "光枢后端.exe"] {
        let p = backend_dir.join(name);
        if p.is_file() {
            return Some(p);
        }
    }
    std::fs::read_dir(&backend_dir)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .find(|p| p.extension().is_some_and(|x| x.eq_ignore_ascii_case("exe")))
}

fn find_python(repo: &Path) -> String {
    if let Ok(p) = std::env::var("GUANGSHU_PY") {
        if !p.is_empty() {
            return p;
        }
    }
    for c in [
        PathBuf::from(r"D:\dev\anaconda3\python.exe"),
        repo.join(".exe-env").join("Scripts").join("python.exe"),
    ] {
        if c.exists() {
            return c.to_string_lossy().into_owned();
        }
    }
    "python".to_string()
}

fn locate_repo(exe_dir: Option<&Path>) -> PathBuf {
    if let Ok(p) = std::env::var("GUANGSHU_APP_ROOT") {
        if !p.is_empty() {
            return PathBuf::from(p);
        }
    }
    if let Some(d) = exe_dir {
        let mut cur = Some(d);
        while let Some(c) = cur {
            if c.join("standalone").join("app.py").exists() {
                return c.to_path_buf();
            }
            cur = c.parent();
        }
    }
    PathBuf::from(r"D:\homework\optiflow-app")
}

/// 极简命令拆分：只处理双引号，够 --backend-cmd 用
fn shell_split(s: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut in_q = false;
    for ch in s.chars() {
        match ch {
            '"' => in_q = !in_q,
            ' ' if !in_q => {
                if !cur.is_empty() {
                    out.push(std::mem::take(&mut cur));
                }
            }
            _ => cur.push(ch),
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

/// 首屏骨架：后端还在起时先给这个，别让人对着白屏
const SPLASH: &str = r#"<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>光枢 · 图纸导入</title>
<style>
html,body{height:100%;margin:0}
body{display:grid;place-items:center;background:#fdfaf6;color:#1d1a16;
     font:13px/1.6 "Segoe UI","Microsoft YaHei",system-ui}
.box{text-align:center;transform:translateY(-6vh)}
.mark{width:44px;height:44px;border-radius:12px;background:linear-gradient(180deg,#3a332c,#1e1a16);
      position:relative;margin:0 auto 14px}
.mark::after{content:"";position:absolute;inset:11px 10px 10px 11px;border:3px solid #fdfaf6;
      border-right-width:0;border-radius:2px 0 0 2px}
.name{font-size:15px;font-weight:650;letter-spacing:.3px}
.hint{margin-top:6px;color:#6b625a;font-size:12px}
.bar{margin:18px auto 0;width:132px;height:3px;border-radius:2px;background:#efe7dc;overflow:hidden}
.bar i{display:block;width:44%;height:100%;border-radius:2px;background:#8a6f45;
       animation:run 1.15s ease-in-out infinite}
@keyframes run{0%{transform:translateX(-100%)}100%{transform:translateX(330%)}}
</style></head><body><div class="box">
<div class="mark"></div>
<div class="name">光枢 · 图纸导入</div>
<div class="hint" id="h">正在启动后端…</div>
<div class="bar"><i></i></div>
</div></body></html>"#;

/// 页面侧诊断：注入 token、收集 JS 错误、回读状态。
fn init_script(token: &str) -> String {
    let mut s = String::new();
    s.push_str("(function(){\n");
    s.push_str(&format!("  window.__GS_TOKEN = {:?};\n", token));
    s.push_str(
        r#"  window.__errs = [];
  window.addEventListener('error', function(e){
    window.__errs.push((e.message||'?') + ' @' + (e.filename||'').split('/').pop() + ':' + e.lineno);
    try { window.ipc.postMessage('JS_ERR ' + window.__errs[window.__errs.length-1]); } catch(_) {}
  });
  window.addEventListener('unhandledrejection', function(e){
    try { window.ipc.postMessage('JS_REJECT ' + (e.reason && e.reason.message || e.reason)); } catch(_) {}
  });
  setTimeout(function(){
    if (!document.getElementById('demo')) return;   // 骨架屏阶段不探活
    fetch('/api/ping')
      .then(function(r){ return r.json(); })
      .then(function(j){ window.ipc.postMessage('FETCH_OK ' + JSON.stringify(j)); })
      .catch(function(e){ window.ipc.postMessage('FETCH_FAIL ' + e); });
  }, 2500);
  setTimeout(function(){
    if (!document.getElementById('demo')) return;
    try {
      window.ipc.postMessage('DIAG readyState=' + document.readyState
        + ' demo=' + !!document.getElementById('demo')
        + ' run=' + !!document.getElementById('run')
        + ' token=' + (window.__GS_TOKEN ? window.__GS_TOKEN.length : 0)
        + ' errs=' + JSON.stringify(window.__errs));
    } catch(err) { window.ipc.postMessage('DIAG_THROW ' + err); }
  }, 3200);
})();"#,
    );
    s
}

/// 单实例所需的 Win32 入口（不引额外依赖，直接声明）
#[cfg(windows)]
mod win {
    use std::ffi::c_void;
    pub type Handle = *mut c_void;
    pub const ERROR_ALREADY_EXISTS: u32 = 183;
    pub const SW_RESTORE: i32 = 9;

    #[link(name = "kernel32")]
    unsafe extern "system" {
        pub fn CreateMutexW(attrs: *mut c_void, owner: i32, name: *const u16) -> Handle;
        pub fn GetLastError() -> u32;
    }

    #[link(name = "user32")]
    unsafe extern "system" {
        pub fn FindWindowW(class: *const u16, title: *const u16) -> Handle;
        pub fn ShowWindow(hwnd: Handle, cmd: i32) -> i32;
        pub fn IsIconic(hwnd: Handle) -> i32;
        pub fn SetForegroundWindow(hwnd: Handle) -> i32;
        pub fn BringWindowToTop(hwnd: Handle) -> i32;
    }
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

/// 单实例：已有实例就把它的窗口唤到前台，自己退出，不再起第二个后端。
/// 互斥体拿不到（API 失败）就当没有，宁可多开也别把正常启动挡在外面。
#[cfg(windows)]
fn handoff_to_existing() -> bool {
    use std::ptr::null_mut;
    let name = wide(r"Local\GuangshuShell.SingleInstance");
    let handle = unsafe { win::CreateMutexW(null_mut(), 0, name.as_ptr()) };
    if handle.is_null() {
        return false;
    }
    // GetLastError 必须紧跟 CreateMutexW，中间不能插别的 API
    if unsafe { win::GetLastError() } != win::ERROR_ALREADY_EXISTS {
        return false; // 互斥体句柄随进程存活，无需显式保留
    }
    // 已有一个壳在跑：它可能还建完窗口，给最多 3 秒
    let title = wide(TITLE);
    for _ in 0..12 {
        let wnd = unsafe { win::FindWindowW(std::ptr::null(), title.as_ptr()) };
        if !wnd.is_null() {
            unsafe {
                if win::IsIconic(wnd) != 0 {
                    win::ShowWindow(wnd, win::SW_RESTORE);
                }
                win::BringWindowToTop(wnd);
                win::SetForegroundWindow(wnd);
            }
            return true;
        }
        std::thread::sleep(Duration::from_millis(250));
    }
    true // 互斥体在但窗口还没出来：多半正在启动中，照样退出
}

#[cfg(not(windows))]
fn handoff_to_existing() -> bool {
    false
}

/// WebView2 Runtime 探测：三个安装根里找 msedgewebview2.exe。
/// 这只是「提前判断」，不是唯一凭据——真正的判据是下面 build 能不能成（双保险）。
fn webview2_available() -> bool {
    let mut roots: Vec<PathBuf> = Vec::new();
    for var in ["ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"] {
        if let Ok(v) = std::env::var(var) {
            if !v.is_empty() {
                roots.push(
                    PathBuf::from(v)
                        .join("Microsoft")
                        .join("EdgeWebView")
                        .join("Application"),
                );
            }
        }
    }
    for r in roots {
        if let Ok(rd) = std::fs::read_dir(&r) {
            for e in rd.flatten() {
                if e.path().join("msedgewebview2.exe").is_file() {
                    return true;
                }
            }
        }
    }
    false
}

/// 回落：不建 WebView2，直接起后端自己的 Tk 窗口，壳在旁等它结束。
/// 此时壳只当启动器与单实例门户，不参与界面。
fn run_tk_fallback(repo: &Path, packaged: &Option<PathBuf>) -> i32 {
    let mut argv: Vec<String> = match packaged {
        Some(bexe) => vec![bexe.to_string_lossy().into_owned()],
        None => vec![
            find_python(repo),
            repo.join("standalone").join("app.py").to_string_lossy().into_owned(),
        ],
    };
    argv.push("--window".into());
    if packaged.is_none() {
        argv.push("--repo".into());
        argv.push(std::env::var("GUANGSHU_REPO").unwrap_or_else(|_| r"D:\dev\dialux-compiler".into()));
    }
    log(&format!("[壳] 回落 Tk 界面：{}", argv.join(" ")));
    let mut cmd = Command::new(&argv[0]);
    cmd.args(&argv[1..])
        .current_dir(repo)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = match child_spawn_traced(&mut cmd) {
        Ok(c) => c,
        Err(e) => {
            log(&format!("[壳] 回落也起不来：{e}"));
            return 1;
        }
    };
    // Tk 界面自己管窗口，壳只等它退出。留一份 stdout 到日志。
    for (name, pipe) in [
        ("out", child.stdout.take().map(|s| Box::new(s) as Box<dyn Read + Send>)),
        ("err", child.stderr.take().map(|s| Box::new(s) as Box<dyn Read + Send>)),
    ] {
        if let Some(p) = pipe {
            let tag = name.to_string();
            std::thread::spawn(move || {
                for line in BufReader::new(p).lines().map_while(Result::ok) {
                    log(&format!("[tk:{tag}] {line}"));
                }
            });
        }
    }
    let code = child.wait().map(|s| s.code().unwrap_or(0)).unwrap_or(1);
    log(&format!("[壳] Tk 界面已退出，code={code}"));
    code
}

enum UserEvent {
    Ready(String),
    Failed(String),
    /// 文件拖进窗口（wry DragDropEvent::Drop 转过来，路径原样带）
    Dropped(Vec<PathBuf>),
    /// 拖拽进入/离开窗口：只给页面画放置提示层，不带路径。
    DragHover(bool),
}

fn main() -> wry::Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut given_url: Option<String> = None;
    let mut backend_cmd: Option<Vec<String>> = None;
    let mut use_token = true;
    let mut force_fallback = false;
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--url" && i + 1 < args.len() {
            given_url = Some(args[i + 1].clone());
            i += 2;
        } else if args[i] == "--backend-cmd" && i + 1 < args.len() {
            backend_cmd = Some(shell_split(&args[i + 1]));
            i += 2;
        } else if args[i] == "--no-token" {
            use_token = false;
            i += 1;
        } else if args[i] == "--force-fallback" {
            // 演练用：本机装着 WebView2，也能强制走一次回落路径
            force_fallback = true;
            i += 1;
        } else if args[i] == "--probe" {
            log("PROBE webview2=ok token=ready");
            return Ok(());
        } else {
            i += 1;
        }
    }

    // 仓库探路：开发态壳在 shell/target/<profile>/ 下，往上找 standalone/app.py；
    // 打包态则看壳旁边有没有 backend\ 子目录
    let exe_dir = std::env::current_exe().ok().and_then(|p| p.parent().map(Path::to_path_buf));
    let packaged = exe_dir.as_deref().and_then(find_packaged_backend);
    let repo = match (&packaged, &exe_dir) {
        (Some(_), Some(d)) => d.clone(), // 打包态：工作根就是壳所在目录
        _ => locate_repo(exe_dir.as_deref()),
    };

    // 日志与 WebView2 用户数据：开发态放仓库 work/，打包态放 %LOCALAPPDATA%\Guangshu。
    // 打包态不能写程序目录：安装到 Program Files 时那里只读；而且 WebView2 的 Cache/
    // GrShaderCache 会长出几兆，跟着程序目录一起进 zip 就是把缓存当成品发出去。
    let log_dir = if packaged.is_some() {
        std::env::var("LOCALAPPDATA")
            .ok()
            .map(PathBuf::from)
            .filter(|p| p.is_dir())
            .unwrap_or_else(|| repo.clone())
            .join("Guangshu")
    } else {
        repo.join("standalone").join("work")
    };
    // 日志目录不可写时退一步写程序目录：宁可脏一点，不能没有排障通道
    let mut log_dir = log_dir;
    if !log_init(&log_dir.join("shell.log")) {
        let fallback = repo.join("work");
        if log_init(&fallback.join("shell.log")) {
            log(&format!("[壳] 日志目录不可写，已回退到 {}", fallback.display()));
            log_dir = fallback;
        }
    }

    // 单实例：第二次双击只把已有窗口唤到前台，不再起第二个后端
    if handoff_to_existing() {
        log("[壳] 已有实例在跑，已把它唤到前台，本次退出");
        return Ok(());
    }

    // WebView2 缺失（或显式强制）就不建窗，改走 Tk：壳只当启动器，窗口由 Tk 自己开
    if force_fallback || !webview2_available() {
        log(if force_fallback {
            "[壳] 显式指定回落（演练）"
        } else {
            "[壳] 未检测到 WebView2 Runtime，回落 Tk"
        });
        let _ = run_tk_fallback(&repo, &packaged);
        return Ok(());
    }

    let token = if use_token { rand_token() } else { String::new() };

    // 后端参数先算好，交给后台线程去 spawn；壳自己先把窗口和骨架画出来
    let mut plan: Option<(Vec<String>, Vec<u16>)> = None;
    if given_url.is_none() {
        let port = pick_port();
        let ports: Vec<u16> = (port..port.saturating_add(PORT_TRIES)).collect();
        let mut argv: Vec<String> = match backend_cmd {
            Some(v) if !v.is_empty() => v,
            _ => {
                if let Some(bexe) = &packaged {
                    log(&format!("[壳] 后端 = {}", bexe.display()));
                    vec![bexe.to_string_lossy().into_owned()]
                } else {
                    let app = repo.join("standalone").join("app.py");
                    if !app.exists() {
                        log(&format!("[壳] 找不到后端 {}", app.display()));
                        log("[壳] 用 --backend-cmd 指定，或 --url 直连已有实例");
                        return Ok(());
                    }
                    let py = find_python(&repo);
                    log(&format!("[壳] 后端 Python = {py}"));
                    vec![py, app.to_string_lossy().into_owned()]
                }
            }
        };
        argv.push("--serve".into());
        argv.push("--no-open".into());
        argv.push("--no-probe".into()); // 端口是壳刚分配的，不必花时间找旧实例
        argv.push("--port".into());
        argv.push(port.to_string());
        if !token.is_empty() {
            argv.push("--token".into());
            argv.push(token.clone());
        }
        if packaged.is_none() {
            // 开发态还要告诉后端解析器仓库在哪
            argv.push("--repo".into());
            argv.push(std::env::var("GUANGSHU_REPO").unwrap_or_else(|_| r"D:\dev\dialux-compiler".into()));
        }
        plan = Some((argv, ports));
    }

    let event_loop = EventLoopBuilder::<UserEvent>::with_user_event().build();
    let proxy = event_loop.create_proxy();

    let window = WindowBuilder::new()
        .with_title(TITLE)
        .with_inner_size(LogicalSize::new(WIN_W, WIN_H))
        .with_min_inner_size(LogicalSize::new(900.0, 600.0))
        .with_window_icon(load_window_icon())
        .build(&event_loop)
        .expect("建窗口失败");

    // WebView2 用户数据独立到工作目录：不污染系统盘，也不和用户的 Edge 配置打架
    let data_dir = log_dir.join("webview2_profile");
    let _ = std::fs::create_dir_all(&data_dir);
    let mut web_context = WebContext::new(Some(data_dir));

    let mut builder = WebViewBuilder::new_with_web_context(&mut web_context)
        // 本机代理（Clash 等）会把 127.0.0.1 的请求当远程流量吞掉，代理层不豁免回环。
        // 后端明明在本机，页面却拿不到——app.py 起 Edge 时也加过同一参数。
        .with_additional_browser_args("--no-proxy-server")
        .with_initialization_script(init_script(&token))
        .with_ipc_handler(|req| {
            log(&format!("[page] {}", req.body()));
        });
    // 拖放：网页里拿不到文件路径（Chromium 安全限制），必须壳侧接。
    // 把 DragDropEvent::Drop 的路径经 proxy 送回事件循环，由那里 evaluate_script。
    // Enter/Leave 只用来让页面画「松开即可放入」的提示层——不改变拖放本身的默认处理（返回 false）。
    {
        let drop_proxy = proxy.clone();
        builder = builder.with_drag_drop_handler(move |event| {
            match event {
                wry::DragDropEvent::Enter { .. } => {
                    let _ = drop_proxy.send_event(UserEvent::DragHover(true));
                }
                wry::DragDropEvent::Leave => {
                    let _ = drop_proxy.send_event(UserEvent::DragHover(false));
                }
                wry::DragDropEvent::Drop { paths, .. } => {
                    log(&format!("[壳] 拖入 {} 个文件", paths.len()));
                    let _ = drop_proxy.send_event(UserEvent::DragHover(false));
                    let _ = drop_proxy.send_event(UserEvent::Dropped(paths));
                }
                _ => {}
            }
            false
        });
    }
    builder = match (&plan, &given_url) {
        (Some(_), _) => builder.with_html(SPLASH),
        (None, Some(u)) => builder.with_url(u),
        (None, None) => builder.with_url("about:blank"),
    };
    let webview = match builder.build(&window) {
        Ok(w) => w,
        Err(e) => {
            // 预探测通过也可能初始化失败（运行时装残/策略锁）：同一回落出口
            log(&format!("[壳] WebView2 初始化失败：{e}，回落 Tk"));
            drop(window);
            let _ = run_tk_fallback(&repo, &packaged);
            return Ok(());
        }
    };
    log("[壳] 窗口已出");

    // 后端在后台线程里起，就绪后经事件循环导航过去
    let backend_slot: Arc<Mutex<Option<Backend>>> = Arc::new(Mutex::new(None));
    if let Some((argv, ports)) = plan {
        let slot = Arc::clone(&backend_slot);
        let token2 = token.clone();
        let repo2 = repo.clone();
        std::thread::spawn(move || {
            let mut cmd = Command::new(&argv[0]);
            cmd.args(&argv[1..]).current_dir(&repo2);
            match Backend::spawn(cmd, ports, &token2) {
                Ok((b, p)) => {
                    *slot.lock().unwrap() = Some(b);
                    log(&format!("[壳] 后端就绪：127.0.0.1:{p}"));
                    let url = if token2.is_empty() {
                        format!("http://127.0.0.1:{p}/")
                    } else {
                        // 首次导航走 query 拿 token：WebView 导航带不了自定义 header
                        format!("http://127.0.0.1:{p}/?t={token2}")
                    };
                    let _ = proxy.send_event(UserEvent::Ready(url));
                }
                Err(e) => {
                    log(&format!("[壳] 后端起不来：{e}"));
                    let _ = proxy.send_event(UserEvent::Failed(e));
                }
            }
        });
    }

    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::Wait;
        match event {
            Event::WindowEvent {
                event: WindowEvent::CloseRequested,
                ..
            } => {
                log("[壳] 窗口关闭，收后端");
                if let Some(b) = backend_slot.lock().unwrap().take() {
                    b.shutdown();
                }
                *control_flow = ControlFlow::Exit;
            }
            Event::UserEvent(UserEvent::Ready(url)) => {
                log("[壳] 导航到后端页面");
                if let Err(e) = webview.load_url(&url) {
                    log(&format!("[壳] 导航失败：{e}"));
                }
            }
            Event::UserEvent(UserEvent::Failed(e)) => {
                let msg = format!("后端起不来：{e}");
                let js = format!(
                    "var h=document.getElementById('h'); if(h) h.textContent = {};",
                    serde_js_string(&msg)
                );
                let _ = webview.evaluate_script(&js);
            }
            Event::UserEvent(UserEvent::DragHover(on)) => {
                let js = format!(
                    "if(window.__gsDragState) window.__gsDragState({});",
                    if on { "true" } else { "false" }
                );
                let _ = webview.evaluate_script(&js);
            }
            Event::UserEvent(UserEvent::Dropped(paths)) => {
                let parts: Vec<String> = paths
                    .iter()
                    .map(|p| serde_js_string(&p.to_string_lossy()))
                    .collect();
                let js = format!(
                    "if(window.__gsDropFiles) window.__gsDropFiles([{}]);",
                    parts.join(",")
                );
                let _ = webview.evaluate_script(&js);
            }
            _ => {}
        }
    });
}

/// 把任意字符串转成可以塞进 JS 源码的字符串字面量（够用：转义反斜杠与引号）
fn serde_js_string(s: &str) -> String {
    let mut out = String::from("\"");
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            _ => out.push(ch),
        }
    }
    out.push('"');
    out
}
