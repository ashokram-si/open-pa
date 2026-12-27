# Contributing

Thanks for helping. Open PA is not released yet and changes quickly, so for anything bigger than a small fix, [open an issue](https://github.com/ashokram-si/open-pa/issues/new/choose) first and say what you plan.

Found a security problem? Follow [SECURITY.md](SECURITY.md), not a public issue.

## Set up

You need Python 3.12 and, for the parts you change, [rustup](https://rustup.rs) (Mac and Windows clients) and Xcode or its Command Line Tools (Mac app). Everything installs inside the folder you cloned.

**Mac**

```bash
make venv
make demo
```

`make demo` runs the scripted model: no key, and nothing is clicked or typed.

**Windows** (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Test

| You changed | On a Mac | On Windows |
|---|---|---|
| Python (`src/`, `tests/`) | `make test-brain` | `.\.venv\Scripts\python.exe -m pytest` |
| Rust (`clients/`) | `make ci-rust` | `cargo +1.98.1 test --locked --manifest-path clients/Cargo.toml` |
| Windows app pages (`clients/app/ui/`) | `make ci-app-ui` | `npm ci --ignore-scripts`, `npm run typecheck`, `npm test` in that folder (Node.js) |
| Swift (`app/`) | `make ci-swift` | Needs a Mac |
| Dependencies | `make ci-security` | Needs a Mac |

On a Mac, `make fmt` formats the code and `make ci` runs all of it. `make ci-rust` needs the pinned Rust once:

```bash
rustup toolchain install 1.98.1 --component clippy,rustfmt --target x86_64-pc-windows-msvc
```

The full Python suite takes a while. While you work, run the one file you need: `.venv/bin/python -m pytest tests/test_gate_floor.py`.

Tests must stay offline: fake model, made-up screens, no real keys, mouse or keyboard. A test that cannot pass on Windows yet is skipped by name, with the reason, in `tests/conftest.py`.

## Open a pull request

1. Branch from `main`, keep to one topic, and open the pull request into `main`.
2. Fill in the template: what changed, why, and how you checked it.
3. **If AI helped, say so in the description**: which tool, and what it did. AI help is welcome. You are still responsible for every line, so read it before you send it.
4. Run the checks yourself, `make ci` on a Mac or the commands above on Windows, and paste the result. Nothing runs on GitHub, so say which system you could not test on. A maintainer runs them again before merging.

Changes to what the assistant may do without asking get the closest review. Explain what could go wrong, and add a test for it.

By contributing, you agree that your work is licensed under [Apache 2.0](LICENSE). Code copied from another project needs its licence text in `LICENSES/`, a line in [`LICENSES/lifted.txt`](LICENSES/lifted.txt) and an entry in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
