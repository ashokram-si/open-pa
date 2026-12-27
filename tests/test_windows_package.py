"""What the Windows installers may hold, and the licence they show (OPA-win-16)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "scripts/windows_package.py"
APP = ROOT / "clients/app/packaging"
SCRIPTS = [APP / "stage-brain-windows.ps1", ROOT / "clients/windows/packaging/build-msi.ps1"]
TERMS = "Additional Conditions for this Windows binary build"


def run(*args):
    return subprocess.run([sys.executable, "-I", TOOL, *map(str, args)], capture_output=True, text=True)


@pytest.fixture
def python(tmp_path):
    folder = tmp_path / "brain/python"
    site = folder / "Lib/site-packages"
    for name in ("vcruntime140.dll", "vcruntime140_1.dll", "python.exe"):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"MZ")
    for name in ("numpy/__init__.py", "numpy.libs/msvcp140-a4c2.dll", "numpy-2.5.5.dist-info/METADATA", "openpa/x.py"):
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_bytes(b"")
    return folder


def test_numpy_and_its_microsoft_file_are_left_out(python):
    done = run("leave-out", python)
    assert done.returncode == 0, done.stderr
    site = python / "Lib/site-packages"
    assert sorted(p.name for p in site.iterdir()) == ["openpa"]
    assert (python / "vcruntime140.dll").is_file()  # python.org's own, under its licence


@pytest.mark.parametrize(
    "name",
    ["msvcp140.dll", "Lib/site-packages/onnx/MSVCP140_1.dll", "Lib/site-packages/x.libs/vcruntime140-9f.dll"]
    + ["concrt140.dll", "Lib/site-packages/y/vcomp140.dll", "Lib/site-packages/z/vcruntime140.dll", "ucrtbase.dll"],
)
def test_any_other_microsoft_runtime_file_stops_the_build(python, name):
    (python / name).parent.mkdir(parents=True, exist_ok=True)
    (python / name).write_bytes(b"MZ")
    done = run("leave-out", python)
    assert done.returncode == 1 and Path(name).name in done.stderr


def test_a_stage_without_numpy_is_a_changed_lock_and_says_so(python):
    assert run("leave-out", python).returncode == 0
    assert run("leave-out", python).returncode == 1


def test_the_installer_shows_our_licence_and_pythons_with_microsofts_conditions(tmp_path):
    ours, py, out = tmp_path / "LICENSE", tmp_path / "py.txt", tmp_path / "page.txt"
    ours.write_text("Apache {License}\n", encoding="utf-8")
    py.write_text(f"PSF by L\u00f6wis \\ x\r\n{TERMS}\r\nconditions\r\n", encoding="utf-8", newline="")
    assert run("licence", out, ours, py).returncode == 0
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\r\n" not in raw  # what NSIS reads as Unicode
    text = raw.decode("utf-8-sig")
    assert text.index("Apache {License}") < text.index("L\u00f6wis") < text.index(TERMS) < text.index("conditions")
    assert run("licence", tmp_path / "page.rtf", ours, py).returncode == 0
    rtf = (tmp_path / "page.rtf").read_bytes().decode("ascii")
    assert rtf.startswith("{\\rtf1\\ansi") and "Apache \\{License\\}" in rtf and "L\\u246?wis \\\\ x" in rtf


def test_a_python_without_those_conditions_stops_the_build(tmp_path):
    (tmp_path / "a").write_text("x")
    done = run("licence", tmp_path / "page.txt", tmp_path / "a", tmp_path / "a")
    assert done.returncode == 1 and TERMS in done.stderr


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_both_builds_try_the_speech_engine_then_leave_numpy_out(path):
    script = path.read_text(encoding="utf-8")
    assert script.index("import numpy, onnxruntime, onnx_asr") < script.index("$PackageTool leave-out $PyDir")
    after = script.split("leave-out $PyDir", 1)[1]
    assert after.lstrip().startswith("if ($LASTEXITCODE -ne 0) { throw") and "compileall" not in after
    assert "$PackageTool licence " in script and '(Join-Path $PyDir "LICENSE.txt")' in script


def test_the_apps_installer_uses_that_page():
    conf = json.loads((ROOT / "clients/app/shell/tauri.bundle.conf.json").read_text(encoding="utf-8"))
    assert conf["bundle"]["licenseFile"] == "../packaging/stage/LICENCE_PAGE.txt"
    assert '"stage\\LICENCE_PAGE.txt"' in (APP / "stage-brain-windows.ps1").read_text(encoding="utf-8")
