"""Every file taken from another project is credited in THIRD_PARTY_NOTICES.md
(scripts/ci/check_notices.py), and the notices ship with the app."""

from __future__ import annotations

import importlib.util
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_notices", ROOT / "scripts" / "ci" / "check_notices.py")
notices = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notices)

ENTRY = """# Notices

## Other
- Source: https://example.com/other
- Copyright: Copyright (c) 2026 Other
- Licence: MIT, [text](LICENSES/Other.txt)
- Used in: `src/a.py`
"""


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "LICENSES").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("# Ported from Other, MIT licensed.\n")
    (tmp_path / "LICENSES/Other.txt").write_text("MIT License\n")
    (tmp_path / "LICENSES/lifted.txt").write_text("# files\nsrc/a.py | Other\n")
    (tmp_path / "THIRD_PARTY_NOTICES.md").write_text(ENTRY)
    return tmp_path


def check(repo, *files):
    return notices.problems(repo, list(files or ["src/a.py"]))


def test_this_repository_is_complete():
    assert notices.problems(ROOT) == []


def test_a_credited_file_passes(repo):
    assert check(repo) == []


def test_a_listed_file_without_an_entry_fails(repo):
    (repo / "LICENSES/lifted.txt").write_text("src/a.py | Someone\n")
    assert check(repo) == ['src/a.py: no entry "Someone" in THIRD_PARTY_NOTICES.md']


def test_an_entry_that_does_not_name_the_file_fails(repo):
    (repo / "src/b.py").write_text("")
    (repo / "LICENSES/lifted.txt").write_text("src/a.py | Other\nsrc/b.py | Other\n")
    assert check(repo) == ['src/b.py: the entry "Other" in THIRD_PARTY_NOTICES.md does not name it under "Used in"']


@pytest.mark.parametrize("field", ["Source", "Copyright", "Licence"])
def test_an_entry_missing_a_field_fails(repo, field):
    kept = [line for line in ENTRY.splitlines() if not line.startswith(f"- {field}:")]
    (repo / "THIRD_PARTY_NOTICES.md").write_text("\n".join(kept))
    assert f'"Other" in THIRD_PARTY_NOTICES.md has no "{field}" line' in check(repo)


def test_a_missing_file_or_licence_text_fails(repo):
    (repo / "src/a.py").unlink()
    (repo / "LICENSES/Other.txt").unlink()
    found = check(repo)
    assert "src/a.py: listed in LICENSES/lifted.txt but not in the repository" in found
    assert "LICENSES/Other.txt: linked from THIRD_PARTY_NOTICES.md but missing" in found


def test_a_file_that_says_it_was_ported_must_be_listed(repo):
    (repo / "src/c.rs").write_text("//! Adapted from the windows port of\n//! Thing (https://github.com/a/thing).\n")
    (repo / "src/d.py").write_text('"""Ported from public #1 by someone."""\n')
    assert check(repo, "src/a.py", "src/c.rs", "src/d.py") == [
        "src/c.rs: says it comes from another licensed work, but LICENSES/lifted.txt has no line for it"
    ]


def test_an_empty_or_broken_list_fails(repo):
    (repo / "LICENSES/lifted.txt").write_text("src/a.py\n")
    found = check(repo)
    assert "LICENSES/lifted.txt lists nothing" in found and any("expected `path | entry`" in p for p in found)


def test_the_package_and_the_installers_carry_the_notices():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["license"] == "Apache-2.0"
    for pattern in project["license-files"]:
        assert list(ROOT.glob(pattern)), pattern
    bundle = (ROOT / "app/scripts/bundle.sh").read_text(encoding="utf-8")
    msi = (ROOT / "clients/windows/packaging/build-msi.ps1").read_text(encoding="utf-8")
    dmg = (ROOT / "scripts/dmg_brain.py").read_text(encoding="utf-8")
    for name in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md", "LICENSES"):
        assert name in project["license-files"] or f"{name}/*" in project["license-files"], name
        assert f"../{name}" in bundle and f'"{name}"' in msi and f'"{name}"' in dmg, name


def test_the_python_inside_the_mac_app_ships_its_licences():
    """The libraries built into python-build-standalone's macOS Python, and
    PyObjC, whose packages carry no licence file (OPA-rel-6)."""
    text = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    files = sorted((ROOT / "LICENSES/python-runtime").glob("*.txt"))
    assert len(files) == 9
    for f in files:
        assert f"(LICENSES/python-runtime/{f.name})" in text and f.stat().st_size > 500, f.name
    release = (ROOT / "scripts/dmg_brain.py").read_text(encoding="utf-8").split('"release": "')[1][:8]
    assert f"release {release}" in text, "a new runtime: check what is built into it"
