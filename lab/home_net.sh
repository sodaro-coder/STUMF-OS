#!/bin/bash
# On the test computer: a tailnet of its own with the owner's PC in it.   lab/home_net.sh FOLDER
set -euo pipefail
d="$1"; mkdir -p "$d"; here="$(cd "$(dirname "$0")/.." && pwd)"; v=0.27.1; ts=1.102.5
curl -fsSL --retry 4 -o "$d/headscale" "https://github.com/juanfont/headscale/releases/download/v$v/headscale_${v}_linux_amd64"; chmod +x "$d/headscale"
command -v tailscaled >/dev/null || { curl -fsSL --retry 4 https://pkgs.tailscale.com/stable/tailscale_${ts}_amd64.tgz | tar -xz -C "$d" --strip-components=1; export PATH="$d:$PATH"; }
cat >"$d/c.yaml" <<Y
server_url: http://10.0.2.2:18080
listen_addr: 0.0.0.0:18080
metrics_listen_addr: 127.0.0.1:19090
grpc_listen_addr: 127.0.0.1:15044
noise: {private_key_path: $d/noise.key}
prefixes: {v4: 100.64.0.0/10, v6: fd7a:115c:a1e0::/48, allocation: sequential}
derp: {server: {enabled: true, region_id: 999, region_code: h, region_name: h, stun_listen_addr: "0.0.0.0:3478", private_key_path: $d/derp.key, automatically_add_embedded_derp_region: true, ipv4: 10.0.2.2}, urls: [], paths: [], auto_update_enabled: false}
database: {type: sqlite, sqlite: {path: $d/db.sqlite}}
unix_socket: $d/hs.sock
dns: {magic_dns: true, base_domain: home.test, override_local_dns: false, nameservers: {global: []}}
policy: {mode: file, path: ""}
log: {level: warn}
Y
ip addr add 10.0.2.2/32 dev lo 2>/dev/null || true          # the address the test machine knows this computer by
openssl req -x509 -newkey rsa:2048 -nodes -days 9 -keyout "$d/k.pem" -out "$d/c.pem" -subj /CN=beelink.home.test -addext subjectAltName=DNS:beelink.home.test -addext basicConstraints=critical,CA:TRUE 2>/dev/null
(setsid nohup "$d/headscale" serve -c "$d/c.yaml" >"$d/hs.log" 2>&1 &); sleep 5
"$d/headscale" -c "$d/c.yaml" users create owner >/dev/null
k=$("$d/headscale" -c "$d/c.yaml" preauthkeys create --user 1 --expiration 2h | tail -1)
mkdir -p "$d/bee"; (TS_NO_LOGS_NO_SUPPORT=1 setsid nohup tailscaled --tun=userspace-networking --state="$d/bee/s" --socket="$d/bee/sock" --statedir="$d/bee" >"$d/bee/log" 2>&1 &); sleep 3
tailscale --socket="$d/bee/sock" up --login-server http://10.0.2.2:18080 --auth-key "$k" --hostname beelink --timeout 40s
(setsid nohup python3 "$here/lab/home_side.py" "$d/headscale" "$d/c.yaml" "$d/c.pem" "$d/k.pem" "$d/home.log" "${PAIR:-}" >"$d/side.log" 2>&1 &); sleep 2
curl -fsS http://127.0.0.1:18999/seen; tailscale --socket="$d/bee/sock" status
