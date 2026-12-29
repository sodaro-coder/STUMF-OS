//! The name, version and icon Windows shows for the program: written as a resource file by hand, so nothing else is needed to build it.
use std::{env, fs, path::PathBuf, process::Command};

fn text(t: &str) -> Vec<u8> {
    t.encode_utf16().chain([0]).flat_map(u16::to_le_bytes).collect()
}
fn pad(b: &mut Vec<u8>) {
    while b.len() % 4 != 0 {
        b.push(0)
    }
}
/// One node of a VERSIONINFO: its length, its name, its value, its children.
fn node(name: &str, value: &[u8], letters: bool, inside: &[Vec<u8>]) -> Vec<u8> {
    let mut b = vec![0u8; 2];
    b.extend(((if letters { value.len() / 2 } else { value.len() }) as u16).to_le_bytes());
    b.extend((letters as u16).to_le_bytes());
    b.extend(text(name));
    pad(&mut b);
    b.extend(value);
    for x in inside {
        pad(&mut b);
        b.extend(x)
    }
    let n = b.len() as u16;
    b[..2].copy_from_slice(&n.to_le_bytes());
    b
}
fn entry(kind: u16, id: u16, lang: u16, data: &[u8]) -> Vec<u8> {
    let mut b = vec![];
    b.extend((data.len() as u32).to_le_bytes());
    b.extend(32u32.to_le_bytes());
    for x in [0xffff, kind, 0xffff, id] {
        b.extend(x.to_le_bytes())
    }
    b.extend(0u32.to_le_bytes());
    b.extend(0x1030u16.to_le_bytes());
    b.extend(lang.to_le_bytes());
    b.extend([0u8; 8]);
    b.extend(data);
    pad(&mut b);
    b
}

fn main() {
    println!("cargo:rerun-if-changed=../icon.ico");
    println!("cargo:rerun-if-changed=build.rs");
    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("windows") {
        return;
    }
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    let version = env::var("CARGO_PKG_VERSION").unwrap();
    let v: Vec<u32> = version.split('.').map(|x| x.parse().unwrap_or(0)).collect();
    let mut fixed = vec![];
    for x in [0xfeef04bdu32, 0x10000, v[0] << 16 | v[1], v[2] << 16, v[0] << 16 | v[1], v[2] << 16, 0x3f, 0, 0x40004, 1, 0, 0, 0] {
        fixed.extend(x.to_le_bytes())
    }
    let strings: Vec<Vec<u8>> = [
        ("CompanyName", "STUMF OS project"),
        ("FileDescription", "STUMF Power"),
        ("FileVersion", version.as_str()),
        ("InternalName", "STUMF Power"),
        ("LegalCopyright", "MIT License, github.com/sodaro-coder/STUMF-OS"),
        ("OriginalFilename", "STUMF Power.exe"),
        ("ProductName", "STUMF Power"),
        ("ProductVersion", version.as_str()),
    ]
    .iter()
    .map(|(k, v)| node(k, &text(v), true, &[]))
    .collect();
    let info = node(
        "VS_VERSION_INFO",
        &fixed,
        false,
        &[node("StringFileInfo", &[], true, &[node("040904b0", &[], true, &strings)]), node("VarFileInfo", &[], true, &[node("Translation", &[9, 4, 0xb0, 4], false, &[])])],
    );
    let mut res = vec![0u8, 0, 0, 0, 0x20, 0, 0, 0, 0xff, 0xff, 0, 0, 0xff, 0xff, 0, 0];
    res.extend([0u8; 16]);
    let ico = fs::read("../icon.ico").expect("windows/icon.ico");
    let n = u16::from_le_bytes([ico[4], ico[5]]);
    let mut group = ico[..6].to_vec();
    for i in 0..n as usize {
        let e = &ico[6 + i * 16..22 + i * 16];
        let (size, at) = (u32::from_le_bytes(e[8..12].try_into().unwrap()) as usize, u32::from_le_bytes(e[12..16].try_into().unwrap()) as usize);
        res.extend(entry(3, i as u16 + 1, 0, &ico[at..at + size]));
        group.extend(&e[..12]);
        group.extend((i as u16 + 1).to_le_bytes());
    }
    res.extend(entry(14, 1, 0, &group));
    res.extend(entry(16, 1, 0x409, &info));
    let f = out.join("stumf-power.res");
    fs::write(&f, res).unwrap();
    let link = if env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("gnu") {
        let o = out.join("stumf-power.o"); // GNU's linker takes it as an object file only
        assert!(Command::new("x86_64-w64-mingw32-windres").args(["-J", "res", "-O", "coff", "-i"]).arg(&f).arg("-o").arg(&o).status().unwrap().success());
        o
    } else {
        f
    };
    println!("cargo:rustc-link-arg-bins={}", link.display());
}
