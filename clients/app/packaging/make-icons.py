"""Render assets/logo.svg into the sizes the bundles and the UI need.

    python3 clients/app/packaging/make-icons.py

Needs rsvg-convert (librsvg) and Pillow. The results are committed, so a build
needs neither.
"""

import io
import subprocess
import sys
from pathlib import Path

from PIL import Image

APP = Path(__file__).resolve().parent.parent
LOGO = APP.parent.parent / "assets" / "logo.svg"
OUT = APP / "shell" / "icons"


def render(size: int) -> Image.Image:
    png = subprocess.run(
        ["rsvg-convert", "-w", str(size), "-h", str(size), str(LOGO)], check=True, capture_output=True
    ).stdout
    return Image.open(io.BytesIO(png)).convert("RGBA")


def main() -> int:
    for name, size in [("32x32.png", 32), ("128x128.png", 128), ("256x256.png", 256), ("icon.png", 512)]:
        render(size).save(OUT / name)
    render(128).save(APP / "ui" / "src" / "assets" / "icon.png")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    small = [render(s) for s in sizes]
    small[-1].save(OUT / "icon.ico", sizes=[(s, s) for s in sizes], append_images=small[:-1])
    render(1024).save(OUT / "icon.icns")
    return 0


if __name__ == "__main__":
    sys.exit(main())
