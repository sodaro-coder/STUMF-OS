//! "STUMF Power.exe": the helper's Python code (windows/power) in a program with its own name, so that Task Manager and Startup apps show what it is
//! instead of "Python". The real work is done by python.org's own signed library in the folder that python.txt names; nothing is unpacked or built in.
//!
//!     "STUMF Power.exe" [WORDS...]    the same as   pythonw.exe start.py [WORDS...]
#![cfg_attr(windows, windows_subsystem = "windows")]

#[cfg(windows)]
fn main() {
    use std::{ffi::c_void, os::windows::ffi::OsStrExt, path::Path};
    extern "system" {
        fn LoadLibraryExW(name: *const u16, none: *mut c_void, flags: u32) -> *mut c_void;
        fn GetProcAddress(library: *mut c_void, name: *const u8) -> *mut c_void;
    }
    let wide = |t: &std::ffi::OsStr| t.encode_wide().chain([0]).collect::<Vec<u16>>();
    let me = std::env::current_exe().unwrap_or_default();
    let here = me.parent().unwrap_or(Path::new("."));
    // one line: python-3.13.17\python313.dll, a folder beside this one
    let Ok(library) = std::fs::read_to_string(here.join("python.txt")) else { std::process::exit(3) };
    let library = here.parent().unwrap_or(here).join(library.trim());
    let mut words = vec![wide(me.as_os_str())];
    words.extend(["-X", "utf8", "-B"].iter().map(|x| wide(x.as_ref())));
    words.push(wide(here.join("start.py").as_os_str()));
    words.extend(std::env::args_os().skip(1).map(|x| wide(&x)));
    let mut p: Vec<*mut u16> = words.iter_mut().map(|x| x.as_mut_ptr()).chain([std::ptr::null_mut()]).collect();
    unsafe {
        let l = LoadLibraryExW(wide(library.as_os_str()).as_ptr(), std::ptr::null_mut(), 8); // 8: its own neighbours come from its own folder
        let run = if l.is_null() { l } else { GetProcAddress(l, c"Py_Main".as_ptr().cast()) };
        if run.is_null() {
            std::process::exit(4)
        }
        let run: extern "C" fn(i32, *mut *mut u16) -> i32 = std::mem::transmute(run);
        std::process::exit(run(words.len() as i32, p.as_mut_ptr()))
    }
}

#[cfg(not(windows))]
fn main() {}
