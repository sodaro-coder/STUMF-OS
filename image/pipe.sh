#!/bin/bash
# Builds stumf-pipe (pipe/, the encrypted way between a PC that lends its power and the PC that uses it) as one file that needs nothing else: any 64-bit PC, any Linux.
#     image/pipe.sh OUT_DIR
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"; out="${1:?where to put the result}"; t=x86_64-unknown-linux-musl
want="$(cd "$here" && cat pipe/Cargo.toml pipe/Cargo.lock pipe/src/*.rs image/pipe.sh | sha256sum | cut -c1-64)"
if [ -x "$out/stumf-pipe" ] && [ "$(cat "$out/made-from" 2>/dev/null)" = "$want" ]; then echo "already built"; exit 0; fi
if ! command -v musl-gcc >/dev/null; then
  if command -v dnf >/dev/null; then dnf -y -q install rustup gcc musl-gcc musl-libc-static musl-devel findutils binutils python3 >/dev/null; else echo "musl-gcc is missing (musl-tools)"; exit 1; fi
fi
# Fedora has no musl part for its own Rust, so the exact version comes from Rust's own installer, which checks what it fetches
rust=1.95.0
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$work/t}" CARGO_HOME="${CARGO_HOME:-$work/cargo}" CC_x86_64_unknown_linux_musl=musl-gcc CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER=musl-gcc SOURCE_DATE_EPOCH=1
# no folder of the PC it was built on in it, and only instructions every 64-bit processor has (the parts for encryption look at the processor first)
export CFLAGS="-ffile-prefix-map=$CARGO_HOME=/c -ffile-prefix-map=$here=/s" CARGO_ENCODED_RUSTFLAGS="$(printf -- '--remap-path-prefix=%s=/c\x1f--remap-path-prefix=%s=/s\x1f-Ctarget-cpu=x86-64' "$CARGO_HOME" "$here")"
cd "$here/pipe"
if ! command -v cargo >/dev/null; then
  export RUSTUP_HOME="$work/rustup"; rustup-init -y -q --no-modify-path --profile minimal --default-toolchain "$rust" --target "$t" >/dev/null; export PATH="$CARGO_HOME/bin:$PATH"
fi
cargo build --release --locked --target "$t"            # --locked: exactly the parts, with the fingerprints, that were tried
mkdir -p "$out"; install -m 0755 "$CARGO_TARGET_DIR/$t/release/stumf-pipe" "$out/stumf-pipe"
if readelf -d "$out/stumf-pipe" | grep NEEDED; then echo "it needs files of the system"; exit 1; fi
if strings "$out/stumf-pipe" | grep -F "$CARGO_HOME"; then echo "a folder of this PC is in it"; exit 1; fi
cargo tree --locked --target "$t" -e normal --prefix none -f '{p}|{l}' | sort -u | python3 -c '
import glob,os,sys
for ln in sys.stdin:
    p,_,l=ln.strip().partition("|"); w=p.split()
    if len(w)<2 or w[0]=="stumf-pipe": continue
    print("=" * 100 + "\n" + w[0], w[1].lstrip("v"), "|", l.replace(" (*)", ""))
    for f in sorted(x for d in glob.glob(os.environ["CARGO_HOME"] + "/registry/src/*/" + w[0] + "-" + w[1].lstrip("v")) for x in glob.glob(d + "/*") if os.path.isfile(x) and os.path.basename(x).upper().startswith(("LICENSE","LICENCE","COPYING","NOTICE","UNLICENSE"))):
        print("-" * 40, os.path.basename(f)); print(open(f, errors="replace").read())
' | gzip -9n >"$out/LICENSES.pipe.gz"
echo "$want" >"$out/made-from"
(cd "$out" && sha256sum stumf-pipe >stumf-pipe.sha256); ls -l "$out"; cat "$out/stumf-pipe.sha256"
