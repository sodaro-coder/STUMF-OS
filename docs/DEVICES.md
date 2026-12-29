# Any device: the first words, the two modes, lent power, its own AI (design, 2026-12-29)

What the owner asked for: any PC started with STUMF OS reads its hardware and says one line that fits it, once; every such PC helps his STUMF with
its processor and graphics chip; every PC gets the smartest AI it runs well; **admin** shows his whole STUMF on that PC, **guest** (not admin) is a
plain Linux for somebody else's PC that only lends power and holds nothing of his. On a guest PC his STUMF may use everything while nobody is at it,
and 30% while somebody is.

## Rules that decide the rest
1. **Nothing of the owner's on a guest PC.** No V3 code, no key, no private text, no address of his PCs. A guest job is only public text (a web page, a
   business's public listing). Whoever owns the PC could read it, so it's treated as if they do.
2. **The person whose PC it is can always see and stop it, and it's never in the way.** Exactly one sign: a small icon in the arrow menu of the bar (Windows' "hidden icons", the same arrow in the guest desktop). Resting on it
   says "Sharing 30% with NAME"; a press opens Pause for an hour, Pause until the next start, Go on, Stop and remove. No window, no message, nothing else on the screen, but also nothing disguised: its real name in Task Manager,
   Startup apps and Installed apps, and in the guest desktop's Settings. Stopped by the person at the PC stays stopped: it never links itself again there.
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
**Share:** 100% while nobody is at the PC (no key or mouse for 5 minutes, no sound or film playing, no full-screen program), 30% while somebody is: processor by a limit of 30% of all cores, with a weight that also gives it those 30% while the PC's own programs want everything, graphics chip by working 30% of the time (by the
kernel's own count of its time), memory at most 30% of the RAM (a smaller model or none when the big one doesn't fit). 0 when paused, on battery, too warm, or memory runs short. `state()/pause(hours|"start"|"always")/resume()` for the bar and the first start.

### STUMF V3 (part D, private repository)
Several PCs in `workshare` and on the page "Devices" (was "Laptop"); add a guest PC by its code there or in chat; `core/guests.py` dials with `stumf-pipe` (from the system, else fetched once from this repository's release, pinned) and is an AI
provider for public text only; kind "ai" for the owner's own devices, over their Tailscale pairing, which may also hold private text and goes to `stumf-brain` on that device.

## How lent power runs (part C, as built)
* An account `stumf-lend` that is nobody's: not root, no password, no home folder, `ProtectHome=yes`. So it goes on behind the lock screen, at the sign-in screen and whoever signs in. `stumf-lend.socket` starts
  `stumf-lend.service` at the first question from the desktop, `stumf-lend.path` at the start of a PC that is paired; with nothing to do the service ends after two minutes.
* Only `stumf-lend-pipe.service` (stumf-pipe) and `stumf-lend-get.service` (the AI's file, then it ends) have a network. The service itself and the AI in it reach 127.0.0.1 only (`IPAddressDeny=any`).
* **Share:** the service owns its own cgroup (`Delegate=cpu memory`) and keeps the AI in a corner of it, `work`: `cpu.max`, `memory.max`, `cgroup.freeze`, `cgroup.kill`. No administrator and no systemd call is needed for a change. For the graphics
  chip the corner sleeps and wakes by what the kernel counts as its time on the chip (`drm-engine-*`), or by the clock where the driver doesn't count. The slice's weight (86 beside 100 for the PC's programs and 100 for its services) is what
  makes 30% true also on a busy PC: with the lowest weight it would be about 1% then.
* **Somebody is there:** `stumf-lend-here.service` in the session tells it, over a line that stays open, for how long nobody touched the PC (the mark of `session/idle`), and whether something is full-screen or sounds. A session that says nothing counts as somebody.
* **For part A:** `lend.state()` (`paired, who, percent, why, text, pause, until, ai`), `pause(1|"start"|"always")`, `resume()`, `stop()`, `code()`; `lend_ui.page(parent, done)`. Everybody signed in at the PC may use them, no password. Nothing runs while nothing is lent.
* **For part B:** the service runs `stumfos.brain` in a process of its own as `stumf-lend`, with no session and no `systemctl --user`: `STUMF_BRAIN_PLAIN=1` (its program is a plain child), `STUMF_BRAIN_DIR` (not on a stick) and `XDG_RUNTIME_DIR` say where.
  It calls `state()`, `ask(messages, max_tokens, schema, share)`, `share(percent)`, `stop()`; the get unit calls `ready(progress)` with `progress(name, percent)`. No question or answer may be written anywhere, also not by the AI's program (its log off), and a
  `Stop`'s words are sent to the other PC, so none may hold a piece of a question. When `share(30)` says it's too big, the job ends with `in use` and the next one starts the smaller one.
* **For part D:** `stumfos/lend_client.py`, copied unchanged.
* `stumf-pipe` is one file of 5.6 MB for any 64-bit PC, uses 5 MB of memory, and is published by hand from "Lent power" (`.github/workflows/pipe.yml`).

## What was checked
Who could want what, and what stops it:

| Who | What they could try | What stops it |
|---|---|---|
| Somebody who sees the code (over a shoulder, on a picture) | pair before the owner does | it works once, for 30 minutes; the screen shows the name of who came, and End. They'd get computing power, nothing of the PC. The name is what they typed: whoever sits there has to know it |
| The same, the other way round | pretend to be the PC that lends | the owner's STUMF would be paired with a stranger's PC, which is no more than a guest PC is anyway: public text only |
| Somebody who knows the id (the lookup service, a relay) | connect, or guess the code from it | with `--allow` every other key is turned away before a byte; before pairing they need the secret from the code: 60 bits, 32 MB and a tenth of a second a guess, five tries at the door |
| The relay and the lookup (n0's public ones) | read along, change something | encrypted end to end between the two keys. They see that two ids talk, when, how much, and both internet addresses |
| Whoever owns the guest PC | read what it's asked, answer nonsense, find the owner | they can read and forge, so: public text only, and every answer is a stranger's text. Nothing is written down. A direct connection shows both sides the other's internet address, as any website sees it; it isn't stored |
| A web page in the guest's browser | ask 127.0.0.1 | needs the password; anything with Origin, Referer, Cookie or another Host is refused; only JSON; no word that lets a page read an answer |
| Another account or program on the guest PC | use the power, read answers, switch it off | the password (only its fingerprint is on the PC); keys and pairing are readable by `stumf-lend` alone. Whoever is signed in may pause, end or start sharing: that's meant so. They could use up a code with five wrong tries: a new one takes a press |
| The owner's STUMF, taken over by somebody | get into the guest PC | one door with four words, strict JSON, at most 200 KB, one job at a time, 15 minutes; behind it an account that can't write, can't see a home folder and has no internet. What's left is a fault in the AI's own program |
| Somebody who recorded an earlier pairing | play it again | encrypted, a nonce in every signature, the code is used up, a new key for each pairing |

* Tried here, on one computer: pairing, asking, breaking the line, a hard end, other keys, wrong and repeated codes, web pages' requests, sizes, pausing in the middle of an answer (under 2 seconds), through the real `stumf-pipe` without the internet
  (`tests/test_lend.py`, `tests/test_pipe.py`). A worker that wanted all 4 processors got 99% of them with nobody there and 30.2% with somebody, by the way that needs no cgroup.
* Tried by GitHub once "Lent power" has run, not before: the real units, account and cgroup limits (`lab/lend_share.sh`), the way over the internet between two computers with only a code, and with every direct way closed (`lab/lend_net.py`).
* Not tried yet: a real guest PC. A graphics chip under the limit (only a made-up one), SELinux with these units, sleep and waking up, a laptop's battery. The graphics chip's own memory isn't limited, only its time.

## Second round (2026-12-29, 17:10 New York): linked once, any number, any system
The owner: a PC is linked once and stays linked, any number of them, without doing it again (only admin mode asks again); it goes on when the PC starts another system (Windows); it's background only, with no more than one icon in the
arrow menu. He sets up every PC himself and tells its owner.
* **One link word instead of a code per PC.** It's his STUMF's, 12 signs like the codes, good until he makes a new one, for any number of PCs. `hashlib.scrypt(word, salt=b"stumf-link-1", n=2**15, r=8, p=1, dklen=64)`: bytes 0-31 the key of
  the *desk*, bytes 32-63 the secret S. This takes the place of the code a guest showed.
* **The desk.** A guest with the word and no pairing listens with the desk's key; STUMF dials the desk (every 10 s for 10 minutes after "Add a PC", else every 5 minutes), does `/pair` as before (signatures with S, now with `"v": 2`), and looks again at once for the next
  one. Several PCs may wait: each sits 90 s, steps away a random 5 to 45 s, until it's its turn. Then the guest has its own lasting key and never needs the desk again.
* **The same PC is the same device.** `/pair`'s answer and `/state` carry `"pc"`: the first 16 hex of `hmac_sha256(S, "pc|" + <SMBIOS product UUID, lower case>)` (without one: the board's serial, else a random one that's kept) and `"system"`: "STUMF OS" or "Windows". STUMF keeps one entry per `pc`, with one
  pairing per system; whichever is running answers.
* **The link line**: `STUMF link XXXX-XXXX-XXXX <STUMF's public id, 64 hex>`. With the id, the desk opens for that key only. It's kept in `STUMF-OS-link.txt` on the stick (written when he types the word on a PC started from it and leaves "Remember on this stick" on), so every later
  guest PC from this stick links itself with nothing typed, at every start. An installed guest keeps its pairing on its drive. Whoever finds the word can only offer a PC as a guest, and guests are never trusted.
* **Windows**: the same thing as a small background helper, put there with one PowerShell line, no administrator, `%LOCALAPPDATA%\STUMF Power`.
* **Address**: both sides talk through the public relays only (`--relay-only`), so neither PC learns the other's internet address.
* A pairing made with a one-time code by an early build isn't a case: none was ever given out.
