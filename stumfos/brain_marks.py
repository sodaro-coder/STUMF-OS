"""What the test on GitHub found out about each AI in brain.py: the exact file (commit and sum) and how smart and heavy it is.

Written by lab/brains/bench.py score, from the workflow "PC AI test" (.github/workflows/brains.yml). Don't edit the numbers by hand:
start the workflow again and put its file here.

PROVISIONAL is True while the numbers below are only guesses from the files' sizes and nobody measured them. An AI without a commit and
a sum is never downloaded."""
from __future__ import annotations

from typing import Any, Dict

PROVISIONAL = False
VERSION = 2                       # goes up with every new test, so each PC chooses again
RATE = 1.71                       # GB of an AI read in a second for each point of the processor (device.points)

MARKS: Dict[str, Dict[str, Any]] = {
    # commit, sha256 (one for each file), smart (0-100, our own questions), active_mb (read for each word), needs_mb (with 4096 of context), tested
    "minicpm5-1b": {"commit": "5385560dd3e232bcc3577fd9442c332cad2facbd", "sha256": ["81b64d05a23b17b34c475f42b3e72fbde62d4b92cc34541f7a8031d0752deafa"], "smart": 51, "active_mb": 560, "needs_mb": 1100, "tested": True},
    "qwen3.5-2b": {"commit": "f6d5376be1edb4d416d56da11e5397a961aca8ae", "sha256": ["aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223"], "smart": 77, "active_mb": 1211, "needs_mb": 1600, "tested": True},
    "qwen3.5-4b": {"commit": "e87f176479d0855a907a41277aca2f8ee7a09523", "sha256": ["00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"], "smart": 88, "active_mb": 2488, "needs_mb": 3050, "tested": True},
    "qwen3.5-9b": {"commit": "3885219b6810b007914f3a7950a8d1b469d598a5", "sha256": ["03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"], "smart": 95, "active_mb": 4267, "needs_mb": 5850, "tested": True},
    "minicpm5-15b": {"commit": "b88a7997e986940c7c55bb6f584ff73d2322ae66", "sha256": ["658e7b698a9ad0a7bd061b9a676a48c5c6acc0cf8bb98e327d6b3c8b306cf523"], "smart": 89, "active_mb": 1467, "needs_mb": 9150, "tested": True},
    "qwen3.8-27b": {"commit": "4af51b3542f775b0a8e4b310bfb3f17e01c306c9", "sha256": ["1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529"], "smart": 99, "active_mb": 15100, "needs_mb": 16500, "tested": False},
    "qwen4-35b": {"commit": "3491e7cd686ae33d406931faf76db98fc6cb9c06", "sha256": ["3541f3a49fa532033534566924d059f408365636fb0bb7e43743e3a1868e972c", "5adee87dac6970b651dae0221d822f8ffbe99f3dbd49b9f654c750ae091a0634", "70d8ede707bb6c36bdd91c3d728b76378e61a991177cdcc7b65bee70dde5f5e7"], "smart": 99, "active_mb": 2000, "needs_mb": 32000, "tested": False},
}
