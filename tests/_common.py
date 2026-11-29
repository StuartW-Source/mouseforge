"""Shared helpers for MouseForge's test scripts (plain scripts, no test framework needed).

Every test uses throwaway config/state directories, so your real profiles are never touched.
Tests that create virtual input devices only ever send small back-and-forth movement through
devices the desktop can see; button presses are only sent through devices the test has grabbed.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def isolate():
    """Point MouseForge at temporary config/state directories."""
    os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mf-test-cfg-")
    os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="mf-test-state-")
    return os.environ["XDG_CONFIG_HOME"], os.environ["XDG_STATE_HOME"]


class Checker:
    def __init__(self):
        self.ok = True

    def __call__(self, label, cond, extra=""):
        self.ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"\n     {extra}"), flush=True)

    def finish(self):
        print("ALL PASS" if self.ok else "SOME FAILED", flush=True)
        sys.exit(0 if self.ok else 1)
