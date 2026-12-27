"""The CI gate's own checks (scripts/ci/gate.py) and the Windows skip list (tests/conftest.py)."""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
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


GOOD = """\
name: x
on:
  pull_request:
permissions:
  contents: read
jobs:
  a:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
      - run: echo ok
"""


def problems_of(gate, tmp_path, text, name="w.yml"):
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True, exist_ok=True)
    path = wf / name
    path.write_text(text)
    gate.ROOT = tmp_path
    try:
        return gate.workflow_problems(path)
    finally:
        gate.ROOT = ROOT


def test_a_clean_workflow_passes(gate, tmp_path):
    assert problems_of(gate, tmp_path, GOOD) == []


@pytest.mark.parametrize(
    "change, expected",
    [
        (("  pull_request:", "  pull_request_target:"), "pull_request_target"),
        (("@3d3c42e5aac5ba805825da76410c181273ba90b1", "@v7"), "not pinned by full commit SHA"),
        (("    timeout-minutes: 5\n", ""), "has no timeout-minutes"),
        (("  contents: read", "  contents: write"), "top-level permissions must be read-only"),
        (("permissions:\n  contents: read\n", ""), "no top-level permissions"),
        (("    timeout-minutes: 5\n", "    timeout-minutes: 5\n    continue-on-error: true\n"), "continue-on-error"),
    ],
)
def test_each_policy_rule_is_enforced(gate, tmp_path, change, expected):
    problems = problems_of(gate, tmp_path, GOOD.replace(*change))
    assert any(expected in p for p in problems), problems


def test_local_actions_need_no_pin(gate, tmp_path):
    assert (
        problems_of(
            gate,
            tmp_path,
            GOOD.replace("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "./.github/actions/local"),
        )
        == []
    )


def test_the_repo_workflows_pass_the_policy(gate):
    assert gate.workflows() == []


CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def ci_jobs() -> dict[str, str]:
    parts = re.split(r"(?m)^  ([\w-]+):\n", CI.split("\njobs:\n", 1)[1])
    return dict(zip(parts[1::2], parts[2::2]))


def test_ci_ok_waits_for_every_other_job():
    """Branch protection requires ci-ok alone: a job it does not wait for would gate nothing."""
    jobs = ci_jobs()
    needs = re.search(r"(?m)^    needs:\n((?:      - [\w-]+\n)+)", jobs["ci-ok"]).group(1)
    assert sorted(re.findall(r"- ([\w-]+)", needs)) == sorted(set(jobs) - {"ci-ok"})
    assert "    if: always()\n" in jobs["ci-ok"], "a skipped required check counts as passed"


def test_every_shard_of_a_job_runs():
    for name, job in ci_jobs().items():
        if "matrix.shard" not in job:
            continue
        shards = [int(n) for n in re.search(r"shard: \[([\d, ]+)\]", job).group(1).split(",")]
        assert shards == list(range(1, len(shards) + 1)), name
        assert set(re.findall(r"\$\{\{ matrix\.shard \}\}/(\d+)", job)) == {str(len(shards))}, name


def test_ci_uses_the_names_and_the_toolchain_of_this_tree():
    env = dict(re.findall(r'(?m)^  ([A-Z_]+): "?([^"\n]+)"?$', CI.split("\njobs:\n", 1)[0]))
    name = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
    assert (env["CRATE_PREFIX"], env["ENV_PREFIX"]) == (name, name.upper())
    windows = tomllib.loads((ROOT / "clients" / "windows" / "Cargo.toml").read_text(encoding="utf-8"))
    assert windows["package"]["name"] == f"{env['CRATE_PREFIX']}-windows"
    build = (ROOT / "clients" / "windows" / "packaging" / "build-msi.ps1").read_text(encoding="utf-8")
    assert re.search(rf'"{re.escape(env["PRODUCT"])}-\$Version-x64\.msi"', build)
    e2e = (ROOT / "clients" / "windows" / "tests" / "e2e_windows.rs").read_text(encoding="utf-8")
    # A renamed variable would make every desktop test return at once, and pass.
    assert f'"{env["ENV_PREFIX"]}_WINDOWS_E2E"' in e2e
    toolchain = re.search(r"(?m)^RUST_TOOLCHAIN := (\S+)$", (ROOT / "Makefile").read_text(encoding="utf-8"))
    assert env["RUST_TOOLCHAIN"] == toolchain.group(1)


def test_nothing_is_published_and_no_secret_is_read():
    """There is no release workflow yet. The one that comes must first run
    scripts/ci/release_files.py on the folder it uploads and refuse a tag that
    is not pyproject.toml's version; test both here and drop this test."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        for banned in ("secrets.", "secrets[", "gh release", "id-token: write", "contents: write", "attest-"):
            assert banned not in text, (path.name, banned)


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
    cask = 'cask "freefall" do\n  version "0.0.0"\n  sha256 "' + "0" * 64 + '"\nend\n'
    out = fill(cask, "1.2.3", "ab" * 32)
    assert '  version "1.2.3"' in out and '  sha256 "' + "ab" * 32 + '"' in out
    for bad in (("v1.2.3", "ab" * 32), ("1.2.3", "xyz"), ("1.2.3", "AB" * 32)):
        with pytest.raises(SystemExit):
            fill(cask, *bad)
    with pytest.raises(SystemExit):
        fill(cask.replace('  version "0.0.0"\n', ""), "1.2.3", "ab" * 32)


def test_the_real_cask_can_be_filled():
    cask = ROOT / "packaging" / "homebrew" / "freefall.rb"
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


@pytest.mark.parametrize("key", ["  a:  # the only job\n", "  a :\n"])
def test_a_job_key_written_plainly_still_needs_a_timeout(gate, tmp_path, key):
    """YAML lets a job key carry a comment or a space before the colon. The gate
    must still see the job, or a missing timeout hides behind that spelling."""
    text = GOOD.replace("  a:\n", key).replace("    timeout-minutes: 5\n", "")
    problems = problems_of(gate, tmp_path, text)
    assert any("job a has no timeout-minutes" in p for p in problems), problems
