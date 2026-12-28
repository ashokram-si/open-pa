# Third-party notices

Open PA is licensed under [Apache-2.0](LICENSE). It contains the work of other projects, listed here. Their licences still apply to their parts.

Every file taken from another project is listed in [`LICENSES/lifted.txt`](LICENSES/lifted.txt). `scripts/ci/check_notices.py` fails when one of them has no entry on this page.

## Freefall

- Source: https://github.com/walidboulanouar/freefall, commit `39a6b9e3597bed476619f4ab58eea4e576398c03` (2026-12-27)
- Copyright: Copyright (c) 2026 Freefall contributors
- Licence: MIT, full text in [LICENSES/Freefall-MIT.txt](LICENSES/Freefall-MIT.txt)
- Used in: `src/`, `app/`, `clients/`, `protocol/`, `scripts/`, `tests/`, `benchmarks/`, `BENCHMARKS.md` and `Makefile`

Open PA started from these files, then renamed and changed them. The git history starts with the import, so it shows what changed since.

Some bug fixes made after the import are adapted from pull requests to Freefall, under the same licence. Author and pull request numbers in the Freefall repository: Abu Sufian (1101); acontn (3040); Adarsh Singh (1670); akshatkalkhanda (2719, 2721, 2722, 2725, 2852); Ameen Aslam (1206, 1300, 1301, 1302, 1303, 1304, 1350, 1351, 1352, 1353, 1354, 1355, 1356, 1438, 1514, 1515, 1516, 1517, 1518, 1519, 1520, 1521, 1522, 1523, 1524); Anand Shah (2407); BreezeKitten (2355); Chowdeswar Reddy (2188); chris-lee-mc (2676); claudeYang-codex (2584); Connor Gao (1991); Daniel Bogale (3143); Dhanvin Vadlamudi (2336); Dhrish Kumar Suman (2244, 2256, 2266, 2272, 2292); DrinkaiLee (3388); E55BOMB (2304, 2310); Giampaolo Casolla (250, 1723); Haoran Zhang (1892, 1903, 1906, 1909); Hariom paswan (3409); huayao (2146, 2320, 2928); Isnaeni Hidayat (1794); Jason Han (1161, 1298, 1299, 1506, 1623, 1866, 1975, 2041, 2111, 2144, 2151, 2308, 2348, 2655, 2970, 3118, 3178); JaySYU (2205); Jonnalagadda Sai Amarthya (962); Junbin Lu (2824); Komorebi-GZM (2008); Lewis Spruce (1759, 1764, 1769); Lewis Wang (2877); LI JAR (3386); Li Rui (1693, 2177); ljy (2029); Lovely Yeswanth Panchumarthi (1952, 1953); m . durga sai vardhan reddy (2376); MD. Rafi Ferdos (2969); Mnimiy (2441); Mohd Altamish (2944); Monroe Stone (2750, 3427); myx-99 (2804); Nikhilgvd (3421); nitishsingh10 (3125, 3126, 3127, 3139, 3140, 3141); Oakawol (949, 1730, 1840, 1894, 2276, 2284, 2337, 2686, 3029, 3038); Oğuz Utku Aydemir (2636); Paul L (3188); Pengusto (2638, 2640); Pouria Madani Sani (3287, 3298); Prajwal Sinha (261); prashanthgit (1498, 1499); PS Narayanan (3196, 3197, 3198, 3199); Rajeev (2754); Rayhan Robin (2352); Ritik Agarwal (802, 814, 1908, 1938, 1943, 1947, 1972, 2254, 2509); Ronald Baker (1747); Sahill channa (1814, 2866); Saim Shafique (1810, 3030, 3296); sangcodex (2829, 2833, 2835, 2837, 2839, 2844, 3075, 3076, 3179, 3180); Santhosh Balasa (1754); Shravan (1854, 1859, 1863, 1885); SYED Mohammad Rizwan (2713, 2716); THEO BARROS (1728); Theskr142 (2030, 2855); Totsugek1 (1651, 1675, 1755, 1833, 1841, 1842, 1895); utkarshhh2603 (3392); xiaosenhao (1779, 1798, 1800, 3051, 3052); Xman (3364); Xyvara Labs (3415); Yantao Yu (998, 1034, 1614, 1615, 1616); YichengQiao (2400); Yuheng Lu (2949); Zhaoyue Liu (2951); zhpy (2329, 2378); Zonglin Feng (2068, 2690, 2692); 姜廷瑞 (1047, 1049, 2360, 2443, 2529, 2537, 2559, 2565, 2570, 2614, 2619, 2731, 2788, 3220, 3223, 3230, 3243, 3246, 3253, 3276, 3277, 3283, 3295, 3307, 3311, 3328, 3330, 3331).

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

## On-device speech engine

Both apps' brains use the same pinned versions (`local-stt` in `pyproject.toml`) and ship them, except numpy on Windows (below). Each package's licence file is inside its folder in the installed brain.

| Package | Made by | Licence |
|---|---|---|
| [onnxruntime](https://github.com/microsoft/onnxruntime) 1.23.2 | Microsoft Corporation | MIT; its `ThirdPartyNotices.txt` lists what it contains |
| [onnx-asr](https://github.com/istupakov/onnx-asr) 0.13.0 | Ilya Stupakov | MIT |
| [numpy](https://github.com/numpy/numpy) 2.5.5 | NumPy Developers | BSD-3-Clause, with 0BSD, MIT, Zlib and CC0-1.0 parts and OpenBLAS (BSD-3-Clause) |
| [protobuf](https://github.com/protocolbuffers/protobuf) 7.37.0 | Google | BSD-3-Clause |
| [flatbuffers](https://github.com/google/flatbuffers) 26.12.11 | Google | Apache-2.0 |
| [sympy](https://github.com/sympy/sympy) 1.14.0, [mpmath](https://github.com/mpmath/mpmath) 1.3.0 | SymPy Development Team; Fredrik Johansson and contributors | BSD-3-Clause |
| [coloredlogs](https://github.com/xolox/python-coloredlogs) 15.0.1, [humanfriendly](https://github.com/xolox/python-humanfriendly) 10.1 | Peter Odding | MIT |
| [packaging](https://github.com/pypa/packaging) 26.4 | Donald Stufft and contributors | Apache-2.0 or BSD-2-Clause |

### The Python inside the Mac app

The Mac app carries CPython 3.13 from [python-build-standalone](https://github.com/astral-sh/python-build-standalone) (release 20261124). These libraries are built into it. The app ships each text below in its `Licences` folder; macOS itself provides zlib, libedit and ncurses.

| Part | Made by | Licence |
|---|---|---|
| [CPython](https://github.com/python/cpython) | Python Software Foundation | [PSF-2.0](LICENSES/python-runtime/cpython.txt) |
| [OpenSSL](https://github.com/openssl/openssl) 3.5.9 | The OpenSSL Project Authors | [Apache-2.0](LICENSES/python-runtime/openssl-3.txt) |
| [SQLite](https://sqlite.org) 3.54.1 | D. Richard Hipp and others | [Public domain](LICENSES/python-runtime/sqlite.txt) |
| [Expat](https://github.com/libexpat/libexpat) 2.11.0 | Thai Open Source Software Center Ltd, Clark Cooper, Expat maintainers | [MIT](LICENSES/python-runtime/expat.txt) |
| [libffi](https://github.com/libffi/libffi) 3.8.1 | Anthony Green, Red Hat, Inc and others | [MIT](LICENSES/python-runtime/libffi.txt) |
| [mpdecimal](https://www.bytereef.org/mpdecimal/) 4.0.0 | Stefan Krah | [BSD-2-Clause](LICENSES/python-runtime/mpdecimal.txt) |
| [bzip2](https://sourceware.org/bzip2/) 1.0.8 | Julian R Seward | [bzip2-1.0.6](LICENSES/python-runtime/bzip2.txt) |
| [XZ Utils](https://github.com/tukaani-project/xz) 5.8.4 (liblzma) | The XZ Utils authors | [0BSD](LICENSES/python-runtime/liblzma.txt) |

The brain also uses [PyObjC](https://github.com/ronaldoussoren/pyobjc) 13.1 by Ronald Oussoren and others ([MIT](LICENSES/python-runtime/pyobjc.txt)), whose packages carry no licence file of their own.

### Microsoft's Visual C++ runtime on Windows

Microsoft allows [passing these files on](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) only to licensed Visual Studio users, under the Visual Studio licence terms. Three places need them, and each is handled apart:

| Files | Needed by | What Open PA does |
|---|---|---|
| `vcruntime140.dll`, `vcruntime140_1.dll` | Python | Ships them inside python.org's embeddable Python, unchanged. [Python's documentation](https://docs.python.org/3.13/using/windows.html#the-embeddable-package) offers that package for use in another program's installer. Its `LICENSE.txt` ("Additional Conditions for this Windows binary build") allows passing it on if the notices stay, nothing suggests Microsoft made or endorses the program, it goes only to Windows, and the program is not harmful. The installer shows that text before you accept, and it stays in `brain\python\LICENSE.txt` |
| A renamed copy of `msvcp140.dll` | numpy, whose Windows wheel carries it | Does not ship it: numpy's licence file does not mention this Microsoft file, so nothing says we may pass it on. The first speech model you download also gets numpy's own wheel from PyPI, checked against a fixed SHA-256 |
| `msvcp140.dll`, `msvcp140_1.dll` | onnxruntime | Does not ship them. If the PC lacks them the app names Microsoft's own [download](https://aka.ms/vc14/vc_redist.x64.exe) |

This is our reading of the published terms, not legal advice.

## Packages fetched at build time

Python packages are pinned in `scripts/brain-lock.txt` and `scripts/brain-lock-windows.txt`, Rust crates in `clients/Cargo.lock` and `clients/app/shell/Cargo.lock`, and npm packages in `clients/app/ui/package-lock.json`. They are not copied into this repository. Each keeps its own licence.

Two of the npm packages draw the movement in the Windows app and in the overview window of both apps. **Three.js** (the orb and the paper roll) is MIT. **GSAP** (everything else that moves) is free to use, but it is **not open source**: it has [its own licence](https://gsap.com/community/standard-license/), which Open PA's Apache-2.0 licence does not replace. To build the app without it, replace `clients/app/ui/src/motion/` and `clients/app/ui/src/overview/`. In the Mac app both are, with **Vue** (MIT), inside the one file `app/Resources/overview.html`; nothing else there uses them.

The Windows app ships their licence texts in `APP_LICENCES.txt`, which `scripts/app_licences.py` collects when the app is built. A few packages include no licence file; `LICENSES/no-text.txt` lists them, and the build adds the text of the licence each one names.
