# Open PA client for Windows

Rust workspace: `core` (shared, OS-neutral) and `windows`. The macOS
client is the Swift package in `app/` (moving to `clients/macos/`). Layout,
technology choice and first tasks: `MONOREPO.md`.

```
make test-clients       # every Rust test, plus end-to-end runs against the real brain with the fake model
make test-windows       # Windows crate only
make check-windows      # type-check the real Windows backends from any OS (needs the msvc target in rustup)
make build-clients      # release binaries
```

The Windows client's real backends, its fixture app, end-to-end test and MSI
packaging: `windows/README.md`.

Every test runs on any OS: the OS seams (`core/src/backend.rs`: capture,
accessibility, input, process identity) have fakes (`core/src/fakes.rs`) that
never capture the real screen or touch the real pointer or keyboard. The
end-to-end tests start the brain with the scripted fake model
(`scripts/fake_brain.py`, loopback only, no key) when `OPENPA_PYTHON` points
at a Python with the brain installed; `make test-clients` sets it.

Try a client against a local brain, with the fakes:

```
cargo run --manifest-path clients/Cargo.toml -p openpa-windows -- --fake --text "show me a dry run"
```

Modes: dry-run (the default), background (needs `--private`: it acts only on
the bound app), guide (explain, point and draw; the client refuses every
acting command itself) and drive (needs the app's consent flow, so the
headless binaries refuse it).

During a Background task the clients normally capture about once a second.
After a successful click, keystroke or accessibility action they check for
the result after about 250 ms. For actions in quick succession, they allow
about 500 ms for the last change to appear while continuing to listen for
commands and stops.

## How a run behaves

`--text` and `--private` are taken once per run; given twice, the run stops
with an error instead of dropping the first one. For several tasks, put them
in one `--text` as a numbered list, one task per line.

Hosted services (public #1250): the brain the Windows client
starts by itself keeps the shell's keys but runs with `serve
--only-named-hosted`, so the safety check and speech-to-text use a hosted
model only when you named one (`decider` / `stt` in the config file,
`OPENPA_DECIDER` / `OPENPA_STT`, `--decider` / `--stt`). The
client prints at the start of every run which hosted services the brain sends
the screen, text or audio to, from its `session.created`; a job an older brain
does not report is printed as "an unknown service". `openpa-brain.cmd` run by hand
does not add the flag.

Consent before the first frame: a run without `--text` connects, prints
"connected, no screen sent" and exits. It sends no frame, and the client
builds no screen or input backend for it.
A real run with `--text` names those hosted services, and the brain itself
when `--brain` is on another machine, then waits for Enter before its first
frame (`--yes` accepts without asking; no terminal and no `--yes` sends no
frame). A brain this run did not start could be any program, so it is asked
about at every run, and `--yes` does not cover it: `--yes --allow-other-brain`
does, for one you started yourself. What is shared and how to stop is printed after the yes. The yes is
kept per recipient in `~/.openpa/client-consent.json`
(`%USERPROFILE%\.openpa` on Windows), and a run that names a service not
accepted yet asks again, as the Mac app's disclosure does. `--fake` runs send
the fixture frame and do not ask.

Owner proof: the Windows client gives the brain it starts a fresh 32-byte
token on the brain's stdin (`serve --owner-token-stdin`), also for the Start
menu entry (`openpa.cmd` runs `openpa-windows --ask`). A start script of your
own can use `OPENPA_OWNER_TOKEN` for the brain and the client, with
`OPENPA_OWNER_BRAIN` naming that brain's URL; other programs of the same user
can read it there (freefall 2275). The client proves the token
with HMAC-SHA256 over a fresh nonce in `session.create` and stops with "brain
not verified" before any frame unless the brain proves it back in
`session.created` (the Mac app's handshake, `core/src/owner.rs`). A brain the
launch did not start is used but named: "brain not verified: this launch did
not start the brain". The Windows client starts its brain on the next free
port when another program (not an Open PA brain) holds the asked one.
`OPENPA_OWNER_BRAIN` names the brain the token is for, so a token in the
environment is never offered to a brain at another address. Until the proof
matches, the client acts on nothing the brain sends. A brain started with a
token serves only the Open PA that started it, so a second launch while it
runs (a second Start menu entry or terminal run) is refused: the
client says another Open PA is running and to close it first, and exits 3.

Dependencies are pinned exactly in `Cargo.toml` and fixed with checksums in
`Cargo.lock`; build with `--locked`. Add one only pinned, with a reason.
