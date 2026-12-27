"""The MSI build's remapping flags are temporary, even when Cargo fails."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_check_msi import pe

REPO = Path(__file__).resolve().parents[1]
SCRIPT = Path("clients/windows/packaging/build-msi.ps1")
# build-msi.ps1 runs this on the client it built, so the fake checkout needs it.
CHECK_MSI = Path("scripts/ci/check_msi.py")


def test_a_folder_with_a_space_is_one_flag():
    """freefall 797: cargo splits RUSTFLAGS at spaces, so C:\\My Work\\open-pa broke the build.
    The encoded form is split only at the character 0x1f."""
    text = (REPO / SCRIPT).read_text(encoding="utf-8")
    assert "$env:RUSTFLAGS = " not in text
    assert re.search(r"\$env:CARGO_ENCODED_RUSTFLAGS = @\([^)]*\) -join \[string\]\[char\]0x1f", text, re.S)
    assert "$env:CARGO_ENCODED_RUSTFLAGS = $PreviousRustFlags" in text


@pytest.mark.skipif(sys.platform != "win32" and not shutil.which("pwsh"), reason="needs PowerShell")
@pytest.mark.parametrize("original", [None, "-C debuginfo=2"])
@pytest.mark.parametrize("outcome", ["success", "failure", "throw"])
def test_msi_restores_rustflags(tmp_path, original, outcome):
    script = tmp_path / SCRIPT
    script.parent.mkdir(parents=True)
    shutil.copyfile(REPO / SCRIPT, script)
    (tmp_path / CHECK_MSI).parent.mkdir(parents=True)
    shutil.copyfile(REPO / CHECK_MSI, tmp_path / CHECK_MSI)
    client = tmp_path / "clients/target/release/openpa-windows.exe"
    client.parent.mkdir(parents=True)
    client.write_bytes(pe(["KERNEL32.dll"]))  # a client the import check passes
    env = dict(os.environ, CARGO_OUTCOME=outcome)
    if original is None:
        env.pop("CARGO_ENCODED_RUSTFLAGS", None)
    else:
        env["CARGO_ENCODED_RUSTFLAGS"] = original

    command = r"""
    $ErrorActionPreference = 'Stop'
    $before = $env:CARGO_ENCODED_RUSTFLAGS
    function cargo {
        $global:observed = $env:CARGO_ENCODED_RUSTFLAGS
        if ($env:CARGO_OUTCOME -eq 'throw') { throw 'cannot start cargo' }
        $global:LASTEXITCODE = if ($env:CARGO_OUTCOME -eq 'failure') { 1 } else { 0 }
        $exe = Join-Path (Get-Location) 'clients\target\release\openpa-windows.exe'
        @{ reason = 'compiler-artifact'; target = @{ name = 'openpa-windows' }; executable = $exe } |
            ConvertTo-Json -Compress
    }
    function Invoke-WebRequest { throw 'stopped before download' }
    $expected = @{ success = 'stopped before download'; failure = 'cargo build failed'; throw = 'cannot start cargo' }
    try {
        & .\clients\windows\packaging\build-msi.ps1 -PythonUrl offline -PythonSha256 ('0' * 64)
    } catch {
        if ($_.Exception.Message -ne $expected[$env:CARGO_OUTCOME]) { throw }
        if ($observed -notlike '*--remap-path-prefix=*=openpa*--remap-path-prefix=*=cargo*') {
            throw 'missing remapping flags'
        }
        if ($before -cne $env:CARGO_ENCODED_RUSTFLAGS) { throw 'RUSTFLAGS changed' }
        exit 0
    }
    exit 1
    """
    subprocess.run(
        [shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        cwd=tmp_path,
        env=env,
        timeout=30,
        check=True,
    )
