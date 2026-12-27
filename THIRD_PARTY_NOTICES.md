# Third-party notices

Open PA is licensed under [Apache-2.0](LICENSE). It contains the work of other projects, listed here. Their licences still apply to their parts.

Every file taken from another project is listed in [`LICENSES/lifted.txt`](LICENSES/lifted.txt). `scripts/ci/check_notices.py` fails when one of them has no entry on this page.

## Freefall

- Source: https://github.com/walidboulanouar/freefall, commit `39a6b9e3597bed476619f4ab58eea4e576398c03` (2026-12-27)
- Copyright: Copyright (c) 2026 Freefall contributors
- Licence: MIT, full text in [LICENSES/Freefall-MIT.txt](LICENSES/Freefall-MIT.txt)
- Used in: `src/`, `app/`, `clients/`, `protocol/`, `scripts/`, `tests/`, `benchmarks/`, `BENCHMARKS.md` and `Makefile`

Open PA started from these files, then renamed and changed them. The git history starts with the import, so it shows what changed since.

Some bug fixes made after the import are adapted from pull requests to Freefall, under the same licence. Author and pull request numbers in the Freefall repository: Abu Sufian (1101); acontn (3040); Adarsh Singh (1670); akshatkalkhanda (2719, 2722, 2725); Ameen Aslam (1206, 1300, 1301, 1302, 1303, 1304, 1350, 1351, 1352, 1353, 1354, 1355, 1356, 1438, 1514, 1515, 1516, 1517, 1518, 1519, 1520, 1521, 1522, 1523, 1524); Anand Shah (2407); BreezeKitten (2355); Chowdeswar Reddy (2188); chris-lee-mc (2676); claudeYang-codex (2584); Dhanvin Vadlamudi (2336); Dhrish Kumar Suman (2244, 2256, 2266, 2272, 2292); DrinkaiLee (3388); E55BOMB (2304, 2310); Haoran Zhang (1892, 1903, 1906, 1909); huayao (2320); Isnaeni Hidayat (1794); Jason Han (1161, 1298, 1299, 1506, 1623, 1866, 1975, 2041, 2111, 2144, 2151, 2308, 2348, 2655, 2970, 3118, 3178); JaySYU (2205); Junbin Lu (2824); Lewis Spruce (1759, 1764, 1769); Lewis Wang (2877); LI JAR (3386); Li Rui (2177); ljy (2029); Lovely Yeswanth Panchumarthi (1952, 1953); MD. Rafi Ferdos (2969); Mnimiy (2441); Mohd Altamish (2944); Monroe Stone (2750, 3427); Nikhilgvd (3421); nitishsingh10 (3125, 3126, 3139, 3140, 3141); Oakawol (1730, 2276, 2284, 2686); Oğuz Utku Aydemir (2636); Pengusto (2638, 2640); Pouria Madani Sani (3287, 3298); Prajwal Sinha (261); prashanthgit (1498); PS Narayanan (3196, 3197, 3198, 3199); Rajeev (2754); Ritik Agarwal (802, 1908, 1943, 1947, 2254); Ronald Baker (1747); Sahill channa (1814, 2866); Saim Shafique (1810, 3030, 3296); sangcodex (2829, 2833, 2837, 2839, 2844, 3075, 3076, 3179, 3180); Shravan (1854, 1859, 1863, 1885); SYED Mohammad Rizwan (2713, 2716); THEO BARROS (1728); Totsugek1 (1651, 1675, 1755, 1833, 1841, 1842, 1895); utkarshhh2603 (3392); xiaosenhao (1779, 1798, 1800, 3051, 3052); Xyvara Labs (3415); Yantao Yu (998, 1034, 1615); Yuheng Lu (2949); Zhaoyue Liu (2951); zhpy (2378); Zonglin Feng (2068, 2690); 姜廷瑞 (2443, 2537, 2614, 2619, 2788, 3220, 3223, 3230, 3253, 3276, 3277, 3283, 3307, 3330).

Comments such as "public #831" refer to issues and pull requests in the Freefall repository, not in Open PA's.

## Voice-control-agent (a fork of Freefall)

- Source: https://github.com/aievolutionpl/Voice-control-agent, file `src/freefall/act/windows.py`
- Copyright: Copyright (c) 2026 Freefall contributors
- Licence: MIT, the same text as [LICENSES/Freefall-MIT.txt](LICENSES/Freefall-MIT.txt)
- Used in: `clients/windows/src/keys.rs` (virtual-key table, extended keys, pointer mapping, Unicode typing, wheel range check)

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

## Packages fetched at build time

Python packages are pinned in `scripts/brain-lock.txt` and `scripts/brain-lock-windows.txt`, and Rust crates in `clients/Cargo.lock`. They are not copied into this repository. Each keeps its own licence.
