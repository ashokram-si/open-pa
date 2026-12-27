"""What both Windows installers may hold, and the licence page they show. Stdlib only.

    python windows_package.py leave-out PYTHON_DIR
    python windows_package.py licence OUT(.txt|.rtf) OUR_LICENSE PYTHON_LICENSE

leave-out: removes numpy, whose wheel carries a copy of Microsoft's
msvcp140.dll that its licence does not mention (the app fetches numpy from
PyPI with the first speech model), then fails if any Microsoft runtime file is
left except the two in python.org's own package. See "Microsoft's Visual C++
runtime on Windows" in THIRD_PARTY_NOTICES.md.

licence: our licence and then Python's, which holds Microsoft's conditions for
those two files, so the user reads them before accepting.
"""

import re
import shutil
import sys
from pathlib import Path

PYTHONS_OWN = ("vcruntime140.dll", "vcruntime140_1.dll")
RUNTIME = re.compile(r"(msvcp|msvcr|vcruntime|vccorlib|concrt|vcomp|vcamp|mfc|ucrtbase|api-ms-win-).*\.dll", re.I)
TERMS = "Additional Conditions for this Windows binary build"


def leave_out(python: Path) -> str:
    site = python / "Lib" / "site-packages"
    numpy = [p for name in ("numpy", "numpy.libs", "numpy-*.dist-info") for p in site.glob(name)]
    if len(numpy) != 3:
        return f"expected numpy, numpy.libs and one numpy dist-info in {site}, found {len(numpy)}: its layout changed"
    for path in numpy:
        shutil.rmtree(path)
    left = [
        str(p.relative_to(python))
        for p in sorted(python.rglob("*"))
        if RUNTIME.fullmatch(p.name) and not (p.parent == python and p.name.lower() in PYTHONS_OWN)
    ]
    return f"Microsoft runtime files we may not pass on: {', '.join(left)}" if left else ""


def licence(out: Path, ours: Path, pythons: Path) -> str:
    python_text = pythons.read_text(encoding="utf-8")
    if TERMS not in python_text:
        return f"{pythons} has no section '{TERMS}': read it again before shipping this Python"
    line = "=" * 70
    text = (
        f"Open PA\n{line}\n\n{ours.read_text(encoding='utf-8').strip()}\n\n\n"
        f"Python, which is part of Open PA for Windows, and the Microsoft files in it\n{line}\n\n{python_text.strip()}\n"
    )
    if out.suffix == ".rtf":
        body = re.sub(r"([\\{}])", r"\\\1", text).replace("\n", "\\par\n")
        body = "".join(c if ord(c) < 128 else f"\\u{ord(c)}?" for c in body)
        text = "{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0 Tahoma;}}\\f0\\fs16 " + body + "}"
        out.write_text(text, encoding="ascii", newline="\r\n")
    else:
        out.write_text(text, encoding="utf-8-sig", newline="\r\n")
    return ""


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == "leave-out":
        why = leave_out(Path(argv[2]))
    elif len(argv) == 5 and argv[1] == "licence":
        why = licence(*map(Path, argv[2:]))
    else:
        why = __doc__
    if why:
        print(why, file=sys.stderr)
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
