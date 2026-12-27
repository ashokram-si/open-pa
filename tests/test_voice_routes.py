"""Hosted speech and Live need their own yes and are counted (voice_routes.py)
when the AI list is in use. No network, no real company."""

import asyncio

import pytest

from openpa import route_settings, voice_routes
from openpa.config import Config
from openpa.server import session as session_mod
from openpa.server.session import LiveStartError, Session
from openpa.voice_routes import LIVE, SPEECH, VoiceNotAllowed


def cfg(tmp_path, **kw):
    kw = {"provider": "routes:", "stt": "openai:whisper-1", "live_provider": "gemini-live:x", **kw}
    return Config(data_dir=str(tmp_path / "data"), runs_dir=str(tmp_path / "runs"), **kw)


def accept(c, *ids):
    for rid in ids:
        route_settings.open_ledger(c).accept(voice_routes.by_id(rid, c))


def used(c, rid):
    return route_settings.open_ledger(c).used(rid)[0]


class Speech:
    name = "fake speech"

    def __init__(self):
        self.heard = []

    async def transcribe(self, pcm, rate):
        self.heard.append(pcm)
        return "open notes"


def session(c, monkeypatch, stt=None):
    if stt is not None:
        monkeypatch.setattr(session_mod, "make_stt", lambda spec, _cfg: stt)
    monkeypatch.setattr(session_mod.local_speech, "downloaded", lambda exclude=None: None)
    s = Session(c, None)
    s.owner = True
    s.sent = []

    async def emit(kind, **data):
        s.sent.append((kind, data))

    s.emit = emit
    return s


def test_who_gets_the_voice(tmp_path):
    c = cfg(tmp_path)
    assert voice_routes.route(SPEECH, "openai:whisper-1", c).label == "OpenAI (your voice)"
    r = voice_routes.route(LIVE, "gemini-duplex:x", c)
    assert (r.id, r.label) == ("live:gemini", "Google Gemini (your voice and your screen, while Live is on)")
    assert voice_routes.route(LIVE, "qwen:x", c).label.startswith("Alibaba Cloud")
    for spec in ("off", "fake:x", "whisper-local", "parakeet:v3", "openai-compatible:x"):
        assert voice_routes.route(SPEECH, spec, c) is None, spec
    c.base_urls["openai-compatible"] = "https://speech.example.com/v1"
    assert voice_routes.route(SPEECH, "openai-compatible:x", c).label == (
        "Another AI server, through speech.example.com (your voice)"
    )
    # Another address than the company's own is named, and needs a new yes.
    accept(c, "speech:openai")
    c.base_urls["openai"] = "https://proxy.example.com/v1"
    assert "through proxy.example.com" in voice_routes.route(SPEECH, c.stt, c).label
    with pytest.raises(VoiceNotAllowed):
        voice_routes.check(SPEECH, c.stt, c)


def test_speech_is_not_sent_before_a_yes_and_counts_after_it(tmp_path, monkeypatch):
    c, stt = cfg(tmp_path), Speech()
    s = session(c, monkeypatch, stt)

    async def go():
        with pytest.raises(VoiceNotAllowed) as refused:
            await s.transcribe(b"voice")
        assert "OpenAI" in refused.value.detail and "nothing was sent" in refused.value.detail
        assert len(str(refused.value)) <= 40  # the overlay's line
        assert stt.heard == [] and used(c, "speech:openai") == 0
        accept(c, "speech:openai")
        assert await s.transcribe(b"voice") == "open notes"
        assert await s.transcribe(b"voice") == "open notes"
        assert used(c, "speech:openai") == 2
        # Taken back: the next recording stays here.
        route_settings.open_ledger(c).withdraw("speech:openai")
        with pytest.raises(VoiceNotAllowed):
            await s.transcribe(b"voice")
        assert len(stt.heard) == 2

    asyncio.run(go())


def test_a_refused_recording_goes_to_speech_on_this_computer(tmp_path, monkeypatch):
    c, hosted, here = cfg(tmp_path), Speech(), Speech()
    s = session(c, monkeypatch)
    monkeypatch.setattr(session_mod, "make_stt", lambda spec, _cfg: hosted if spec == c.stt else here)
    monkeypatch.setattr(session_mod.local_speech, "downloaded", lambda exclude=None: "parakeet:v3")
    assert asyncio.run(s.transcribe(b"voice")) == "open notes"
    assert hosted.heard == [] and here.heard == [b"voice"]


def test_a_yes_for_the_screen_is_not_a_yes_for_the_voice(tmp_path):
    c = cfg(tmp_path)
    settings, ledger = route_settings.open_settings(c), route_settings.open_ledger(c)
    ledger.accept(route_settings.one("openai", settings.rows.get("openai", {}), c).route)
    ledger.accept(route_settings.one("gemini", settings.rows.get("gemini", {}), c).route)
    for job, spec in ((SPEECH, c.stt), (LIVE, c.live_provider)):
        with pytest.raises(VoiceNotAllowed):
            voice_routes.check(job, spec, c)
    accept(c, "speech:openai")
    with pytest.raises(VoiceNotAllowed):
        voice_routes.check(LIVE, "openai:x", c)


def test_live_does_not_start_before_a_yes(tmp_path, monkeypatch):
    c = cfg(tmp_path)
    s = session(c, monkeypatch)
    made = []

    def make(spec, *_a, **_k):
        made.append(spec)
        raise RuntimeError("no network here")

    monkeypatch.setattr("openpa.live.make_backend", make)

    async def go():
        with pytest.raises(LiveStartError):
            await s.live_start()
        kind, data = s.sent[-1]
        assert kind == "live.state" and data["on"] is False and "Google Gemini" in data["error"]
        assert made == [] and used(c, "live:gemini") == 0
        accept(c, "live:gemini")
        with pytest.raises(LiveStartError):
            await s.live_start()
        # Each try to connect is one request, a fallback of the same company too.
        assert made and used(c, "live:gemini") == len(made)

    asyncio.run(go())


def test_live_sends_screen_crops_to_no_second_company(tmp_path):
    c = cfg(tmp_path)
    google = "gemini-computer-use:gemini-3.5-flash-lite"
    assert voice_routes.grounder(google, "gemini-live:x", c) == google
    assert voice_routes.grounder(google, "openai-realtime:x", c) == ""
    assert voice_routes.grounder("ollama:qwen3-vl", "openai-realtime:x", c) == "ollama:qwen3-vl"
    assert voice_routes.grounder("", "gemini-live:x", c) == ""
    c.provider = "openai:x"  # named directly: as before
    assert voice_routes.grounder(google, "openai-realtime:x", c) == google


def test_a_directly_named_provider_has_no_list_to_check(tmp_path):
    c = cfg(tmp_path, provider="openai:gpt-6-luna")
    assert voice_routes.check(SPEECH, c.stt, c) is None
    stt = Speech()
    assert voice_routes.speech(stt, c) is stt


def test_the_state_lists_each_voice_receiver_once(tmp_path):
    c = cfg(tmp_path)
    accept(c, "live:gemini")
    rows = {r["id"]: r for r in voice_routes.state(c)}
    assert set(rows) == {"speech:openai", "live:gemini", "live:openai"}
    assert rows["live:gemini"]["accepted"] and not rows["speech:openai"]["accepted"]
    assert rows["speech:openai"]["in_use"] and not rows["live:openai"]["in_use"]
    assert rows["live:openai"]["key_env"] == "OPENAI_API_KEY"


@pytest.mark.parametrize("stt", ["gemini:gemini-3.5-flash-lite", "deepseek:asr", "openai:gpt-4o-mini-transcribe"])
def test_a_picked_company_without_its_key_can_still_be_allowed(tmp_path, monkeypatch, stt):
    """The app brings the key only after the yes, so the list has to name the
    picked company before that (Plane OPA-ai-30)."""
    from openpa.cli import serve_notes

    for name in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    c = cfg(tmp_path, stt=stt, decider="local")
    serve_notes(c)
    assert c.stt == stt
    row = next(r for r in voice_routes.state(c) if r["id"] == f"speech:{stt.split(':')[0]}")
    assert row["in_use"] and not row["accepted"]
    s = session(c, monkeypatch)
    with pytest.raises(VoiceNotAllowed):
        asyncio.run(s.speech().transcribe(b"\0" * 4800, 24000))
    assert used(c, row["id"]) == 0


def test_speech_on_this_computer_has_no_company_in_use(tmp_path):
    for stt in ("system", "parakeet:v3"):
        rows = voice_routes.state(cfg(tmp_path, stt=stt))
        assert not [r for r in rows if r["job"] == SPEECH and r["in_use"]]
