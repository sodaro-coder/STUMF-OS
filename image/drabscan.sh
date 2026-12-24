#!/bin/bash
# Builds DrabScan (what fills a drive, as a ring; files by name; MIT, github.com/Drabsnarg/drabscan) from one pinned commit, because its own Linux download is only for Ubuntu.
#     image/drabscan.sh OUT_DIR
# Its code was read before it came in: it makes no network connection, starts nothing but the file manager, and writes only its own saved scans and the lists its owner exports.
set -euo pipefail
out="${1:?where to put the result}"
commit=9cce121a95fd99502158f3c6a99ddfe1e6421b3c        # v1.0.0
if [ -x "$out/drabscan-window" ] && [ "$(cat "$out/commit" 2>/dev/null)" = "$commit" ]; then echo "already built"; exit 0; fi
if ! command -v cargo >/dev/null && command -v dnf >/dev/null; then dnf -y -q install git-core cargo rust gcc findutils python3 >/dev/null; fi
src="$(mktemp -d)"; trap 'rm -rf "$src"' EXIT
git -C "$src" init -q && git -C "$src" fetch -q --depth 1 https://github.com/Drabsnarg/drabscan "$commit" && git -C "$src" checkout -q FETCH_HEAD
[ "$(git -C "$src" rev-parse HEAD)" = "$commit" ]
export CARGO_HOME="$src/cargo" CARGO_TARGET_DIR="$src/t"
cd "$src"
# --locked: exactly the parts, with the fingerprints, that its author released. The older instructions keep it running on every PC STUMF OS runs on
CARGO_ENCODED_RUSTFLAGS="$(printf -- '--remap-path-prefix=%s=.\x1f-Ctarget-cpu=x86-64-v2' "$src")" cargo build --release --locked --workspace
if grep -rnE 'TcpStream|UdpSocket|std::net' --include=*.rs src window/src; then echo "it talks to a network now"; exit 1; fi
mkdir -p "$out/icons"
install -m 0755 t/release/drabscan t/release/drabscan-window "$out/"
rustc --edition 2024 -O -o t/icon installer/mac-icon.rs && t/icon t/icons
for s in 32 128 256; do install -m 0644 "t/icons/icon_${s}x${s}.png" "$out/icons/$s.png"; done
install -m 0644 LICENSE "$out/LICENSE.drabscan"
# the licences of the parts it is made of
cargo tree --locked --offline --target x86_64-unknown-linux-gnu -e normal --prefix none -p drabscan-window -f '{p}|{l}' | sort -u | python3 -c '
import glob,os,sys
for ln in sys.stdin:
    p,_,l=ln.strip().partition("|"); w=p.split()
    if len(w)<2 or w[0].startswith("drabscan"): continue
    print("=" * 100 + "\n" + w[0], w[1].lstrip("v"), "|", l)
    for f in sorted(x for d in glob.glob(os.environ["CARGO_HOME"] + "/registry/src/*/" + w[0] + "-" + w[1].lstrip("v")) for x in glob.glob(d + "/*") if os.path.isfile(x) and os.path.basename(x).upper().startswith(("LICENSE","LICENCE","COPYING","NOTICE","UNLICENSE"))):
        print("-" * 40, os.path.basename(f)); print(open(f, errors="replace").read())
' | gzip -9n >"$out/LICENSES.parts.gz"
echo "$commit" >"$out/commit"
ls -lR "$out"
