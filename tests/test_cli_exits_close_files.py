"""freefall 2000: a voice run that ends early left its run log and its task
store open (the cases are from Freefall PR 2008)."""

import asyncio

import pytest

from openpa import cli
from openpa.audio.voice import TranscriptionFailed, VoiceDecisionFailed
from openpa.config import Config
from openpa.tasks import TaskStore
from openpa.telemetry import Telemetry
from test_voice_local import _fake_capture


@pytest.mark.parametrize(
    "said, code",
    [
        (None, 1),
        ("", 2),
        (TranscriptionFailed("HTTP 503"), 3),
        (VoiceDecisionFailed(), 3),
        (RuntimeError("no microphone"), 2),
        ("show me", 0),
    ],
)
def test_every_exit_closes_the_log_and_the_tasks(tmp_path, monkeypatch, said, code):
    _fake_capture(monkeypatch)

    async def start(args, cfg, decider, brain, out):
        if isinstance(said, Exception):
            raise said
        brain._voice_task = asyncio.create_task(asyncio.sleep(60))
        return said

    monkeypatch.setattr(cli, "_voice_start", start)
    closed = []
    for owner in (Telemetry, TaskStore):
        real = owner.close
        monkeypatch.setattr(owner, "close", lambda self, real=real: (closed.append(type(self)), real(self))[1])
    cfg = Config(
        provider="fake:demo", decider="fake", stt="fake:x", data_dir=str(tmp_path), runs_dir=str(tmp_path / "runs")
    )
    args = cli.build_parser().parse_args(["run", "--no-tap", "--quiet", "--voice"])
    assert asyncio.run(cli._run_async(args, cfg)) == code
    assert {Telemetry, TaskStore} <= set(closed)
