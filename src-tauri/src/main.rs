//! The MARS app window. Python still does the listening, thinking and building;
//! this program starts it and shows its pages in native windows.
//!
//! Python prints `MARS_URL=...` once it is ready and `MARS_OPEN=...` when the
//! FRIDAY workspace is wanted. When this program ends, Python's input closes and
//! it stops too, so nothing is left listening in the background.

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use tauri::{AppHandle, PhysicalPosition, PhysicalSize, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};

struct Engine {
    child: Mutex<Child>,
    input: Mutex<Option<ChildStdin>>,
}

impl Engine {
    fn tell(&self, line: &str) {
        if let Some(input) = self.input.lock().unwrap().as_mut() {
            let _ = writeln!(input, "{line}").and_then(|_| input.flush());
        }
    }

    /// Ask Python to stop, and end it if it has not after a few seconds.
    fn stop(&self) {
        drop(self.input.lock().unwrap().take());
        let mut child = self.child.lock().unwrap();
        for _ in 0..50 {
            if matches!(child.try_wait(), Ok(Some(_))) {
                return;
            }
            thread::sleep(Duration::from_millis(100));
        }
        let _ = child.kill();
    }
}

fn mars_folder() -> PathBuf {
    std::env::var_os("MARS_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(".."))
}

/// Only MARS's own local pages are ever shown.
fn local(address: &str) -> Option<Url> {
    let url = Url::parse(address.trim()).ok()?;
    (url.scheme() == "http" && url.host_str() == Some("127.0.0.1")).then_some(url)
}

// The browser inside FRIDAY's desktop: a frameless window that belongs to the
// desktop and sits exactly over its browser tile. It gets no access to MARS.

/// Links that would open another window stay in this one.
const ONE_WINDOW: &str = r#"
window.open = (to) => { if (to) location.href = to; return null; };
document.addEventListener("click", (e) => {
  const link = e.target.closest && e.target.closest("a[target=_blank]");
  if (link) link.target = "_self";
}, true);
"#;

/// Real web pages only, never MARS itself or a file on this PC.
fn web(url: &Url) -> bool {
    matches!(url.scheme(), "http" | "https")
        && !matches!(url.host_str(), None | Some("127.0.0.1") | Some("localhost") | Some("0.0.0.0") | Some("[::1]"))
}

/// Put the browser over the tile. The page gives its place in real screen dots,
/// so page zoom and Windows scaling cannot shift it.
fn place(owner: &WebviewWindow, view: &WebviewWindow, spot: [f64; 4]) {
    if let Ok(corner) = owner.inner_position() {
        let _ = view.set_position(PhysicalPosition::new(corner.x + spot[0] as i32, corner.y + spot[1] as i32));
        let _ = view.set_size(PhysicalSize::new(spot[2].max(100.0) as u32, spot[3].max(100.0) as u32));
    }
}

/// Every open tab is its own window; only the one in front is shown.
fn tabs(app: &AppHandle) -> Vec<(String, WebviewWindow)> {
    app.webview_windows().into_iter().filter(|(label, _)| label.starts_with("browser-")).collect()
}

fn browser(app: &AppHandle, order: serde_json::Value) {
    let tab = order["tab"].as_u64().unwrap_or(0);
    let label = format!("browser-{}", tab.max(1));
    let view = app.get_webview_window(&label);
    let what = order["order"].as_str().unwrap_or("");
    match what {
        "hide" => { for (_, view) in tabs(app) { let _ = view.hide(); } return; }
        "close" => {
            for (name, view) in tabs(app) {
                if tab == 0 || name == label { let _ = view.destroy(); }
            }
            return;
        }
        "back" | "forward" => { if let Some(view) = view { let _ = view.eval(&format!("history.{what}()")); } return; }
        "reload" => { if let Some(view) = view { let _ = view.eval("location.reload()"); } return; }
        "run" => {
            let (teller, id) = (app.clone(), order["id"].as_u64().unwrap_or(0));
            if let (Some(view), Some(script)) = (view, order["script"].as_str()) {
                let _ = view.eval_with_callback(script, move |answer| teller.state::<Engine>().tell(&format!("web {id} {answer}")));
            }
            return;
        }
        "show" | "go" => {}
        _ => return,
    }
    // The desktop is shown in whichever MARS window opened it.
    let Some(owner) = ["friday", "main"].iter().filter_map(|l| app.get_webview_window(l))
        .find(|w| w.url().map(|u| u.path() == "/desktop").unwrap_or(false)) else { return };
    for (name, other) in tabs(app) {
        if name != label { let _ = other.hide(); }
    }
    let spot = [0, 1, 2, 3].map(|i| order["box"][i].as_f64().unwrap_or(0.0));
    let url = order["url"].as_str().and_then(|u| Url::parse(u).ok()).filter(web);
    if let Some(view) = view {
        place(&owner, &view, spot);
        if what == "go" { if let Some(url) = url { let _ = view.navigate(url); } }
        let _ = view.show();
        return;
    }
    let Some(url) = url else { return };
    let teller = app.clone();
    let number = tab.max(1);
    let built = WebviewWindowBuilder::new(app, &label, WebviewUrl::External(url))
        .title("FRIDAY browser")
        .decorations(false)
        .skip_taskbar(true)
        .shadow(false)
        .visible(false)
        .initialization_script(ONE_WINDOW)
        .on_navigation(move |to| {
            if !web(to) { return to.as_str() == "about:blank"; }
            teller.state::<Engine>().tell(&format!("browsed {number} {to}"));
            true
        })
        .parent(&owner)
        .and_then(|builder| builder.build());
    match built {
        Ok(view) => { place(&owner, &view, spot); let _ = view.show(); }
        Err(error) => eprintln!("MARS could not open its browser: {error}"),
    }
}

fn show(app: &AppHandle, label: &str, url: Url) {
    let desktop = url.path() == "/desktop";
    if let Some(window) = app.get_webview_window(label) {
        if desktop {
            // Already on the desktop: leave it, so nothing open there is lost.
            if window.url().map(|now| now.path() != "/desktop").unwrap_or(true) {
                let _ = window.navigate(url);
            }
            let _ = window.set_fullscreen(true);
        }
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
        return;
    }
    let (title, width, height) = match label {
        "friday" => ("FRIDAY workspace", 1400.0, 860.0),
        _ => ("MARS", 1200.0, 800.0),
    };
    let built = WebviewWindowBuilder::new(app, label, WebviewUrl::External(url))
        .title(title)
        .inner_size(width, height)
        .min_inner_size(960.0, 620.0)
        .fullscreen(desktop)
        .disable_drag_drop_handler() // So icons and files can be dragged inside the page on Windows.
        .build();
    if let Err(error) = built {
        eprintln!("MARS could not open a window: {error}");
    }
}

fn main() {
    let python = std::env::var("MARS_PYTHON").unwrap_or_else(|_| "python".into());
    let mut child = Command::new(&python)
        .args(["-u", "-m", "mars.desktop.launcher", "--hands-free", "--shell"])
        .current_dir(mars_folder())
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap_or_else(|error| panic!("MARS needs Python: could not start '{python}': {error}"));
    let output = child.stdout.take().expect("piped");
    let engine = Engine {
        input: Mutex::new(child.stdin.take()),
        child: Mutex::new(child),
    };

    let app = tauri::Builder::default()
        .manage(engine)
        .setup(move |app| {
            let handle = app.handle().clone();
            thread::spawn(move || {
                for line in BufReader::new(output).lines().map_while(Result::ok) {
                    if line.trim() == "MARS_CLOSE=friday" {
                        let app = handle.clone();
                        let _ = handle.run_on_main_thread(move || {
                            for (_, view) in tabs(&app) {
                                let _ = view.destroy();
                            }
                            if let Some(window) = app.get_webview_window("friday") {
                                let _ = window.close();
                            }
                        });
                        continue;
                    }
                    if let Some(text) = line.strip_prefix("MARS_BROWSER=") {
                        if let Ok(order) = serde_json::from_str::<serde_json::Value>(text) {
                            let app = handle.clone();
                            // Building a window must not happen on the main thread's event handler.
                            let _ = thread::spawn(move || browser(&app, order)).join();
                        }
                        continue;
                    }
                    let wanted = line
                        .strip_prefix("MARS_URL=")
                        .map(|url| ("main", url))
                        .or_else(|| line.strip_prefix("MARS_OPEN=").map(|url| ("friday", url)));
                    match wanted {
                        Some((label, address)) => {
                            if let Some(url) = local(address) {
                                let app = handle.clone();
                                let _ = handle.run_on_main_thread(move || show(&app, label, url));
                            }
                        }
                        None => println!("{line}"),
                    }
                }
                handle.exit(0); // Python stopped, so there is nothing left to show.
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing FRIDAY ends listening without the wake word.
            if window.label() == "friday" && matches!(event, WindowEvent::Destroyed) {
                window.state::<Engine>().tell("closed friday");
                for (_, view) in tabs(window.app_handle()) {
                    let _ = view.destroy();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("MARS could not start its window");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            handle.state::<Engine>().stop();
        }
    });
}
