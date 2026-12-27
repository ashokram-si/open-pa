# Third-party notices

Open PA is licensed under [Apache-2.0](LICENSE). It contains the work of other projects, listed here. Their licences still apply to their parts.

Every file taken from another project is listed in [`LICENSES/lifted.txt`](LICENSES/lifted.txt). `scripts/ci/check_notices.py` fails when one of them has no entry on this page.

## Freefall

- Source: https://github.com/walidboulanouar/freefall, commit `39a6b9e3597bed476619f4ab58eea4e576398c03` (2026-12-27)
- Copyright: Copyright (c) 2026 Freefall contributors
- Licence: MIT, full text in [LICENSES/Freefall-MIT.txt](LICENSES/Freefall-MIT.txt)
- Used in: `src/`, `app/`, `clients/`, `protocol/`, `scripts/`, `tests/`, `benchmarks/`, `BENCHMARKS.md` and `Makefile`

Open PA started from these files, then renamed and changed them. The git history starts with the import, so it shows what changed since.

Comments such as "public #831" refer to issues and pull requests in the Freefall repository, not in Open PA's.

## Freefall pull requests #1706 and #1979

- Source: https://github.com/walidboulanouar/freefall/pull/1706 by sathvik3115 and https://github.com/walidboulanouar/freefall/pull/1979 by sricharan1710, not merged there
- Copyright: Copyright (c) 2026 their authors and the Freefall contributors
- Licence: MIT, the same text as [LICENSES/Freefall-MIT.txt](LICENSES/Freefall-MIT.txt)
- Used in: `clients/app/` (the Windows desktop app), `clients/core/src/ui.rs` and `clients/core/tests/ui_fake.rs`

Smaller parts of them are in `clients/core/src/runner.rs`, `clients/core/src/session.rs`, `src/openpa/cli.py` and `src/openpa/providers/chatgpt.py`.

## Freefall pull request #2758

- Source: https://github.com/walidboulanouar/freefall/pull/2758 by Rajkumar2002-Rk, `tests/bench/injection/`, commit `0b2ee4941bb3efd725fbb904b4f5bb6c45dfac90`, not merged there
- Copyright: Copyright (c) 2026 its author and the Freefall contributors
- Licence: MIT, the same text as [LICENSES/Freefall-MIT.txt](LICENSES/Freefall-MIT.txt)
- Used in: `tests/hostile_set.py` (screens drawn with an order on them, and the ideas of six of the screens), rewritten for Open PA

## Voice-control-agent (a fork of Freefall)

- Source: https://github.com/aievolutionpl/Voice-control-agent, file `src/freefall/act/windows.py`
- Copyright: Copyright (c) 2026 Freefall contributors
- Licence: MIT, the same text as [LICENSES/Freefall-MIT.txt](LICENSES/Freefall-MIT.txt)
- Used in: `clients/windows/src/keys.rs` (virtual-key table, extended keys, pointer mapping, Unicode typing, wheel range check)

## OpenJarvis

- Source: https://github.com/open-jarvis/OpenJarvis, commit `d5ec4b29e72056fb3f965e0697651de50f9911b4`, file `src/openjarvis/core/config.py`
- Copyright: Copyright 2025 The OpenJarvis Authors
- Licence: Apache-2.0, full text in [LICENSES/OpenJarvis-Apache-2.0.txt](LICENSES/OpenJarvis-Apache-2.0.txt)
- Used in: `src/openpa/ollama.py` (reading this computer's memory, and how much of it a model may take)

Changed: other systems and graphics cards left out, no PowerShell on Windows, our own list of models.

## Open Ultron

- Source: https://github.com/codeWithNitish01/OpenUltron, commit `f412cac82da8606dc847585bc82100722e0edec4`, file `src/ultron/first_run.py`
- Copyright: Ultron (Open Ultron) Copyright 2026 Nitish (https://github.com/codeWithNitish01); it is a derivative of OpenJarvis, Copyright 2025 The OpenJarvis Authors
- Licence: Apache-2.0, the same text as [LICENSES/OpenJarvis-Apache-2.0.txt](LICENSES/OpenJarvis-Apache-2.0.txt)
- Used in: `src/openpa/ollama.py` (listing Ollama's models and downloading one with progress)

Changed: async with cancel, this computer only, cloud models left out, and a download needs the user's yes to its size.

## Unicode Character Database

- Source: https://www.unicode.org/Public/15.1.0/ucd/, read through Python 3.13's `unicodedata`
- Copyright: Copyright © 1991-2026 Unicode, Inc.
- Licence: Unicode-3.0, full text in [LICENSES/Unicode-3.0.txt](LICENSES/Unicode-3.0.txt)
- Used in: `clients/brain/pycompat/src/pyclass.rs` (character tables)

## Dexter

- Source: https://github.com/Steelman-Labs/dexter, `StepPlayer` in `src/interfaces/vla_client/session.py`, checked at commit `5a22b339994bf4da106f709d2dfdc27c900ce743`
- Copyright: Copyright Steelman Labs and the Dexter contributors (the repository names no holder)
- Licence: Apache-2.0, full text in [LICENSES/Dexter-Apache-2.0.txt](LICENSES/Dexter-Apache-2.0.txt)
- Used in: `src/openpa/point/dexter.py` (request pacing in `_Steps`)

Freefall ported this part to Python and changed it. Open PA uses it only when a user connects their own Dexter server.

## NOCA

- Source: https://github.com/NVIDIA/NOCA, `agent/src/noca_agent/mcp_authorization_store.py` and `executor.py`, commit `0807956d52a0da2664259973ceb5d1e9122dd00f`
- Copyright: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
- Licence: Apache-2.0, full text in [LICENSES/NOCA-Apache-2.0.txt](LICENSES/NOCA-Apache-2.0.txt)
- Used in: `src/openpa/undo/approval.py` (an approval tied to one exact action) and `src/openpa/undo/classify.py` (unknown actions count as changing something), both rewritten for Open PA

## Speech models

Not in this repository and not in the app. A model is downloaded from its publisher only when a user picks it, and its SHA-256 is checked (`src/openpa/audio/local_speech.py`). `openpa speech-model install` shows the size and the licence first.

| Setting | Model | Made by | ONNX files | Licence | Size |
|---|---|---|---|---|---|
| `parakeet:v3` | [parakeet-tdt-0.6b-v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) | NVIDIA | [istupakov/parakeet-tdt-0.6b-v3-onnx](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx) (converted, int8) | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) | 670 MB |
| `canary:180m-flash` | [canary-180m-flash](https://huggingface.co/nvidia/canary-180m-flash) | NVIDIA | [istupakov/canary-180m-flash-onnx](https://huggingface.co/istupakov/canary-180m-flash-onnx) (converted) | CC-BY-4.0 | 582 MB |
| `whisper:small` | [whisper-small](https://huggingface.co/openai/whisper-small) | OpenAI | [onnx-community/whisper-small](https://huggingface.co/onnx-community/whisper-small) (converted) | Apache-2.0 | 250 MB |
| `whisper:turbo` | [whisper-large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) | OpenAI | [onnx-community/whisper-large-v3-turbo](https://huggingface.co/onnx-community/whisper-large-v3-turbo) (converted) | MIT | 1086 MB |

The licence is the one its maker gives the model. The two `onnx-community` repositories do not name one of their own. macOS dictation is part of macOS and is not listed here.

## Packages fetched at build time

Python packages are pinned in `scripts/brain-lock.txt` and `scripts/brain-lock-windows.txt`, Rust crates in `clients/Cargo.lock` and `clients/app/shell/Cargo.lock`, and npm packages in `clients/app/ui/package-lock.json`. They are not copied into this repository. Each keeps its own licence.

The Windows app ships their licence texts in `APP_LICENCES.txt`, which `scripts/app_licences.py` collects when the app is built. A few packages include no licence file; `LICENSES/no-text.txt` lists them, and the build adds the text of the licence each one names.
