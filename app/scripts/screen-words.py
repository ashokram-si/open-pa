#!/usr/bin/env python3
"""Make <Resources>/<language>.lproj from app/Resources/Screens/<language>.json.

The files map the English text in the Swift code to the translation. macOS
shows the English text for anything that is missing.
"""

import json
import plistlib
import sys
from pathlib import Path


def main(out: Path) -> None:
    src = Path(__file__).resolve().parent.parent / "Resources" / "Screens"
    for code in ["en", *sorted(p.stem for p in src.glob("*.json"))]:
        words = {} if code == "en" else json.loads((src / f"{code}.json").read_text(encoding="utf-8"))
        folder = out / f"{code}.lproj"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "Localizable.strings").write_bytes(plistlib.dumps(words, fmt=plistlib.FMT_BINARY))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
