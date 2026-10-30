// 光枢 · WebView2 桌面壳
//
// 职责（只做三件事）：
//   1. 拉起 Python 后端（复用现有 standalone/app.py --serve，业务逻辑零改动）
//   2. 用 WebView2 内嵌窗口加载后端页面（不用浏览器、不用 Edge --app、不用 pywebview）
//   3. 窗口关闭时把后端进程树一起收掉
//
// 为什么这么切：界面壳与业务后端是两件事。后端已经是 HTTP，换界面不该动它。
//
// 用法：
//   guangshu-shell.exe                       开发态：自动探测仓库与 Python
//   guangshu-shell.exe --url http://...      直接加载给定地址（调试/已有实例）
//   guangshu-shell.exe --backend-cmd "..."   自定义后端命令（打包态用）
use std::io::{BufRead, BufReader, Write};
use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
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

fn log(msg: &str) {
    println!("{msg}");
    let _ = std::io::stdout().flush();
}

/// 后端进程的看护：窗口一走就把树杀掉，不留孤儿 python.exe
struct Backend {
    child: Arc<Mutex<Option<Child>>>,
}

impl Backend {
    fn spawn(mut cmd: Command) -> std::io::Result<(Self, String)> {
        cmd.stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        // 无控制台闪窗（GUI 程序起子进程必须显式给这个标志）
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        let mut child = cmd.spawn()?;
        let stdout = child.stdout.take().expect("stdout");
        let stderr = child.stderr.take().expect("stderr");

        // 后端把自述信息写到 stderr（"窗口模式：http://..."），stdout 留给数据。
        // 两条都扫，谁先给出 URL 用谁：壳不该规定后端用哪个流。
        let url = Arc::new(Mutex::new(None::<String>));
        let t0 = Instant::now();
        let url_out = Arc::clone(&url);

        let scan = |reader: Box<dyn BufRead + Send>, url_slot: Arc<Mutex<Option<String>>>| {
            std::thread::spawn(move || {
                for line in reader.lines().map_while(Result::ok) {
                    log(&format!("[backend] {line}"));
                    if url_slot.lock().unwrap().is_none() {
                        if let Some(u) = extract_url(&line) {
                            *url_slot.lock().unwrap() = Some(u);
                        }
                    }
                }
            })
        };
        scan(Box::new(BufReader::new(stdout)), Arc::clone(&url_out));
        scan(Box::new(BufReader::new(stderr)), Arc::clone(&url));

        // 等 URL 出现（后端起服务很快，但它要 import 一堆东西）
        let url = loop {
            if let Some(u) = url.lock().unwrap().clone() {
                break u;
            }
            if t0.elapsed() > BOOT_TIMEOUT {
                let _ = kill_tree(&mut child);
                return Err(std::io::Error::new(
                    std::io::ErrorKind::TimedOut,
                    format!("后端 {} 秒内没有给出监听地址", BOOT_TIMEOUT.as_secs()),
                ));
            }
            std::thread::sleep(Duration::from_millis(120));
        };

        // URL 有了不等于能连：再等端口真的接得上，避免 WebView 先吃到 ERR_CONNECTION_REFUSED
        if let Some(addr) = url_to_addr(&url) {
            let deadline = Instant::now() + Duration::from_secs(20);
            while Instant::now() < deadline {
                if std::net::TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok() {
                    break;
                }
                std::thread::sleep(Duration::from_millis(150));
            }
        }

        Ok((
            Self {
                child: Arc::new(Mutex::new(Some(child))),
            },
            url,
        ))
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

fn extract_url(line: &str) -> Option<String> {
    const SCHEME: &str = "http://";
    let idx = line.find("http://127.0.0.1:")?;
    let rest = &line[idx + SCHEME.len()..]; // 跳过 scheme 本身，否则第一个 '/' 就是 scheme 里的斜杠
    let end = rest
        .find(|c: char| c == '/' || c == '\\' || c == ' ' || c == '\r' || c == '\n' || c == '"' || c == '，' || c == '。')
        .unwrap_or(rest.len());
    if end == 0 {
        return None;
    }
    Some(format!("{SCHEME}{}/", &rest[..end]))
}

fn url_to_addr(url: &str) -> Option<SocketAddr> {
    let rest = url.strip_prefix("http://")?;
    let host_port = rest.split('/').next()?;
    host_port.parse().ok()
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

fn main() -> wry::Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut given_url: Option<String> = None;
    let mut backend_cmd: Option<Vec<String>> = None;
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--url" && i + 1 < args.len() {
            given_url = Some(args[i + 1].clone());
            i += 2;
        } else if args[i] == "--backend-cmd" && i + 1 < args.len() {
            backend_cmd = Some(shell_split(&args[i + 1]));
            i += 2;
        } else if args[i] == "--probe" {
            // 只验环境，不开窗：给打包机和 CI 用
            log("PROBE webview2=ok");
            return Ok(());
        } else {
            i += 1;
        }
    }

    // 仓库探路：壳在 shell_webview2/target/<profile>/ 下时，往上找 standalone/app.py
    let exe_dir = std::env::current_exe().ok().and_then(|p| p.parent().map(Path::to_path_buf));
    let repo = locate_repo(exe_dir.as_deref());

    let backend = match given_url.clone() {
        Some(_) => None, // 外部给地址：不管后端死活
        None => {
            let (prog, rest) = match backend_cmd {
                Some(mut v) if !v.is_empty() => {
                    let prog = v.remove(0);
                    (prog, v)
                }
                _ => {
                    let app = repo.join("standalone").join("app.py");
                    if !app.exists() {
                        log(&format!("[壳] 找不到后端 {}", app.display()));
                        log("[壳] 用 --backend-cmd 指定，或 --url 直连已有实例");
                        return Ok(());
                    }
                    let py = find_python(&repo);
                    log(&format!("[壳] 后端 Python = {py}"));
                    (
                        py,
                        vec![
                            app.to_string_lossy().into_owned(),
                            "--serve".into(),
                            "--no-open".into(),   // 后端只供壳，不要自己弹浏览器
                            "--port".into(),
                            "0".into(),      // 0 = 让系统分配，永不撞端口
                            "--repo".into(),
                            std::env::var("GUANGSHU_REPO").unwrap_or_else(|_| r"D:\dev\dialux-compiler".into()),
                        ],
                    )
                }
            };
            let mut cmd = Command::new(prog);
            cmd.args(rest).current_dir(&repo);
            match Backend::spawn(cmd) {
                Ok((b, url)) => {
                    log(&format!("[壳] 后端就绪：{url}"));
                    Some((b, url))
                }
                Err(e) => {
                    log(&format!("[壳] 后端起不来：{e}"));
                    return Ok(());
                }
            }
        }
    };

    let url = match &backend {
        Some((_, u)) => u.clone(),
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
    let data_dir = repo.join("standalone").join("work").join("webview2_profile");
    let _ = std::fs::create_dir_all(&data_dir);
    let mut web_context = WebContext::new(Some(data_dir));

    let ready = Arc::new(AtomicBool::new(false));
    let ready_cb = Arc::clone(&ready);

    let _webview = WebViewBuilder::new_with_web_context(&mut web_context)
        // 本机代理（Clash 等）会把 127.0.0.1 的请求当远程流量吞掉，代理层不豁免回环。
        // 后端明明在本机，浏览器却拿不到——app.py 起 Edge 时也加过同一参数。
        .with_additional_browser_args("--no-proxy-server")
        .with_url(&url)
        .with_initialization_script(
            r#"(function(){
  window.__errs = [];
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
  }, 4000);
  setTimeout(function(){
    try {
      window.ipc.postMessage('DIAG readyState=' + document.readyState
        + ' demo=' + !!document.getElementById('demo')
        + ' run=' + !!document.getElementById('run')
        + ' scripts=' + document.scripts.length
        + ' errs=' + JSON.stringify(window.__errs));
    } catch(err) { window.ipc.postMessage('DIAG_THROW ' + err); }
  }, 3000);
})();"#,
        )
        .with_ipc_handler(move |req| {
            // 前端可以 postMessage 报"首屏画完了"，壳据此才知道真的活了
            let body = req.body().to_string();
            if body.contains("SHELL_READY") {
                ready_cb.store(true, Ordering::SeqCst);
            }
            log(&format!("[page] {body}"));
        })
        .build(&window)?;

    log(&format!("[壳] 窗口已加载 {url}"));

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
