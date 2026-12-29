#!/bin/bash
# Builds the STUMF OS system tree from Fedora's own packages (their signatures are checked), inside a Fedora container.
#     image/build.sh OUT_DIR
# Result: OUT_DIR/root (the tree), OUT_DIR/manifest.json (what is in it). image/pack.sh turns that into the install archive and the
# USB image. Everything comes from this repository and Fedora; nothing here ever contains a key or anybody's data.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:?where to put the result}"; root="$out/root"; rel="${FEDORA:-44}"
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$here" log -1 --format=%ct 2>/dev/null || date +%s)}"
mkdir -p "$root"
step() { echo "$(date -u +%T) == $*"; }
pk() { sed -e 's/#.*//' "$here/image/packages.txt" | xargs -n1; }

step "packages"
mkdir -p "$root/etc/kernel/install.d" "$root/etc/dnf"
# STUMF OS starts its kernels itself (stumfos/boot.py), so the packages must not write menu entries or a second initramfs
for x in 20-grub 50-dracut 51-dracut-rescue 90-loaderentry 99-grub-mkconfig 92-crashkernel; do ln -sf /dev/null "$root/etc/kernel/install.d/$x.install"; done
dnf -y --installroot="$root" --releasever="$rel" --use-host-config --setopt=install_weak_deps=False --setopt=keepcache=False \
    --setopt=tsflags= --exclude=grubby install $(pk) >"$out/dnf.log" 2>&1 || { tail -40 "$out/dnf.log"; exit 1; }
rpm --root "$root" -qa --qf '%{NAME} %{VERSION}-%{RELEASE} %{SIGPGP:pgpsig}%{RSAHEADER:pgpsig}\n' | sort >"$out/packages.lst"
if grep -E '\(none\)\(none\)$' "$out/packages.lst" | grep -v '^gpg-pubkey'; then echo "unsigned package in the image"; exit 1; fi

step "the screen toolkit for STUMF's native app"
qt="$root/usr/lib/stumf-os/qt"; mkdir -p "$qt"
python3 -m pip -q install --no-deps --target "$qt" --require-hashes --only-binary=:all: -r "$here/image/qt.txt"
"$here/image/slim_qt.sh" "$qt"

step "the program that runs the small AI (no model comes with the system; its owner downloads one when he switches it on)"
llm="${LLM:-$out/llm}"; "$here/image/llm.sh" "$llm" >"$out/llm.log" 2>&1 || { tail -30 "$out/llm.log"; exit 1; }
install -D -m 0755 "$llm/llama-server" "$root/usr/libexec/stumf-os/llama-server"
any="${LLM_ANY:-$out/llm-any}"; "$here/image/llm.sh" "$any" any >"$out/llm-any.log" 2>&1 || { tail -30 "$out/llm-any.log"; exit 1; }      # for every other PC: brain.py
mkdir -p "$root/usr/libexec/stumf-os/llm"; install -m 0755 "$any"/any/llama-server "$any"/any/*.so* "$root/usr/libexec/stumf-os/llm/"
install -D -m 0644 "$llm/LICENSE.llama.cpp" "$root/usr/share/licenses/stumf-os/LICENSE.llama.cpp"

step "stumf-pipe: the encrypted way of a PC that lends its power"
pipe="${PIPE:-$out/pipe}"; "$here/image/pipe.sh" "$pipe" >"$out/pipe.log" 2>&1 || { tail -30 "$out/pipe.log"; exit 1; }
install -D -m 0755 "$pipe/stumf-pipe" "$root/usr/lib/stumf-os/bin/stumf-pipe"
install -m 0644 "$pipe/LICENSES.pipe.gz" "$root/usr/share/licenses/stumf-os/"

step "DrabScan: what fills a drive, as a ring, and files by name (MIT)"
drab="${DRAB:-$out/drab}"; "$here/image/drabscan.sh" "$drab" >"$out/drabscan.log" 2>&1 || { tail -30 "$out/drabscan.log"; exit 1; }
install -m 0755 "$drab/drabscan" "$drab/drabscan-window" "$root/usr/bin/"
install -m 0644 "$drab/LICENSE.drabscan" "$drab/LICENSES.parts.gz" "$root/usr/share/licenses/stumf-os/"
for s in 32 128 256; do install -D -m 0644 "$drab/icons/$s.png" "$root/usr/share/icons/hicolor/${s}x${s}/apps/io.github.drabsnarg.drabscan.png"; done

step "STUMF OS"
# everything belongs to the system, not to whoever checked this out, and Fedora's folders keep their own owner and rights
tar -C "$here/image/overlay" --owner=0 --group=0 -cf - . | tar -C "$root" --no-overwrite-dir -xpf -
mkdir -p "$root/usr/lib/stumf-os/stumfos"
cp "$here"/stumfos/*.py "$root/usr/lib/stumf-os/stumfos/"
cp -r "$here/installer" "$root/usr/lib/stumf-os/installer"
chown -R 0:0 "$root/usr/lib/stumf-os" "$root/etc/stumf-os"
chmod 0755 "$root"/usr/bin/stumf-os* "$root"/usr/lib/stumf-os/shims/* "$root"/usr/lib/stumf-os/session/*
chmod 0440 "$root"/etc/sudoers.d/*
python3 -m compileall -q -o 0 -o 1 "$root/usr/lib/stumf-os/stumfos" || true
kv="$(ls "$root/usr/lib/modules" | sort -V | tail -1)"
v="${STUMFOS_VERSION:-f$rel-$(date -u -d @"$SOURCE_DATE_EPOCH" +%Y%m%d-%H%M)}"
cat >"$root/usr/lib/stumf-os/deployment.json" <<J
{"version": "$v", "stumf_os": "$(cat "$here/VERSION")", "commit": "$(git -C "$here" rev-parse HEAD 2>/dev/null || echo unknown)", "fedora": "$rel", "kernel": "$kv", "built": $SOURCE_DATE_EPOCH}
J
sed -i -e 's/^NAME=.*/NAME="STUMF OS"/' -e "s/^PRETTY_NAME=.*/PRETTY_NAME=\"STUMF OS $(cat "$here/VERSION") (Fedora $rel)\"/" -e 's/^DEFAULT_HOSTNAME=.*/DEFAULT_HOSTNAME="stumf"/' "$root/usr/lib/os-release"
echo 'VARIANT="STUMF OS"' >>"$root/usr/lib/os-release"

# Chromium only tells what's on a page when it starts while the session's reading switch is on; the switch itself costs nothing until then
cat >>"$root/etc/chromium/chromium.conf" <<'C'

# STUMF OS: let screen readers and STUMF read pages (STUMF V3, core/a11y.py)
busctl --user set-property org.a11y.Bus /org/a11y/bus org.a11y.Status IsEnabled b true 2>/dev/null
C
chroot "$root" glib-compile-schemas /usr/share/glib-2.0/schemas 2>/dev/null      # with 90_stumf-os.gschema.override: the theme Stumf, dark, and the three buttons on every window
chroot "$root" foot --config=/etc/xdg/foot/foot.ini --check-config || sed -i "s/colors-dark/colors/" "$root/etc/xdg/foot/foot.ini"   # the name of that part changed between versions
step "services"
systemd-sysusers --root="$root" >/dev/null 2>&1 || true
systemctl --root="$root" preset-all >/dev/null 2>&1 || true
systemctl --root="$root" enable $(cat "$here/image/enable.txt" | sed 's/#.*//') 2>&1 | grep -iv '^created' || true
systemctl --root="$root" --global enable pipewire.socket pipewire-pulse.socket wireplumber.service stumf-brain-get.timer 2>&1 | grep -iv '^created' || true
# Fedora marks good starts with a program that needs admin rights without asking. STUMF OS takes those rights away and
# has its own check of a start (stumfos/boot.py), so this one would only fail at every sign-in.
systemctl --root="$root" --global mask grub-boot-success.timer grub-boot-success.service >/dev/null 2>&1
systemctl --root="$root" mask $(sed 's/#.*//' "$here/image/mask.txt") >/dev/null 2>&1
systemctl --root="$root" set-default graphical.target >/dev/null
rm -f "$root/etc/machine-id"; : >"$root/etc/machine-id"
echo stumf >"$root/etc/hostname"
ln -sf ../run/systemd/resolve/stub-resolv.conf "$root/etc/resolv.conf"

touch "$root/etc/.updated" "$root/var/.updated"      # nothing left to rebuild at the first start
if [ -n "$(find "$root" -xdev \( -uid +999 -o -gid +999 \) ! -uid 65534 -print -quit)" ]; then echo "files that belong to nobody on this system:"; find "$root" -xdev \( -uid +999 -o -gid +999 \) | head; exit 1; fi
if [ "$(stat -c %u:%g "$root" "$root/etc" "$root/usr" "$root/etc/sudoers.d" | sort -u)" != 0:0 ]; then echo "the system's folders aren't its own"; exit 1; fi
step "first-start files (initramfs)"
for d in dev proc sys; do mount --rbind "/$d" "$root/$d"; done
trap 'for d in dev proc sys; do umount -R -l "$root/$d" 2>/dev/null || true; done' EXIT
"$here/image/initramfs.sh" "$root" "$kv" >"$out/dracut.log" 2>&1 || { tail -30 "$out/dracut.log"; exit 1; }
# Fedora's signed startup programs, for the stick (a PC with Secure Boot accepts them); the installed system uses the ones already there
mkdir -p "$out/boot-files"; cp "$root"/boot/efi/EFI/fedora/{shimx64.efi,mmx64.efi,grubx64.efi} "$out/boot-files/"
rm -rf "$root"/boot/* "$root"/var/cache/* "$root"/var/log/dnf* "$root"/var/lib/dnf "$root"/tmp/* "$root"/usr/share/{doc,info,gtk-doc}/* "$root"/var/lib/systemd/random-seed
find "$root/usr/share/locale" -mindepth 1 -maxdepth 1 ! -name 'en*' ! -name 'locale.alias' -exec rm -rf {} + 2>/dev/null || true
step "security labels"
chroot "$root" semodule -n -X 400 -i /usr/share/stumf-os/box.cil
chroot "$root" setfiles -F -e /proc -e /sys -e /dev /etc/selinux/targeted/contexts/files/file_contexts / >"$out/setfiles.log" 2>&1 || { tail "$out/setfiles.log"; exit 1; }
trap - EXIT; for d in dev proc sys; do umount -R -l "$root/$d"; done

python3 - "$root" "$out" "$v" <<'P'
import json, os, sys
root, out, v = sys.argv[1:]
size, n = 0, 0
for d, _, fs in os.walk(root):
    for f in fs:
        st = os.lstat(os.path.join(d, f)); size += st.st_blocks * 512; n += 1
pk = [ln.split(" ")[:2] for ln in open(os.path.join(out, "packages.lst")) if ln.strip()]
json.dump({**json.load(open(root + "/usr/lib/stumf-os/deployment.json")), "files": n, "bytes": size, "packages": dict(pk)}, open(out + "/manifest.json", "w"), indent=0)
print(f"{v}: {len(pk)} packages, {n} files, {size/1e9:.2f} GB")
P
