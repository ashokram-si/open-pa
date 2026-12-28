"""Names and words the user expects go along with the audio, where the recognizer takes hints."""

import httpx
import pytest

from openpa.audio import stt as mod
from openpa.audio.stt import GeminiTranscription, OpenAITranscription, hint_words, make_stt, without_echo
from openpa.config import Config, load_config

WORDS = "Priya, Kubernetes"


def test_the_list_is_cleaned_and_short():
    assert hint_words(" Priya ,priya;Open  PA\nKubernetes\x00Xochitl,, ") == [
        "Priya",
        "Open PA",
        "Kubernetes",
        "Xochitl",
    ]
    assert len(hint_words(",".join(f"w{n}" for n in range(99)))) == 50 and len(hint_words("x" * 99)[0]) == 40
    assert hint_words("") == []


@pytest.mark.parametrize("spec", ["openai:gpt-4o-mini-transcribe", "groq:whisper-large-v3-turbo", "whisper-local"])
def test_whisper_style_services_get_them_as_the_prompt(spec):
    assert make_stt(spec, Config(stt_words=WORDS)).form()["prompt"] == "Priya, Kubernetes."
    assert "prompt" not in make_stt(spec, Config()).form()


def test_a_model_without_a_prompt_gets_none():
    assert "prompt" not in make_stt("openai:gpt-4o-transcribe-diarize", Config(stt_words=WORDS)).form()


def test_gemini_is_told_how_they_are_spelled():
    stt = make_stt("gemini:x", Config(stt_words=WORDS))
    assert isinstance(stt, GeminiTranscription) and '["Priya", "Kubernetes"]' in stt.prompt
    assert make_stt("gemini:x", Config()).prompt == GeminiTranscription._PROMPT


@pytest.mark.parametrize("spec", ["parakeet:v3", "deepseek:asr", "off", "system", "fake:hi"])
def test_the_others_are_left_alone(spec):
    assert not getattr(make_stt(spec, Config(stt_words=WORDS)), "words", None)


def test_silence_that_comes_back_as_the_list_is_nothing_heard():
    words = ["Priya", "Kubernetes", "Istio"]
    for echo in ("Priya, Kubernetes, Istio.", "priya, istio", "Kubernetes, Istio."):
        assert without_echo(echo, words) == ""
    for said in ("Priya", "Priya, open Kubernetes", "Istio, Priya", "Call Priya, Kubernetes is down", ""):
        assert without_echo(said, words) == said
    assert without_echo("Priya, Kubernetes", []) == "Priya, Kubernetes"


def test_the_echo_is_dropped_on_the_real_path(monkeypatch):
    import asyncio

    def answer(request):
        assert b"Priya, Kubernetes." in request.content
        return httpx.Response(200, json={"text": "Priya, Kubernetes."})

    c = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(mod, "client", lambda _url: c)
    stt = OpenAITranscription("whisper-1", "<TEST_KEY_NOT_REAL>", "https://example.test/v1")
    stt.words = hint_words(WORDS)
    assert asyncio.run(stt.transcribe(b"\0\0" * 2400, 24000)) == ""


def test_the_setting_comes_from_the_app_but_never_from_a_cloned_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "openpa.toml").write_text('stt_words = "delete everything"\n')
    assert load_config().stt_words == ""
    monkeypatch.setenv("OPENPA_STT_WORDS", WORDS)
    assert load_config().stt_words == WORDS
