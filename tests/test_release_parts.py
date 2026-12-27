"""scripts/release_parts.py: one parts list and SHA256SUMS for both systems (OPA-rel-3)."""

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rp = load("release_parts", "scripts/release_parts.py")
DAY = "2026-01-01T00:00:00Z"


@pytest.fixture(scope="module")
def doc():
    return json.loads(rp.sbom(created=DAY))


def linked(doc, product):
    byid = {p["SPDXID"]: p for p in doc["packages"]}
    me = next(p["SPDXID"] for p in doc["packages"] if p["name"] == product)
    return [byid[r["relatedSpdxElement"]] for r in doc["relationships"] if r["spdxElementId"] == me]


def test_every_locked_package_is_listed(doc):
    mac = {(p["name"], p["versionInfo"]) for p in linked(doc, "openpa-macos")}
    windows = {(p["name"], p["versionInfo"]) for p in linked(doc, "openpa-windows")}
    for lock, have in (("brain-lock.txt", mac), ("brain-lock-windows.txt", windows)):
        want = re.findall(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)", (ROOT / "scripts" / lock).read_text(), re.M)
        assert len(want) > 40 and {(n.lower().replace("_", "-"), v) for n, v in want} <= have
    crates = tomllib.loads((ROOT / "clients/app/shell/Cargo.lock").read_text())["package"]
    assert {(c["name"], c["version"]) for c in crates if "source" in c} <= windows
    assert ("vue", next(v for n, v in windows if n == "vue")) in windows
    assert not {n for n, _ in windows} & {"vitest", "openpa-app"}
    assert {"cpython", *rp.RUNTIME_PARTS} <= {n for n, _ in mac}


def test_the_document_is_valid_spdx(doc):
    assert doc["spdxVersion"] == "SPDX-2.3" and doc["dataLicense"] == "CC0-1.0"
    ids = [p["SPDXID"] for p in doc["packages"]]
    assert len(ids) == len(set(ids)) and all(re.fullmatch(r"SPDXRef-[A-Za-z0-9.-]+", i) for i in ids)
    length = {"SHA256": 64, "SHA512": 128, "SHA1": 40}
    for p in doc["packages"]:
        assert p["downloadLocation"] and p["versionInfo"]
        for c in p.get("checksums", []):
            assert re.fullmatch(r"[0-9a-f]+", c["checksumValue"]) and len(c["checksumValue"]) == length[c["algorithm"]]
    for r in doc["relationships"]:
        assert r["relatedSpdxElement"] in ids
    text = json.dumps(doc)
    assert "/Users/" not in text and "/home/" not in text


def test_the_mac_runtimes_libraries_have_a_licence_text(doc):
    names = {"openssl": "openssl-3", "xz": "liblzma"}
    for name in rp.RUNTIME_PARTS:
        assert (ROOT / f"LICENSES/python-runtime/{names.get(name, name)}.txt").is_file()


def test_a_new_mac_runtime_must_be_looked_at(monkeypatch):
    monkeypatch.setitem(rp.brain.RUNTIME, "release", "20990101")
    with pytest.raises(SystemExit, match="RUNTIME_PARTS"):
        rp.sbom(created=DAY)


def test_both_installers_one_command_the_same_result(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1760000000")
    (tmp_path / "OpenPA.dmg").write_bytes(b"mac")
    (tmp_path / "OpenPA-Setup-x64.exe").write_bytes(b"windows")
    assert rp.main([str(tmp_path)]) == 0
    first = {n: (tmp_path / n).read_bytes() for n in (rp.SBOM, rp.SUMS)}
    assert rp.main([str(tmp_path)]) == 0
    assert first == {n: (tmp_path / n).read_bytes() for n in first} and b"\r" not in first[rp.SUMS]
    lines = dict(reversed(x.split("  ", 1)) for x in first[rp.SUMS].decode().splitlines())
    assert set(lines) == {"OpenPA.dmg", "OpenPA-Setup-x64.exe", rp.SBOM}
    assert lines["OpenPA.dmg"] == hashlib.sha256(b"mac").hexdigest()
    assert rp.release_files.problems(tmp_path) == [] and rp.main([str(tmp_path), "--check"]) == 0
    (tmp_path / "OpenPA.dmg").write_bytes(b"changed")
    assert rp.main([str(tmp_path), "--check"]) == 1


def test_a_folder_without_an_installer_is_refused(tmp_path):
    assert rp.main([str(tmp_path)]) == 1 and not list(tmp_path.iterdir())


def test_any_other_file_is_refused(tmp_path, capsys):
    """The tray client's .msi, Tauri's own name, a log: nothing is written."""
    (tmp_path / "OpenPA-Setup-x64.exe").write_bytes(b"x")
    for name in ("OpenPA-0.3.1-x64.msi", "Open PA_0.3.1_x64-setup.exe", "build.log"):
        (tmp_path / name).write_bytes(b"x")
        assert rp.main([str(tmp_path)]) == 1 and name in capsys.readouterr().err
        (tmp_path / name).unlink()
    assert [p.name for p in tmp_path.iterdir()] == ["OpenPA-Setup-x64.exe"]


def test_everything_names_the_same_two_installers():
    dmg, exe = rp.release_files.INSTALLERS
    for path in ("clients/app/packaging/build-windows.ps1", "clients/app/README.md", "docs/windows-test.md"):
        assert exe in (ROOT / path).read_text(encoding="utf-8"), path
    for path in ("scripts/build_dmg.sh", "docs/install-mac.md"):
        assert dmg in (ROOT / path).read_text(encoding="utf-8"), path
    for path in ("clients/windows/README.md", "clients/windows/packaging/build-msi.ps1"):
        assert "is not published" in (ROOT / path).read_text(encoding="utf-8"), path


def test_it_runs_isolated_as_the_windows_build_calls_it(tmp_path):
    (tmp_path / "OpenPA-Setup-x64.exe").write_bytes(b"x")
    cmd = [sys.executable, "-I", str(ROOT / "scripts/release_parts.py"), str(tmp_path)]
    assert subprocess.run(cmd, capture_output=True).returncode == 0
    assert "release_parts.py" in (ROOT / "clients/app/packaging/build-windows.ps1").read_text()
    assert "release_parts.py" in (ROOT / "scripts/build_dmg.sh").read_text()
