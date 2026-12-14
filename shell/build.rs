use std::env;
use std::path::{Path, PathBuf};
use std::process::Command;

fn find_rc() -> Option<PathBuf> {
    if let Ok(out) = Command::new("rc.exe").arg("/?").output() {
        if out.status.success() || !out.stdout.is_empty() || !out.stderr.is_empty() {
            return Some(PathBuf::from("rc.exe"));
        }
    }
    let kits = Path::new(r"C:\Program Files (x86)\Windows Kits\10\bin");
    if let Ok(entries) = std::fs::read_dir(kits) {
        let mut cands: Vec<PathBuf> = entries
            .flatten()
            .map(|e| e.path().join("x64").join("rc.exe"))
            .filter(|p| p.is_file())
            .collect();
        cands.sort();
        if let Some(last) = cands.pop() {
            return Some(last);
        }
    }
    None
}

fn is_newer(a: &Path, b: &Path) -> bool {
    let ma = std::fs::metadata(a).and_then(|m| m.modified()).ok();
    let mb = std::fs::metadata(b).and_then(|m| m.modified()).ok();
    match (ma, mb) {
        (Some(ta), Some(tb)) => ta >= tb,
        _ => false,
    }
}

fn main() {
    println!("cargo:rerun-if-changed=guangshu.rc");
    println!("cargo:rerun-if-changed=guangshu.res");
    println!("cargo:rerun-if-changed=../assets/guangshu.ico");

    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("windows") {
        return;
    }

    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").expect("CARGO_MANIFEST_DIR"));
    let precompiled = manifest_dir.join("guangshu.res");
    let rc_src = manifest_dir.join("guangshu.rc");
    let ico_src = manifest_dir.join("..").join("assets").join("guangshu.ico");

    if precompiled.is_file() && is_newer(&precompiled, &rc_src) && is_newer(&precompiled, &ico_src) {
        println!("cargo:rustc-link-arg={}", precompiled.display());
        return;
    }

    let Some(rc) = find_rc() else {
        if precompiled.is_file() {
            println!("cargo:rustc-link-arg={}", precompiled.display());
        } else {
            println!("cargo:warning=rc.exe not found; skipping Windows exe icon embedding");
        }
        return;
    };

    let out_dir = PathBuf::from(env::var("OUT_DIR").expect("OUT_DIR not set"));
    let res_path = out_dir.join("guangshu.res");
    let status = Command::new(&rc)
        .arg("/nologo")
        .arg("/fo")
        .arg(&res_path)
        .arg("guangshu.rc")
        .status();
    if matches!(status, Ok(s) if s.success()) {
        println!("cargo:rustc-link-arg={}", res_path.display());
    } else if precompiled.is_file() {
        println!("cargo:warning=rc.exe failed ({status:?}); falling back to precompiled guangshu.res");
        println!("cargo:rustc-link-arg={}", precompiled.display());
    } else {
        panic!("rc.exe failed: {status:?}");
    }
}
