"""What `openpa doctor` may claim (freefall 1838, 2453, 3233, 3247, 3318,
3337, 3342, 3351, 3376, 3403). Mock servers only: no network, no device."""

import asyncio
import json

import httpx
import pytest
from test_doctor_ping import doctor  # noqa: F401  (fixture)

from openpa import cli, datadir
from openpa.audio import local_speech, stt
from openpa.config import Config, load_config

LISTED = "not listed"


def models(*names):
    return httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"id": n} for n in names]}))


def servers(cfg, transport):
    return dict(asyncio.run(cli._local_servers(cfg, transport=transport)))


def test_a_slow_local_server_gets_time_to_answer():
    waits = {}

    def answer(request):
        waits[request.url.host] = request.extensions["timeout"]
        return httpx.Response(200, json={"data": []})

    servers(Config(), httpx.MockTransport(answer))
    assert waits and all(w["read"] >= 5 for w in waits.values())
    assert all(w["connect"] >= 2 for w in waits.values())  # localhost may try IPv6 first


CUSTOM = {"openai-compatible": "http://127.0.0.1:8081/v1"}


def test_a_keyless_custom_server_is_a_reachable_model():
    cfg = Config(provider="openai-compatible:m", base_urls=dict(CUSTOM))
    status = servers(cfg, models("m"))
    assert status["openai-compatible"].startswith("reachable")
    assert "openai-compatible" in cli._local_up(list(status.items()))
    # No model list is no proof that it cannot answer.
    status = servers(cfg, httpx.MockTransport(lambda r: httpx.Response(404)))
    assert "openai-compatible" in cli._local_up(list(status.items()))
    # Not chosen: not asked.
    assert "openai-compatible" not in servers(Config(base_urls=dict(CUSTOM)), models("m"))


def test_a_custom_server_that_is_off_is_named():
    fixes = []
    cfg = Config(provider="openai-compatible:m", base_urls=dict(CUSTOM))
    cli._model_fixes(fixes, {"openai"}, set(), cfg, (None, None))
    assert fixes and "127.0.0.1:8081" in fixes[0]


@pytest.mark.parametrize("vendor", ["lmstudio", "vllm"])
def test_a_model_the_local_server_does_not_list_is_named(vendor):
    status = servers(Config(provider=f"{vendor}:vision:4b"), models("vision:8b"))
    assert LISTED in status[vendor] and vendor in cli._local_up(list(status.items()))
    status = servers(Config(provider=f"{vendor}:vision:8b"), models("vision:8b"))
    assert LISTED not in status[vendor]


def speech(model, *names):
    def answer(request):
        return httpx.Response(200, json={"data": [{"id": n} for n in names]})

    real = httpx.AsyncClient
    with pytest.MonkeyPatch.context() as m:
        m.setattr(stt.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
        return cli.voice_check(Config(stt=f"whisper-local:{model}" if model else "whisper-local"))


def test_a_speech_model_the_local_server_does_not_list_is_named():
    line, fix = speech("small.en", "small")
    assert "answers" in line and "small.en" in fix
    assert speech("small", "small")[1] is None
    assert speech("", "small")[1] is None  # none asked for
    assert speech("small.en")[1] is None  # an empty list proves nothing


def test_ping_spec_alone_pings(doctor):  # noqa: F811
    calls, _ = doctor("--ping-spec", "gemini:first")
    assert calls == ["first"]


def test_a_ping_of_nothing_is_not_all_good(doctor, monkeypatch):  # noqa: F811
    monkeypatch.delenv("TEST_GEMINI_KEY")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    calls, output = doctor("--ping", provider="ollama:m")
    assert calls == [] and "Nothing was pinged" in output and "All good" not in output


def test_a_ping_of_another_model_says_so(doctor):  # noqa: F811
    _, output = doctor("--ping", "--ping-spec", "gemini:first")
    assert "gemini:selected was not pinged" in " ".join(output.split())
    _, output = doctor("--ping", "--ping-spec", "gemini:selected")
    assert "was not pinged" not in output


def test_a_listener_is_not_called_the_brain(doctor, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(cli, "_port_open", lambda host, port: seen.append(port) or True)
    _, output = doctor("--port", "8799")
    assert seen == [8799] and "127.0.0.1:8799" in output
    assert "8799: running" not in output and "did not check that it is Open PA" in " ".join(output.split())


@pytest.mark.parametrize(
    "data, word",
    [
        (b'{"version": 1, "apps": {"\xff": []}}', "cannot be read"),
        (b'{"version": 2, "apps": {}}', "newer"),
        (b'{"version": 1, "apps": {}}', ""),
        (b'\xef\xbb\xbf{"apps": {}}', ""),  # Notepad's mark: the reader takes it
    ],
)
def test_damaged_or_newer_notes_are_named(tmp_path, data, word):
    path = tmp_path / datadir.NOTES_FILE
    path.write_bytes(data)
    said = datadir._notes_problem(path)
    assert word in said and bool(said) == bool(word)


def test_the_apps_timing_logs_are_counted(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    for name in ("20261218-143523-1e5410.jsonl", f"s_{'0a' * 16}.jsonl", "other.jsonl"):
        (runs / name).write_text(json.dumps({}))
    assert "2 timing log(s)" in "\n".join(datadir.report(tmp_path))


def test_a_variable_that_overrides_the_file_is_named(tmp_path, monkeypatch):
    path = tmp_path / "c.toml"
    path.write_text('provider = "ollama:a"\ndecider = "local"\n')
    monkeypatch.delenv("OPENPA_PROVIDER", raising=False)
    assert "OPENPA_PROVIDER" not in " ".join(cli.doctor_notes(load_config(path)))
    monkeypatch.setenv("OPENPA_PROVIDER", "ollama:secret-name")
    notes = " ".join(cli.doctor_notes(load_config(path)))
    assert "OPENPA_PROVIDER" in notes and "secret-name" not in notes


def test_the_language_canary_will_use_is_named(monkeypatch):
    monkeypatch.setenv("OPENPA_SPEECH_LANGUAGE", "en")
    monkeypatch.setattr(local_speech, "problem", lambda spec: None)
    line, _ = cli.voice_check(Config(stt="canary:180m-flash", stt_language="zh"))
    assert "language Chinese" not in line and "English" in line and "does not know Chinese" in line
    line, _ = cli.voice_check(Config(stt="canary:180m-flash", stt_language="de"))
    assert "does not know" not in line
