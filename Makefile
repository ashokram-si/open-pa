# Open PA: one-word entry points. Everything stays inside this folder (.venv, app/build).
PY := .venv/bin/python
CLI := $(PY) -m openpa.cli

.PHONY: app app-debug app-stable app-adhoc forget-signing brain-only open brain doctor demo dmg dmg-check release-parts test test-python test-swift clean help

help:
	@echo "make app         Python brain + OpenPA.app in one go (scripts/install.sh), signed with a"
	@echo "                 stable identity so rebuilds keep macOS permissions (the build says which)"
	@echo "make app-debug   same, with a faster debug build of the app"
	@echo "make app-adhoc   same as make app, ad-hoc signed (permissions drop on each rebuild)"
	@echo "make forget-signing  delete the local signing identity make app created (its own keychain)"
	@echo "make open        open app/build/OpenPA.app"
	@echo "make doctor      check permissions, keys and models, with fixes in plain words"
	@echo "make demo        safe dry run in the terminal with the scripted demo model (no key)"
	@echo "make brain       run the brain on ws://127.0.0.1:8765 (the app starts one by itself)"
	@echo "make dmg         dist/OpenPA.dmg with the brain inside (scripts/build_dmg.sh)"
	@echo "make dmg-check   mount it and prove the app runs its bundled brain (scripts/check_dmg.sh)"
	@echo "make bench-speed end of speech to feedback, first action and written answer, offline (scripts/bench_speed.py)"
	@echo "make bench-report  BENCHMARKS.md from the raw runs in benchmarks/ (scripts/bench_report.py)"
	@echo "make test        Python tests and Swift tests"
	@echo "make test-all    brain, macOS and Windows clients, protocol (clients/MONOREPO.md)"
	@echo "make check-windows  type-check the real Windows backends from any OS (rustup target add x86_64-pc-windows-msvc)"
	@echo "make ci          the merge gate: lint, tests with coverage, Rust, Swift, security (all of it on this Mac)"
	@echo "make fmt         format Python (ruff) and Rust (cargo fmt), and apply safe lint fixes"
	@echo "make clean       remove .venv and build output"

app:
	OPENPA_SIGNING=stable scripts/install.sh

app-debug:
	OPENPA_SIGNING=stable scripts/install.sh --debug

# The old name: make app is stable now (public #831).
app-stable: app

app-adhoc:
	OPENPA_SIGNING=adhoc scripts/install.sh

# Removes only what app/scripts/local-identity.sh made. macOS then asks for
# the permissions again after the next build.
forget-signing:
	-security delete-keychain "$(HOME)/Library/Keychains/openpa-signing.keychain-db"
	rm -f "$(HOME)/Library/Application Support/Open PA/signing-keychain.pass"
	@echo "Removed the local signing identity. The next make app creates a new one, or use make app-adhoc."

brain-only:
	scripts/install.sh --brain

open:
	open app/build/OpenPA.app

$(PY):
	scripts/install.sh --brain

brain: $(PY)
	$(CLI) serve

doctor: $(PY)
	$(CLI) doctor

demo: $(PY)
	$(CLI) run --provider fake:demo --decider local --text "show me a dry run"

dmg:
	scripts/build_dmg.sh

# SHA256SUMS and the parts list for the installers in DIST, Mac or Windows.
DIST ?= dist
release-parts: $(PY)
	$(PY) scripts/release_parts.py "$(DIST)"

dmg-check:
	scripts/check_dmg.sh

test: test-python test-swift

test-python: $(PY)
	$(PY) -m pip install --quiet --disable-pip-version-check -e '.[dev]' 2>/dev/null || uv pip install --quiet --python $(PY) -e '.[dev]'
	$(PY) -m pytest -p no:cacheprovider

test-swift:
	app/scripts/test.sh

clean:
	rm -rf .venv app/build app/.build build/dmg dist

# ---------------------------------------------------------------- monorepo parts (clients/MONOREPO.md)
# These targets never write the installed app's brain path: `make venv` builds
# .venv for tests only.
CLIENTS := clients/Cargo.toml

.PHONY: venv test-all test-app-ui test-brain test-protocol test-gate-parity test-lines-parity test-clients test-windows check-windows test-macos build-clients

# The Windows backends type-check from any OS: `rustup target add
# x86_64-pc-windows-msvc` for the pinned toolchain first (no linker needed).
RUST_TOOLCHAIN := 1.98.1
WINDOWS_TARGET := x86_64-pc-windows-msvc

venv:
	@if [ ! -x $(PY) ]; then if command -v uv >/dev/null 2>&1; then uv venv --quiet --python ">=3.11" .venv; else python3 -m venv .venv; fi; fi
	@if command -v uv >/dev/null 2>&1; then uv pip install --quiet --python $(PY) -e '.[dev]'; else $(PY) -m pip install --quiet --disable-pip-version-check -e '.[dev]'; fi

test-all: test-brain test-macos test-clients test-app-ui

test-brain: venv
	$(PY) -m pytest -p no:cacheprovider

test-protocol: venv
	$(PY) -m pytest -p no:cacheprovider tests/test_protocol_spec.py
	app/scripts/test.sh --filter ProtocolSpecTests
	cargo test --locked --manifest-path $(CLIENTS) -p openpa-client-core --test spec
	cargo test --locked --manifest-path $(CLIENTS) -p openpa-protocol --test spec

# The Rust brain's safety gate against the Python gate's verdicts
# (the Rust brain plan, phase 1): the fixture still matches the Python gate,
# and the Rust gate gives the same verdict on every case.
# Changing the Python gate: regenerate the fixture, run this, and add each
# case it prints where Python is now stricter to
# clients/brain/gate/tests/pending_rust.json with your PR number. Safety
# fixes land in Python first; the entries go when Rust is ported.
test-gate-parity: venv
	$(PY) -m pytest -p no:cacheprovider tests/test_gate_parity_fixture.py
	cargo test --locked --manifest-path $(CLIENTS) -p openpa-gate
	cargo test --locked --release --manifest-path $(CLIENTS) -p openpa-gate --test backtracking

# The Rust brain's line parser against the Python parser, the same way.
test-lines-parity: venv
	$(PY) -m pytest -p no:cacheprovider tests/test_lines_parity_fixture.py
	cargo test --locked --manifest-path $(CLIENTS) -p openpa-pycompat -p openpa-lines

test-clients: venv
	OPENPA_PYTHON=$(abspath $(PY)) cargo test --locked --manifest-path $(CLIENTS)

# The Windows app's pages: installed from the lock file without running any
# package's install script, type-checked and tested. The app's shell is its own
# Cargo workspace: its lock file must still fit its Cargo.toml.
APP_UI := clients/app/ui
test-app-ui:
	npm ci --prefix $(APP_UI) --ignore-scripts --no-audit --no-fund
	npm run --prefix $(APP_UI) typecheck
	npm test --prefix $(APP_UI)
	$(CARGO) metadata --locked --format-version 1 --manifest-path clients/app/shell/Cargo.toml > /dev/null

test-windows:
	cargo test --locked --manifest-path $(CLIENTS) -p openpa-windows

# The toolchain's own cargo and rustc, so a Homebrew Rust earlier on PATH is not used.
check-windows:
	RUSTFLAGS="-D warnings" RUSTC="$$(rustup which --toolchain $(RUST_TOOLCHAIN) rustc)" \
		"$$(rustup which --toolchain $(RUST_TOOLCHAIN) cargo)" check --locked --manifest-path $(CLIENTS) \
		--workspace --all-targets --target $(WINDOWS_TARGET)

test-macos:
	app/scripts/test.sh

build-clients:
	cargo build --locked --release --manifest-path $(CLIENTS)

# ---------------------------------------------------------------- the local gate (CONTRIBUTING.md)
# `make ci` runs every check a Mac can run and stops at the first problem.
# Nothing runs on GitHub. On Windows run pytest and cargo directly, since this
# Makefile uses .venv/bin.
# Tools are pinned and checksum-verified into .tools/ by scripts/ci/tools.sh;
# Rust comes from rustup's pinned toolchain, never a Homebrew cargo on PATH.
TOOLS_BIN := .tools/bin
TPY := .tools/venv/bin
# The pinned toolchain's own folder first on PATH, so cargo, rustc, clippy and
# rustfmt all come from it (a Homebrew Rust on PATH has no Windows std).
TOOLCHAIN_BIN = $(dir $(shell rustup which --toolchain $(RUST_TOOLCHAIN) cargo))
CARGO = PATH="$(TOOLCHAIN_BIN):$$PATH" cargo
# Line coverage of the brain on macOS was 81.11% on 15 Dec 2026; the floor
# sits one point under it. Raise it when coverage goes up, never lower it.
# Linux and Windows skip the macOS-only modules, so they report coverage
# without a floor.
COV_FLOOR := 80.11
ifeq ($(shell uname -s),Darwin)
COV_FAIL_UNDER := $(COV_FLOOR)
else
COV_FAIL_UNDER := 0
endif
# Own temp folder: the shared system one is cleaned up by other pytest runs on
# the same machine, which fails tests at setup.
PYTEST_ARGS := -p no:cacheprovider --basetemp .scratch/pytest-tmp
# These scans only use the standard library. Prefer an existing project
# interpreter, or the python3 on PATH (3.11 or newer).
GATE_PY = $(firstword $(wildcard $(PY)) $(wildcard $(TPY)/python) python3)
LEAK_SCAN = $(GATE_PY) scripts/ci/gate.py leaks

.PHONY: ci tools fmt ci-lint ci-style ci-types ci-schema ci-python ci-coverage ci-recall ci-rust ci-rust-host ci-rust-windows ci-app-ui ci-backtracking ci-licences ci-tools-check ci-swift ci-swift-lint ci-security ci-secrets ci-deps ci-leaks ci-conflicts

ci: ci-lint ci-python ci-recall ci-rust ci-app-ui ci-swift ci-security
	@echo "make ci: PASS"

CI_TOOLS := tools-python tools-gitleaks tools-cargo-deny
.PHONY: $(CI_TOOLS)
tools: $(CI_TOOLS)

$(CI_TOOLS):
	@scripts/ci/tools.sh $(@:tools-%=%)

fmt: tools-python
	$(TPY)/ruff check --fix .
	$(TPY)/ruff format .
	$(CARGO) fmt --manifest-path $(CLIENTS) --all

# Lint: ruff (rules in pyproject.toml), ruff format, cargo fmt; mypy reports only.
ci-lint: ci-style ci-types

ci-style: tools-python venv
	$(TPY)/ruff check .
	$(TPY)/ruff format --check .
	$(CARGO) fmt --manifest-path $(CLIENTS) --all --check

ci-types: tools-python venv
	@n=$$($(TPY)/mypy --python-executable $(PY) 2>&1 | grep -c ': error:' || true); \
		echo "mypy (report only, not a gate yet): $$n error(s) in src/"

# The protocol schema is valid JSON Schema and every example in it validates,
# and the brain's frames match it (tests/test_protocol_spec.py).
ci-schema: venv
	@mkdir -p .scratch  # --basetemp's parent: a fresh checkout has no .scratch yet
	$(PY) -m pytest $(PYTEST_ARGS) tests/test_protocol_spec.py

# SHARD=2/3 runs one part (scripts/ci/shard.py) and keeps its coverage data for
# ci-coverage, which checks the floor over all the parts.
SHARD ?=
ci-python: venv
	@mkdir -p .scratch/coverage  # also --basetemp's parent (.scratch)
ifeq ($(SHARD),)
	$(PY) -m coverage run -m pytest $(PYTEST_ARGS)
	@echo "line coverage (%), floor $(COV_FAIL_UNDER):"
	$(PY) -m coverage report --format=total --fail-under=$(COV_FAIL_UNDER)
else
	files=$$($(PY) scripts/ci/shard.py $(SHARD)) && \
		COVERAGE_FILE=.scratch/coverage/coverage-$(subst /,-of-,$(SHARD)) $(PY) -m coverage run -m pytest $(PYTEST_ARGS) $$files
endif

ci-coverage: venv
	$(PY) -m coverage combine .scratch/coverage/coverage-*-of-*
	@echo "line coverage (%) on macOS, floor $(COV_FLOOR):"
	$(PY) -m coverage report --format=total --fail-under=$(COV_FLOOR)

# Confirm recall: every risky line asks, over-asks no higher than main's
# (tests/e2e_macos/README.md, "Confirm recall").
ci-recall: venv
	$(PY) scripts/confirm_recall.py --check --out .scratch/recall/ci.json

# The deny patterns' timing guard (clients/brain/gate/tests/backtracking.rs):
# BACKTRACKING=full (the default) times every case in full; BACKTRACKING=pr
# runs every case once at the cap and retries only what fails, for a quick look.
BACKTRACKING ?= full

# Clippy with warnings as errors (also for the Windows backends, from macOS),
# then every client test, end to end against the real brain.
ci-rust: ci-rust-windows ci-rust-host

ci-rust-windows:
	@if ! rustup target list --toolchain $(RUST_TOOLCHAIN) --installed | grep -qx $(WINDOWS_TARGET); then \
		echo "missing: rustup target add $(WINDOWS_TARGET) --toolchain $(RUST_TOOLCHAIN)"; exit 1; fi
	$(CARGO) clippy --locked --manifest-path $(CLIENTS) --workspace --all-targets --target $(WINDOWS_TARGET) -- -D warnings

ci-rust-host: venv
	$(CARGO) clippy --locked --manifest-path $(CLIENTS) --workspace --all-targets -- -D warnings
	OPENPA_BACKTRACKING=$(BACKTRACKING) OPENPA_PYTHON=$(abspath $(PY)) $(CARGO) test --locked --manifest-path $(CLIENTS)
	@$(MAKE) --no-print-directory ci-backtracking

# The timing guard alone, release build (debug builds skip it).
ci-backtracking:
	OPENPA_BACKTRACKING=$(BACKTRACKING) $(CARGO) test --locked --release --manifest-path $(CLIENTS) -p openpa-gate --test backtracking

# The Windows app's pages (needs Node.js 22.22 or newer).
ci-app-ui: test-app-ui

# A bare @State attribute fails to build with the macOS 27 SDK under Command
# Line Tools (it is a macro there whose plugin ships only with Xcode, #386).
# Views use @ViewState (app/Sources/*/ViewState.swift) instead. Catches
# @State, @SwiftUI.State and @State<...>; comment lines are skipped.
ci-swift-lint:
	@if grep -rnE '@(SwiftUI\.)?State([^A-Za-z0-9_]|$$)' app/Sources app/Tests | grep -vE '^[^:]+:[0-9]+:[[:space:]]*//'; then \
		echo "bare @State found: use @ViewState instead (#386)"; exit 1; fi

ci-swift: ci-swift-lint
	@if [ "$$(uname -s)" = Darwin ]; then \
		swift build --package-path app && app/scripts/test.sh; \
	else echo "swift: macOS only, skipped on $$(uname -s)"; fi

ci-security: ci-tools-check ci-secrets ci-deps ci-licences ci-leaks ci-conflicts

# Secrets anywhere in the git history (.gitleaksignore lists the reviewed false positives).
ci-secrets: tools-gitleaks
	$(TOOLS_BIN)/gitleaks detect --source . --no-banner --redact --exit-code 1

# Known vulnerabilities: every exact Python pin (pyproject.toml, all platforms
# and extras), the DMG's hashed brain lock, the gate tools' lock; then RustSec
# advisories, licenses and sources (crates.io only) with cargo-deny.
# The ignore on the two calls that cover Pillow: CVE-2026-137940
# (GHSA-rr9w-vmjp-9cg9, ImageMath crash), fixed upstream but in no release yet,
# and Open PA never uses ImageMath (public #2860). Remove together
# with the Pillow bump once a release with the fix ships; `gate.py
# audit-ignores` fails once it does, or once the pin moves with the ignore left.
ci-deps: tools-python tools-cargo-deny
	$(TPY)/python scripts/ci/gate.py pins --out .scratch/ci/pins.txt
	$(TPY)/python scripts/ci/gate.py audit-ignores --pip-audit $(TPY)/pip-audit
	$(TPY)/pip-audit --strict --progress-spinner off --no-deps --disable-pip --ignore-vuln CVE-2026-137940 -r .scratch/ci/pins.txt
	@if [ -f scripts/brain-lock.txt ]; then \
		$(TPY)/pip-audit --strict --progress-spinner off --require-hashes --disable-pip --ignore-vuln CVE-2026-137940 -r scripts/brain-lock.txt; fi
	$(TPY)/pip-audit --strict --progress-spinner off --require-hashes --disable-pip -r scripts/ci/requirements-tools.txt
	PATH="$(TOOLCHAIN_BIN):$$PATH" $(TOOLS_BIN)/cargo-deny --manifest-path $(CLIENTS) --locked check

# The licence of every Python pin, on every platform, from PyPI (the Rust
# crates' licences are cargo-deny's part of ci-deps).
ci-licences:
	$(GATE_PY) scripts/ci/gate.py licences
	$(GATE_PY) scripts/ci/check_notices.py

# Each target installs only the tools it needs (offline).
ci-tools-check:
	@sh scripts/ci/test_tools.sh

ci-leaks:
	$(LEAK_SCAN)

# Merge conflict markers in any tracked text file, docs/ included (stdlib only).
ci-conflicts:
	$(GATE_PY) scripts/ci/gate.py conflicts

# End of speech to feedback, first action and first written answer, offline:
# fake model, fixture audio, a simulated FixtureApp, fixed seed.
# ARGS="--runs 5 --scenario search" for a quick look, ARGS="--replay" for the endpoint only.
.PHONY: bench-speed
bench-speed: venv
	$(PY) scripts/bench_speed.py $(ARGS)

# BENCHMARKS.md, rendered from the raw runs in benchmarks/ (never edit it by hand).
.PHONY: bench-report
bench-report: venv
	$(PY) scripts/bench_report.py

