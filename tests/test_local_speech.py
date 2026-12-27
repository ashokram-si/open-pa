"""On-device speech-to-text: catalog and install, offline."""

import ast
import asyncio
import dataclasses
import hashlib
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from openpa.audio import local_speech
from openpa.audio.stt import make_stt
from openpa.cli import main
from openpa.config import Config

SPEC = "whisper:small"


@pytest.fixture
def files(monkeypatch, tmp_path):
    data = {"a.onnx": b"a" * 5000, "vocab.txt": b"b" * 10}
    remote = {"a.onnx": "onnx/a.onnx", "vocab.txt": "vocab.txt"}
    files = {n: (remote[n], len(d), hashlib.sha256(d).hexdigest()) for n, d in data.items()}
    monkeypatch.setitem(
        local_speech.MODELS, SPEC, local_speech.LocalModel("tiny", "org/tiny", "abc123", files, "whisper", "int8")
    )
    monkeypatch.setattr(local_speech, "other_copies", lambda: [])
    monkeypatch.setenv("OPENPA_MODELS_DIR", str(tmp_path / "models"))
    return data


def web(data, seen=None):
    def handler(request):
        name = request.url.path.rsplit("/", 1)[-1]
        if seen is not None:
            seen.append(str(request.url))
        return httpx.Response(200, content=data[name]) if name in data else httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_install_downloads_a_pinned_revision_and_reports_progress(files):
    seen, steps = [], []
    assert not local_speech.installed(SPEC)
    folder = local_speech.install(SPEC, steps.append, http=web(files, seen))
    assert local_speech.installed(SPEC) and (folder / "a.onnx").read_bytes() == files["a.onnx"]
    assert all(u.startswith("https://huggingface.co/org/tiny/resolve/abc123/") for u in seen)
    assert steps == sorted(steps) and steps[-1] == 1.0
    local_speech.remove(SPEC)
    assert not local_speech.installed(SPEC)


def test_overlapping_speech_installs_keep_each_download_intact(files):
    second_folder = None

    def progress(_):
        nonlocal second_folder
        if second_folder is None:
            # Pause the first write while the other installer completes.
            with web(files) as other_client:
                second_folder = local_speech.install(SPEC, http=other_client)

    with web(files) as client:
        folder = local_speech.install(SPEC, progress, http=client)

    assert folder == second_folder
    assert all((folder / name).read_bytes() == data for name, data in files.items())
    assert not list(folder.glob("*.part"))


def test_a_wrong_or_failed_download_never_looks_installed(files):
    with pytest.raises(local_speech.LocalSpeechError, match="not the expected"):
        local_speech.install(SPEC, http=web({**files, "a.onnx": b"x" * 5000}))
    with pytest.raises(local_speech.LocalSpeechError, match="no longer"):
        local_speech.install(SPEC, http=web({"a.onnx": files["a.onnx"]}))
    down = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    with pytest.raises(local_speech.LocalSpeechError, match="Download failed.*Check your connection"):
        local_speech.install(SPEC, http=down)
    assert not local_speech.installed(SPEC) and not list(local_speech.model_dir(SPEC).glob("*.part"))


def by_revision(served, seen):
    """Hugging Face by revision: served maps a revision to its files."""

    def handler(request):
        rev, name = request.url.path.split("/resolve/", 1)[1].split("/", 1)
        seen.append(rev)
        data = served.get(rev, {})
        key = name.rsplit("/", 1)[-1]
        return httpx.Response(200, content=data[key]) if key in data else httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def with_older(monkeypatch, *older):
    model = local_speech.MODELS[SPEC]
    monkeypatch.setitem(local_speech.MODELS, SPEC, dataclasses.replace(model, older=older))


def test_a_revision_gone_upstream_falls_back_to_an_older_one_with_the_same_files(files, monkeypatch):
    # Upstream rewrote its history: the pinned revision answers 404, and an
    # older revision still serves the very same bytes (the hashes decide).
    with_older(monkeypatch, "old1", "old2")
    seen = []
    served = {"old1": {"vocab.txt": files["vocab.txt"], "a.onnx": b"x" * 5000}, "old2": files}
    local_speech.install(SPEC, http=by_revision(served, seen))
    assert local_speech.installed(SPEC)
    assert (local_speech.model_dir(SPEC) / "a.onnx").read_bytes() == files["a.onnx"]
    assert seen == ["abc123", "old1", "old2", "abc123", "old1"]


def test_files_gone_upstream_say_so_instead_of_blaming_the_connection(files, monkeypatch):
    with_older(monkeypatch, "old1")
    with pytest.raises(local_speech.LocalSpeechError) as err:
        local_speech.install(SPEC, http=by_revision({}, []))
    message = str(err.value)
    assert "no longer" in message and "another speech model" in message
    assert "connection" not in message
    assert not local_speech.installed(SPEC) and not list(local_speech.model_dir(SPEC).glob("*.part"))


def test_no_model_is_pinned_to_a_revision_upstream_removed():
    # 0.3.0's Parakeet and Canary pins answer 404 since upstream rewrote both
    # repos (public issues: Parakeet v3 and Canary downloads fail).
    gone = {"36f28a2de19134f6ff12d6fe9da639041b92ae7f", "a9b578f6113a23995e1e75224ead44db1582e74b"}
    for m in local_speech.MODELS.values():
        assert not gone & {m.revision, *m.older}


def test_install_reuses_a_verified_copy(files, tmp_path):
    other = tmp_path / "other"
    (other / "tiny/onnx").mkdir(parents=True)
    (other / "tiny/onnx/a.onnx").write_bytes(files["a.onnx"])
    (other / "tiny/vocab.txt").write_bytes(b"z" * 10)  # right size, wrong content
    seen = []
    local_speech.install(SPEC, copies=[other], http=web(files, seen))
    assert local_speech.installed(SPEC) and [u.rsplit("/", 1)[-1] for u in seen] == ["vocab.txt"]


def test_repair_leaves_a_verified_file_in_place(files, monkeypatch):
    """freefall 3266 (from Freefall PR 2721)."""
    folder = local_speech.model_dir(SPEC)
    folder.mkdir(parents=True)
    existing = folder / "a.onnx"
    existing.write_bytes(files["a.onnx"])
    before = existing.stat().st_ino
    seen, steps = [], []
    with web(files, seen) as client:
        local_speech.install(SPEC, steps.append, http=client)
    assert existing.stat().st_ino == before
    assert [url.rsplit("/", 1)[-1] for url in seen] == ["vocab.txt"]
    assert steps == sorted(steps) and steps[-1] == 1.0


def test_repair_counts_the_space_a_damaged_file_needs(files, monkeypatch):
    folder = local_speech.model_dir(SPEC)
    folder.mkdir(parents=True)
    (folder / "a.onnx").write_bytes(b"half")
    monkeypatch.setattr(local_speech.shutil, "disk_usage", lambda _: SimpleNamespace(free=100))
    with web(files, seen := []) as client, pytest.raises(local_speech.LocalSpeechError, match="free space"):
        local_speech.install(SPEC, http=client)
    assert not seen


def no_client(*_, **__):
    raise AssertionError("an HTTP client was built for a local install")


def test_a_local_install_builds_no_client_even_when_the_ca_file_is_missing(files, tmp_path, monkeypatch):
    # Public report: SSL_CERT_FILE named a missing file and an install from
    # local copies alone raised FileNotFoundError before reading any copy.
    other = tmp_path / "other"
    (other / "tiny/onnx").mkdir(parents=True)
    (other / "tiny/onnx/a.onnx").write_bytes(files["a.onnx"])
    (other / "tiny/vocab.txt").write_bytes(files["vocab.txt"])
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    monkeypatch.setattr(httpx.Client, "__init__", no_client)
    monkeypatch.setattr(httpx.Client, "send", no_client)
    local_speech.install(SPEC, copies=[other])
    assert local_speech.installed(SPEC)
    # Installed files count as local copies too: a second install reads nothing.
    local_speech.install(SPEC, copies=[])
    assert local_speech.installed(SPEC)


@pytest.mark.parametrize("var", ["SSL_CERT_FILE", "SSL_CERT_DIR"])
def test_a_download_with_a_missing_ca_path_names_the_variable_and_the_path(files, tmp_path, monkeypatch, var):
    missing = tmp_path / "missing.pem"
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setenv(var, str(missing))
    monkeypatch.setattr(httpx.Client, "send", no_client)
    with pytest.raises(local_speech.LocalSpeechError) as err:
        local_speech.install(SPEC, copies=[])
    message = str(err.value)
    assert var in message and str(missing) in message and "\n" not in message
    assert not local_speech.installed(SPEC) and not list(local_speech.model_dir(SPEC).glob("*.part"))


def test_a_ca_file_that_is_not_certificates_gives_a_plain_message(files, tmp_path, monkeypatch):
    bad = tmp_path / "bad.pem"
    bad.write_text("not a certificate")
    monkeypatch.setenv("SSL_CERT_FILE", str(bad))
    monkeypatch.setattr(httpx.Client, "send", no_client)
    with pytest.raises(local_speech.LocalSpeechError, match="CA certificates.*SSL_CERT_FILE"):
        local_speech.install(SPEC, copies=[])


def test_a_one_shot_list_of_copies_serves_every_file(files, monkeypatch, tmp_path):
    other = tmp_path / "other"
    (other / "tiny/onnx").mkdir(parents=True)
    (other / "tiny/onnx/a.onnx").write_bytes(files["a.onnx"])
    (other / "tiny/vocab.txt").write_bytes(files["vocab.txt"])
    monkeypatch.setattr(httpx, "Client", no_client)
    folder = local_speech.install(SPEC, copies=iter([other]))
    assert all((folder / name).read_bytes() == data for name, data in files.items())


@pytest.mark.parametrize("error", [FileNotFoundError("private path"), ValueError("private proxy")])
def test_download_setup_error_reaches_the_speech_model_command(files, monkeypatch, capsys, error):
    def broken_client(**kwargs):
        raise error

    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(local_speech, "python_supported", lambda: True)
    monkeypatch.setattr(local_speech, "runtime_available", lambda: True)
    monkeypatch.setattr(httpx, "Client", broken_client)
    monkeypatch.setattr("signal.signal", lambda *_: None)
    assert main(["speech-model", "install", SPEC]) == 1
    out = capsys.readouterr().out
    assert out.startswith("error ") and "download" in out.lower()
    assert "private" not in out and "ready" not in out
    assert not local_speech.installed(SPEC)


def test_download_client_is_shared_and_only_closed_by_its_owner(files, monkeypatch):
    seen = []
    client = web(files, seen)
    create = Mock(return_value=client)
    with web(files) as supplied:
        monkeypatch.setattr(httpx, "Client", create)
        local_speech.install(SPEC)
        assert len(seen) == len(files) and client.is_closed
        local_speech.remove(SPEC)
        local_speech.install(SPEC, http=supplied)
        assert not supplied.is_closed
    create.assert_called_once()


def test_install_closes_its_download_client_on_failure(files, monkeypatch):
    client = web({})
    monkeypatch.setattr(httpx, "Client", Mock(return_value=client))
    with pytest.raises(local_speech.LocalSpeechError):
        local_speech.install(SPEC)
    assert client.is_closed
    assert not local_speech.installed(SPEC)


def test_speech_model_command(files, monkeypatch, capsys):
    monkeypatch.setattr(local_speech, "python_supported", lambda: True)
    monkeypatch.setattr(local_speech, "runtime_available", lambda: True)
    assert main(["speech-model", "status"]) == 0
    out = capsys.readouterr().out
    assert f"{SPEC} missing\n" in out and "needs-runtime" not in out
    monkeypatch.setattr(local_speech, "installed", lambda spec: True)
    monkeypatch.setattr(local_speech, "runtime_available", lambda: False)
    assert main(["speech-model", "status"]) == 0
    out = capsys.readouterr().out  # a model without the extra cannot run, so it is offered again
    assert out.startswith("needs-runtime\n") and f"{SPEC} missing\n" in out
    monkeypatch.setattr(local_speech, "python_supported", lambda: False)
    assert main(["speech-model", "status"]) == 0 and capsys.readouterr().out == "unavailable\n"
    assert (
        main(["speech-model", "install", SPEC]) == 1
        and "error On-device speech needs Python 3.12" in capsys.readouterr().out
    )


@pytest.fixture
def no_extra(monkeypatch):
    """A brain without the local-stt extra. Any attempt to install Python
    packages at runtime fails the test: the extra ships with the brain."""
    monkeypatch.setattr(local_speech, "python_supported", lambda: True)
    monkeypatch.setattr(local_speech, "runtime_available", lambda: False)
    for module, name in (
        (subprocess, "run"),
        (subprocess, "Popen"),
        (subprocess, "call"),
        (subprocess, "check_call"),
        (subprocess, "check_output"),
        (os, "system"),
        (asyncio, "create_subprocess_exec"),
        (asyncio, "create_subprocess_shell"),
    ):
        monkeypatch.setattr(module, name, lambda *a, _n=name, **k: pytest.fail(f"{_n} ran {a[:1]!r} at runtime"))


def test_without_the_extra_install_says_so_and_installs_nothing(files, no_extra, monkeypatch, capsys):
    monkeypatch.setattr(local_speech, "install", lambda *a: pytest.fail("downloaded a model that cannot run"))
    assert main(["speech-model", "install", SPEC]) == 1
    out = capsys.readouterr().out
    assert out.startswith("error On-device speech is not part of this brain") and "make app" in out


def test_nothing_installs_python_packages_at_runtime():
    for name in ("install_runtime", "runtime_pins", "_installer"):
        assert not hasattr(local_speech, name), name


# An installer in an argv list ("pip", "-m", "ensurepip", "uv") or a shell
# command line that starts with one. Hints such as "... needs pip install ..."
# in an error message are words in a sentence and do not match.
INSTALLER_ARG = {"pip", "pip3", "uv", "ensurepip", "get-pip.py"}
INSTALLER_SHELL = re.compile(r"^\s*(\S*/)?(pip3?|uv|python3?\s+-m\s+(pip|ensurepip))(\s|$)")


def installer_uses(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
            found += [f"import {n}" for n in names if n.split(".")[0] in {"pip", "ensurepip"}]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value in INSTALLER_ARG or INSTALLER_SHELL.match(node.value):
                found.append(repr(node.value))
    return found


def test_the_guard_catches_an_installer_in_code_and_skips_hints():
    assert installer_uses('subprocess.run([sys.executable, "-m", "pip", "install", "x"])') == ["'pip'"]
    assert installer_uses('os.system("uv pip install x")') == ["'uv pip install x'"]
    assert installer_uses("import ensurepip") == ["import ensurepip"]
    assert installer_uses('raise RuntimeError("needs the extra: pip install x")') == []


def test_no_brain_code_runs_an_installer():
    # The brain ships its extras; no code path may install packages at
    # runtime, whatever it would call (subprocess, os.system, asyncio).
    # The one exception runs no installer: on Windows the first speech model
    # the user downloads brings numpy, one file with a fixed address and hash
    # (OPA-win-16, test_another_numpy_than_the_pinned_one_is_never_unpacked).
    src = Path(__file__).parents[1] / "src"
    hits = [
        f"{p.relative_to(src)}: {u}"
        for p in sorted(src.rglob("*.py"))
        for u in installer_uses(p.read_text(encoding="utf-8"))
    ]
    assert hits == []


def test_a_missing_extra_is_explained(files, no_extra, capsys):
    with pytest.raises(local_speech.LocalSpeechError, match="not part of this brain .the local-stt extra."):
        local_speech._run(SPEC, b"")
    assert main(["run", "--voice-file", "x.wav", "--stt", SPEC, "--provider", "fake:demo"]) == 2


def test_the_extra_stays_out_of_the_default_install():
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extra = {p.split("==")[0] for p in project["optional-dependencies"]["local-stt"]}
    assert {"onnx-asr", "onnxruntime", "numpy"} <= extra
    assert not extra & {p.split("==")[0] for p in project["dependencies"]}


def test_local_speech_needs_no_key():
    from openpa.cli import serve_notes

    cfg = Config(provider="fake:demo", decider="local", stt="parakeet:v3")
    assert serve_notes(cfg) == [] and cfg.stt == "parakeet:v3"


def test_the_catalog_is_pinned_and_each_spec_makes_a_recognizer():
    for spec, m in local_speech.MODELS.items():
        assert all(len(r) == 40 for r in (m.revision, *m.older))
        assert all(len(sha) == 64 and size > 0 for _, size, sha in m.files.values())
        assert make_stt(spec, Config()).name == spec
    assert len({m.folder for m in local_speech.MODELS.values()}) == len(local_speech.MODELS)


def test_language_follows_the_user(monkeypatch):
    monkeypatch.setenv("OPENPA_SPEECH_LANGUAGE", "fr-FR")
    assert local_speech.language(("en", "de", "es", "fr")) == "fr"


@pytest.mark.parametrize(
    ("override", "lang", "expected"), [("it_IT.UTF-8", "en_US.UTF-8", "it"), ("", "fr.UTF-8", "fr")]
)
def test_language_follows_the_effective_linux_messages_locale(monkeypatch, override, lang, expected):
    monkeypatch.setattr(local_speech.sys, "platform", "linux")
    monkeypatch.delenv("OPENPA_SPEECH_LANGUAGE", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    monkeypatch.setenv("LC_ALL", override)
    monkeypatch.setenv("LANG", lang)

    assert local_speech.language(("en", "fr", "it")) == expected


def dropping(data, seen, drop_after=None, ranges=True):
    """A server that can drop the first download after some bytes and answer Range."""

    class Dropped(httpx.SyncByteStream):
        def __init__(self, body):
            self.body = body

        def __iter__(self):
            yield self.body
            raise httpx.ReadError("dropped")

    def handler(request):
        name = request.url.path.rsplit("/", 1)[-1]
        asked = request.headers.get("range")
        seen.append((name, asked))
        body = data[name]
        if asked and ranges:
            at = int(asked.removeprefix("bytes=").removesuffix("-"))
            return httpx.Response(206, content=body[at:])
        if name == "a.onnx" and drop_after and len(seen) == 1:
            return httpx.Response(200, stream=Dropped(body[:drop_after]))
        return httpx.Response(200, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("ranges", [True, False])
def test_a_dropped_download_goes_on_where_it_stopped(files, monkeypatch, ranges):
    monkeypatch.setattr(local_speech, "CHUNK", 1000)
    seen, steps = [], []
    client = dropping(files, seen, drop_after=3000, ranges=ranges)
    with pytest.raises(local_speech.LocalSpeechError, match="Download failed"):
        local_speech.install(SPEC, http=client)
    folder = local_speech.model_dir(SPEC)
    assert not local_speech.installed(SPEC) and (folder / "a.onnx.part").stat().st_size == 3000
    local_speech.install(SPEC, steps.append, http=client)
    assert seen[1] == ("a.onnx", "bytes=3000-")
    assert (folder / "a.onnx").read_bytes() == files["a.onnx"] and local_speech.installed(SPEC)
    assert not [p.name for p in folder.iterdir() if p.suffix in (".part", ".tmp")]
    assert steps == sorted(steps) and steps[-1] == 1.0


def test_a_cancelled_download_keeps_what_it_got(files):
    def cancel(_):
        raise SystemExit(143)  # what cmd_speech_model turns a SIGTERM into

    seen = []
    with pytest.raises(SystemExit):
        local_speech.install(SPEC, cancel, http=dropping(files, seen))
    folder = local_speech.model_dir(SPEC)
    assert (folder / "a.onnx.part").is_file() and not local_speech.installed(SPEC)


def test_a_kept_part_with_wrong_bytes_is_thrown_away_not_installed(files):
    folder = local_speech.model_dir(SPEC)
    folder.mkdir(parents=True)
    (folder / "a.onnx.part").write_bytes(b"z" * 3000)
    seen = []
    local_speech.install(SPEC, http=dropping(files, seen))
    assert [asked for name, asked in seen if name == "a.onnx"] == ["bytes=3000-", None]
    assert (folder / "a.onnx").read_bytes() == files["a.onnx"]


def test_a_full_disk_says_how_much_is_needed(files, monkeypatch):
    monkeypatch.setattr(local_speech.shutil, "disk_usage", lambda _: Mock(free=10))
    with pytest.raises(local_speech.LocalSpeechError, match="Not enough free space"):
        local_speech.install(SPEC, http=web(files))


def test_every_model_says_its_licence_and_size():
    for model in local_speech.MODELS.values():
        assert model.licence and model.size > 100e6
        assert isinstance(model.languages, tuple)


def _windows(monkeypatch, codes):
    """The extra is there, but Windows refuses to load part of it: `codes` is
    the Windows error of each file (0 or absent: it loads)."""
    monkeypatch.setattr(local_speech.sys, "platform", "win32")
    monkeypatch.setattr(local_speech, "python_supported", lambda: True)
    monkeypatch.setattr(local_speech, "runtime_available", lambda: True)
    monkeypatch.setattr(local_speech, "_dll_error", lambda path: codes.get(Path(path).name.lower(), 0))

    def load():
        try:
            raise ImportError("DLL load failed", path="C:/x/engine.pyd")
        except ImportError as exc:  # as numpy does: its own words around the real error
            raise ImportError("see the numpy docs") from exc

    monkeypatch.setattr(local_speech, "_import_engine", load)
    monkeypatch.setattr(local_speech, "_load", None)


@pytest.mark.parametrize(
    "codes, state, words",
    [
        ({"msvcp140_1.dll": 126, "engine.pyd": 126}, "needs-vc-runtime", "https://aka.ms/vc14/vc_redist.x64.exe"),
        ({"msvcp140.dll": 126}, "needs-vc-runtime", "Microsoft Visual C++"),
        ({"engine.pyd": 4551}, "blocked", "Smart App Control"),
        ({"engine.pyd": 1260}, "blocked", "Windows blocked"),
        ({"engine.pyd": 193}, "broken", "could not start"),
    ],
)
def test_a_speech_engine_windows_cannot_load_is_named_and_typing_goes_on(
    files, monkeypatch, capsys, codes, state, words
):
    _windows(monkeypatch, codes)
    monkeypatch.setattr(local_speech, "installed", lambda spec: True)
    why = local_speech.problem(SPEC)
    assert words in why and "typ" in why.lower()
    assert local_speech.downloaded() is None  # not offered as the fallback either
    with pytest.raises(local_speech.LocalSpeechError, match=re.escape(why)):
        local_speech._run(SPEC, b"\0\0")
    assert main(["speech-model", "status"]) == 0
    assert capsys.readouterr().out.startswith(state + "\n")
    # No download of hundreds of MB for an engine that cannot use them.
    monkeypatch.setattr(local_speech, "install", Mock(side_effect=AssertionError("downloaded")))
    monkeypatch.setattr("signal.signal", lambda *_: None)
    assert main(["speech-model", "install", SPEC]) == 1
    assert words in capsys.readouterr().out


def test_the_load_check_runs_once_and_only_on_windows(monkeypatch):
    seen = []
    monkeypatch.setattr(local_speech, "_load", None)
    monkeypatch.setattr(local_speech, "_import_engine", lambda: seen.append(1))
    monkeypatch.setattr(local_speech.sys, "platform", "darwin")
    assert local_speech.load_problem() == ("", "") and seen == []
    monkeypatch.setattr(local_speech.sys, "platform", "win32")
    assert local_speech.load_problem() == ("", "") == local_speech.load_problem()
    assert seen == [1]


def test_a_speech_engine_that_cannot_load_never_sends_the_voice_away(monkeypatch):
    """The local choice fails with its own reason; no hosted speech is made."""
    _windows(monkeypatch, {"msvcp140.dll": 126})
    monkeypatch.setattr(httpx.AsyncClient, "send", Mock(side_effect=AssertionError("sent")))
    engine = make_stt(SPEC, Config(stt=SPEC))
    assert isinstance(engine, local_speech.LocalTranscription)
    with pytest.raises(local_speech.LocalSpeechError, match="Visual C"):
        asyncio.run(engine.transcribe(b"\1\0" * 24000, 24000))


def test_the_windows_app_shows_the_right_download_sizes():
    source = (Path(__file__).parent.parent / "clients/app/core/src/models.rs").read_text()
    names = re.findall(r'"([^"]+)"', re.search(r"SPEECH_MODELS: .*?= \[(.*?)\]", source, re.S).group(1))
    sizes = re.search(r"SPEECH_MODELS_MB: .*?= \[(.*?)\]", source, re.S).group(1).split(",")
    assert {n: int(s) for n, s in zip(names, sizes, strict=True)} == {
        name: round(m.size / 1e6) for name, m in local_speech.MODELS.items()
    }


def _wheel(monkeypatch, good=True):
    """The Windows app before its first speech download: everything but numpy."""
    import io
    import zipfile

    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("numpy/__init__.py", "here = 1\n")
        z.writestr("numpy.libs/msvcp140-x.dll", b"MZ")
        z.writestr("numpy-2.5.5.dist-info/METADATA", "Metadata-Version: 2.1\nName: numpy\nVersion: 2.5.5\n")
    data = body.getvalue()
    sha = local_speech.hashlib.sha256(data if good else b"other").hexdigest()
    monkeypatch.setattr(local_speech, "NUMPY", (local_speech.NUMPY[0], len(data), sha))
    monkeypatch.setattr(local_speech.sys, "platform", "win32")
    monkeypatch.setattr(local_speech.sys, "path", list(sys.path))
    monkeypatch.setattr(local_speech, "_numpy_fits", lambda: True)
    monkeypatch.setattr(local_speech, "_dll_error", lambda path: 0)
    monkeypatch.setattr(local_speech, "_load", None)
    monkeypatch.setattr(local_speech, "_import_engine", lambda: None)
    real = local_speech._has

    def has(name):
        return name != "numpy" or any((Path(p) / "numpy-2.5.5.dist-info/INSTALLER").is_file() for p in sys.path[-1:])

    assert real("pip-that-is-not-there") is False
    monkeypatch.setattr(local_speech, "_has", has)
    return data


def _web_with_wheel(files, wheel, seen):
    def answer(request):
        seen.append(request.url.host)
        if request.url.host == "files.pythonhosted.org":
            return httpx.Response(200, content=wheel)
        return httpx.Response(200, content=files[request.url.path.rsplit("/", 1)[1]])

    return httpx.Client(transport=httpx.MockTransport(answer))


def test_the_windows_app_gets_numpy_from_pypi_with_the_first_model(files, monkeypatch, capsys):
    """OPA-win-16: numpy's wheel holds a Microsoft file nobody let us pass on,
    so the installer leaves it out and the user's own download brings it."""
    wheel = _wheel(monkeypatch)
    assert local_speech.runtime_available() and not local_speech.installed(SPEC)
    assert "not downloaded" in local_speech.problem(SPEC)
    assert local_speech.downloaded() is None
    assert main(["speech-model", "status"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert f"{SPEC} missing" in out and all(line.endswith(" missing") for line in out)
    seen, steps = [], []
    local_speech.install(SPEC, steps.append, http=_web_with_wheel(files, wheel, seen))
    assert seen[0] == "files.pythonhosted.org" and seen.count("files.pythonhosted.org") == 1
    assert steps == sorted(steps) and steps[-1] == 1.0
    assert local_speech.installed(SPEC) and local_speech.problem(SPEC) is None
    folder = Path(sys.path[-1])
    assert (folder / "numpy.libs/msvcp140-x.dll").is_file() and folder.is_relative_to(local_speech.models_root())
    # A second model needs no second copy.
    local_speech.remove(SPEC)
    local_speech.install(SPEC, http=_web_with_wheel(files, wheel, seen))
    assert seen.count("files.pythonhosted.org") == 1


def test_another_numpy_than_the_pinned_one_is_never_unpacked(files, monkeypatch):
    wheel = _wheel(monkeypatch, good=False)
    with pytest.raises(local_speech.LocalSpeechError, match="numpy"):
        local_speech.install(SPEC, http=_web_with_wheel(files, wheel, []))
    assert not list(local_speech.models_root().rglob("*.dll")) and not local_speech.installed(SPEC)


def test_an_engine_windows_blocks_stops_before_the_big_download(files, monkeypatch):
    wheel = _wheel(monkeypatch)
    monkeypatch.setattr(local_speech, "_dll_error", lambda path: 4551 if path.endswith(".pyd") else 0)

    def blocked():
        raise ImportError("DLL load failed", path="C:/x/_multiarray_umath.pyd")

    monkeypatch.setattr(local_speech, "_import_engine", blocked)
    seen = []
    with pytest.raises(local_speech.LocalSpeechError, match="Smart App Control"):
        local_speech.install(SPEC, http=_web_with_wheel(files, wheel, seen))
    assert set(seen) == {"files.pythonhosted.org"}


def test_a_missing_vc_runtime_is_said_before_anything_is_fetched(files, monkeypatch):
    _wheel(monkeypatch)
    monkeypatch.setattr(local_speech, "_dll_error", lambda path: 126)
    assert "Visual C++" in local_speech.problem(SPEC)


def test_the_numpy_the_windows_app_gets_is_the_locked_one():
    url, size, sha = local_speech.NUMPY
    lock = (Path(__file__).parent.parent / "scripts/brain-lock-windows.txt").read_text()
    entry = re.search(r"^numpy==(\S+) .*?(?=^\S)", lock, re.S | re.M)
    assert url.startswith("https://files.pythonhosted.org/packages/") and size > 1e6
    assert url.endswith(f"/numpy-{entry[1]}-cp313-cp313-win_amd64.whl") and f"sha256:{sha}" in entry[0]
