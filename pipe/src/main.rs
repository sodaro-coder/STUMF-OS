//! stumf-pipe: one way between two PCs that know each other's key. Encrypted end to end, no open port, no address to type.
//!
//!     stumf-pipe id     --key FILE                                    prints this PC's public id
//!     stumf-pipe listen --key FILE --to 127.0.0.1:PORT [--allow ID]   whoever comes in is handed on to that port of this PC, nowhere else
//!     stumf-pipe dial   --key FILE --id ID --at 127.0.0.1:PORT        that port of this PC leads to the other one (port 0 picks a free one)
//!
//! A key file is 32 bytes that only its owner can read. An id is the public half, as 64 hex signs or in z-base-32. With --allow every other key is
//! turned away before a single byte is handed on; without it anybody who knows the id gets in, which is for the minutes of pairing only.
//! What it does is said on stderr, one plain line per change, never with a key in it.
#![cfg_attr(windows, windows_subsystem = "windows")] // no window of its own there: whoever starts it reads its words
#[cfg(unix)]
use std::os::unix::fs::{FileTypeExt, PermissionsExt};
use std::{
    env, fs,
    io::{self, Write as _},
    net::{Ipv4Addr, SocketAddr, SocketAddrV4},
    path::PathBuf,
    process::exit,
    str::FromStr,
    sync::{
        atomic::{AtomicU64, AtomicUsize, Ordering::Relaxed},
        Arc, Mutex,
    },
    time::Duration,
};

use iroh::{
    address_lookup::memory::MemoryLookup,
    endpoint::{presets, Connection, ConnectionError, QuicTransportConfig, RecvStream, SendStream},
    endpoint_info::EndpointInfo,
    Endpoint, EndpointId, SecretKey, Watcher,
};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt},
    net::{TcpListener, TcpStream},
    sync::Semaphore,
    time::{sleep, timeout, Instant},
};

const ALPN: &[u8] = b"stumf-lend/1";
const GONE_AFTER: Duration = Duration::from_secs(20); // no sign of life from the other PC for this long: the way is closed and looked for anew
const HANDSHAKE: Duration = Duration::from_secs(10);
const REACH: Duration = Duration::from_secs(25);
const UNUSED: Duration = Duration::from_secs(600); // a way nobody uses is let go; the next use opens it again
const STREAMS: u32 = 16; // at once, over one way
const NOT_YOU: u32 = 1; // told to a key that isn't the allowed one

/// How long one request may take, and how long it may be silent: an answer can be thought about for a while, pairing takes a moment.
#[derive(Clone, Copy)]
struct Limits {
    ways: usize,
    silent: Duration,
    whole: Duration,
    empty: Duration,
}
const PAIRING: Limits = Limits { ways: 8, silent: Duration::from_secs(20), whole: Duration::from_secs(60), empty: Duration::from_secs(30) };
const PAIRED: Limits = Limits { ways: 4, silent: Duration::from_secs(1200), whole: Duration::from_secs(3600), empty: Duration::from_secs(3600) };

/// One line on stderr when something changed; the same line twice in a row is said once.
#[derive(Default)]
struct Say(Mutex<String>);
impl Say {
    fn it(&self, t: impl Into<String>) {
        let t = t.into();
        let mut last = self.0.lock().unwrap();
        if *last != t {
            let _ = writeln!(io::stderr(), "{t}");
            *last = t;
        }
    }
}

fn fail(t: impl std::fmt::Display) -> ! {
    let _ = writeln!(io::stderr(), "stumf-pipe: {t}");
    exit(2)
}

struct Args {
    key: Option<PathBuf>,
    to: Option<SocketAddrV4>,
    at: Option<SocketAddrV4>,
    id: Option<EndpointId>,
    allow: Option<EndpointId>,
}

fn read_id(t: &str) -> Option<EndpointId> {
    match t.len() {
        64 => EndpointId::from_str(&t.to_ascii_lowercase()).ok(),
        52 => EndpointId::from_z32(t).ok(),
        _ => None,
    }
}

/// Only this PC itself: never an address of another one, whatever the caller says.
fn here(t: &str) -> SocketAddrV4 {
    match t.parse::<SocketAddrV4>() {
        Ok(a) if *a.ip() == Ipv4Addr::LOCALHOST => a,
        _ => fail("only an address like 127.0.0.1:4000 is possible"),
    }
}

fn args(mut it: impl Iterator<Item = String>) -> Args {
    let mut a = Args { key: None, to: None, at: None, id: None, allow: None };
    while let Some(k) = it.next() {
        let v = it.next().unwrap_or_else(|| fail(format!("{k} needs a value")));
        let id = |v: &str| read_id(v).unwrap_or_else(|| fail("that isn't the id of a PC"));
        match k.as_str() {
            "--key" => a.key = Some(v.into()),
            "--to" => a.to = Some(here(&v)),
            "--at" => a.at = Some(here(&v)),
            "--id" => a.id = Some(id(&v)),
            "--allow" => a.allow = Some(id(&v)),
            _ => fail(format!("there is no {k}")),
        }
    }
    a
}

fn read_key(f: Option<PathBuf>) -> SecretKey {
    let f = f.unwrap_or_else(|| fail("--key FILE is missing"));
    #[cfg(unix)] // in Windows a file in somebody's own folder is theirs alone from the start
    if fs::metadata(&f).is_ok_and(|m| m.permissions().mode() & 0o077 != 0) {
        fail("the key file can be read by others: its mode has to be 600")
    }
    match fs::read(&f).map(<[u8; 32]>::try_from) {
        Ok(Ok(b)) => SecretKey::from_bytes(&b),
        Ok(Err(_)) => fail("a key file is exactly 32 bytes"),
        Err(e) => fail(format!("the key file can't be read ({})", e.kind())),
    }
}

/// For tests on one computer without the internet: a folder where each side leaves its address under its id. It only replaces the public lookup;
/// both sides still have to prove their keys to each other.
fn test_folder() -> Option<PathBuf> {
    env::var_os("STUMF_PIPE_TEST_FOLDER").map(PathBuf::from)
}

async fn open(key: SecretKey, listens: bool, look_for: Option<EndpointId>) -> Endpoint {
    let way = QuicTransportConfig::builder()
        .max_idle_timeout(Some(GONE_AFTER.try_into().expect("a short time")))
        .keep_alive_interval(Duration::from_secs(5))
        .max_concurrent_uni_streams(0u32.into())
        .max_concurrent_bidi_streams(if listens { STREAMS } else { 0 }.into())
        .build();
    let found = MemoryLookup::new();
    let test = test_folder();
    let b = match &test {
        Some(_) => Endpoint::builder(presets::Minimal).relay_mode(iroh::RelayMode::Disabled).address_lookup(found.clone()),
        None => Endpoint::builder(presets::N0).proxy_from_env(),
    };
    let b = b.secret_key(key).transport_config(way).alpns(if listens { vec![ALPN.to_vec()] } else { vec![] });
    let ep = b.bind().await.unwrap_or_else(|e| fail(format!("the network can't be used ({e})")));
    if let Some(d) = test {
        let ep = ep.clone();
        tokio::spawn(async move {
            let mut last = String::new();
            loop {
                if let Some(id) = look_for {
                    if let Ok(t) = fs::read_to_string(d.join(id.to_string())) {
                        found.set_endpoint_info(EndpointInfo::new(id).with_ip_addrs(t.lines().filter_map(|x| x.parse().ok()).collect()));
                    }
                } else {
                    let t = ep.addr().ip_addrs().map(|x| format!("{x}\n")).collect::<String>();
                    if t != last && !t.is_empty() {
                        let f = d.join(ep.id().to_string());
                        let _ = fs::write(f.with_extension("new"), &t).and_then(|()| fs::rename(f.with_extension("new"), &f));
                        last = t;
                    }
                }
                sleep(Duration::from_millis(200)).await;
            }
        });
    }
    ep
}

async fn pour(mut from: impl AsyncRead + Unpin, mut to: impl AsyncWrite + Unpin, start: Instant, last: &AtomicU64) -> io::Result<()> {
    let mut b = vec![0u8; 16 * 1024];
    loop {
        let n = from.read(&mut b).await?;
        if n == 0 {
            return to.shutdown().await;
        }
        to.write_all(&b[..n]).await?;
        to.flush().await?;
        last.store(start.elapsed().as_millis() as u64, Relaxed);
    }
}

/// One request: both directions until each has said all it had, or until it's silent or running for too long.
async fn join(tcp: TcpStream, mut send: SendStream, mut recv: RecvStream, l: Limits) {
    let _ = tcp.set_nodelay(true);
    let (r, w) = tcp.into_split();
    let (start, last) = (Instant::now(), AtomicU64::new(0));
    let done = {
        let both = async { tokio::try_join!(pour(r, &mut send, start, &last), pour(&mut recv, w, start, &last)) };
        let over = async {
            loop {
                sleep(Duration::from_secs(1)).await;
                let silent = start.elapsed().saturating_sub(Duration::from_millis(last.load(Relaxed)));
                if silent > l.silent || start.elapsed() > l.whole {
                    return;
                }
            }
        };
        tokio::select! { x = both => x.is_ok(), _ = over => false }
    };
    if !done {
        let _ = send.reset(0u32.into());
        let _ = recv.stop(0u32.into());
    }
}

/// Says how the two are connected now, and when that changes, until the way is closed.
async fn watch(way: Connection, say: Arc<Say>) {
    loop {
        if let Some(p) = way.paths().iter().find(|p| p.is_selected()) {
            say.it(if p.is_relay() { "connected through a relay" } else { "connected directly" });
        }
        tokio::select! { _ = way.closed() => return, _ = sleep(Duration::from_secs(2)) => {} }
    }
}

async fn listen(ep: Endpoint, to: SocketAddrV4, allow: Option<EndpointId>, say: Arc<Say>) {
    let l = if allow.is_some() { PAIRED } else { PAIRING };
    let (knocking, ways) = (Arc::new(Semaphore::new(32)), Arc::new(Semaphore::new(l.ways)));
    let s = say.clone();
    let e = ep.clone();
    let inside = Arc::new(AtomicUsize::new(0));
    let n = inside.clone();
    tokio::spawn(async move {
        if test_folder().is_some() {
            return s.it("ready");
        }
        let mut home = e.home_relay_status();
        loop {
            let on = home.get().iter().any(|x| x.is_connected());
            if n.load(Relaxed) == 0 {
                s.it(if on { "ready" } else { "offline: there is no way to the internet yet" });
            }
            tokio::select! { x = home.updated() => if x.is_err() { return }, _ = sleep(Duration::from_secs(3)) => {} }
        }
    });
    while let Some(incoming) = ep.accept().await {
        let Ok(knock) = knocking.clone().try_acquire_owned() else {
            incoming.refuse();
            continue;
        };
        let (say, ways, inside) = (say.clone(), ways.clone(), inside.clone());
        tokio::spawn(async move {
            let Ok(accepting) = incoming.accept() else { return };
            let Ok(Ok(way)) = timeout(HANDSHAKE, accepting).await else { return };
            drop(knock);
            if allow.is_some_and(|x| x != way.remote_id()) {
                way.close(NOT_YOU.into(), b"not allowed");
                return say.it("turned away: another PC than the one that was let in");
            }
            let Ok(_one) = ways.try_acquire() else { return way.close(2u32.into(), b"busy") };
            inside.fetch_add(1, Relaxed);
            tokio::spawn(watch(way.clone(), say.clone()));
            while let Ok(Ok((send, recv))) = timeout(l.empty, way.accept_bi()).await {
                tokio::spawn(async move {
                    match timeout(Duration::from_secs(5), TcpStream::connect(SocketAddr::V4(to))).await {
                        Ok(Ok(tcp)) => join(tcp, send, recv, l).await,
                        _ => {
                            let (mut send, mut recv) = (send, recv);
                            let _ = send.reset(3u32.into());
                            let _ = recv.stop(3u32.into());
                        }
                    }
                });
            }
            way.close(0u32.into(), b"");
            if inside.fetch_sub(1, Relaxed) == 1 {
                say.it("the other PC has gone");
            }
        });
    }
}

struct Dial {
    ep: Endpoint,
    id: EndpointId,
    way: tokio::sync::Mutex<(Option<Connection>, Option<Instant>)>,
    busy: AtomicUsize,
    used: Mutex<Instant>,
    say: Arc<Say>,
}
impl Dial {
    /// The way to the other PC: the open one, or a new one. After sleep or on another network the old one is closed by then.
    async fn way(&self) -> Option<Connection> {
        let mut w = self.way.lock().await;
        if let Some(c) = w.0.as_ref().filter(|c| c.close_reason().is_none()) {
            return Some(c.clone());
        }
        if w.1.is_some_and(|t| t.elapsed() < Duration::from_millis(500)) {
            return None; // several asked at once and it has only just failed
        }
        *w = (None, None);
        match timeout(REACH, self.ep.connect(self.id, ALPN)).await {
            Ok(Ok(c)) => {
                tokio::spawn(watch(c.clone(), self.say.clone()));
                w.0 = Some(c.clone());
                let (say, k) = (self.say.clone(), c.clone());
                tokio::spawn(async move {
                    match k.closed().await {
                        ConnectionError::ApplicationClosed(x) if x.error_code == NOT_YOU.into() => say.it("turned away: the other PC lets in somebody else"),
                        ConnectionError::LocallyClosed => {}
                        _ => say.it("the way was closed; the next use opens it again"),
                    }
                });
                Some(c)
            }
            _ => {
                w.1 = Some(Instant::now());
                self.say.it("the other PC can't be reached: it's off, or one of the two has no internet");
                None
            }
        }
    }
    async fn one(&self, tcp: TcpStream) {
        self.busy.fetch_add(1, Relaxed);
        for again in [true, false] {
            let Some(c) = self.way().await else { break };
            match timeout(Duration::from_secs(10), c.open_bi()).await {
                Ok(Ok((send, recv))) => {
                    join(tcp, send, recv, PAIRED).await;
                    break;
                }
                Ok(Err(_)) if again => {} // it closed in this very moment
                _ => break,
            }
        }
        *self.used.lock().unwrap() = Instant::now();
        self.busy.fetch_sub(1, Relaxed);
    }
}

async fn dial(ep: Endpoint, id: EndpointId, door: TcpListener, say: Arc<Say>) {
    let d = Arc::new(Dial { ep, id, way: Default::default(), busy: AtomicUsize::new(0), used: Mutex::new(Instant::now()), say });
    let e = d.clone();
    tokio::spawn(async move {
        loop {
            sleep(Duration::from_secs(20)).await;
            if e.busy.load(Relaxed) == 0 && e.used.lock().unwrap().elapsed() > UNUSED {
                if let Some(c) = e.way.lock().await.0.take() {
                    c.close(0u32.into(), b"");
                }
            }
        }
    });
    loop {
        match door.accept().await {
            Ok((tcp, _)) if d.busy.load(Relaxed) < STREAMS as usize => {
                let d = d.clone();
                tokio::spawn(async move { d.one(tcp).await });
            }
            Ok(_) => {}
            Err(_) => sleep(Duration::from_millis(200)).await,
        }
    }
}

/// Is its input a pipe from whoever started it?
#[cfg(unix)]
fn from_a_pipe() -> bool {
    fs::metadata("/proc/self/fd/0").is_ok_and(|m| m.file_type().is_fifo())
}
#[cfg(windows)]
fn from_a_pipe() -> bool {
    use std::os::windows::io::AsRawHandle;
    extern "system" {
        fn GetFileType(h: *mut std::ffi::c_void) -> u32;
    }
    unsafe { GetFileType(io::stdin().as_raw_handle()) == 3 }
}

#[cfg(unix)]
async fn signalled() {
    use tokio::signal::unix::{signal, SignalKind};
    let (mut t, mut i) = (signal(SignalKind::terminate()).expect("signals"), signal(SignalKind::interrupt()).expect("signals"));
    tokio::select! { _ = t.recv() => {}, _ = i.recv() => {} }
}
#[cfg(windows)]
async fn signalled() {
    let _ = tokio::signal::ctrl_c().await;
}

/// Ends with SIGTERM or Ctrl-C, and when whoever started it through a pipe is gone, so none is ever left behind.
async fn told_to_stop() {
    let starter = async {
        if from_a_pipe() {
            let (tx, rx) = tokio::sync::oneshot::channel();
            std::thread::spawn(move || {
                let _ = io::copy(&mut io::stdin(), &mut io::sink());
                let _ = tx.send(());
            });
            let _ = rx.await;
        } else {
            std::future::pending::<()>().await
        }
    };
    tokio::select! { _ = signalled() => {}, _ = starter => {} }
}

fn main() {
    let mut it = env::args().skip(1);
    let what = it.next().unwrap_or_default();
    if !matches!(what.as_str(), "id" | "listen" | "dial") {
        fail("id --key FILE | listen --key FILE --to 127.0.0.1:PORT [--allow ID] | dial --key FILE --id ID --at 127.0.0.1:PORT")
    }
    let a = args(it);
    let key = read_key(a.key);
    if what == "id" {
        println!("{}", key.public());
        return;
    }
    let say = Arc::new(Say::default());
    let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap_or_else(|e| fail(e));
    rt.block_on(async {
        let ep = if what == "listen" {
            let to = a.to.filter(|x| x.port() != 0).unwrap_or_else(|| fail("--to 127.0.0.1:PORT is missing"));
            let ep = open(key, true, None).await;
            tokio::select! { _ = listen(ep.clone(), to, a.allow, say.clone()) => {}, _ = told_to_stop() => {} }
            ep
        } else {
            let (id, at) = (a.id.unwrap_or_else(|| fail("--id ID is missing")), a.at.unwrap_or_else(|| fail("--at 127.0.0.1:PORT is missing")));
            let door = TcpListener::bind(at).await.unwrap_or_else(|e| fail(format!("{at} can't be used ({})", e.kind())));
            let ep = open(key, false, Some(id)).await;
            say.it(format!("open at {}", door.local_addr().unwrap_or(SocketAddr::V4(at))));
            tokio::select! { _ = dial(ep.clone(), id, door, say.clone()) => {}, _ = told_to_stop() => {} }
            ep
        };
        let _ = timeout(Duration::from_secs(3), ep.close()).await;
        say.it("stopped");
    });
    exit(0) // the thread that waits for the starter may still be reading
}
