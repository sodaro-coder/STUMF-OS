set -e; run=51581845887; sha=4d770a4
gh run download $run -n iso -D /tmp/i; (cd /tmp/i && sha256sum -c STUMF-OS.iso.sha256)
printf '%s\n' "For looking at STUMF OS from a USB stick. It changes nothing on the PC and can't install itself: that copy comes after the install tests." "" \
 "It started in a virtual machine from an ordinary stick and from a Ventoy stick, with Secure Boot off and on. Not tested on a real PC yet." "" "How: docs/USB.md" "" "Checksum (SHA256): $(cut -c1-64 /tmp/i/STUMF-OS.iso.sha256)" >/tmp/n
gh release delete try --yes --cleanup-tag 2>/dev/null || true
gh release create try --target lab --prerelease --title "STUMF OS for trying, build $sha" --notes-file /tmp/n /tmp/i/STUMF-OS.iso /tmp/i/STUMF-OS.iso.sha256
