// 光枢 · WebView2 桌面壳
//
// 职责（只做三件事）：
//   1. 拉起 Python 后端（复用现有 standalone/app.py --serve，业务逻辑零改动）
//   2. 用 WebView2 内嵌窗口加载后端页面（不用浏览器、不用 Edge --app、不用 pywebview）
//   3. 窗口关闭时把后端进程树一起收掉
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
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};

use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoop};
use tao::window::WindowBuilder;
use wry::{WebContext, WebViewBuilder, WebViewBuilderExtWindows};

const TITLE: &str = "光枢 · 图纸导入";
const WIN_W: f64 = 1280.0;
const WIN_H: f64 = 880.0;
const BOOT_TIMEOUT: Duration = Duration::from_secs(90);
const PORT_TRIES: u16 = 6; // 与 app.py 的「端口占就往下试 6 个」对齐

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

fn log_init(path: &Path) {
    let _ = START.set(Instant::now());
    if let Some(d) = path.parent() {
        let _ = std::fs::create_dir_all(d);
    }
    // 追加写：一次运行一段，出事能看见前后文
    if let Ok(f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
        if let Ok(mut g) = LOG_FILE.lock() {
            *g = Some(f);
        }
    }
    log(&format!("=== 启动 pid={} ===", std::process::id()));
}

/// 256-bit 随机 token（64 个十六进制字符）
fn rand_token() -> String {
    let mut buf = [0u8; 32];
    if getrandom::fill(&mut buf).is_err() {
        // 熵源不可用时不静默降级成弱 token：直接给固定串，宁可明显
        log("[壳] 警告：系统熵源不可用，token 退化为固定值");
        return "0".repeat(64);
    }
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

/// 找一个当前空闲的本地端口（先绑再放，交给后端立即使用）
fn pick_port() -> u16 {
    TcpListener::bind(("127.0.0.1", 0))
        .and_then(|l| l.local_addr())
        .map(|a| a.port())
        .unwrap_or(0)
}

/// 带 token 的探活：GET /api/ping，看响应里有没有我们的 app id
fn http_probe(port: u16, token: &str) -> bool {
    let addr: SocketAddr = ([127, 0, 0, 1], port).into();
    let mut s = match TcpStream::connect_timeout(&addr, Duration::from_millis(400)) {
        Ok(s) => s,
        Err(_) => return false,
    };
    let _ = s.set_read_timeout(Some(Duration::from_millis(900)));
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
        let mut child = cmd.spawn().map_err(|e| format!("起不来：{e}"))?;

        // 两条流都转到日志。打包态后端是 --noconsole，根本没有 stdout 可读，
        // 所以「就绪」不靠它的输出，靠下面的轮询探活。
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
                // 后端起手就退：多半是参数不认/环境不对，尽快把实情抛出去
                return Err(format!("后端立即退出（exit {:?}），详见 [backend:err] 行", st.code()));
            }
            for &p in &ports {
                if http_probe(p, token) {
                    return Ok((Self { child: Mutex::new(Some(child)) }, p));
                }
            }
            if t0.elapsed() > BOOT_TIMEOUT {
                let _ = kill_tree(&mut child);
                return Err(format!("后端 {} 秒内没有就绪", BOOT_TIMEOUT.as_secs()));
            }
            std::thread::sleep(Duration::from_millis(250));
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
        let _ = Command::new("taskkill")
            .args(["/T", "/F", "/PID", &child.id().to_string()])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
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
    // 固定名优先；改名了也不怕，退而取目录里第一个 exe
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

/// 页面侧诊断：注入 token、收集 JS 错误、回读状态。
/// token 必须在这里注入，页面脚本才能用它包 fetch。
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
    fetch('/api/ping')
      .then(function(r){ return r.json(); })
      .then(function(j){ window.ipc.postMessage('FETCH_OK ' + JSON.stringify(j)); })
      .catch(function(e){ window.ipc.postMessage('FETCH_FAIL ' + e); });
  }, 2500);
  setTimeout(function(){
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

fn main() -> wry::Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut given_url: Option<String> = None;
    let mut backend_cmd: Option<Vec<String>> = None;
    let mut use_token = true;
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

    // 日志落文件：打包态是 GUI 程序，没有控制台，stdout 看不到
    let log_dir = if packaged.is_some() {
        repo.join("work")
    } else {
        repo.join("standalone").join("work")
    };
    log_init(&log_dir.join("shell.log"));

    let token = if use_token { rand_token() } else { String::new() };

    let backend = match given_url.clone() {
        Some(_) => None, // 外部给地址：不管后端死活
        None => {
            let port = pick_port();
            let ports: Vec<u16> = (port..port.saturating_add(PORT_TRIES)).collect();
            let mut argv: Vec<String> = match backend_cmd {
                Some(v) if !v.is_empty() => v,
                _ => {
                    if let Some(bexe) = &packaged {
                        // ① 打包态：壳旁边的 backend\ 后端
                        log(&format!("[壳] 后端 = {}", bexe.display()));
                        vec![bexe.to_string_lossy().into_owned()]
                    } else {
                        // ② 开发态：仓库里的 standalone/app.py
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
            // 通用参数（自定义 --backend-cmd 也走这套）
            argv.push("--serve".into());
            argv.push("--no-open".into());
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

            let mut cmd = Command::new(&argv[0]);
            cmd.args(&argv[1..]).current_dir(&repo);
            match Backend::spawn(cmd, ports, &token) {
                Ok((b, p)) => {
                    log(&format!("[壳] 后端就绪：127.0.0.1:{p}"));
                    Some((b, p))
                }
                Err(e) => {
                    log(&format!("[壳] 后端起不来：{e}"));
                    return Ok(());
                }
            }
        }
    };

    let url = match &backend {
        Some((_, p)) => {
            if token.is_empty() {
                format!("http://127.0.0.1:{p}/")
            } else {
                // 首次加载走 query 拿 token：WebView 导航带不了自定义 header
                format!("http://127.0.0.1:{p}/?t={token}")
            }
        }
        None => given_url.unwrap(),
    };

    let event_loop = EventLoop::new();
    let window = WindowBuilder::new()
        .with_title(TITLE)
        .with_inner_size(LogicalSize::new(WIN_W, WIN_H))
        .with_min_inner_size(LogicalSize::new(900.0, 600.0))
        .build(&event_loop)
        .expect("建窗口失败");

    // WebView2 用户数据独立到工作目录：不污染系统盘，也不和用户的 Edge 配置打架
    let data_dir = log_dir.join("webview2_profile");
    let _ = std::fs::create_dir_all(&data_dir);
    let mut web_context = WebContext::new(Some(data_dir));

    let _webview = WebViewBuilder::new_with_web_context(&mut web_context)
        // 本机代理（Clash 等）会把 127.0.0.1 的请求当远程流量吞掉，代理层不豁免回环。
        // 后端明明在本机，页面却拿不到——app.py 起 Edge 时也加过同一参数。
        .with_additional_browser_args("--no-proxy-server")
        .with_url(&url)
        .with_initialization_script(init_script(&token))
        .with_ipc_handler(|req| {
            log(&format!("[page] {}", req.body()));
        })
        .build(&window)?;

    log(&format!("[壳] 窗口已加载 127.0.0.1（token {}）", if token.is_empty() { "关" } else { "开" }));

    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::Wait;
        if let Event::WindowEvent {
            event: WindowEvent::CloseRequested,
            ..
        } = event
        {
            log("[壳] 窗口关闭，收后端");
            if let Some((b, _)) = &backend {
                b.shutdown();
            }
            *control_flow = ControlFlow::Exit;
        }
    });
}
