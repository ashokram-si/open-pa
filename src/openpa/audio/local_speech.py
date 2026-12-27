"""Speech-to-text on this computer: a small catalog of open models, run by
ONNX Runtime on the CPU through onnx-asr.

Specs: `parakeet:v3`, `canary:180m-flash`, `whisper:small`, `whisper:turbo`.
A model is fetched once with `openpa speech-model install <spec>`, pinned to
one revision and checked against the hashes below. After that nothing leaves
the machine to transcribe.

Needs the `local-stt` extra (onnx-asr, onnxruntime, numpy). OpenPA.dmg's
brain ships with it (hashed in scripts/brain-lock.txt) and install.sh adds it
on Python 3.12 or 3.13. Only the model files are downloaded at runtime, each
checked against its SHA-256. One exception, on Windows: the installer leaves
numpy out (see NUMPY), and the first model the user downloads brings it.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
import re
import shutil
import stat
import sys
import sysconfig
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from itertools import chain
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING, Callable, Iterable

from .languages import normalize_language

if TYPE_CHECKING:
    import httpx

RATE = 16_000
THREADS = 4  # more is slower for Parakeet on the machines measured
CHUNK = 1 << 20


UNSUPPORTED = (
    "On-device speech needs Python 3.12 or 3.13; Open PA runs on "
    f"{sys.version_info[0]}.{sys.version_info[1]} here. Install Python 3.13, delete the .venv folder in the Open PA folder, then run: make app"
)


NO_RUNTIME = (
    "On-device speech is not part of this brain (the local-stt extra). OpenPA.dmg includes it; "
    "for a source install with Python 3.12 or 3.13, run in the Open PA folder: make app"
)


TYPING = "You can type your request."
# Windows (public pages of Microsoft; read before changing): the engine's DLLs
# need Microsoft's Visual C++ runtime, which Open PA does not ship because only
# licensed Visual Studio users may pass it on.
VC_RUNTIME_URL = "https://aka.ms/vc14/vc_redist.x64.exe"
# state (what `openpa speech-model status` says) -> the user's words.
LOAD_PROBLEMS = {
    "needs-vc-runtime": "On-device speech needs the Microsoft Visual C++ runtime, and this PC doesn't have it. Get it "
    f"from Microsoft at {VC_RUNTIME_URL}, install it, then restart Open PA. {TYPING}",
    "blocked": "Windows blocked the on-device speech engine (Smart App Control or a rule of your organisation), so "
    f"voice is off and nothing was sent. Open PA does not get around that. {TYPING}",
    "broken": f"The on-device speech engine could not start on this PC, so voice is off and nothing was sent. {TYPING}",
}
VC_RUNTIME = ("msvcp140.dll", "msvcp140_1.dll")
# ERROR_ACCESS_DISABLED_BY_POLICY, ERROR_VIRUS_INFECTED, ERROR_INVALID_IMAGE_HASH,
# ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION.
BLOCKED_CODES = {1260, 225, 577, 4551}

# numpy for the Windows app: address, bytes, SHA-256, the same file as in
# scripts/brain-lock-windows.txt (tests/test_local_speech.py compares them).
# This wheel holds a copy of Microsoft's msvcp140.dll that numpy's licence
# does not mention, so Open PA does not pass it on: each user gets it from
# PyPI, where numpy publishes it (THIRD_PARTY_NOTICES.md).
NUMPY = (
    "https://files.pythonhosted.org/packages/45/74/bb9161943fb65caf24e4bb04c788f5c7815e6cb78ac595e7f46781033c82/"
    "numpy-2.5.5-cp313-cp313-win_amd64.whl",
    12_573_354,
    "e0608d1585557b68dcb6a70a41654f7536567960afad79d91752d2863b242b68",
)


class LocalSpeechError(RuntimeError):
    """The local model cannot run. The message is for the user.

    `detail`: the whole reason, for brain.log, when the message is the short
    line push to talk shows (the app's overlay fits 40 characters)."""

    def __init__(self, message: str, detail: str | None = None):
        super().__init__(message)
        self.detail = detail or message


@dataclass(frozen=True)
class LocalModel:
    folder: str
    repo: str
    revision: str
    files: dict[str, tuple[str, int, str]]  # saved name: (name in the repo, bytes, sha256)
    kind: str  # onnx-asr's model type
    variant: str  # the file name suffix onnx-asr looks for
    licence: str = ""  # of the weights; the full record is in THIRD_PARTY_NOTICES.md
    languages: tuple[str, ...] = ()  # must be told the language, one of these; () detects it
    # Older revisions that also serve some of these exact files, tried in order
    # when `revision` answers 404 or other bytes: upstream repos rewrite their
    # history, and the hashes, not the revision, decide what is installed.
    older: tuple[str, ...] = ()
    detects: frozenset[str] = frozenset()  # what it tells apart itself: only to choose a model

    @property
    def size(self) -> int:
        """Bytes to download."""
        return sum(size for _, size, _ in self.files.values())


# The language tokens of Whisper Small; Turbo adds Cantonese.
_WHISPER = frozenset(
    "af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi hr "
    "ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no oc "
    "pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo zh".split()
)

MODELS = {
    # 0.3.0 pinned 36f28a2, which upstream removed on 17 Dec 2026. 676e7df
    # serves the same four files byte for byte.
    "parakeet:v3": LocalModel(
        "parakeet-tdt-0.6b-v3-int8",
        "istupakov/parakeet-tdt-0.6b-v3-onnx",
        "676e7dfc730a954fba4463b3c03611ab513fa273",
        {
            "config.json": ("config.json", 131, "7bca5613d27a6afbd685bc7fed04a216e75370c5e62db1d14dbd97bbdc8b29cd"),
            "vocab.txt": ("vocab.txt", 93939, "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
            "decoder_joint-model.int8.onnx": (
                "decoder_joint-model.int8.onnx",
                18202004,
                "eea7483ee3d1a30375daedc8ed83e3960c91b098812127a0d99d1c8977667a70",
            ),
            "encoder-model.int8.onnx": (
                "encoder-model.int8.onnx",
                652183999,
                "6139d2fa7e1b086097b277c7149725edbab89cc7c7ae64b23c741be4055aff09",
            ),
        },
        "nemo-conformer-tdt",
        "int8",
        "CC-BY-4.0",
        older=(
            "52f237ef8ceb35228717b31a9f689eec2b5d704b",  # config.json and vocab.txt
            "30888a17aa193ffcca9f8c9348bc03cee370bcc5",  # vocab.txt and both weights
        ),
        detects=frozenset("bg hr cs da nl en et fi fr de el hu it lv lt mt pl pt ro sk sl es sv ru uk".split()),
    ),
    # The int8 encoder invents text on CPUs without VNNI (Intel Macs), so this
    # pairs the full-precision encoder with the int8 decoder. 0.3.0 pinned
    # a9b578f, which upstream removed; no revision left serves its weights, so
    # these are a5a8427's re-exported weights (checked by transcribing).
    "canary:180m-flash": LocalModel(
        "canary-180m-flash-mix",
        "istupakov/canary-180m-flash-onnx",
        "a5a8427ca53ed2a2f3e7ef61b7bb5fe9c77b50cb",
        {
            "config.json": ("config.json", 193, "9aaa81c1b2c812b338e9ad4fbe008ce5e8f0dea54adcf7730b5409af0e494734"),
            "vocab.txt": ("vocab.txt", 53555, "2dae6fc7815f9640645e0c765522b278ee0cef49b482d91f6913e334628d3e77"),
            "decoder-model.mix.onnx": (
                "decoder-model.int8.onnx",
                85230868,
                "ee46ef52e0c998483814808e6fac5e7bb004e1356aadd478b237fb15798fc5bd",
            ),
            "encoder-model.mix.onnx": (
                "encoder-model.onnx",
                497185209,
                "26bb3b5d51019dc52ab2896204e39544b1df38612c36a9f653db44380fa37bff",
            ),
        },
        "nemo-conformer-aed",
        "mix",
        "CC-BY-4.0",
        ("en", "de", "es", "fr"),
    ),
    "whisper:small": LocalModel(
        "whisper-small-quantized",
        "onnx-community/whisper-small",
        "36050c46d777d46dc4b5f43f6d90574fc38f8732",
        {
            "config.json": ("config.json", 2227, "457854d452f17661e197d74aee12b8e74fb75ba30ebfaa7426d0d61ea1e08a18"),
            "vocab.json": ("vocab.json", 1036584, "50d6a919f0a0601d56a04eb583c780d18553aa388254ba3158eb6a00f13e2c1a"),
            "added_tokens.json": (
                "added_tokens.json",
                34604,
                "9715fd2243b6f06a5858b5e32950d2853f73dd5bc201aafcf76f5082a2d8acd1",
            ),
            "encoder_model_quantized.onnx": (
                "onnx/encoder_model_quantized.onnx",
                92326160,
                "a43a83f3c5361cd591cfa7c36f14b43cf7cb22f47a415cc14a8d557be800fa92",
            ),
            "decoder_model_merged_quantized.onnx": (
                "onnx/decoder_model_merged_quantized.onnx",
                156750845,
                "ec07c3cbb64172c39791e26ee870a65ac22b458c36722bfe2776b3dbf741e0c9",
            ),
        },
        "whisper",
        "quantized",
        "Apache-2.0",
        detects=_WHISPER,
    ),
    "whisper:turbo": LocalModel(
        "whisper-large-v3-turbo-quantized",
        "onnx-community/whisper-large-v3-turbo",
        "360ebcde2559d60bb474678be3c1de9ef347d01a",
        {
            "config.json": ("config.json", 1332, "35cd83669f75bc2867f3b3a4461850392d5e308cd6ea951c3700539883c28df1"),
            "vocab.json": ("vocab.json", 1036558, "e2aa043ef015641d363d8288e7c241c85e36a5c761fb303598e0710233344387"),
            "added_tokens.json": (
                "added_tokens.json",
                34648,
                "3c51f66c4c21f9e126970078f11ae77a78c74aee8df606ee9daba86e467108e0",
            ),
            "encoder_model_quantized.onnx": (
                "onnx/encoder_model_quantized.onnx",
                644822195,
                "d2f853dc3254fdc0079f55dd4433ea716ac98ec5574d3b475f288f2a77cebba9",
            ),
            "decoder_model_merged_quantized.onnx": (
                "onnx/decoder_model_merged_quantized.onnx",
                439936716,
                "61481bd3be3a445d5a4b9070e8f8b2c6cc4fbbbbdc9f0e7ed048a132b8b84e0d",
            ),
        },
        "whisper",
        "quantized",
        "MIT",
        detects=_WHISPER | {"yue"},
    ),
}
DEFAULT = "parakeet:v3"


def is_local(spec: str) -> bool:
    return spec in MODELS


# The loopback Whisper server's vendor name (stt.LocalWhisper).
LOCAL_VENDOR = "whisper-local"
# The Mac app turns speech into text itself, with Apple's engine on the Mac,
# and sends the brain the words (stt.SystemSpeech).
SYSTEM = "system"


def voice_stays_local(config) -> bool:
    """True when speech-to-text is the loopback Whisper server, a speech
    model the brain runs itself or the app's own ("Voice stays on this Mac"). Live mode, which
    streams the mic to its model, is refused then. Here, not in stt, so the
    brain can say it in session.created before the speech clients load."""
    from ..config import split_spec

    return split_spec(config.stt)[0] in (LOCAL_VENDOR, SYSTEM) or is_local(config.stt)


def models_root() -> Path:
    root = os.environ.get("OPENPA_MODELS_DIR")
    if root:
        return Path(root).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Open PA/models"
    return Path.home() / ".openpa/models"


def model_dir(spec: str) -> Path:
    return models_root() / MODELS[spec].folder


def other_copies() -> list[Path]:
    """Model folders of another app that may hold the same files (Handy)."""
    return [Path.home() / "Library/Application Support/com.pais.handy/models"] if sys.platform == "darwin" else []


def python_supported() -> bool:
    """The versions the extra's pins have wheels for (pyproject.toml)."""
    return (3, 12) <= sys.version_info[:2] < (3, 14)


def _has(name: str) -> bool:
    """INSTALLER is written after a package's files, here too, so one that
    was interrupted does not count."""
    try:
        return bool(importlib.metadata.distribution(name).read_text("INSTALLER"))
    except importlib.metadata.PackageNotFoundError:
        return False


def runtime_available() -> bool:
    """Whether the `local-stt` extra is installed, or all of it but the numpy
    that comes with the first model (Windows)."""
    return _has("onnx-asr") and _has("onnxruntime") and (_has("numpy") or numpy_to_fetch())


def _numpy_fits() -> bool:
    """Whether NUMPY is made for this Python."""
    return sys.version_info[:2] == (3, 13) and sysconfig.get_platform() == "win-amd64"


def _numpy_dir() -> Path:
    return models_root() / "engine" / NUMPY[0].rpartition("/")[2].removesuffix(".whl")


def numpy_to_fetch() -> bool:
    """Whether the first model still has to bring numpy. Uses the copy an
    earlier download left; last on the path, so it can replace nothing."""
    if sys.platform != "win32" or _has("numpy") or not _numpy_fits():
        return False
    folder = str(_numpy_dir())
    if folder not in sys.path:
        sys.path.append(folder)
        importlib.invalidate_caches()
    return not _has("numpy")


def _install_numpy(client: httpx.Client, progress: Callable[[int], None]) -> None:
    url, size, sha = NUMPY
    folder = _numpy_dir()
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        wheel, digest, got = Path(temp) / "numpy.whl", hashlib.sha256(), 0
        with client.stream("GET", url) as resp, wheel.open("wb") as f:
            resp.raise_for_status()
            for chunk in resp.iter_bytes(CHUNK):
                got += len(chunk)
                if got > size:
                    break
                f.write(chunk)
                digest.update(chunk)
                progress(got)
        if digest.hexdigest() != sha:  # checked before anything is unpacked
            raise LocalSpeechError(
                "The downloaded numpy, a part of the speech engine, is not the expected one. Try again."
            )
        new = Path(temp) / "new"
        with zipfile.ZipFile(wheel) as z:
            z.extractall(new)
        info = next(new.glob("numpy-*.dist-info"))
        (info / "INSTALLER").write_text("openpa\n", encoding="utf-8")
        if folder.exists():  # incomplete, or it would have been used
            shutil.rmtree(folder)
        new.replace(folder)
    importlib.invalidate_caches()


def _dll_error(path: str) -> int:
    """The Windows error of loading a DLL, 0 when it loads."""
    import ctypes

    try:
        ctypes.WinDLL(path)
    except OSError as exc:
        return getattr(exc, "winerror", None) or -1
    return 0


def _import_engine() -> None:
    import numpy  # noqa: F401
    import onnxruntime  # noqa: F401
    import onnx_asr  # noqa: F401  isort: skip


_load: tuple[str, str] | None = None


def load_problem() -> tuple[str, str]:
    """Why the installed engine cannot be loaded on Windows: a state of
    LOAD_PROBLEMS and its words, or two empty strings. Tried once per process
    (it imports the engine). Elsewhere the wheels need nothing else."""
    global _load
    if sys.platform != "win32":
        return "", ""
    if numpy_to_fetch():  # not all there yet: only what Windows itself must have
        state = "needs-vc-runtime" if _needs_vc_runtime() else ""
        return state, LOAD_PROBLEMS.get(state, "")
    if _load is None:
        try:
            _import_engine()
            _load = "", ""
        except (ImportError, OSError) as exc:
            state = _load_state(exc)
            _load = state, LOAD_PROBLEMS[state]
    return _load


def _needs_vc_runtime() -> bool:
    return any(_dll_error(dll) == 126 for dll in VC_RUNTIME)  # ERROR_MOD_NOT_FOUND


def _load_state(exc: BaseException | None) -> str:
    if _needs_vc_runtime():
        return "needs-vc-runtime"
    return "blocked" if refused_file(exc) else "broken"


def refused_file(exc: BaseException | None) -> str:
    """The file Windows itself refused to load in a failed import, or ""."""
    # The import's text is in the user's language: ask Windows for the number,
    # with the file that failed (numpy wraps the first error in its own).
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        codes = {getattr(exc, "winerror", None)}
        path = getattr(exc, "path", None) or ""
        if path:
            codes.add(_dll_error(path))
        if codes & BLOCKED_CODES:
            return PureWindowsPath(path).name or "a file"
        exc = exc.__cause__ or exc.__context__
    return ""


def problem(spec: str) -> str | None:
    """Why this model cannot run now and what to do about it, or None."""
    run = f"un: openpa speech-model install {spec}"
    fix = f"Download it in Settings > Voice, or r{run}" if sys.platform in ("darwin", "win32") else f"R{run}"
    if not python_supported():
        return UNSUPPORTED
    if not runtime_available():
        return NO_RUNTIME
    if why := load_problem()[1]:
        return why
    if not installed(spec):
        return f"The speech model {spec} is not downloaded. {fix}"
    return None


def downloaded(*exclude: str, language: str = "") -> str | None:
    """A speech model on this computer that can run now, other than `exclude`:
    push to talk's fallback when the configured speech-to-text cannot work.
    One that knows `language` comes first (freefall 3325)."""
    try:
        code = normalize_language(language)
    except ValueError:
        code = ""
    order = sorted(MODELS, key=lambda s: bool(code) and code not in (MODELS[s].languages or MODELS[s].detects))
    for spec in order:
        if spec not in exclude and problem(spec) is None:
            return spec
    return None


def installed(spec: str) -> bool:
    """Sizes only: the hashes were checked when the files were written."""
    if numpy_to_fetch():
        return False
    folder = model_dir(spec)
    for name, (_, size, _) in MODELS[spec].files.items():
        # A concurrent removal can race separate checks for type and size.
        try:
            info = (folder / name).stat()
        except OSError:
            return False
        if not stat.S_ISREG(info.st_mode) or info.st_size != size:
            return False
    return True


def ca_problem() -> str | None:
    """httpx loads SSL_CERT_FILE, or else SSL_CERT_DIR, when it builds a
    client, so a path that is not there fails every download. One line that
    names the variable and the path, or None."""
    for var, exists in (("SSL_CERT_FILE", os.path.isfile), ("SSL_CERT_DIR", os.path.isdir)):
        path = os.environ.get(var)
        if path:
            if exists(path):
                return None
            return (
                f"{var} names {path}, which does not exist. "
                f"Point {var} at your CA certificates or unset it, then try again."
            )
    return None


def install(
    spec: str,
    progress: Callable[[float], None] = lambda _: None,
    *,
    copies: Iterable[Path] | None = None,
    http: httpx.Client | None = None,
) -> Path:
    """Copy or download the model. A file appears under its name only after
    its hash matched, so a stopped download never looks installed. What a
    stopped download already got is kept as `<name>.part` and continued."""
    import httpx  # only a download needs it; the brain imports this module at start

    model = MODELS[spec]
    folder = model_dir(spec)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise LocalSpeechError(f"Cannot create the speech model folder: {exc.strerror or exc}") from exc

    def size_of(path: Path) -> int:
        try:
            return path.stat().st_size
        except OSError:
            return 0

    numpy = NUMPY[1] if numpy_to_fetch() else 0
    needed = numpy + sum(size for name, (_, size, _) in model.files.items() if size_of(folder / name) != size)
    if shutil.disk_usage(folder).free < needed:
        raise LocalSpeechError(f"Not enough free space: the speech model needs {needed / 1e6:.0f} MB.")
    total = model.size + numpy
    done = numpy
    client = http

    def connect() -> httpx.Client:
        # Built only when a file needs a download: an install from local
        # copies never reads the CA settings or touches the network.
        nonlocal client
        if client is None:
            if why := ca_problem():
                raise LocalSpeechError(why)
            try:
                client = httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30.0))
            except OSError as exc:  # ssl.SSLError too: a CA file it cannot read
                raise LocalSpeechError(
                    f"Cannot load the CA certificates for the download ({type(exc).__name__}). "
                    "Check SSL_CERT_FILE and SSL_CERT_DIR, then try again."
                ) from exc
            except (ValueError, ImportError, httpx.InvalidURL) as exc:  # proxy settings, SOCKS without socksio
                raise LocalSpeechError(
                    f"Cannot start the download ({type(exc).__name__}). Check your proxy settings, then try again."
                ) from exc
        return client

    if copies is not None:
        copies = tuple(copies)  # read for every file, so a one-shot iterator must not run out
    try:
        if numpy:
            try:
                _install_numpy(connect(), lambda got: progress(got / total))
            except httpx.HTTPError as exc:
                raise LocalSpeechError(
                    f"Download failed ({type(exc).__name__}). Check your connection and try again."
                ) from exc
            # Now the engine can be tried, before the much bigger model.
            if why := load_problem()[1]:
                raise LocalSpeechError(why)
        for name, (remote, size, sha) in model.files.items():
            target = folder / name
            if target.is_file() and target.stat().st_size == size:
                with target.open("rb") as f:
                    good = hashlib.file_digest(f, "sha256").hexdigest() == sha
                if good:
                    done += size
                    progress(done / total)
                    continue

            partial = folder / f"{name}.part"

            # The helpers run within this iteration with these file values.
            def save(
                chunks: Iterable[bytes], target=target, size=size, sha=sha, done=done, partial=partial, keep=False
            ) -> bool:
                """Write, check, then name the file. `keep`: a download that
                stops half way leaves what it got, for the next try to go on from."""
                digest, got = hashlib.sha256(), 0
                fd, temp_path = tempfile.mkstemp(prefix=f"{target.name}.", suffix=".tmp", dir=folder)
                part = Path(temp_path)
                try:
                    try:
                        with os.fdopen(fd, "wb") as f:
                            for chunk in chunks:
                                got += len(chunk)
                                if got > size:
                                    return False
                                f.write(chunk)
                                digest.update(chunk)
                                progress(min(1.0, (done + got) / total))
                    except BaseException:
                        if keep and got:
                            part.replace(partial)
                        raise
                    if digest.hexdigest() != sha:
                        return False
                    part.replace(target)
                    partial.unlink(missing_ok=True)
                    return True
                finally:
                    part.unlink(missing_ok=True)

            def download(url: str, size=size, partial=partial, save=save) -> int | bool:
                """404, or whether the file is now in place."""
                try:
                    have = partial.stat().st_size
                except OSError:
                    have = 0
                headers = {}
                if 0 < have < size:
                    headers = {"range": f"bytes={have}-", "accept-encoding": "identity"}
                with connect().stream("GET", url, headers=headers) as resp:
                    if resp.status_code == 404:
                        return 404
                    if resp.status_code == 416:
                        partial.unlink(missing_ok=True)
                        return False
                    resp.raise_for_status()
                    chunks = resp.iter_bytes(CHUNK)
                    if headers and resp.status_code == 206:
                        # The bytes kept from last time are hashed again with
                        # the rest: only the whole file's SHA-256 counts.
                        ok = save(chain(read(partial), chunks), keep=True)
                        if not ok:
                            partial.unlink(missing_ok=True)
                        return ok
                    return save(chunks, keep=True)

            def read(path: Path) -> Iterable[bytes]:
                with path.open("rb") as f:
                    while chunk := f.read(CHUNK):
                        yield chunk

            sources = [*(d / model.folder / remote for d in (other_copies() if copies is None else copies))]
            gone = 0
            revisions = (model.revision, *model.older)
            try:
                ok = any(p.is_file() and p.stat().st_size == size and save(read(p)) for p in sources)
                for revision in () if ok else revisions:
                    url = f"https://huggingface.co/{model.repo}/resolve/{revision}/{remote}"
                    resumed = partial.exists()
                    got = download(url)
                    if got is False and resumed:
                        got = download(url)  # what was kept did not fit: once more, whole
                    if got == 404:
                        gone += 1
                        continue
                    if ok := got is True:
                        break
            except httpx.HTTPError as exc:
                raise LocalSpeechError(
                    f"Download failed ({type(exc).__name__}). Check your connection and try again."
                ) from exc
            if not ok and gone == len(revisions):
                raise LocalSpeechError(
                    f"The file {name} of {spec} is no longer where this version of Open PA downloads it from "
                    "(the model's publisher moved it). Update Open PA, or pick another speech model."
                )
            if not ok:
                raise LocalSpeechError(f"The downloaded file {name} is not the expected one. Try again.")
            done += size
    except OSError as exc:
        raise LocalSpeechError(f"Cannot save the speech model: {exc.strerror or exc}") from exc
    finally:
        if http is None and client is not None:
            client.close()
    return folder


def remove(spec: str) -> None:
    folder = model_dir(spec)
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        if isinstance(exc, FileNotFoundError) and not folder.exists():
            return
        raise LocalSpeechError(f"Cannot remove the speech model: {exc.strerror or exc}") from exc


def language(supported: tuple[str, ...]) -> str:
    """The user's first preferred language the model knows, else its first."""
    wanted = [os.environ.get("OPENPA_SPEECH_LANGUAGE", "")]
    if sys.platform == "darwin":
        try:
            from Foundation import NSLocale

            wanted += list(NSLocale.preferredLanguages())
        except ImportError:
            pass
    wanted.append(os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG", ""))
    for tag in wanted:
        locale_tag = tag.partition(".")[0].partition("@")[0]
        code = locale_tag.replace("_", "-").split("-")[0].lower()
        if code in supported:
            return code
    return supported[0]


class Transcript(str):
    """The words, and how sure the model was of its least sure one (0 to 1,
    None when it does not say)."""

    confidence: float | None

    def __new__(cls, text: str, confidence: float | None = None):
        self = super().__new__(cls, text)
        self.confidence = confidence
        return self


class Model:
    def __init__(self, spec: str):
        import numpy as np
        import onnx_asr
        import onnxruntime as ort

        m = MODELS[spec]
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(THREADS, os.cpu_count() or 1)
        opts.log_severity_level = 3
        self.np, self.spec = np, spec
        self.options = {"language": language(m.languages)} if m.languages else {}
        self.hints = set(m.languages)
        if m.kind == "whisper":
            # It has one token for each language it can be told (freefall 3434).
            try:
                tokens = json.loads((model_dir(spec) / "added_tokens.json").read_text(encoding="utf-8"))
                self.hints = {t[2:-2] for t in tokens if re.fullmatch(r"<\|[a-z]{2,3}\|>", t)}
            except (OSError, ValueError):
                pass  # then it detects the language, as before
        self.asr = onnx_asr.load_model(
            m.kind, str(model_dir(spec)), quantization=m.variant, sess_options=opts, providers=["CPUExecutionProvider"]
        ).with_timestamps()

    def transcribe(self, pcm: bytes, rate: int, language_hint: str = "") -> Transcript:
        np = self.np
        wave = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16).astype(np.float32) / 32768
        if rate != RATE and len(wave):
            at = np.arange(int(len(wave) * RATE / rate)) * rate / RATE
            wave = np.interp(at, np.arange(len(wave)), wave).astype(np.float32)
        if len(wave) < RATE // 10:
            return Transcript("")
        # The loaded model is shared. Override its default only for this utterance.
        options = {"language": language_hint} if language_hint in self.hints else self.options
        result = self.asr.recognize(wave, sample_rate=RATE, **options)
        # Models that report no token probabilities leave it unknown.
        probabilities = list(result.logprobs or ())
        return Transcript(result.text.strip(), math.exp(min(probabilities)) if probabilities else None)


_model: Model | None = None
_model_files: tuple | None = None  # the files it was loaded from
_lock = threading.Lock()  # one load, and one utterance at a time


def _files_now(spec: str) -> tuple:
    folder, state = model_dir(spec), []
    for name in MODELS[spec].files:
        try:
            info = (folder / name).stat()
            state.append((info.st_ino, info.st_size, info.st_mtime_ns))
        except OSError:
            state.append(None)
    return tuple(state)


def _run(spec: str, pcm: bytes | None, rate: int = RATE, language_hint: str = "") -> str:
    global _model, _model_files
    with _lock:
        files = _files_now(spec)
        # Repaired, replaced or removed since it was loaded: not that one again.
        if _model is None or _model.spec != spec or files != _model_files:
            if why := problem(spec):
                raise LocalSpeechError(why)
            _model = None  # free the other one first
            _model = Model(spec)
            _model_files = files
        return _model.transcribe(pcm, rate, language_hint) if pcm is not None else ""


def preload(spec: str) -> None:
    """Load the model in the background, so the first request does not wait."""
    if problem(spec) is None:
        threading.Thread(target=_run, args=(spec, None), name="speech-model", daemon=True).start()


class LocalTranscription:
    def __init__(self, spec: str, language_hint: str = ""):
        self.name = spec
        self.language_hint = language_hint
        self.last_ms = 0.0

    async def warm(self) -> None:
        """Load the model now (seconds), so the first request does not wait."""
        await asyncio.to_thread(_run, self.name, None)

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        t0 = time.perf_counter()
        text = await asyncio.to_thread(_run, self.name, pcm, rate, self.language_hint)
        self.last_ms = (time.perf_counter() - t0) * 1000
        return text
