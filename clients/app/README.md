# Desktop app (Windows)

A Tauri 2 tray app: an ask bar, push to talk, a click-through overlay with the
agent's pointer and drawings, a confirm pill, settings and a first-run guide.
Based on Freefall PR #1706 by sathvik3115 and PR #1979 by sricharan1710 (MIT).

**Status: compiles for Windows and macOS; never run on a real Windows PC.** The
steps for that first run are in [docs/windows-test.md](../../docs/windows-test.md).

| Folder | What it holds |
| --- | --- |
| `core/` | OS-neutral Rust: brain launcher, session bridge, keys, settings, voice. Member of `clients/`. |
| `shell/` | The Tauri shell: windows, tray, commands. Its own Cargo workspace and lock file. |
| `ui/` | Vue 3 pages for the bar, the overlay and the pill. |
| `packaging/` | The installer build for Windows. Unsigned; it never uploads anything. |
| `scripts/` | Stand-in brains for the tests. |

## What it may do

- It works inside the one app you choose. It can't open apps, folders or links yet,
  so open the app first. If you ask for it anyway, it says so.
- It talks only to the brain on this computer (loopback). The pages make no
  network calls and can only use the commands in `shell/capabilities/`.
- Nothing is captured or recorded for a task before you accept who receives it.
  Consent is written only by the disclosure's own button or the confirm pill.
- Provider keys live in Windows Credential Manager. The pages can set, remove
  or check a key, never read it back.
- Turn, time and token limits are the brain's own. The app changes none. It also
  gives up after 150 seconds, not counting the time a confirmation waits for you.
- Drive mode (the real pointer and keyboard) is locked: `DRIVE_VERIFIED` in
  `shell/src/main.rs` becomes true only after it was checked on a real Windows
  desktop. Even then the user must allow it in Settings.
- Apps it never touches: password managers, Open PA itself and the apps you add in
  Settings, Privacy. It refuses every action in them where it would act, their
  windows are black in the picture and their controls are not listed.
- There is no updater. If the user turns it on in Settings, the brain asks GitHub
  once a day at most whether there is a new version. The app shows the address.

## Smart App Control

Windows 11 can refuse programs it does not know. With Smart App Control on, a file [runs only if Microsoft's service trusts it or it is signed](https://learn.microsoft.com/windows/apps/develop/smart-app-control/overview). Open PA is not signed yet, so each unsigned file depends on what that service knows, and we can't tell in advance. Python and onnxruntime are signed.

| Windows refuses | What happens | Who says why |
| --- | --- | --- |
| The installer or `openpa-app.exe` | Open PA does not start: no speech and no typing | Only Windows. We can show nothing |
| Pillow, which reads screenshots | The app opens but its brain can't start: no speech and no typing | The status line: "Windows blocked a part of Open PA", with the file |
| numpy | Speech is off, before the big download. **Typing works.** The voice goes nowhere | Settings, Voice |
| Any other compiled package | Typed tasks work. Programs connected over MCP may not | Nobody yet |

Open PA never asks you to turn this protection off. The cure is a signed release. `tests/test_smart_app_control.py` refuses the same files on any computer; the real thing needs a real PC.

## Develop

```sh
cd clients/app/ui && npm ci --ignore-scripts && npm run build && npm test
cd clients && OPENPA_PYTHON=/path/to/venv/bin/python cargo test --locked -p openpa-app-core
cargo check --locked --manifest-path clients/app/shell/Cargo.toml
```

`--fake` runs the app with stand-in backends: no capture, no input, no stored
keys. On macOS only `--fake` works; the Mac app is the Swift one in `app/`.

## Build on Windows

```powershell
pwsh clients/app/packaging/build-windows.ps1 -Check   # what is missing on this PC
pwsh clients/app/packaging/build-windows.ps1          # the installer, in packaging/dist
```

The first command lists what the PC needs: Python 3.13, Rust, Node.js, Microsoft's C++
tools with the Windows SDK (`rc.exe`; `llvm-rc` alone is not enough, the linker needs
the SDK's libraries), the Visual C++ runtime and 15 GB. PowerShell 7 runs it. The
result is one unsigned `OpenPA-Setup-x64.exe`, the only Windows installer a release
carries, with `SHA256SUMS` and the parts list.

The brain's Python comes from python.org with a pinned SHA-256, its packages from the
hash-locked list. numpy is tried and then left out ([why](../../THIRD_PARTY_NOTICES.md#microsofts-visual-c-runtime-on-windows)).
The Tauri bundler also downloads NSIS and the WebView2 bootstrapper.

## Uninstall

It installs for one user, without an administrator. The uninstaller asks to close a
running Open PA, waits until its brain is gone, and then asks two questions. Both
start at **No**, and a silent uninstall or an update deletes neither:

- your history: `.openpa` in your user folder and the app's settings, including what is needed to undo changes;
- your AI keys in Windows Credential Manager.
