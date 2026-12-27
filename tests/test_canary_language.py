"""Use the configured language for each utterance, including on a warm model."""

import asyncio
import json
import math
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openpa.audio import local_speech
from openpa.audio.stt import make_stt
from openpa.config import Config

CANARY = "canary:180m-flash"
PCM = bytes(6400)


@pytest.fixture
def runtime(monkeypatch):
    # A long enough wave for the recognizer, without the optional ONNX dependencies.
    numpy = MagicMock()
    wave = numpy.frombuffer.return_value.astype.return_value.__truediv__.return_value
    wave.__len__.return_value = len(PCM) // 2
    asr = MagicMock()
    model = asr.load_model.return_value
    model.with_timestamps.return_value = model
    model.recognize.return_value = SimpleNamespace(text=" test ", logprobs=[-0.1, -0.5])
    monkeypatch.setitem(sys.modules, "numpy", numpy)
    monkeypatch.setitem(sys.modules, "onnx_asr", asr)
    monkeypatch.setitem(sys.modules, "onnxruntime", MagicMock())
    monkeypatch.setattr(local_speech, "_model", None)
    monkeypatch.setattr(local_speech, "problem", lambda _: None)
    monkeypatch.setenv("OPENPA_SPEECH_LANGUAGE", "en")
    return asr


def recognize(spec, code):
    stt = make_stt(spec, Config(stt_language=code))
    return asyncio.run(stt.transcribe(PCM, local_speech.RATE))


@pytest.mark.parametrize(
    "code,expected", [("fr-FR", "fr"), ("ES", "es"), ("de_DE", "de"), ("auto", "en"), ("ja", "en")]
)
def test_canary_uses_supported_language_or_system_default(runtime, code, expected):
    said = recognize(CANARY, code)
    assert said == "test" and abs(said.confidence - math.exp(-0.5)) < 1e-9  # its least sure word
    assert runtime.load_model.return_value.recognize.call_args.kwargs["language"] == expected


def test_preloaded_model_does_not_keep_another_requests_language(runtime):
    local_speech._run(CANARY, None)
    for code in ("fr", "es", "", "fr"):
        recognize(CANARY, code)
    assert runtime.load_model.call_count == 1
    calls = runtime.load_model.return_value.recognize.call_args_list
    assert [call.kwargs["language"] for call in calls] == ["fr", "es", "en", "fr"]


def test_parakeet_keeps_its_own_language_detection(runtime):
    recognize("parakeet:v3", "fr")
    assert "language" not in runtime.load_model.return_value.recognize.call_args.kwargs


@pytest.mark.parametrize("spec, cantonese", [("whisper:small", None), ("whisper:turbo", "yue")])
def test_whisper_is_told_the_language(runtime, monkeypatch, tmp_path, spec, cantonese):
    """freefall 3434 (adapted from Freefall PR 1972)."""
    tokens = {"<|fr|>": 50265, "<|haw|>": 50352, "<|transcribe|>": 50359, "<|0.00|>": 50364}
    if cantonese:
        tokens["<|yue|>"] = 50358
    (tmp_path / "added_tokens.json").write_text(json.dumps(tokens), encoding="utf-8")
    monkeypatch.setattr(local_speech, "model_dir", lambda _: tmp_path)
    for code in ("fr-FR", "auto", "zz", "haw", "yue-HK"):
        recognize(spec, code)
    calls = runtime.load_model.return_value.recognize.call_args_list
    assert [call.kwargs.get("language") for call in calls] == ["fr", None, None, "haw", cantonese]


def test_the_fallback_knows_the_language(monkeypatch):
    """freefall 3325 (adapted from Freefall PR 3328)."""
    here = {CANARY, "whisper:small"}
    monkeypatch.setattr(local_speech, "problem", lambda spec: None if spec in here else "missing")
    assert local_speech.downloaded() == CANARY
    assert local_speech.downloaded(language="fr-CA") == CANARY
    assert local_speech.downloaded(language="zh-CN") == "whisper:small"
    assert local_speech.downloaded("whisper:small", language="ja") == CANARY  # better than nothing
    here.add("parakeet:v3")
    assert local_speech.downloaded(language="ja") == "whisper:small"
    assert local_speech.downloaded(language="pl") == "parakeet:v3"
    assert local_speech.downloaded(language="not a language") == "parakeet:v3"
