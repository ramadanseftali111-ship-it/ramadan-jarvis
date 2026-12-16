// RAMADAN J.A.R.V.I.S. Windows shell.
// Starts the bundled SQLite core on a free 127.0.0.1 port, shows a boot screen,
// opens the holographic UI once /api/meta answers, and shuts the core down cleanly on exit.
// No Tauri IPC commands are exposed: the UI talks to its own backend over HTTP like in the browser.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::OpenOptions;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder};

struct Core(Mutex<Option<Child>>);
struct BootError(Mutex<Option<String>>);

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

fn spawn_core(app: &AppHandle, port: u16) -> Result<Child, String> {
    let res = resource_dir(app).map_err(|e| format!("Kaynak dizini okunamadı: {}", e))?;
    let data = app.path().app_local_data_dir().map_err(|e| format!("Veri dizini oluşturulamadı: {}", e))?;
    std::fs::create_dir_all(&data).map_err(|e| format!("Veri klasörü oluşturulamadı: {}", e))?;

    let core = res.join("core").join(exe("jarvis-core"));
    if !core.is_file() {
        return Err(format!("JARVIS çekirdeği bulunamadı: {}", core.display()));
    }

    // Open log file for core stdout/stderr
    let logs_dir = data.join("logs");
    std::fs::create_dir_all(&logs_dir).map_err(|e| format!("Log klasörü oluşturulamadı ({}): {}", logs_dir.display(), e))?;
    let log_path = logs_dir.join("core.log");
    let log_file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .map_err(|e| format!("Log dosyası açılamadı ({}): {}", log_path.display(), e))?;

    let mut cmd = Command::new(&core);
    cmd.arg("--port").arg(port.to_string())
        .arg("--data-dir").arg(&data)
        .arg("--frontend").arg(res.join("frontend"))
        .arg("--parent-pid").arg(std::process::id().to_string())
        .arg("--app-version").arg(app.package_info().version.to_string())
        .arg("--watch-stdin")
        .stdin(Stdio::piped())
        .stdout(log_file.try_clone().map_err(|e| format!("Log dosyası klonlanamadı: {}", e))?)
        .stderr(log_file);

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }

    cmd.spawn().map_err(|e| format!("Çekirdek işlemi başlatılamadı: {}", e))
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

/// Asks the core to stop; SQLite transactions are committed before the process exits.
fn stop_core(app: &AppHandle) {
    shell_log("stopping core (app exit)");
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

/// Appends one line to %LOCALAPPDATA%\com.ramadan.jarvis\logs\shell.log.
/// Never panics: logging must not be able to break startup.
fn shell_log(message: &str) {
    let Some(base) = std::env::var_os("LOCALAPPDATA") else { return };
    let dir = PathBuf::from(base).join("com.ramadan.jarvis").join("logs");
    let _ = std::fs::create_dir_all(&dir);
    if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(dir.join("shell.log")) {
        let secs = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let _ = writeln!(file, "[{secs}] {message}");
    }
}

/// Blocking native message box (Windows). Returns the MessageBox result id.
#[cfg(windows)]
fn message_box(message: &str, u_type: u32) -> i32 {
    use std::os::windows::ffi::OsStrExt;
    #[link(name = "user32")]
    extern "system" {
        fn MessageBoxW(hwnd: *mut core::ffi::c_void, text: *const u16, caption: *const u16, u_type: u32) -> i32;
    }
    let text: Vec<u16> = std::ffi::OsStr::new(message).encode_wide().chain(std::iter::once(0)).collect();
    let caption: Vec<u16> = std::ffi::OsStr::new("RAMADAN J.A.R.V.I.S.").encode_wide().chain(std::iter::once(0)).collect();
    unsafe { MessageBoxW(std::ptr::null_mut(), text.as_ptr(), caption.as_ptr(), u_type) }
}

#[cfg(not(windows))]
fn message_box(message: &str, _u_type: u32) -> i32 {
    eprintln!("{message}");
    0
}

/// Last-resort error dialog when the app cannot start at all.
fn show_error_box(message: &str) {
    message_box(message, 0x10); // MB_ICONERROR
}

/// Yes/No prompt; true means the user chose Yes.
fn ask_yes_no(message: &str) -> bool {
    message_box(message, 0x0004 | 0x0020 | 0x40000) == 6 // MB_YESNO | MB_ICONQUESTION | MB_TOPMOST, IDYES
}

/// Checks for an update in the background and asks the user before installing.
/// The app keeps running with the current version if the check or the install fails.
fn check_updates(app: AppHandle) {
    use tauri_plugin_updater::UpdaterExt;
    tauri::async_runtime::spawn(async move {
        let updater = match app.updater() {
            Ok(updater) => updater,
            Err(error) => {
                shell_log(&format!("updater unavailable: {error}"));
                return;
            }
        };
        match updater.check().await {
            Ok(Some(update)) => {
                shell_log(&format!("update available: {}", update.version));
                let message = format!(
                    "Yeni sürüm {} hazır.\n\nŞimdi güncellemek ister misiniz?\n\nEvet = Güncelle    Hayır = Daha Sonra",
                    update.version
                );
                if !ask_yes_no(&message) {
                    shell_log("update postponed by user");
                    return;
                }
                shell_log("update accepted; downloading and installing");
                match update.download_and_install(|_, _| {}, || {}).await {
                    Ok(()) => shell_log("update installer launched"),
                    Err(error) => {
                        shell_log(&format!("update failed: {error}"));
                        show_error_box(&format!("Güncelleme başarısız oldu. Mevcut sürüm çalışmaya devam ediyor.\n\n{error}"));
                    }
                }
            }
            Ok(None) => shell_log("no update available"),
            Err(error) => shell_log(&format!("update check failed: {error}")),
        }
    });
}

fn main() {
    std::panic::set_hook(Box::new(|info| {
        shell_log(&format!("PANIC: {info}"));
    }));
    shell_log("shell starting");

    let built = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(|app| {
            let port = free_port()?;
            shell_log(&format!("free port: {port}"));

            // Spawn core or store error
            let spawn_error = match spawn_core(app.handle(), port) {
                Ok(child) => {
                    shell_log(&format!("core spawned: pid {}", child.id()));
                    app.manage(Core(Mutex::new(Some(child))));
                    None
                }
                Err(e) => {
                    shell_log(&format!("core spawn failed: {e}"));
                    eprintln!("Çekirdek başlatma hatası: {}", e);
                    app.manage(Core(Mutex::new(None)));
                    Some(e)
                }
            };
            
            // Store error in state for boot screen
            if let Some(err) = spawn_error {
                app.manage(BootError(Mutex::new(Some(err))));
            }

            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("RAMADAN J.A.R.V.I.S.")
                .inner_size(1366.0, 820.0)
                .min_inner_size(1024.0, 640.0)
                .on_navigation(move |url| navigation_allowed(url, port))
                .build()?;

            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(30);
                loop {
                    if core_ready(port) {
                        shell_log(&format!("core ready on port {port}"));
                        if let Ok(url) = Url::parse(&format!("http://127.0.0.1:{port}/")) {
                            let _ = window.navigate(url);
                        }
                        return;
                    }
                    if core_exited(&handle) || Instant::now() > deadline {
                        // Get stored error message from BootError state
                        let error_msg = handle
                            .try_state::<BootError>()
                            .and_then(|state| {
                                state.0.lock().ok().and_then(|mut guard| guard.take())
                            })
                            .unwrap_or_else(|| "Çekirdek başlatılamadı veya zaman aşımı".to_string());
                        shell_log(&format!("core did not become ready: {error_msg}"));
                        
                        // Safely serialize error for JavaScript
                        let escaped = error_msg
                            .replace('\\', "\\\\")
                            .replace('"', "\\\"")
                            .replace('\n', "\\n")
                            .replace('\r', "\\r");
                        let js = format!("window.jarvisBootFailed && window.jarvisBootFailed(\"{}\")", escaped);
                        let _ = window.eval(&js);
                        return;
                    }
                    std::thread::sleep(Duration::from_millis(300));
                }
            });

            check_updates(app.handle().clone());
            Ok(())
        })
        .build(tauri::generate_context!());

    match built {
        Ok(app) => {
            app.run(|app, event| {
                if let RunEvent::Exit = event {
                    stop_core(app);
                }
            });
            shell_log("shell exited");
        }
        Err(error) => {
            shell_log(&format!("startup failed: {error}"));
            show_error_box(&format!("RAMADAN J.A.R.V.I.S. başlatılamadı:\n\n{error}"));
            std::process::exit(1);
        }
    }
}
