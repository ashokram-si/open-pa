#!/usr/bin/env python3
"""The parts list (SBOM) and SHA256SUMS of a release, for both systems. Stdlib only.

    python3 scripts/release_parts.py DIR           write DIR/openpa-sbom.spdx.json, then DIR/SHA256SUMS
    python3 scripts/release_parts.py DIR --check   write nothing; fail when either does not match

DIR holds the installers of one or both systems, under their release names
(scripts/ci/release_files.py), and nothing else. The parts come from the
lock files and the pinned Python runtimes, so a Mac and a PC write the same
list for the same commit. A lock file also names packages that only other
systems use: the list can hold a part an installer leaves out, never the
other way round. Nothing is downloaded or uploaded.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "ci"))
import dmg_brain as brain  # noqa: E402
import release_files  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SBOM = "openpa-sbom.spdx.json"
SUMS = "SHA256SUMS"
REPO = "https://github.com/ashokram-si/open-pa"
NONE = "NOASSERTION"

# Built into the Mac app's Python, from pythonbuild/downloads.json of the
# python-build-standalone release in dmg_brain.RUNTIME: name -> version,
# source, SHA-256 of the source. Look again when RELEASE_OF_PARTS changes.
RELEASE_OF_PARTS = "20261124"
RUNTIME_PARTS = {
    "openssl": (
        "3.5.9",
        "https://github.com/openssl/openssl/releases/download/openssl-3.5.9/openssl-3.5.9.tar.gz",
        "603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a",
        "Apache-2.0",
    ),
    "sqlite": (
        "3.54.1",
        "https://www.sqlite.org/2026/sqlite-autoconf-3540100.tar.gz",
        "926ef8d3eab93fbf6e06011901273eec076b25594a4e1cdadd50c987f4f6d64e",
        "blessing",
    ),
    "expat": (
        "2.11.0",
        "https://github.com/libexpat/libexpat/releases/download/R_2_11_0/expat-2.11.0.tar.xz",
        "61e7614b602201c28a189dafee78f5bceaee192bbde46a930752ff09cf5542fa",
        "MIT",
    ),
    "libffi": (
        "3.8.1",
        "https://github.com/libffi/libffi/releases/download/v3.8.1/libffi-3.8.1.tar.gz",
        "81e879c094cc5ec3186c48510c6385ac6b3e866192e8bc71a35245703757ee40",
        "MIT",
    ),
    "mpdecimal": (
        "4.0.0",
        "https://www.bytereef.org/mpdecimal/",
        "942445c3245b22730fd41a67a7c5c231d11cb1b9936b9c0f76334fb7d0b4468c",
        "BSD-2-Clause",
    ),
    "bzip2": (
        "1.0.8",
        "https://sourceware.org/bzip2/",
        "ab5a03176ee106d3f0fa90e381da478ddae405918153cca248e682cd0c4a2269",
        "bzip2-1.0.6",
    ),
    "xz": (
        "5.8.4",
        "https://github.com/tukaani-project/xz/releases/download/v5.8.4/xz-5.8.4.tar.gz",
        "0014c7886930454fe8bd4228665b51af55eeae560ea135c9c4cd33f55b2591d9",
        "0BSD",
    ),
}


def part(kind: str, name: str, version: str, where: str = NONE, sums=(), licence: str = NONE, purl="", note="") -> dict:
    out = {
        "SPDXID": "SPDXRef-" + re.sub(r"[^A-Za-z0-9.-]+", "-", f"{kind}-{name}-{version}"),
        "name": name,
        "versionInfo": version,
        "downloadLocation": where,
        "filesAnalyzed": False,
        "licenseConcluded": NONE,
        "licenseDeclared": licence,
        "copyrightText": NONE,
    }
    sums = list(sums)
    if len(sums) == 1:
        out["checksums"] = [{"algorithm": sums[0][0], "checksumValue": sums[0][1]}]
    elif sums:  # the lock allows several builds of it; one of them is used
        note = " ".join(filter(None, [note, "SHA-256, one of: " + ", ".join(v for _, v in sums)]))
    if purl:
        out["externalRefs"] = [
            {"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl", "referenceLocator": purl}
        ]
    if note:
        out["comment"] = note
    return out


def python_parts(lock: Path, kind: str) -> list[dict]:
    out = []
    for name, (version, hashes) in sorted(brain.parse_lock(lock.read_text(encoding="utf-8")).items()):
        note = ""
        if kind == "pypi-windows" and name == "numpy":
            note = "Not in the installer: the app gets it from PyPI with the first speech model."
        sums = [("SHA256", h) for h in hashes]
        where = f"https://pypi.org/project/{name}/{version}/"
        out.append(part(kind, name, version, where, sums, purl=f"pkg:pypi/{name}@{version}", note=note))
    return out


def cargo_parts(lock: Path) -> list[dict]:
    out = []
    for p in tomllib.loads(lock.read_text(encoding="utf-8"))["package"]:
        if "source" not in p:
            continue  # ours
        name, version = p["name"], p["version"]
        crates = p["source"].startswith("registry+https://github.com/rust-lang/crates.io-index")
        where = f"https://crates.io/api/v1/crates/{name}/{version}/download" if crates else p["source"]
        sums = [("SHA256", p["checksum"])] if "checksum" in p else []
        out.append(part("cargo", name, version, where, sums, purl=f"pkg:cargo/{name}@{version}"))
    return out


def npm_parts(lock: Path) -> list[dict]:
    """What the windows are built from; tools that only build or test them are left out."""
    out = []
    for path, p in sorted(json.loads(lock.read_text(encoding="utf-8"))["packages"].items()):
        if not path or p.get("dev") or p.get("link"):
            continue
        name = path.rpartition("node_modules/")[2]
        algo, _, digest = p.get("integrity", "").partition("-")
        sums = [(algo.upper(), binascii.hexlify(base64.b64decode(digest)).decode())] if digest else []
        purl = f"pkg:npm/{quote(name, safe='/')}@{p['version']}"
        where = p.get("resolved", NONE)
        out.append(part("npm", name, p["version"], where, sums, licence=p.get("license", NONE), purl=purl))
    return out


def windows_python(script: Path) -> dict:
    text = script.read_text(encoding="utf-8")
    version = re.search(r'\$PythonVersion = "([\d.]+)"', text).group(1)
    digest = re.search(r'\$PythonSha256 = "([0-9a-f]{64})"', text).group(1)
    url = f"https://www.python.org/ftp/python/{version}/python-{version}-embed-amd64.zip"
    return part("python-windows", "cpython", version, url, [("SHA256", digest)], "PSF-2.0")


def mac_python() -> list[dict]:
    if brain.RUNTIME["release"] != RELEASE_OF_PARTS:
        raise SystemExit(
            f"error: the Mac runtime is now {brain.RUNTIME['release']}: update RUNTIME_PARTS and the licence texts"
        )
    out = [
        part(
            "python-mac",
            "cpython",
            brain.RUNTIME["python"],
            brain.RUNTIME_URL,
            [("SHA256", brain.RUNTIME["sha256"])],
            "PSF-2.0",
            note=f"python-build-standalone {brain.RUNTIME['release']}",
        )
    ]
    for name, (version, url, digest, licence) in RUNTIME_PARTS.items():
        out.append(
            part(
                "python-mac", name, version, url, [("SHA256", digest)], licence, note="Built into the Mac app's Python."
            )
        )
    return out


def when(root: Path) -> str:
    """The commit's time, so the same commit gives the same file."""
    seconds = os.environ.get("SOURCE_DATE_EPOCH")
    if not seconds:
        done = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%ct"], capture_output=True, text=True)
        seconds = done.stdout.strip()
    if not seconds:
        raise SystemExit("error: no git commit here; set SOURCE_DATE_EPOCH")
    return datetime.fromtimestamp(int(seconds), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def sbom(root: Path = ROOT, created: str | None = None) -> str:
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    mac = mac_python() + python_parts(root / "scripts/brain-lock.txt", "pypi-mac")
    windows = (
        [windows_python(root / "clients/app/packaging/stage-brain-windows.ps1")]
        + python_parts(root / "scripts/brain-lock-windows.txt", "pypi-windows")
        + cargo_parts(root / "clients/app/shell/Cargo.lock")
        + npm_parts(root / "clients/app/ui/package-lock.json")
    )
    products = [
        part("app", "openpa-macos", version, REPO, licence="Apache-2.0"),
        part("app", "openpa-windows", version, REPO, licence="Apache-2.0"),
    ]
    links = [
        {"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES", "relatedSpdxElement": p["SPDXID"]}
        for p in products
    ]
    for product, parts in zip(products, (mac, windows), strict=True):
        links += [
            {"spdxElementId": product["SPDXID"], "relationshipType": "DEPENDS_ON", "relatedSpdxElement": p["SPDXID"]}
            for p in parts
        ]
    packages = products + mac + windows
    ids = [p["SPDXID"] for p in packages]
    if len(ids) != len(set(ids)):
        raise SystemExit("error: two parts have the same name and version")
    digest = hashlib.sha256(json.dumps(packages, sort_keys=True).encode()).hexdigest()
    doc = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"openpa-{version}",
        "documentNamespace": f"{REPO}/sbom/{version}/{digest}",
        "creationInfo": {"created": created or when(root), "creators": ["Tool: open-pa-release_parts.py"]},
        "comment": "From the lock files. They name packages for every system, so a part listed here may not be in an installer.",
        "packages": packages,
        "relationships": links,
    }
    return json.dumps(doc, indent=1) + "\n"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sums(folder: Path) -> str:
    """One line per file, as sha256sum writes them."""
    names = sorted(p.name for p in folder.iterdir() if p.name != SUMS)
    return "".join(f"{digest(folder / n)}  {n}\n" for n in names)


def main(argv: list[str]) -> int:
    check = "--check" in argv
    rest = [a for a in argv if a != "--check"]
    if len(rest) != 1 or not Path(rest[0]).is_dir():
        print(__doc__, file=sys.stderr)
        return 2
    folder = Path(rest[0])
    names = {p.name for p in folder.iterdir()}
    if other := sorted(names - release_files.ALLOWED):
        print(f"error: not a release file: {', '.join(other)}", file=sys.stderr)
        return 1
    if not names & set(release_files.INSTALLERS):
        print(f"error: no installer in {folder}: {' or '.join(release_files.INSTALLERS)}", file=sys.stderr)
        return 1
    if check:
        for name, want in ((SBOM, sbom), (SUMS, lambda: sums(folder))):
            have = folder / name
            if not have.is_file() or have.read_bytes() != want().encode():
                print(f"error: {name} is missing or does not match", file=sys.stderr)
                return 1
        print("SHA256SUMS and the parts list match")
        return 0
    (folder / SBOM).write_bytes(sbom().encode())
    (folder / SUMS).write_bytes(sums(folder).encode())
    print((folder / SUMS).read_text(), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
