"""The app's Windows build and installer, read as text: nothing here ran on Windows."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "clients/app/packaging"
BUILD = (PKG / "build-windows.ps1").read_text(encoding="utf-8")
HOOKS = (PKG / "uninstall.nsh").read_text(encoding="utf-8")
CONF = json.loads((ROOT / "clients/app/shell/tauri.conf.json").read_text(encoding="utf-8"))

spec = importlib.util.spec_from_file_location("preflight", PKG / "preflight.py")
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)


class FakePC(preflight.PC):
    """A PC that has everything, but for what a test takes away."""

    def __init__(self, **lacks):
        self.lacks = lacks

    def env(self, name):
        return "C:/Program Files (x86)"

    def machine(self):
        return self.lacks.get("machine", ("Windows", "AMD64"))

    def python(self):
        return self.lacks.get("python", ("3.13", True))

    def out(self, *cmd):
        name = re.split(r"[\\/]", cmd[0])[-1]
        have = {
            "rustc": "rustc 1.99.0\nhost: x86_64-pc-windows-msvc",
            "vswhere.exe": "C:/VS",
            "node": "v22.12.0",
            "npm": "10.9.0",
        }
        return self.lacks.get(name, have[name])

    def files(self, folder, pattern):
        return [] if self.lacks.get("sdk") and self.lacks["sdk"] in pattern else [pattern]

    def loads(self, dll):
        return dll != self.lacks.get("dll")

    def free_gb(self):
        return self.lacks.get("free", 100)


def test_a_complete_pc_passes(capsys):
    assert preflight.main(FakePC()) == 0
    assert "MISSING" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "lacks, fix",
    [
        ({"machine": ("Windows", "ARM64")}, "x64 PC"),
        ({"python": ("3.14", True)}, "Python.Python.3.13"),
        ({"python": ("3.13", False)}, "Python.Python.3.13"),
        ({"rustc": ""}, "Rustlang.Rustup"),
        ({"rustc": "rustc 1.90.0\nhost: x86_64-pc-windows-msvc"}, "rustup update"),
        ({"rustc": "rustc 1.99.0\nhost: x86_64-pc-windows-gnu"}, "Rustlang.Rustup"),
        ({"vswhere.exe": ""}, "Desktop development with C++"),
        ({"sdk": "rc.exe"}, "Windows 11 SDK"),
        ({"sdk": "kernel32.lib"}, "Windows 11 SDK"),
        ({"node": "v21.0.0"}, "OpenJS.NodeJS.LTS"),
        ({"node": "v20.18.0"}, "OpenJS.NodeJS.LTS"),
        ({"npm": ""}, "Node.js"),
        ({"dll": "msvcp140_1.dll"}, "vc_redist.x64.exe"),
        ({"free": 3}, "Make room"),
    ],
)
def test_each_missing_part_is_named_with_how_to_get_it(capsys, lacks, fix):
    assert preflight.main(FakePC(**lacks)) == 1
    out = capsys.readouterr().out
    assert out.count("[MISSING]") == 1 and fix in out.split("[MISSING]")[1]


def test_the_check_asks_for_the_python_the_app_ships():
    stage = (PKG / "stage-brain-windows.ps1").read_text(encoding="utf-8")
    assert re.search(r'\$PythonVersion = "(\d+\.\d+)\.\d+"', stage)[1] == preflight.PYTHON


def test_the_check_comes_before_the_build_and_can_run_alone():
    assert BUILD.startswith("#requires -Version 7\n")
    check, build = BUILD.index("preflight.py"), BUILD.index("npm ci")
    assert check < BUILD.index("if ($Check) { return }") < build
    # npm install scripts of others never run, and every lock is kept.
    assert "npm ci --ignore-scripts" in BUILD and "-- --locked" in BUILD


def test_a_folder_with_a_space_does_not_break_the_build():
    assert "$env:RUSTFLAGS" not in BUILD  # cargo splits that one on spaces (freefall 797)
    assert "CARGO_ENCODED_RUSTFLAGS" in BUILD and "-join [char] 0x1f" in BUILD


def test_one_installer_with_its_checksum_and_nothing_goes_out():
    assert CONF["bundle"]["targets"] == ["nsis"]
    assert CONF["bundle"]["windows"]["nsis"]["installMode"] == "currentUser"  # no administrator needed
    assert "if ($Files.Count -ne 1)" in BUILD and '"sums.py") write $Dist' in BUILD
    assert "check_msi.py" in BUILD and "imports" in BUILD
    assert not re.search(r"\b(gh|curl|scp|Invoke-WebRequest|Invoke-RestMethod|signtool)\b", BUILD)


def test_the_uninstaller_is_ours_and_speaks_the_apps_languages():
    nsis = CONF["bundle"]["windows"]["nsis"]
    assert (ROOT / "clients/app/shell" / nsis["installerHooks"]).resolve() == PKG / "uninstall.nsh"
    assert nsis["languages"] == ["English", "Dutch"]
    assert HOOKS.isascii()


def test_uninstall_keeps_keys_and_history_unless_the_user_says_yes():
    questions = re.findall(r"MessageBox MB_YESNO.*", HOOKS)
    assert len(questions) == 2  # history, keys
    for q in questions:  # No is the default, and the answer of a silent uninstall
        assert "MB_DEFBUTTON2" in q and "/SD IDNO IDNO openpa_keep_" in q
    keys, history = HOOKS.index("--forget keys"), HOOKS.index("--forget history")
    assert HOOKS.index("openpa_keep_history") < history < HOOKS.index("openpa_keep_keys") < keys
    assert keys < HOOKS.index("openpa_keep_keys:")
    # An update asks nothing, and passive mode asks and forgets no keys.
    assert HOOKS.index("${If} $UpdateMode <> 1") < HOOKS.index("MB_YESNO")
    between = HOOKS[HOOKS.rindex("${If} $PassiveMode <> 1", 0, keys) : keys]
    assert "openpa_keep_keys" in between


def test_uninstall_first_stops_the_app_and_waits_for_its_brain():
    stop, wait = HOOKS.index("CheckIfAppIsRunning"), HOOKS.index("FileOpen")
    assert stop < wait < HOOKS.index("MB_YESNO")
    loop = HOOKS[HOOKS.index("${Do}") : HOOKS.index("${Loop}")]
    assert "Abort" in loop and "Sleep 500" in loop


def test_every_if_and_loop_in_the_uninstaller_is_closed():
    opened = len(re.findall(r"^\s*\$\{(?:If|IfNot|Do)\}", HOOKS, re.M))
    assert opened == len(re.findall(r"^\s*\$\{(?:EndIf|Loop)\}", HOOKS, re.M))
    for var in re.findall(r"\$\{([A-Z_]{4,})\}", HOOKS):
        assert var in {"MAINBINARYNAME", "PRODUCTNAME", "OPENPA_DUTCH"}, var


def test_the_app_knows_its_own_folder_name():
    main = (ROOT / "clients/app/shell/src/main.rs").read_text(encoding="utf-8")
    assert f'const BUNDLE_ID: &str = "{CONF["identifier"]}";' in main
    # Before the window, the tray and the single-instance check.
    assert main.index("forget::asked(") < main.index("instance::first(fake)")
