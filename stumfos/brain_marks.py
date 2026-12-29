"""What the test on GitHub found out about each AI in brain.py: the exact file (commit and sum) and how smart and heavy it is.

Written by lab/brains/bench.py --marks, from the workflow "PC AI test" (.github/workflows/brains.yml). Don't edit the numbers by hand:
start the workflow again and put its file here.

PROVISIONAL is True while the numbers below are only guesses from the files' sizes and nobody measured them. An AI without a commit and
a sum is never downloaded."""
from __future__ import annotations

from typing import Any, Dict

PROVISIONAL = True
VERSION = 0                       # goes up with every new test, so each PC chooses again
RATE = 1.0                        # GB of an AI read in a second for each point of the processor (device.points)

MARKS: Dict[str, Dict[str, Any]] = {
    # commit, sha256 (one for each file), smart (0-100, our own questions), active_mb (read for each word), needs_mb (with 4096 of context)
    "minicpm5-1b": {"commit": "", "sha256": [""], "smart": 42, "active_mb": 560, "needs_mb": 950},
    "qwen3.5-2b": {"commit": "", "sha256": [""], "smart": 50, "active_mb": 1200, "needs_mb": 1500},
    "minicpm5-2b": {"commit": "", "sha256": [""], "smart": 55, "active_mb": 1350, "needs_mb": 1860},
    "qwen3.5-4b": {"commit": "", "sha256": [""], "smart": 63, "active_mb": 2600, "needs_mb": 3000},
    "nanbeige4.3-3b": {"commit": "", "sha256": [""], "smart": 66, "active_mb": 4500, "needs_mb": 3700},
    "qwen3.5-9b": {"commit": "", "sha256": [""], "smart": 72, "active_mb": 4900, "needs_mb": 5900},
    "minicpm5-15b": {"commit": "", "sha256": [""], "smart": 76, "active_mb": 1450, "needs_mb": 9200},
    "qwen3.8-27b": {"commit": "", "sha256": [""], "smart": 86, "active_mb": 15100, "needs_mb": 16500},
    "qwen4-35b": {"commit": "", "sha256": ["", "", ""], "smart": 88, "active_mb": 2000, "needs_mb": 32000},
}
