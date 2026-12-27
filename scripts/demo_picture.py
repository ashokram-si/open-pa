#!/usr/bin/env python3
"""Draw assets/demo.gif: the no-login demo, as Open PA's own receipt shows it.

  .venv/bin/python scripts/demo_picture.py [OUT.gif]

macOS. Runs the real demo (undo/demo.py) on its own sample folder, then a Swift
test draws the app's receipt view with what came out. The app is not started,
the screen is not read, and nothing here is typed in by hand.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from openpa.undo import receipt  # noqa: E402
from openpa.undo.demo import SAMPLES, demo, moved_words, undone_words  # noqa: E402
from openpa.undo.journal import Journal  # noqa: E402


async def scenes(folder: Path) -> list[dict]:
    """What the demo said and the receipt it left, step by step."""
    journal = Journal(folder / "journal.db")
    out, task = [], ""
    async for step, detail in demo(journal, folder):
        match step:
            case "made":
                out.append({"say": f"A folder with {len(SAMPLES)} mixed files.", "files": SAMPLES})
            case "moved":
                out.append({"say": moved_words(detail)})
            case "receipt":
                task = detail.task
                out[-1]["receipt"] = detail.as_dict()
            case "undone":
                out.append({"say": undone_words(detail), "receipt": receipt.build(journal, task).as_dict()})
    return out


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "assets/demo.gif").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "scenes.json"
        data.write_text(json.dumps(asyncio.run(scenes(Path(tmp)))), encoding="utf-8")
        env = {**os.environ, "OPENPA_DEMO_SCENES": str(data), "OPENPA_DEMO_OUT": str(out)}
        return subprocess.run(["sh", str(ROOT / "app/scripts/test.sh"), "--filter", "DemoPicture"], env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
