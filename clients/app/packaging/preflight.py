"""Has this PC what the Windows build needs? Stdlib only; changes nothing.

    python preflight.py

Prints one line per item, and for each missing one the command that gets it.
build-windows.ps1 runs it first, so a missing part shows up in seconds and not
after half an hour. Exit 0: everything is there.
"""

import ctypes
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON = "3.13"  # the minor version of the Python the app ships (stage-brain-windows.ps1)
FREE_GB = 15  # our estimate for the build folders, not a measured number
VS = "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"


class PC:
    """What the checks ask; tests answer instead."""

    def env(self, name):
        return os.environ.get(name, "")

    def machine(self):
        return platform.system(), platform.machine()

    def python(self):
        return "%d.%d" % sys.version_info[:2], sys.maxsize > 2**32

    def out(self, *cmd):
        """What a program prints, "" when it is missing or fails."""
        exe = shutil.which(cmd[0])
        if not exe:
            return ""
        try:
            done = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    def files(self, folder, pattern):
        return [str(p) for p in Path(folder).glob(pattern)] if folder else []

    def loads(self, dll):
        try:
            ctypes.WinDLL(dll)
        except OSError:
            return False
        return True

    def free_gb(self):
        return shutil.disk_usage(HERE).free / 1e9


def version(text):
    found = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    return tuple(int(n or 0) for n in found.groups()) if found else (0, 0, 0)


def rust_wanted():
    text = (HERE.parent / "shell/Cargo.toml").read_text(encoding="utf-8")
    return version(re.search(r'^rust-version = "([^"]+)"', text, re.M)[1])


def node_ok(have):
    """What the page builder (vite) asks: ^20.19.0 || >=22.12.0."""
    return (have[0] == 20 and have >= (20, 19, 0)) or have >= (22, 12, 0)


def checks(pc):
    """(what, is it there, how to get it) for each need."""
    system, machine = pc.machine()
    yield "Windows on a normal 64-bit PC (x64)", (system, machine) == ("Windows", "AMD64"), "Use an x64 PC"

    have, wide = pc.python()
    yield f"Python {PYTHON}, 64-bit", have == PYTHON and wide, f"winget install Python.Python.{PYTHON}"

    rust = pc.out("rustc", "-vV")
    wanted = rust_wanted()
    ok = version(rust) >= wanted and "host: x86_64-pc-windows-msvc" in rust
    yield (
        f"Rust {wanted[0]}.{wanted[1]} or later (MSVC)",
        ok,
        "winget install Rustlang.Rustup, then: rustup update stable",
    )

    x86 = pc.env("ProgramFiles(x86)")
    find = [str(Path(x86) / "Microsoft Visual Studio/Installer/vswhere.exe"), "-latest", "-products", "*"]
    tools = pc.out(*find, "-requires", VS, "-property", "installationPath")
    fix = "Install Visual Studio Community and tick 'Desktop development with C++': winget install Microsoft.VisualStudio.2022.Community"
    yield "Microsoft's C++ tools (link.exe)", bool(tools), fix

    # Tauri puts the icon and version into the program with rc.exe, and the
    # linker needs the SDK's libraries: llvm-rc alone is not enough here.
    kits = str(Path(x86) / "Windows Kits/10") if x86 else ""
    sdk = pc.files(kits, "bin/*/x64/rc.exe") and pc.files(kits, "Lib/*/um/x64/kernel32.lib")
    yield "Windows SDK (rc.exe and libraries)", bool(sdk), "In the Visual Studio Installer, tick a 'Windows 11 SDK'"

    node = version(pc.out("node", "--version"))
    yield "Node.js 20.19, or 22.12 and later", node_ok(node), "winget install OpenJS.NodeJS.LTS"
    yield "npm", bool(pc.out("npm", "--version")), "It comes with Node.js: install that again"

    runtime = all(pc.loads(dll) for dll in ("msvcp140.dll", "msvcp140_1.dll"))
    yield "Microsoft's Visual C++ runtime, to try the speech engine", runtime, "https://aka.ms/vc14/vc_redist.x64.exe"

    yield f"{FREE_GB} GB free on this drive", pc.free_gb() >= FREE_GB, "Make room, or put the project on another drive"


def main(pc=None):
    missing = 0
    for what, ok, fix in checks(pc or PC()):
        print(f"[{'ok' if ok else 'MISSING'}] {what}" + ("" if ok else f"\n          Get it: {fix}"))
        missing += not ok
        if missing and what.startswith("Windows on"):
            return 1  # the rest says nothing about another kind of computer
    if missing:
        print(f"\n{missing} missing. After installing, open a new PowerShell window and try again.")
    else:
        print(
            "\nThis PC has everything. The build also needs the internet: python.org, pypi.org, npm, crates.io, GitHub."
        )
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
