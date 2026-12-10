// RAMADAN J.A.R.V.I.S. Windows shell.
// Starts the bundled core (FastAPI + private MongoDB) on a free 127.0.0.1 port, shows a boot screen,
// opens the holographic UI once /api/meta answers, and shuts the core down cleanly on exit.
// No Tauri IPC commands are exposed: the UI talks to its own backend over HTTP like in the browser.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder};

struct Core(Mutex<Option<Child>>);

fn free_port() -> std::io::Result<u16> {
    Ok(TcpListener::bind("127.0.0.1:0")?.local_addr()?.port())
}

fn exe(name: &str) -> String {
    if cfg!(windows) { format!("{name}.exe") } else { name.to_string() }
}

fn resource_dir(app: &AppHandle) -> tauri::Result<PathBuf> {
    // development builds only: lets the shell run against desktop/build on any OS
    if cfg!(debug_assertions) {
        if let Some(dir) = std::env::var_os("JARVIS_RESOURCE_DIR") {
            return Ok(PathBuf::from(dir));
        }
    }
    app.path().resource_dir()
}

fn spawn_core(app: &AppHandle, port: u16) -> Result<Child, Box<dyn std::error::Error>> {
    let res = resource_dir(app)?;
    let data = app.path().app_local_data_dir()?; // %LOCALAPPDATA%\com.ramadan.jarvis
    std::fs::create_dir_all(&data)?;
    let core = res.join("core").join(exe("jarvis-core"));
    if !core.is_file() {
        return Err(format!("JARVIS çekirdeği bulunamadı: {}", core.display()).into());
    }
    let mut cmd = Command::new(&core);
    cmd.arg("--port").arg(port.to_string())
        .arg("--data-dir").arg(&data)
        .arg("--mongod").arg(res.join("mongodb").join(exe("mongod")))
        .arg("--frontend").arg(res.join("frontend"))
        .arg("--parent-pid").arg(std::process::id().to_string())
        .arg("--watch-stdin")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    Ok(cmd.spawn()?)
}

/// True once the core answers GET /api/meta with HTTP 200.
fn core_ready(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(500)) else { return false };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(3)));
    let request = format!("GET /api/meta HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }
    let mut head = [0u8; 12];
    stream.read_exact(&mut head).is_ok() && &head[9..12] == b"200"
}

fn core_exited(app: &AppHandle) -> bool {
    let Some(state) = app.try_state::<Core>() else { return true };
    let Ok(mut guard) = state.0.lock() else { return true };
    match guard.as_mut() {
        Some(child) => !matches!(child.try_wait(), Ok(None)),
        None => true,
    }
}

/// Asks the core to stop (it flushes MongoDB to disk), then force-kills after 10 s.
fn stop_core(app: &AppHandle) {
    let Some(state) = app.try_state::<Core>() else { return };
    let Ok(mut guard) = state.0.lock() else { return };
    let Some(mut child) = guard.take() else { return };
    drop(guard);
    if let Some(stdin) = child.stdin.as_mut() {
        let _ = stdin.write_all(b"shutdown\n");
        let _ = stdin.flush();
    }
    let deadline = Instant::now() + Duration::from_secs(10);
    while Instant::now() < deadline {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        std::thread::sleep(Duration::from_millis(200));
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// The window may only show the boot screen or the local core; every other address is blocked.
fn navigation_allowed(url: &Url, port: u16) -> bool {
    match url.scheme() {
        "tauri" => true,
        "http" | "https" => {
            url.host_str() == Some("tauri.localhost")
                || (url.host_str() == Some("127.0.0.1") && url.port() == Some(port))
        }
        _ => false,
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .setup(|app| {
            let port = free_port()?;
            let child = spawn_core(app.handle(), port).map_err(|e| e.to_string())?;
            app.manage(Core(Mutex::new(Some(child))));

            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("RAMADAN J.A.R.V.I.S.")
                .inner_size(1366.0, 820.0)
                .min_inner_size(1024.0, 640.0)
                .on_navigation(move |url| navigation_allowed(url, port))
                .build()?;

            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(90);
                loop {
                    if core_ready(port) {
                        if let Ok(url) = Url::parse(&format!("http://127.0.0.1:{port}/")) {
                            let _ = window.navigate(url);
                        }
                        return;
                    }
                    if core_exited(&handle) || Instant::now() > deadline {
                        let _ = window.eval("window.jarvisBootFailed && window.jarvisBootFailed()");
                        return;
                    }
                    std::thread::sleep(Duration::from_millis(400));
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("RAMADAN J.A.R.V.I.S. başlatılamadı")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                stop_core(app);
            }
        });
}
