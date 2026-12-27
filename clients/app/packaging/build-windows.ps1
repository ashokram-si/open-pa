#requires -Version 7
<#
.SYNOPSIS
  Build the Open PA installer for Windows: OpenPA-Setup-x64.exe, with checksum and parts list.

.DESCRIPTION
  First checks that this PC has everything (preflight.py) and stops with what
  to install if not. Then it builds, on this PC only. It never uploads, signs
  or installs anything.

.EXAMPLE
  pwsh clients/app/packaging/build-windows.ps1 -Check
  Only the check list. Changes nothing.

.EXAMPLE
  pwsh clients/app/packaging/build-windows.ps1
  Checks, then builds into clients\app\packaging\dist.
#>
param(
  [string] $HostPython = "python",
  [switch] $Check,
  [switch] $NoBrain
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$Here = $PSScriptRoot
$Root = (Resolve-Path -LiteralPath (Join-Path $Here "..\..\..")).Path
$App = Join-Path $Root "clients\app"

Write-Host "1/6 what this PC needs"
# The Microsoft Store puts a "python" on PATH that only opens the Store.
$Runs = $false
if (Get-Command $HostPython -ErrorAction SilentlyContinue) {
  & $HostPython -c "print()" *> $null
  $Runs = $LASTEXITCODE -eq 0
}
if (-not $Runs) { throw "Python does not run. Get it: winget install Python.Python.3.13, then open a new PowerShell window" }
& $HostPython -I (Join-Path $Here "preflight.py")
if ($LASTEXITCODE -ne 0) { throw "something is missing (see above); nothing was built" }
if ($Check) { return }

Write-Host "2/6 pages"
Push-Location (Join-Path $App "ui")
try {
  npm ci --ignore-scripts
  if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
  npm run build
  if ($LASTEXITCODE -ne 0) { throw "ui build failed" }
} finally { Pop-Location }

$Config = @()
if ($NoBrain) {
  Write-Host "3/6 brain: skipped (-NoBrain)"
  if (Test-Path -LiteralPath (Join-Path $Here "stage")) { Remove-Item -LiteralPath (Join-Path $Here "stage") -Recurse -Force }
} else {
  Write-Host "3/6 brain"
  & (Join-Path $Here "stage-brain-windows.ps1") -HostPython $HostPython
  if ($LASTEXITCODE -ne 0) { throw "staging the brain failed" }
  # Licence texts of the Rust and npm packages in this build. It stops the
  # build when a new package names no licence or ships no text.
  & $HostPython (Join-Path $Root "scripts\app_licences.py") --out (Join-Path $Here "stage\APP_LICENCES.txt")
  if ($LASTEXITCODE -ne 0) { throw "collecting licence texts failed" }
  $Config = @("--config", "tauri.bundle.conf.json")
}

Write-Host "4/6 installer"
# No build-machine paths in the program, as build-msi.ps1. The encoded form
# keeps a folder with a space in its name whole.
$CargoHome = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $HOME ".cargo" }
$Target = Join-Path $Here "out\target"
$Before = @{ Flags = $env:CARGO_ENCODED_RUSTFLAGS; Target = $env:CARGO_TARGET_DIR }
$env:CARGO_ENCODED_RUSTFLAGS = @("--remap-path-prefix=$Root=openpa", "--remap-path-prefix=$CargoHome=cargo") -join [char] 0x1f
$env:CARGO_TARGET_DIR = $Target
$Bundle = Join-Path $Target "release\bundle"
if (Test-Path -LiteralPath $Bundle) { Remove-Item -LiteralPath $Bundle -Recurse -Force } # no installer of an earlier build
Push-Location (Join-Path $App "shell")
try {
  & (Join-Path $App "ui\node_modules\.bin\tauri.cmd") build @Config --bundles nsis -- --locked
  if ($LASTEXITCODE -ne 0) { throw "tauri build failed" }
} finally {
  Pop-Location
  $env:CARGO_ENCODED_RUSTFLAGS = $Before.Flags
  $env:CARGO_TARGET_DIR = $Before.Target
}

Write-Host "5/6 the program starts on a PC without Microsoft's C++ runtime"
& $HostPython -I (Join-Path $Root "scripts\ci\check_msi.py") imports (Join-Path $Target "release\openpa-app.exe")
if ($LASTEXITCODE -ne 0) { throw "the app needs a Visual C++ runtime file (see above)" }

Write-Host "6/6 checksum and parts list"
$Dist = Join-Path $Here "dist"
if (Test-Path -LiteralPath $Dist) { Remove-Item -LiteralPath $Dist -Recurse -Force }
$Files = @(Get-ChildItem -LiteralPath $Bundle -Recurse -File -Filter "*.exe" | ForEach-Object { $_.FullName })
if ($Files.Count -ne 1) { throw "expected one installer, found $($Files.Count)" }
New-Item -ItemType Directory -Path $Dist | Out-Null
# The one name a release takes (scripts/ci/release_files.py), whatever Tauri calls it.
Copy-Item -LiteralPath $Files[0] -Destination (Join-Path $Dist "OpenPA-Setup-x64.exe")
# SHA256SUMS and the parts list: the same command as for the Mac app.
& $HostPython -I (Join-Path $Root "scripts\release_parts.py") $Dist
if ($LASTEXITCODE -ne 0) { throw "the parts list failed" }
Write-Host "built (not signed, not published): $Dist"
