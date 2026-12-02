#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::Manager;
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

struct SidecarHandle(Mutex<Option<CommandChild>>);

fn wait_for_loopback_ready(port: u16, timeout_secs: u64) {
    let addr = format!("127.0.0.1:{}", port);
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(timeout_secs) {
        if std::net::TcpStream::connect(&addr).is_ok() {
            return;
        }
        std::thread::sleep(Duration::from_millis(120));
    }
}

fn main() {
    let port: u16 = 18421;
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(move |app| {
            let data_dir = app
                .path()
                .app_local_data_dir()
                .unwrap_or_else(|_| std::env::temp_dir().join("prepped-data"));
            let _ = std::fs::create_dir_all(&data_dir);

            let cmd = app
                .shell()
                .sidecar("prepped-sidecar")?
                .args([
                    "--host",
                    "127.0.0.1",
                    "--port",
                    &port.to_string(),
                    "--data-dir",
                    &data_dir.to_string_lossy(),
                    "--watch-stdin",
                ]);
            let (_rx, child) = cmd.spawn()?;
            app.manage(SidecarHandle(Mutex::new(Some(child))));

            wait_for_loopback_ready(port, 20);
            if let Some(win) = app.get_webview_window("main") {
                let target = format!("http://127.0.0.1:{}/", port);
                let _ = win.eval(&format!("window.location.replace({:?});", target));
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                if let Some(handle) = window.app_handle().try_state::<SidecarHandle>() {
                    if let Ok(mut guard) = handle.0.lock() {
                        if let Some(mut child) = guard.take() {
                            let _ = child.write(b"shutdown\n");
                            let _ = child.kill();
                        }
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Prepped desktop application");
}
