"""A made-up STUMF with every kind of key and data he can have, for the tests that nothing gets lost. Nothing in it is real.
   python3 fullstumf.py HOME"""
import base64
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

KEYS = ["groq_api_key", "groq_voice_api_key", "gemini_api_key", "cerebras_api_key", "mistral_api_key", "openrouter_api_key", "sambanova_api_key", "nvidia_api_key", "ollama_api_key", "tailqwen_api_key",
        "freellmapi_api_key", "cj_api_key", "re_rentcast_key", "re_email_pass", "watch_inbox_1_pass", "watch_inbox_2_pass", "watch_inbox_3_pass", "telegram_bot_token", "discord_bot_token", "slack_app_token",
        "slack_bot_token", "gumroad_token", "github_token", "github_push_token", "github_app_key", "cloudflare_token", "bigcartel_token", "ecwid_token", "yt_client_secret", "some_new_api_key"]


def full(home: Path, sealed: bool = False) -> None:
    d = home / ".stumf"
    for x in ("memory", "os", "uploads", "gvoice_profile", "logs", "diary", "shop", "renov8ers"):
        (d / x).mkdir(parents=True, exist_ok=True)
    c = {k: f"value-of-{k}" for k in KEYS} | {"port": 8888, "update_branch": "stable", "passcode_hash": "x" * 20, "accounts": [{"name": "shop", "access_token": "nested-value"}], "empty_api_key": ""}
    if sealed:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        k = os.urandom(32)
        (d / "secret.key").write_text(base64.b64encode(k).decode() + "\n")
        for n in KEYS:
            i = os.urandom(12)
            c[n] = "enc:v1:" + base64.b64encode(i + AESGCM(k).encrypt(i, c[n].encode(), ("stumf:" + n).encode())).decode()
    (d / "config.json").write_text(json.dumps(c))
    (d / "config.json").chmod(0o600)
    (d / "wallet-keys.json").write_text('{"a": "b"}')
    (d / "gvoice_profile/Cookies").write_bytes(b"cookie jar")
    (d / "memory/chat.jsonl").write_text("".join(json.dumps({"n": i}) + "\n" for i in range(400)))
    (d / "memory/notes.json").write_text('[{"t": "a note"}]')
    (d / "text_contacts.json").write_text('[{"name": "A Person"}]')
    (d / "wholesale.json").write_text(json.dumps({"leads": {f"L{i}": {
        "id": f"L{i}", "code": f"T{i}", "address": f"{i} Test Street", "domain": "example.invalid", "stage": "dnc"} for i in range(1, 4)}}))
    (d / "os/goals.json").write_text('[{"title": "a goal"}]')
    (d / "uploads/lease.pdf").write_bytes(os.urandom(5000))
    (d / "diary/1.md").write_text("a day")
    (d / "logs/today.log").write_text("not carried over by name")
    (d / "empty.json").write_text("")
    for f, n in (("memory_v3.db", 300), ("facts.db", 120), ("os/leads.db", 80)):
        q = sqlite3.connect(d / f)
        q.execute("create table t (a text)")
        q.executemany("insert into t values (?)", [("x" * 200,)] * n)
        q.commit()
        q.close()
    (home / ".ssh").mkdir(exist_ok=True)
    (home / ".ssh/id_ed25519").write_text("made up")
    (home / ".config/gh").mkdir(parents=True, exist_ok=True)
    (home / ".config/gh/hosts.yml").write_text("made up")
    a = home / "stumf/STUMF.v2"
    if a.exists():
        return
    a.mkdir(parents=True)
    (a / "stumf.py").write_text("print(1)")
    g = ["git", "-C", str(a), "-c", "user.name=x", "-c", "user.email=x@x"]
    subprocess.run([*g, "init", "-q"], check=True)
    subprocess.run([*g, "add", "-A"], check=True)
    subprocess.run([*g, "commit", "-qm", "his own change"], check=True)


if __name__ == "__main__":
    full(Path(sys.argv[1]), Path("/usr/bin/python3").exists() and subprocess.run(["/usr/bin/python3", "-c", "import cryptography"], capture_output=True).returncode == 0)
