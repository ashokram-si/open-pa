"""A fresh brain loads only what starting needs (OPA-ai-35)."""

import subprocess
import sys

import pytest


@pytest.mark.skipif(sys.platform == "win32", reason="Windows reads its version through platform")
def test_starting_the_brain_does_not_load_what_only_later_work_uses():
    code = (
        "import sys; before = set(sys.modules); import openpa.cli, openpa.server.session\n"
        "print(sorted({'statistics', 'decimal', 'fractions', 'platform'} & (set(sys.modules) - before)))"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[]", done.stdout + done.stderr
