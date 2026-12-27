#!/usr/bin/env python3
"""Collect the licence texts of everything the Windows app ships. Stdlib only.

    python3 scripts/app_licences.py [--out FILE] [--check]

Reads both Cargo lock files for the Windows target and the UI's production npm
packages, and writes one text file: each package with its version, licence and
source, then every distinct licence text once. --check writes nothing and fails
when a package names no licence, or ships no text and is not listed in NO_TEXT.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = "x86_64-pc-windows-msvc"
MANIFESTS = ("clients/app/shell/Cargo.toml",)
UI = ROOT / "clients/app/ui"
NAMES = re.compile(r"^(licen[cs]e|copying|notice|unlicense|copyright)", re.I)
# Packages whose archive has no licence file: the licence they name still
# applies. Reviewed by hand; a new one fails --check until it is looked at.
NO_TEXT_FILE = ROOT / "LICENSES/no-text.txt"
STANDARD = ROOT / "LICENSES/standard"


def cargo_packages(manifest: Path) -> list[dict]:
    """The packages compiled into the program: no build or test dependencies."""
    out = subprocess.run(
        [
            "cargo",
            "metadata",
            "--locked",
            "--format-version",
            "1",
            "--filter-platform",
            TARGET,
            "--manifest-path",
            str(manifest),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    meta = json.loads(out)
    byid = {p["id"]: p for p in meta["packages"]}
    nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}
    todo, seen = [meta["resolve"]["root"]], set()
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        for dep in nodes[pid]["deps"]:
            if any(kind["kind"] is None for kind in dep["dep_kinds"]):
                todo.append(dep["pkg"])
    return [
        {
            "name": p["name"],
            "version": p["version"],
            "licence": p["license"] or p["license_file"],
            "source": p["repository"] or f"https://crates.io/crates/{p['name']}",
            "folder": Path(p["manifest_path"]).parent,
        }
        for p in (byid[i] for i in seen)
        if p["source"]  # ours have none
    ]


def npm_packages(ui: Path) -> list[dict]:
    """Production packages from package-lock.json; build tools are marked dev."""
    lock = json.loads((ui / "package-lock.json").read_text(encoding="utf-8"))
    rows = []
    for path, info in lock["packages"].items():
        if not path or info.get("dev") or info.get("optional"):
            continue
        name = path.split("node_modules/")[-1]
        rows.append(
            {
                "name": name,
                "version": info["version"],
                "licence": info.get("license"),
                "source": f"https://www.npmjs.com/package/{name}",
                "folder": ui / path,
            }
        )
    return rows


def texts(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    files = [f for f in sorted(folder.iterdir()) if f.is_file() and NAMES.match(f.name)]
    files += [f for d in sorted(folder.glob("LICENSES")) if d.is_dir() for f in sorted(d.iterdir()) if f.is_file()]
    return [t for f in files if (t := f.read_text(encoding="utf-8", errors="replace").strip())]


def known_without_text() -> dict[str, str]:
    """Package name -> the text to print for it."""
    known = {}
    for line in NO_TEXT_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, file, owner = (part.strip() for part in line.split("|"))
        body = (STANDARD / file).read_text(encoding="utf-8").strip()
        known[name] = f"The package has no licence file. Copyright: {owner}\n\n{body}"
    return known


def collect(packages: list[dict]) -> tuple[str, list[str]]:
    known, problems, rows = known_without_text(), [], []
    shared: dict[str, list[str]] = {}
    for p in sorted(packages, key=lambda p: (p["name"].lower(), p["version"])):
        label = f"{p['name']} {p['version']}"
        if not p["licence"]:
            problems.append(f"{label}: names no licence")
        found = texts(p["folder"])
        if not found and p["name"] in known:
            found = [known[p["name"]]]
        elif not found:
            problems.append(
                f"{label}: has no licence text ({p['licence']}); review it and add it to {NO_TEXT_FILE.name}"
            )
        rows.append(f"{label} | {p['licence']} | {p['source']}")
        for text in found:
            shared.setdefault(text, []).append(label)
    out = ["Software in the Open PA desktop app", "", *rows]
    for text, users in shared.items():
        out += ["", "=" * 78, "Used by: " + ", ".join(dict.fromkeys(users)), "", text]
    return "\n".join(out) + "\n", problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=ROOT / "clients/app/packaging/stage/APP_LICENCES.txt")
    ap.add_argument("--check", action="store_true", help="only report problems")
    args = ap.parse_args(argv)
    packages = {(p["name"], p["version"]): p for m in MANIFESTS for p in cargo_packages(ROOT / m)}
    packages |= {(p["name"], p["version"]): p for p in npm_packages(UI)}
    text, problems = collect(list(packages.values()))
    for problem in problems:
        print(problem, file=sys.stderr)
    if not args.check:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"{len(packages)} packages, {len(text) // 1024} KB: {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
