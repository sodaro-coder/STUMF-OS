# Any device: the first words, the two modes, lent power, its own AI (design, 2026-12-29)

What the owner asked for: any PC started with STUMF OS reads its hardware and says one line that fits it, once; every such PC helps his STUMF with
its processor and graphics chip; every PC gets the smartest AI it runs well; **admin** shows his whole STUMF on that PC, **guest** (not admin) is a
plain Linux for somebody else's PC that only lends power and holds nothing of his. On a guest PC his STUMF may use everything while nobody is at it,
and 30% while somebody is.

## Rules that decide the rest
1. **Nothing of the owner's on a guest PC.** No V3 code, no key, no private text, no address of his PCs. A guest job is only public text (a web page, a
   business's public listing). Whoever owns the PC could read it, so it's treated as if they do.
2. **The person whose PC it is always sees it.** The bar of the guest desktop always shows "Sharing power" with the share right now (0, 30 or 100%), who gets
   it and a Pause button (an hour, until the next start, for good). No password, no hiding, no switch for the owner to take it away. It's also on the first
   start's last page and under Settings.
3. **The owner's PC at home has no door.** It never listens: it dials the guest. The guest's door opens only for that one key.
4. A PC with the owner's own STUMF on it (`home.own_stumf()`) runs no local AI by itself: his Beelink overheats. Its first line is said, its AI stays the internet's.
5. Free, open programs only; every download pinned by size and SHA-256. Python: standard library (PySide6 for windows). Everything works offline up to the point it needs the network.

## Who builds what, and the contracts between the parts
### `stumfos/device.py` (part A)
`read() -> dict` the hardware in numbers, no names of people or serials: `{cpu, cores, threads, ghz, flags:[avx2,avx512,...], ram_mb, gpus:[{name, maker, vram_mb, driver, shared:bool}],
disk_free_mb, laptop:bool, ac:bool}`. Every path it reads hangs under a `root` argument, so tests use made-up PCs.
`points(d) -> float` = (cores + 0.3*(threads-cores)) * ghz * (1.6 avx2/avx512, 1.2 avx, else 1).
`tier(d) -> "weak"|"fine"|"strong"|"beast"` and `LINES`:
| tier | when | line |
|---|---|---|
| beast | video memory >= 20 GB, or >= 64 GB RAM with points >= 130, or >= 48 threads | Dear god I can BREATHE. THIS IS POWER. |
| strong | video memory >= 6 GB with >= 15 GB RAM and points >= 30, or points >= 60 with >= 23 GB RAM | Now this is hardware. I like this feeling. |
| weak | RAM < 3.2 GB or points < 5 | I can barely breathe here. |
| fine | everything else (a 2-core 3.7 GB laptop, an N5095 with 16 GB) | Managing system efficiently. |
Shared graphics memory (built-in chips) never counts as video memory.

`state() / keep(**kw)`: the PC's own file, `/var/lib/stumf-os/device.json` on an installed PC, `/run/stumf-os/device.json` on a stick:
`{"mode": ""|"admin"|"guest"|"home", "said": "<time>", "tier": "...", "name": "<what this PC is called>", "id": "<8 random hex, made once>"}`. `mode()` = "home" when his own STUMF is on the
PC, "admin" while it shows his STUMF from home, else what the file says; `stumf.mode=` counts while the file says nothing. Written by root or through the admin helper's job `device`. On a stick `id` comes from a hash of the board, so a PC keeps it from one
evening to the next, and "said" is remembered in one small file on the stick (`STUMF-OS-seen.txt`, a hash of the board per line, nothing readable), so it's once per PC there too.
`device_name()` = "STUMF OS laptop" for the one PC paired before this version (it keeps its name), else "STUMF OS <kind> <id>" (kind: laptop or PC; in his Tailscale `stumf-os-<kind>-<id>`); `home.py` uses it for the pairing and the Tailscale name, so a
second PC never throws the first one out.

### First start (part A) `stumfos/first.py`
Full screen, before the desktop, once: reads the hardware line by line, then the line big, then the tier's numbers in plain words, then (only when mode is "") "Whose PC is this?":
**Mine: show my STUMF here (admin)** -> the desktop starts and opens `home` ("Connect to my STUMF") once each session until it's connected; **Someone else's: plain Linux that shares its power (guest)** -> code page of `lend` (below), then a last page that says in plain words what is
shared and where the switch is. Boot argument `stumf.mode=admin|guest` answers the question (startup menu entries of the stick). Escape or 60 s without a press on the reading page never locks anyone out: it goes on.
### Guest desktop (part A) `stumfos/plain.py`
A real, simple desktop: bar with apps menu, open windows, network, sound, battery, clock, the "Sharing power" part; wallpaper; apps grid with search; files, browser, terminal, settings that exist without V3 (Wi-Fi, sound, screen, time zone,
updates, sharing); Flathub apps can be installed. No word of businesses, leads or any person's name except "who gets the power". `basic.py` stays the emergency desktop of a PC with his STUMF.

### `stumfos/brain.py` (part B): the PC's own AI
`CATALOG`: list of `{id, name, file, url (with commit), sha256, bytes, needs_mb, active_mb (read per word), licence, licence_at, smart (0-100, from our own test), thinks}`, smallest first.
`pick(device.read(), beside_mb) -> model|None`: smartest that fits in the memory left (video memory first, else RAM minus what the PC needs) and is expected to write >= 8 words a second; after the download it's measured, and too slow steps down once.
`get(model, progress)`, `start()/stop()`, `state() -> {id, name, state: none|getting|ready|running|error, tok_s, percent, why}`; user unit `stumf-brain.service`, socket `$XDG_RUNTIME_DIR/stumf-brain/ai.sock` that speaks llama.cpp's
`/v1/chat/completions`; starts at the first question, ends after 10 quiet minutes. `ask(messages, max_tokens, schema=None, share=100) -> {text, tokens, secs}`.
`share(percent)` changes the share at any moment, also inside an answer (the processor's quota and, on a card, working only that part of the time); 0 stops it. False means it had to unload, because it's too big for that share: the next `ask(share=30)`
starts the small model a guest's PC also keeps. `ask` raises `common.Stop` with a plain reason, also while the person at the PC gets an answer in the chat. `ready()` does everything (pick, get, measure, step down); the user timer `stumf-brain-get.timer` calls it as `auto()`.
Program: `image/llm.sh` builds llama.cpp with every processor variant and Vulkan as loadable parts. A small chat window `stumfos/chat.py` ("Ask this PC") for guests.

### `pipe/` + `stumfos/lend.py` (part C): the lent power
`stumf-pipe` (Rust, iroh 1.x: keys instead of addresses, encrypted end to end, no open port, its public relays when a direct way fails):
`stumf-pipe id --key FILE` prints the public id; `stumf-pipe listen --key FILE --to 127.0.0.1:PORT [--allow ID]`; `stumf-pipe dial --key FILE --id ID --at 127.0.0.1:PORT`. A key file is 32 bytes, mode 600.
Pairing by a code of 12 signs (Crockford base 32, shown as XXXX-XXXX-XXXX, good for 30 minutes and one use):
`hashlib.scrypt(code, salt=b"stumf-lend-1", n=2**15, r=8, p=1, dklen=64)`; bytes 0-31 = the key the guest listens with until it's paired, bytes 32-63 = pairing secret S. The dialer posts
`/pair {"v":1, "id": <its own public id>, "who": <name to show>, "n": <hex nonce>, "mac": hmac_sha256(S, "pair|" + id + "|" + who + "|" + n)}`; answer `{"id": <the guest's lasting public id>, "token": <hex 32 bytes>, "name": ..., "mac": hmac_sha256(S, "paired|" + id + "|" + token + "|" + n)}`.
Then the guest listens with its lasting key and `--allow` that dialer only. Every later request carries `Authorization: Bearer <token>`.
Guest's server on 127.0.0.1 (JSON, at most 200 KB): `GET /state` -> `{v, name, tier, cores, ram_mb, gpu, ai: brain.state(), share: {percent, why: "idle"|"in use"|"paused"|"battery"|"hot"|"memory"|"off"}, done: {jobs, secs}}`;
`POST /ask {"id", "messages", "max_tokens" (<= 1500), "schema"?}` -> `{"ok": true, "text", "tokens", "secs", "model"}` or `{"ok": false, "why"}`; one job at a time; `POST /bye` ends the pairing from the other side.
**Share:** 100% while nobody is at the PC (no key or mouse for 5 minutes, no sound or film playing, no full-screen program), 30% while somebody is: processor by the unit's `CPUQuota` (30% of all cores) at the lowest weight, graphics chip by working 30% of the time (a pause of 7/3 of each piece), memory at
most 30% of the RAM (a smaller model or none when the big one doesn't fit). 0 when paused, on battery, too warm, or memory runs short. `state()/pause(hours|"start"|"always")/resume()` for the bar and the first start.

### STUMF V3 (part D, private repository)
Several PCs in `workshare` and on the page "Devices" (was "Laptop"); add a guest PC by its code there or in chat; `core/guests.py` dials with `stumf-pipe` (from the system, else fetched once from this repository's release, pinned) and is an AI
provider for public text only; kind "ai" for the owner's own devices, over their Tailscale pairing, which may also hold private text and goes to `stumf-brain` on that device.
