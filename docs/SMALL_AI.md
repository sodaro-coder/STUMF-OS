# The small AI on the PC itself

A helper beside the big AIs STUMF uses over the internet, never instead of them. It sorts, tags, picks and copies details out of short texts. It costs nothing per use, and what it reads stays on the PC.

| Tested 2026-12-24, 80 new examples each | File | Most memory | Sort mail | Tag a business | Pick a worker | Copy details | Short summary |
|---|---|---|---|---|---|---|---|
| **Gemma 4 E2B** (chosen) | 2.84 GB | 3,063 MB | 14 of 15 | 11 of 11 | 18 of 20 | 12 of 14 | not good enough |
| Granite 4.2 3B | 2.13 GB | 2,483 MB | no | 11 of 11 | 15 of 16 | no | 3 of 3 |
| Qwen3.5 2B | 1.21 GB | 1,531 MB | no | 13 of 13 | no | no | no |
| MiniCPM5 2B | 1.52 GB | 1,767 MB | no | 10 of 10 | no | no | no |

A cell reads "right of the ones it was sure about". When it isn't sure, or an answer breaks a rule (a detail that isn't in the text, a label that isn't on the list), a big AI does the job. All four are Apache 2.0, business use included.

**Limits.** One job at a time in a box of its own: at most 3 GB (never above 4), two processors and only when nobody else wants them, no network. It loads for a job, unloads when idle, waits while the owner uses the PC or it's hot, and has one switch. No model comes with the system: STUMF downloads it (2.84 GB, checksum checked) when the owner switches it on.

**Not measured yet:** speed and heat on the owner's PC. GitHub's computer with AVX off reads 37 and writes 7.6 tokens a second. The hardware check on the USB stick measures it when the model's file is on the stick.

**Change something:** `stumfos/smallai.py` first (STUMF V3 carries the same file as `core/smallai.py`), then the workflow "Small AI test". Results: branch `lab`, folders `model-*`.
