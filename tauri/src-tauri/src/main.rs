//! MPV Config Builder · Tauri 预览外壳（2026-11-16）
//!
//! 职责与 `electron/main.js` 对齐的那几条：
//!   1. spawn Python 后端，**走 stdio，不开任何端口**；
//!   2. 把页面的 invoke 请求按 `id` 配对转发给后端；
//!   3. 退出时先关 stdin 让后端自然收尾，轮询等在途请求清空、最多 1500ms 不退才 kill 并 wait()
//!      （否则会打断正在写的 mpv.conf，也不能把等待完全异步化：主进程一退出，等待线程会被直接砍掉，
//!      kill 后不 wait 会留孤儿）；
//!   4. 窗口加载的是**同一份** `webui/static`（由 tauri.conf.json 的 frontendDist 指过去），
//!      前端只有一份，不存在第二份会漂移的副本。
//!
//! 预览版**没有**做的（见 `DECISIONS.md` 2026-11-16）：安装包、自绘标题栏、原生菜单、单实例锁。
//!
//! ⚠ 别把窗口改成加载 `http://127.0.0.1:<port>` —— 那样就开了端口，而且 CSP 同源兜底全没。

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::collections::HashMap;
use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc::{channel, Sender};
use std::sync::{Mutex, OnceLock};
use std::thread;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use tauri::menu::MenuBuilder;
use tauri::Manager;

/// 单条请求的上限。与 `main.js` 的 `call(req, timeoutMs = 120000)` 一致。
const REQUEST_TIMEOUT: Duration = Duration::from_secs(120);
/// 退出时留给在途写操作收尾的上限（恢复 1500ms）：后端逐行串行处理 stdin，
/// 关管道后仍会把已入队的请求处理完，300ms 可能在备份 / 原子替换 mpv.conf 中途
/// 把进程杀掉。轮询 pending 与 try_wait，等请求全部拿到响应、后端自然退出。
/// 关窗不能无限卡住主线程，且必须在进程退出前 reap 子进程，所以等待不能纯异步化。
const SHUTDOWN_GRACE: Duration = Duration::from_millis(1500);
/// 没有在途请求时的短宽限：没活儿要收尾，关窗不必白等 1500ms。
const SHUTDOWN_IDLE_GRACE: Duration = Duration::from_millis(300);
/// 退出等待的轮询间隔。
const SHUTDOWN_POLL: Duration = Duration::from_millis(20);
/// 子进程已退出后，额外留给 stdout 读线程排空管道缓冲的时长。
/// 后端可能把响应写进管道就立刻退出了，直接唤醒 pending 会把已落盘的写操作误报成失败。
const SHUTDOWN_EXIT_DRAIN: Duration = Duration::from_millis(150);

struct Backend {
    stdin: Mutex<Option<ChildStdin>>,
    child: Mutex<Option<Child>>,
    pending: Mutex<HashMap<u64, Sender<Value>>>,
    dead: Mutex<Option<String>>,
    seq: AtomicU64,
}

static BACKEND: OnceLock<Backend> = OnceLock::new();
/// 单实例锁：进程活多久就占多久，退出自动释放（Windows 文件句柄）。
static INSTANCE_LOCK: OnceLock<File> = OnceLock::new();

fn backend() -> &'static Backend {
    BACKEND.get_or_init(|| Backend {
        stdin: Mutex::new(None),
        child: Mutex::new(None),
        pending: Mutex::new(HashMap::new()),
        dead: Mutex::new(None),
        seq: AtomicU64::new(0),
    })
}

/// 只标记后端不可用，**不清空 pending** —— 退出宽限期要靠 pending 判断
/// 在途写操作是否已经收尾。保留第一条错误原因：后到的 EOF 不该覆盖更具体的错误。
fn set_backend_dead(reason: &str) {
    let mut dead = backend().dead.lock().unwrap();
    if dead.is_none() {
        *dead = Some(reason.to_string());
    }
}

/// 标记后端不可用，并立刻唤醒所有在途请求（不让它们等满 120s）。
fn mark_backend_dead(reason: String) {
    let be = backend();
    set_backend_dead(&reason);
    let waiting: Vec<Sender<Value>> = {
        let mut pending = be.pending.lock().unwrap();
        pending.drain().map(|(_, tx)| tx).collect()
    };
    for tx in waiting {
        let _ = tx.send(json!({ "ok": false, "error": reason.clone() }));
    }
}

/// 逐行读字节流并做 lossy UTF-8 解码：后端输出任意非 UTF-8 字节都不许断连。
fn for_each_lossy_line<R: BufRead>(mut reader: R, mut on_line: impl FnMut(&str)) {
    let mut buf = Vec::new();
    loop {
        buf.clear();
        match reader.read_until(b'\n', &mut buf) {
            Ok(0) => break,
            Ok(_) => {
                let line = String::from_utf8_lossy(&buf);
                on_line(line.trim());
            }
            Err(e) => {
                eprintln!("[backend] 读取管道失败：{e}");
                break;
            }
        }
    }
}

/* ---------------------------------------------------------------- 路径
 *
 * 预览版有两种跑法：
 *   `cargo run`（源码）      exe 在 tauri/src-tauri/target/debug/ —— 往上找到含
 *                            webui/server.py 的那一层就是仓库根；
 *   打好的 exe 被搬走         用 MPVCB_ROOT 显式指定。
 * Python 解释器用 MPVCB_PYTHON 覆盖（默认 "python"）。
 * ⚠ 这里**不写死盘符**（verify.py 有一条检查会拦机器专用绝对路径）。
 */

fn repo_root() -> PathBuf {
    if let Ok(p) = std::env::var("MPVCB_ROOT") {
        let p = PathBuf::from(p);
        if p.is_dir() {
            return p;
        }
    }
    let mut dir = std::env::current_exe()
        .ok()
        .and_then(|e| e.parent().map(|p| p.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));
    for _ in 0..6 {
        if dir.join("webui").join("server.py").is_file() {
            return dir;
        }
        if !dir.pop() {
            break;
        }
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

/* ------------------------------------------------------- 后端进程管理 */

/// 拿单实例锁。拿不到 = 已经有一个窗口在跑，第二个直接退出。
fn acquire_instance_lock() -> bool {
    let base = std::env::var("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|_| std::env::temp_dir());
    let dir = base.join("MPVConfigBuilder");
    let _ = std::fs::create_dir_all(&dir);
    let path = dir.join("instance.lock");
    let file = match OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(&path)
    {
        Ok(f) => f,
        Err(_) => return true, // 锁文件都建不了就别拦用户
    };
    match file.try_lock() {
        Ok(()) => {
            let _ = INSTANCE_LOCK.set(file);
            true
        }
        Err(_) => false,
    }
}

fn spawn_backend(app: &tauri::AppHandle) -> Result<(), String> {
    let root = repo_root();
    // 打包后：后端是和安装包一起装进来的 exe，优先用它；源码运行才回落到 python。
    let bundled = std::env::var("MPVCB_BACKEND")
        .ok()
        .map(PathBuf::from)
        .filter(|p| p.is_file())
        .or_else(|| {
            app.path()
                .resource_dir()
                .ok()
                .map(|d| d.join("backend").join("MPVConfigBuilderBackend.exe"))
                .filter(|p| p.is_file())
        })
        // 源码运行（cargo run / dev）：资源目录里没有，就去仓库的 dist 找
        .or_else(|| {
            let p = root
                .join("dist")
                .join("MPVConfigBuilderBackend")
                .join("MPVConfigBuilderBackend.exe");
            if p.is_file() {
                Some(p)
            } else {
                None
            }
        });

    let mut cmd = if let Some(exe) = bundled {
        let mut c = Command::new(exe);
        c.arg("--stdio");
        c
    } else {
        let server = root.join("webui").join("server.py");
        if !server.is_file() {
            let msg = format!(
                "找不到后端脚本：{}（可用 MPVCB_ROOT 指定仓库根）",
                server.display()
            );
            mark_backend_dead(msg.clone());
            return Err(msg);
        }
        let python = std::env::var("MPVCB_PYTHON").unwrap_or_else(|_| "python".to_string());
        let mut c = Command::new(&python);
        c.arg(&server).arg("--stdio");
        c
    };

    cmd.current_dir(&root)
        .env("PYTHONIOENCODING", "utf-8")
        .env("PYTHONUTF8", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    let program = cmd.get_program().to_string_lossy().to_string();
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => {
            let msg = format!("启动后端失败（{program}）：{e}");
            mark_backend_dead(msg.clone());
            return Err(msg);
        }
    };
    let stdin = child.stdin.take();
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    let (Some(stdin), Some(stdout)) = (stdin, stdout) else {
        kill_and_wait(child);
        let msg = "拿不到后端 stdio 管道".to_string();
        mark_backend_dead(msg.clone());
        return Err(msg);
    };

    let be = backend();
    *be.stdin.lock().unwrap() = Some(stdin);
    *be.child.lock().unwrap() = Some(child);
    *be.dead.lock().unwrap() = None;

    // stdout = 协议流，一行一条 JSON。非 JSON 行是 bug，打日志但别装作没看见。
    // 读线程退出（EOF / 读错误）时立刻标记 dead 并唤醒所有 pending。
    thread::spawn(move || {
        for_each_lossy_line(BufReader::new(stdout), |s| {
            if s.is_empty() {
                return;
            }
            match serde_json::from_str::<Value>(s) {
                Ok(v) => {
                    if let Some(id) = v.get("id").and_then(|x| x.as_u64()) {
                        if let Some(tx) = backend().pending.lock().unwrap().remove(&id) {
                            let _ = tx.send(v);
                        }
                    }
                }
                Err(_) => {
                    let cut: String = s.chars().take(200).collect();
                    eprintln!("[backend] stdout 出现非 JSON 行（协议被污染）：{cut}");
                }
            }
        });
        mark_backend_dead("后端已退出".to_string());
    });

    // stderr = 日志，原样转出来（**绝不解析**）；同样按字节读，避免非 UTF-8 中断日志
    if let Some(err) = stderr {
        thread::spawn(move || {
            for_each_lossy_line(BufReader::new(err), |s| {
                eprintln!("[backend] {s}");
            });
        });
    }

    Ok(())
}

fn call_backend(req: Value) -> Value {
    let be = backend();
    if let Some(err) = be.dead.lock().unwrap().clone() {
        return json!({ "ok": false, "error": err });
    }

    let mut msg = match req {
        Value::Object(o) => Value::Object(o),
        _ => return json!({ "ok": false, "error": "请求必须是 JSON 对象" }),
    };
    if msg
        .get("path")
        .and_then(|p| p.as_str())
        .unwrap_or("")
        .is_empty()
    {
        return json!({ "ok": false, "error": "请求缺少 path" });
    }

    let id = be.seq.fetch_add(1, Ordering::SeqCst) + 1;
    let (tx, rx) = channel::<Value>();
    msg["id"] = json!(id);

    // 与读线程 EOF / 退出 shutdown 共存：在 dead 锁内检查并登记 pending。
    // 这样「后端已关闭」一旦置位就不会再有新请求入队，shutdown_backend 看到的
    // pending 精确等于全部在途写操作；也不会漏唤醒等满 120s。
    {
        let dead = be.dead.lock().unwrap();
        if let Some(err) = dead.clone() {
            return json!({ "ok": false, "error": err });
        }
        be.pending.lock().unwrap().insert(id, tx);
    }

    let write_err = {
        let mut guard = be.stdin.lock().unwrap();
        match guard.as_mut() {
            Some(stdin) => {
                let line = format!("{msg}\n");
                stdin
                    .write_all(line.as_bytes())
                    .and_then(|_| stdin.flush())
                    .err()
                    .map(|e| e.to_string())
            }
            None => Some("后端 stdin 已关闭".to_string()),
        }
    };
    if let Some(err) = write_err {
        mark_backend_dead(format!("写入后端失败：{err}"));
        return json!({ "ok": false, "error": format!("写入后端失败：{err}") });
    }

    match rx.recv_timeout(REQUEST_TIMEOUT) {
        Ok(mut v) => {
            if let Some(o) = v.as_object_mut() {
                o.remove("id");
            }
            v
        }
        Err(_) => {
            be.pending.lock().unwrap().remove(&id);
            // 后端已退出时读线程会唤醒 pending；这里兜住极窄的竞态窗口
            if let Some(err) = be.dead.lock().unwrap().clone() {
                return json!({ "ok": false, "error": err });
            }
            let msg = format!("后端超时（{} ms）", REQUEST_TIMEOUT.as_millis());
            json!({ "ok": false, "error": msg })
        }
    }
}

/// 先礼后兵：关 stdin 让后端读到 EOF 自己退，每轮轮询等在途请求清空 + 子进程自然退出；
/// 超过宽限（或子进程已退但管道缓冲仍排不空）才兜底唤醒 pending 并 kill + wait。
///
/// 不清空 pending：call_backend 在写 stdin 前就把请求登记进去，stdout 读线程在
/// 收到响应后才移除；后端是逐行串行处理的，关管道后仍会把已入队的请求一条条做完。
/// 因此 pending 清空 = 后端没有正在备份 / 原子替换 mpv.conf 的写操作，应尽早结束退出流程；
/// 若宽限内没清空，说明后端可能卡住或已中断，最终仍会兜底 kill + wait（可能打断在途写操作）。
/// 宽限有上限（1500ms），避免卡死退出，也不做纯异步等待。
fn shutdown_backend() {
    let be = backend();
    set_backend_dead("后端已关闭"); // 拒绝新请求，但保留 pending 供下面轮询
    drop(be.stdin.lock().unwrap().take()); // 关管道 = 后端 for-line 读到 EOF

    let grace = if be.pending.lock().unwrap().is_empty() {
        SHUTDOWN_IDLE_GRACE
    } else {
        SHUTDOWN_GRACE
    };
    let deadline = Instant::now() + grace;
    let mut exited_deadline: Option<Instant> = None;
    loop {
        // 每 20ms 复查：pending 清空即提前结束，不必等后端晚退白耗宽限
        if be.pending.lock().unwrap().is_empty() {
            break;
        }
        let exited = {
            let mut guard = be.child.lock().unwrap();
            match guard.as_mut() {
                Some(child) => matches!(child.try_wait(), Ok(Some(_))),
                None => true,
            }
        };
        if exited {
            // 子进程已退但 stdout 管道里可能还有未读响应：先给读线程一小段时间排空，
            // 避免把成功落盘的写操作误报成失败；排不空才兜底唤醒。
            let drain_until = *exited_deadline
                .get_or_insert_with(|| Instant::now() + SHUTDOWN_EXIT_DRAIN);
            if Instant::now() >= drain_until {
                break;
            }
        } else if Instant::now() >= deadline {
            break;
        }
        thread::sleep(SHUTDOWN_POLL);
    }
    // 兜底唤醒宽限耗尽 / 管道排空失败后仍挂着的 pending（不让调用方等满 120s）
    mark_backend_dead("后端已关闭".to_string());
    if let Some(child) = be.child.lock().unwrap().take() {
        kill_and_wait(child);
    }
}

/// kill 之后必须 wait() 回收子进程，否则 Windows 上可能遗留孤儿进程。
fn kill_and_wait(mut child: Child) {
    let _ = child.kill();
    let _ = child.wait();
}

/* ------------------------------------------------------------- 窗口 */

/// 页面从 Tauri 的资源协议加载，`api.js` 只看 `__MPVCB_INVOKE__` 在不在——
/// 在就走这条桥（stdio），不在才 fetch。所以这里注入一个同名函数即可，
/// 9 个页面一行都不用改。
const INIT_SCRIPT: &str = r#"
(function () {
  window.__MPVCB_INVOKE__ = function (req) {
    return window.__TAURI_INTERNALS__.invoke('mpvcb_invoke', { req: req });
  };
})();
"#;

#[tauri::command]
async fn mpvcb_invoke(req: Value) -> Value {
    match tauri::async_runtime::spawn_blocking(move || call_backend(req)).await {
        Ok(v) => v,
        Err(e) => json!({ "ok": false, "error": format!("内部错误：{e}") }),
    }
}

#[tauri::command]
fn mpvcb_window(window: tauri::WebviewWindow, action: String) -> Result<(), String> {
    match action.as_str() {
        "min" => window.minimize().map_err(|e| e.to_string()),
        "max" => {
            if window.is_maximized().unwrap_or(false) {
                window.unmaximize().map_err(|e| e.to_string())
            } else {
                window.maximize().map_err(|e| e.to_string())
            }
        }
        "close" => window.close().map_err(|e| e.to_string()),
        _ => Ok(()),
    }
}

/// 标题栏 ☰ 打开原生菜单（自绘标题栏 + 原生菜单并存的办法：
/// Windows 的无边框窗口没有菜单栏位置，改成弹出原生菜单）。
#[tauri::command]
fn mpvcb_menu(window: tauri::WebviewWindow) -> Result<(), String> {
    let menu = MenuBuilder::new(&window)
        .text("reload", "刷新")
        .text("help", "快捷键帮助")
        .separator()
        .text("quit", "退出")
        .build()
        .map_err(|e| e.to_string())?;
    window.popup_menu(&menu).map_err(|e| e.to_string())
}

#[tauri::command]
fn mpvcb_info() -> Value {
    let be = backend();
    let dead = be.dead.lock().unwrap().clone();
    json!({
        "tauri": true,
        "version": env!("CARGO_PKG_VERSION"),
        "backendAlive": dead.is_none(),
        "backendError": dead,
    })
}

fn main() {
    if !acquire_instance_lock() {
        eprintln!("[instance] 已经有一个 MPV Config Builder 在运行，本次启动退出");
        return;
    }
    let ctx = tauri::generate_context!();
    tauri::Builder::default()
        // v3 的运行时是显式选的（拆包成 tauri-runtime-wry）。不写这一行，
        // build 直接 RuntimeNotConfigured —— 不会走到 setup。
        .runtime(tauri_runtime_wry::Wry::default())
        .invoke_handler(tauri::generate_handler![
            mpvcb_invoke,
            mpvcb_info,
            mpvcb_window,
            mpvcb_menu
        ])
        .setup(|app| {
            if let Err(err) = spawn_backend(app.handle()) {
                eprintln!("[backend] 启动失败：{err}");
                mark_backend_dead(err); // 兜底：spawn 失败绝不能报 backendAlive:true
            }
            // 原生菜单：无边框窗口没有菜单栏位置，由标题栏 ☰ 弹出；
            // 事件统一在这里接，菜单项 ID 与 mpvcb_menu 里保持一致。
            app.on_menu_event(|app, event| {
                let id = event.id().0.as_str();
                match id {
                    "reload" => {
                        if let Some(w) = app.get_webview_window("main") {
                            let _ = w.eval("location.reload()");
                        }
                    }
                    "help" => {
                        if let Some(w) = app.get_webview_window("main") {
                            let _ = w.eval(
                                "document.dispatchEvent(new KeyboardEvent('keydown',{key:'?'}))",
                            );
                        }
                    }
                    "quit" => app.exit(0),
                    _ => {}
                }
            });
            tauri::WebviewWindowBuilder::new(
                app,
                "main",
                // 默认入口：目标优先界面（老页面已退役，界面里不再有入口）
                tauri::WebviewUrl::App(PathBuf::from("app.html")),
            )
            .title("MPV Config Builder")
            .inner_size(1280.0, 860.0)
            .min_inner_size(900.0, 600.0)
            .decorations(false)
            .center()
            .initialization_script(INIT_SCRIPT)
            .build()?;
            Ok(())
        })
        .build(ctx)
        .expect("Tauri 应用初始化失败")
        .run(|_handle, event| {
            if let tauri::RunEvent::Exit = event {
                shutdown_backend();
            }
        });
}
