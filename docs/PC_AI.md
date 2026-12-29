# The PC's own AI

Every PC that somebody called "mine" (admin) or "a guest's" gets an AI of its own: the smartest one it runs well while it stays usable. The PC his STUMF lives on gets none. `stumfos/brain.py` does it, `stumfos/chat.py` is the window "Ask this PC", `stumf-os brain state | get | ask WORDS | stop | remove` the same in a terminal.

| PC (made up) | Gets | Where it runs | While somebody uses a guest's PC (30%) |
|---|---|---|---|
| 3.7 GB, 2 cores | MiniCPM5 2B | processor | MiniCPM5 1B |
| 8 GB, 4 cores | Qwen3.5 4B | processor | MiniCPM5 2B |
| 16 GB, 6 cores | MiniCPM5 15B | processor | Qwen3.5 4B |
| 16 GB, N5095 | MiniCPM5 15B, a smaller one if it's too slow there | processor | MiniCPM5 1B |
| 8 GB card, 16 GB | MiniCPM5 15B | card, its experts in the PC's memory | Qwen3.5 4B |
| 12 or 16 GB card, 32 GB | MiniCPM5 15B | card | the same, 30% of the time |
| 24 GB card, 64 GB | Qwen3.8 27B | card | MiniCPM5 15B |
| 64 or 128 GB, no card | Qwen4 35B | processor | MiniCPM5 15B or Qwen4 35B |

**The table is provisional.** The marks, weights and speeds behind it are estimates until the workflow "PC AI test" has run, and without its commits and sums nothing can be downloaded (`stumfos/brain_marks.py`, `PROVISIONAL`).

**How it chooses.** Memory: what the desktop needs stays free (1.6 GB on a small PC, up to 8 GB on a big one; 0.9 GB of a card). Speed: at least 8 words a second expected. Of the ones that fit, the smartest; of nearly equal ones the quickest. After the download it's measured here; too slow steps down once. Other memory or another card, or new marks: it chooses again.

**Downloading.** Goes on where it stopped, uses 60% of the line, waits for the charger and for a connection that isn't counted, keeps 6 GB or a tenth of the drive free (at most 20 GB), and takes the file only when size and SHA-256 are right as read back from the drive. On a stick the file can only lie in memory: from 8 GB of memory on, and at most a third of it.

**Running.** The user's unit `stumf-brain.service`: a limit on memory, the lowest weight, no network (local sockets only), its own socket `$XDG_RUNTIME_DIR/stumf-brain/ai.sock`. It ends after 10 quiet minutes and as soon as memory runs short. With a smaller share the processor gets a quota and a card works that part of the time.

**The program.** llama.cpp v1.2.0 as `image/llm.sh OUT any` builds it: one part for each kind of processor and one for graphics cards (Vulkan), 44 MB, about 10 MB packed. STUMF V3 keeps its own, older one (`docs/SMALL_AI.md`). Built-in graphics chips aren't used: they share the PC's memory and the screen needs them.

**Change something.** The list is `CATALOG` in `brain.py`; the numbers come from the workflow: Actions, "PC AI test", Run workflow (about an hour), then put `brain_marks.txt` from branch `lab`, folder `brains-*`, in place of `stumfos/brain_marks.py`. The questions are in `lab/brains/quiz.py`. Two models are too big for GitHub's free computers and keep an estimate.
