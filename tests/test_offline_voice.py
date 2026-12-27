"""One recorded phrase to the action, the receipt and the undo, with the
network blocked for every process, and the block itself proven."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import no_network  # noqa: E402
import offline_voice  # noqa: E402

sys.path.remove(str(ROOT / "scripts"))
MODELS = os.environ.get("OPENPA_MODELS_DIR")  # conftest.py hides it from each test
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="needs macOS sandbox-exec and say")
# As scripts/check_bundle.py had them: they look right and block nothing.
LEAKY = '(version 1)(allow default)(deny network*)(allow network* (local ip "localhost:*") (remote ip "localhost:*"))'


def prove(rules):
    return subprocess.run(
        ["sandbox-exec", "-p", rules, sys.executable, "-c", "import no_network; no_network.prove(); print('blocked')"],
        cwd=ROOT / "scripts",
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_the_block_refuses_what_must_fail():
    done = prove(no_network.profile())
    assert done.returncode == 0 and done.stdout.strip() == "blocked", done.stderr


def test_a_speech_process_that_is_still_starting_is_asked_again():
    answers = iter([0, 0, 1])
    assert offline_voice.settled(lambda: next(answers)) == 1


def test_a_speech_process_that_stays_open_is_still_reported():
    assert offline_voice.settled(lambda: 0, limit=0.1) == 0


@pytest.mark.parametrize("rules", ["(version 1)(allow default)", LEAKY])
def test_the_proof_notices_a_missing_block(rules):
    done = prove(rules)
    assert done.returncode and "the network is not blocked: udp 192.0.2.1" in done.stderr


def test_a_process_outside_the_sandbox_is_noticed():
    with pytest.raises(SystemExit, match="may use the network"):
        offline_voice.all_blocked(os.getpid())


@pytest.mark.parametrize("engine", ["mac", "parakeet"])
def test_from_a_recording_to_the_undo(engine, monkeypatch, tmp_path):
    if engine == "mac" and not offline_voice.client():
        pytest.skip("needs the speech tool: cd app && swift build --product openpa-client")
    if engine == "parakeet":
        from openpa.audio import local_speech

        if MODELS:
            monkeypatch.setenv("OPENPA_MODELS_DIR", MODELS)
        if why := local_speech.problem("parakeet:v3"):
            pytest.skip(why)
    out = tmp_path / "rows.json"
    # The stand-in planner: what a real model writes is not this code's to promise.
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts/offline_voice.py"), "--quick", "--planner", "fake", "--engine", engine]
        + ["--out", str(out)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if "dictation is not ready" in done.stderr:
        pytest.skip("this Mac has no English dictation on the device")
    assert done.returncode == 0, done.stderr
    got = json.loads(out.read_text())
    assert got["network"].startswith("blocked") and got["processes_checked"] >= 1
    assert (got["apple_speech_processes_checked"] >= 1) == (engine == "mac")
    assert {r["by"] for r in got["rows"]} == {"instant", "model"}
    # The same sound gets another confidence each time (0.54 to 0.64 for the first
    # phrase), so the right words may also come as a question. Then nothing ran.
    asked = [r for r in got["rows"] if r["end"] == "speech.heard"]
    for r in asked:
        words = [offline_voice.plain(t) for t in (r["error"]["text"], r["said"])]
        assert words[0] == words[1] and not r["lines"], r
    done = [r for r in got["rows"] if r not in asked]
    assert len(asked) <= 2
    for r in done:
        assert r["did"] and r["receipt"], r
        if "undo" in r:
            assert r["undo"] != "missed" and r["undone"], r
    assert sum("undo" in r for r in done) >= 4


def test_only_this_macs_own_speech_process_counts():
    own = (
        "/System/Library/Frameworks/Speech.framework/Versions/A/XPCServices/localspeechrecognition.xpc/Contents/MacOS/"
    )
    phone = "/private/var/run/com.apple.security.cryptexd/mnt/x/Library/Developer/CoreSimulator/Profiles/Runtimes/y/"
    assert offline_voice.is_apples_speech(own + "localspeechrecognition")
    assert not offline_voice.is_apples_speech(phone + "localspeechrecognition")
    assert not offline_voice.is_apples_speech("/System/Library/PrivateFrameworks/CoreSpeech.framework/corespeechd")
