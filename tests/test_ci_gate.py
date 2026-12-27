"""The local gate's own checks (scripts/ci/gate.py) and the Windows skip list (tests/conftest.py)."""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
import time
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GATE_PATH = ROOT / "scripts" / "ci" / "gate.py"

pytestmark = pytest.mark.skipif(sys.version_info < (3, 11), reason="gate.py needs tomllib")


@pytest.fixture(scope="module")
def gate():
    spec = importlib.util.spec_from_file_location("ci_gate", GATE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_nothing_runs_on_github():
    """Every check runs on our own machines (make ci). A workflow or Dependabot
    file would start jobs on GitHub with the next push."""
    assert not (ROOT / ".github" / "workflows").exists()
    assert not [p.name for p in (ROOT / ".github").glob("dependabot.y*ml")]


def test_the_names_and_the_toolchain_agree():
    name = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
    windows = tomllib.loads((ROOT / "clients" / "windows" / "Cargo.toml").read_text(encoding="utf-8"))
    assert windows["package"]["name"] == f"{name}-windows"
    build = (ROOT / "clients" / "windows" / "packaging" / "build-msi.ps1").read_text(encoding="utf-8")
    assert '"OpenPA-$Version-x64.msi"' in build
    # The desktop tests return at once, and pass, without this variable: the
    # one the README tells people to set must be the one they read.
    variable = f"{name.upper()}_WINDOWS_E2E"
    for rel in ("clients/windows/tests/e2e_windows.rs", "clients/windows/README.md"):
        assert variable in (ROOT / rel).read_text(encoding="utf-8"), rel
    toolchain = re.search(r"(?m)^RUST_TOOLCHAIN := (\S+)$", (ROOT / "Makefile").read_text(encoding="utf-8")).group(1)
    assert f"rustup toolchain install {toolchain} " in (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("count", [1, 3, 5])
def test_every_test_file_is_in_exactly_one_shard(count):
    shard = load_script("shard")
    files = shard.test_files()
    assert "tests/test_ci_gate.py" in files and "tests/bench/everyday_requests/test_everyday_requests.py" in files
    parts = [shard.shard(i, count, files) for i in range(1, count + 1)]
    assert all(parts) and sorted(f for part in parts for f in part) == files


def test_the_slow_files_exist_and_bad_shards_fail():
    shard = load_script("shard")
    assert set(shard.SLOW_S) <= {Path(f).name for f in shard.test_files()}
    for bad in (["0/3"], ["4/3"], ["1"], []):
        with pytest.raises(SystemExit):
            shard.main(bad)


@pytest.mark.parametrize(
    "info, allowed",
    [
        ({"license_expression": "MIT"}, True),
        ({"license_expression": "GPL-3.0-only OR Apache-2.0"}, True),
        ({"license_expression": "MIT AND GPL-3.0-only"}, False),
        ({"license_expression": "MIT", "classifiers": ["License :: OSI Approved :: BSD License"]}, True),
        ({"classifiers": ["License :: OSI Approved :: MIT License"], "license": ""}, True),
        ({"classifiers": ["License :: OSI Approved :: GNU Affero General Public License v3"]}, False),
        ({"license": "Apache License                                 Version 2.0\n..."}, True),
        ({"license": "GPLv3"}, False),
        ({"license": None, "classifiers": []}, False),
    ],
)
def test_licences(gate, info, allowed):
    assert gate.licence_allowed(info)[0] is allowed
    assert (gate.licences(lambda name, version: info) == []) is allowed


def test_a_licence_that_cannot_be_read_fails(gate):
    def offline(name, version):
        raise OSError("offline")

    assert all("cannot read its licence" in p for p in gate.licences(offline)) and gate.licences(offline)


def test_every_python_dependency_is_pinned_exactly(gate, tmp_path):
    out = tmp_path / "pins.txt"
    assert gate.pins(out) == []
    lines = out.read_text().splitlines()
    assert lines and all("==" in line and ";" not in line for line in lines)


def test_leak_patterns(gate):
    home = "/" + "Users/" + "someone/project"
    assert gate.MACHINE_PATH.search(home)
    assert gate.MACHINE_PATH.search("/" + "home/" + "someone")
    assert not gate.MACHINE_PATH.search("/" + "Users/" + "Shared/x")
    mail = "someone" + "@" + "mail.test"
    assert gate.EMAIL.search(mail) and not gate.EMAIL_OK.search(mail)
    for ok in ("a" + "@" + "example.com", "1+a" + "@" + "users.noreply.github.com"):
        assert gate.EMAIL_OK.search(gate.EMAIL.search(ok).group(0))
    assert not gate.EMAIL.search("cargo-deny" + "@" + "0.22.1")  # a version, not an address


def test_only_the_authors_in_a_licence_text_may_show_an_address(gate, tmp_path, monkeypatch):
    rel = "LICENSES/python-runtime/bzip2.txt"
    author, other = "jseward" + "@" + "bzip.org", "someone" + "@" + "mail.test"
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "tracked_text_files", lambda: [p for p in tmp_path.rglob("*") if p.is_file()])
    for name in (rel, "README.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(f"{author}\n{other}\n")
    assert [p.split(": ")[0] for p in sorted(gate.leaks())] == [rel + ":2", "README.md:1", "README.md:2"]


def test_conflict_markers_are_found(gate, tmp_path):
    ours, base, mid, theirs = "<" * 7, "|" * 7, "=" * 7, ">" * 7
    text = f"intro\n{ours} HEAD\nmine\n{base} base\nold\n{mid}\nyours\n{theirs} origin/main\nend\n"
    found = gate.conflict_problems(text, "docs/safety.md")
    assert [p.split(": ", 1)[0] for p in found] == ["docs/safety.md:2", "docs/safety.md:4", "docs/safety.md:8"]
    # A bare marker line with nothing after it counts too.
    assert gate.conflict_problems(f"{ours}\nx\n{theirs}\n", "a.py") != []
    # Markdown headings, diff hunks in prose and arrows are not markers.
    clean = f"Title\n{mid}\n\n    {ours} indented in a code block\nx <<<<<<<< y\n{'>' * 8} eight\n-> and >> stay\n"
    assert gate.conflict_problems(clean, "README.md") == []


def test_the_repo_has_no_conflict_markers(gate):
    assert gate.conflicts() == []


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "ci" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_release_fills_the_cask_version_and_sha256():
    fill = load_script("fill_cask").fill
    cask = 'cask "openpa" do\n  version "0.0.0"\n  sha256 "' + "0" * 64 + '"\nend\n'
    out = fill(cask, "1.2.3", "ab" * 32)
    assert '  version "1.2.3"' in out and '  sha256 "' + "ab" * 32 + '"' in out
    for bad in (("v1.2.3", "ab" * 32), ("1.2.3", "xyz"), ("1.2.3", "AB" * 32)):
        with pytest.raises(SystemExit):
            fill(cask, *bad)
    with pytest.raises(SystemExit):
        fill(cask.replace('  version "0.0.0"\n', ""), "1.2.3", "ab" * 32)


def test_the_real_cask_can_be_filled():
    cask = ROOT / "packaging" / "homebrew" / "openpa.rb"
    if not cask.is_file():
        pytest.skip("no Homebrew cask in this tree")
    out = load_script("fill_cask").fill(cask.read_text(), "1.2.3", "cd" * 32)
    assert 'version "1.2.3"' in out and "0" * 64 not in out


def test_windows_skip_list_names_only_tests_that_exist():
    """A stale entry would silently skip nothing; a typo would never skip. Both fail here."""
    conftest = ROOT / "tests" / "conftest.py"
    spec = importlib.util.spec_from_file_location("tests_conftest", conftest)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    missing = []
    for node_id, reason in mod.WINDOWS_KNOWN_FAILURES.items():
        assert reason.strip(), node_id
        rel, name = node_id.split("::")
        tree = ast.parse((ROOT / rel).read_text())
        names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if name not in names:
            missing.append(node_id)
    assert missing == []


def test_a_long_line_is_scanned_in_linear_time(gate):
    """freefall 1090: 40,000 letters took 2.5 s, four times as long as 20,000."""
    start = time.perf_counter()
    assert gate.emails("a" * 400_000) == []
    assert gate.emails("a" * 200_000 + "@" + "b" * 200_000) == []
    assert time.perf_counter() - start < 2


def test_every_address_on_a_line_is_found(gate):
    at = "@"
    two = f"x{at}example.com+ann{at}corp.io, <bob.b+c{at}mail.corp.io> a{at}b{at}c.de {at}only.com 0.22{at}1.2"
    assert gate.emails(two) == [f"x{at}example.com", f"+ann{at}corp.io", f"bob.b+c{at}mail.corp.io", f"b{at}c.de"]
