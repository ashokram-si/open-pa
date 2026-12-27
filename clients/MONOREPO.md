# Open PA repository layout and the Windows client

Open PA has one brain and one client per OS. The brain (Python) plans. Each
client captures the screen, reads accessibility, and acts. They speak one
protocol, written down in `protocol/` and checked against every
implementation by tests.

## Layout

```
src/openpa/          Python brain
tests/                     brain tests
app/                       macOS client (Swift app, headless client, FixtureApp)
clients/
  protocol/                Rust: the wire contract (events, envelope, payloads) for clients and the Rust brain
  core/                    Rust: session, safety, privacy, fakes (OS-neutral); re-exports protocol
  brain/pycompat/          Rust brain: how Python's str and re read text (generated tables, pattern translator)
  brain/gate/              Rust brain, phase 1: the safety gate's deny and key-combination rules
  brain/lines/             Rust brain, phase 2a: the command line grammar, key names and draw lines
  windows/                 Rust: Windows backends and the openpa-windows binary
  scripts/fake_brain.py    the real brain with the scripted fake model, for client tests
  Cargo.toml, Cargo.lock   Rust workspace, every dependency pinned
protocol/
  openpa-protocol.v1.json   the protocol as JSON Schema (2020-12)
  README.md
pyproject.toml             builds the brain
Makefile                   one target per part
```

The brain and the macOS client will later move to `brain/` and
`clients/macos/`.

## Build and test

| Part | Build | Test |
|---|---|---|
| Brain | `make venv` | `make test-brain` |
| macOS client | `make app` | `make test-macos` |
| Windows client | `make build-clients` | `make test-windows`; `make check-windows` type-checks the real backends from any OS |
| All Rust clients | | `make test-clients` (adds end-to-end runs against the real brain with the fake model) |
| Windows app pages | | `make test-app-ui` (npm without install scripts, type-check, tests, the shell's lock file) |
| Protocol | | `make test-protocol` (the spec against the brain, the Swift client and the Rust clients) |
| Everything | | `make test-all` |

Every client test runs on any OS. The OS seams (capture, accessibility,
input, process identity) have fakes that never
capture the real screen or touch the real pointer or keyboard.

Try a client against a local brain with the fakes:

```
make brain        # terminal 1: ws://127.0.0.1:8765/v1/session
cargo run --manifest-path clients/Cargo.toml -p openpa-windows -- --fake --text "show me a dry run"
```

## Why Rust for Windows

- It is strong for capture (Windows.Graphics.Capture for a monitor or one
  window), for reading the target app's accessibility tree only (UI
  Automation), and for acting without taking the user's pointer.
- Every dependency stays pinned exactly: `=x.y.z` in Cargo.toml, checksums in
  Cargo.lock, `--locked` everywhere.
- All client logic is tested with fakes on any OS.
- A client that posts input benefits from memory safety.

The brain stays Python and ships inside each installer.

## Rules every client keeps

- Dry-run is the default mode: plan every event, post nothing. Guide mode
  explains, points and draws; the client refuses every acting command itself.
- Full-screen capture is the default. Private mode binds the session to one
  app instance (pid plus process start time) and fails closed: no window
  means no frame, and a frame from anything else, or after the process exits
  or its pid is reused, stops capture for good.
- Accessibility reads only the bound target. Secure text fields and
  everything under them are never read or listed. Another app's name never
  goes to the brain.
- Esc twice stops everything. A client without UI denies every confirmation.
- Guide mode never acts: the client refuses every input-posting line itself.
- `session.create` names the client's `platform` (macos, windows, linux), so
  the brain plans ctrl shortcuts on Windows and Linux.
- The brain listens on loopback only.

## Help wanted: first tasks

Windows: all six steps below are built (`clients/windows/README.md`). The
Windows API code type-checks from any OS (`make check-windows`) and
needs a Windows PC to run; reports from real Windows machines are welcome.

Windows, in order:

1. Process identity (OpenProcess plus GetProcessTimes) and the top-level
   window list (visible, not cloaked).
2. Capture with Windows.Graphics.Capture: a monitor for full screen, one item
   per target window for Private mode, D3D11 readback, JPEG.
3. Accessibility with UI Automation on the target's windows, one cache
   request, then `uia::to_ax`.
4. Act without the pointer: InvokePattern, ValuePattern, SetFocus.
5. Drive mode only: `keys::records` to SendInput, refused while the user holds
   a modifier; low-level hooks for Esc twice and user takeover.
6. A Win32 fixture app with an end-to-end test, then an MSI with the brain.

## Credit

The Windows key and pointer mapping (`clients/windows/src/keys.rs`) is ported
from the Windows port in the aievolutionpl/Voice-control-agent fork
(`src/freefall/act/windows.py`, MIT,
https://github.com/aievolutionpl/Voice-control-agent/blob/main/LICENSE).
