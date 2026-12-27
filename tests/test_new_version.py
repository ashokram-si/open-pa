"""Telling people about a new version (OPA-oth-9), against a fake GitHub on
127.0.0.1: one plain request a day at most, and only a link comes out."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fake_github import FakeGitHub  # noqa: E402
from openpa import new_version, update  # noqa: E402
from openpa.cli import main  # noqa: E402
from openpa.update import Feed  # noqa: E402

DAY = 24 * 3600
PAGE = "https://github.com/ashokram-si/open-pa/releases/tag/"


@pytest.fixture
def gh(tmp_path):
    root = tmp_path / "feed"
    root.mkdir()
    with FakeGitHub(root) as fake:
        yield fake


def publish(gh, *tags, **kw):
    rows = [{"tag_name": t, "draft": False, "prerelease": False, "assets": [], **kw} for t in tags]
    (gh.root / "releases.json").write_text(json.dumps(rows))


def look(gh, tmp_path, now=1_000_000.0, current="0.3.1"):
    return new_version.look(current, tmp_path / "data", Feed.loopback(gh.base), now=now)


def test_a_newer_release_gives_its_page_and_nothing_is_downloaded(gh, tmp_path):
    publish(gh, "v0.4.0", "v0.10.0", "v0.9.0", "v11.0.0-beta", "nonsense")
    assert look(gh, tmp_path) == {
        "status": "available",
        "current": "0.3.1",
        "version": "0.10.0",
        "url": PAGE + "v0.10.0",
    }
    assert [p.name for p in (tmp_path / "data").iterdir()] == [new_version.FILE_NAME]


def test_the_request_says_nothing_about_the_user(gh, tmp_path):
    look(gh, tmp_path)
    ((method, path, headers, body),) = gh.requests
    assert (method, path, body) == ("GET", "/api/repos/ashokram-si/open-pa/releases?per_page=20", 0)
    assert {k.lower() for k in headers} == {"host", "accept", "user-agent"}
    assert headers["User-Agent"] == "OpenPA-update-check"  # no version, no system


@pytest.mark.parametrize("answer", ["fine", "broken", "gone"])
def test_at_most_one_request_a_day_whatever_the_answer_was(gh, tmp_path, answer):
    publish(gh, "v0.4.0")
    if answer == "broken":
        (gh.root / "releases.json").write_text("<html>")
    base = Feed.loopback("http://127.0.0.1:9") if answer == "gone" else Feed.loopback(gh.base)
    first = new_version.look("0.3.1", tmp_path / "data", base, now=1000.0)
    assert first["status"] == ("available" if answer == "fine" else "not_known")
    asked = len(gh.requests)
    assert look(gh, tmp_path, 1000.0 + DAY - 1)["status"] == first["status"]
    assert len(gh.requests) == asked, "not again within the day"
    assert look(gh, tmp_path, 1000.0 + DAY)["status"] != "not_known" or answer == "broken"
    assert len(gh.requests) == asked + 1


def test_after_updating_the_remembered_version_is_no_longer_news(gh, tmp_path):
    publish(gh, "v0.4.0")
    assert look(gh, tmp_path)["status"] == "available"
    assert look(gh, tmp_path, current="0.4.0") == {"status": "up_to_date", "current": "0.4.0"}
    assert len(gh.requests) == 1


def test_a_clock_that_went_back_does_not_stop_it_for_years(gh, tmp_path):
    look(gh, tmp_path, now=9_000_000.0)
    look(gh, tmp_path, now=1_000_000.0)
    assert len(gh.requests) == 2


def test_nothing_is_asked_when_that_can_not_be_remembered(gh, tmp_path):
    (tmp_path / "data").write_text("a file where the folder should be")
    assert look(gh, tmp_path)["status"] == "not_known"
    assert gh.requests == []


@pytest.mark.parametrize("kw", [{"draft": True}, {"prerelease": True}])
def test_drafts_and_trial_versions_are_not_news(gh, tmp_path, kw):
    publish(gh, "v0.9.0", **kw)
    assert look(gh, tmp_path)["status"] == "up_to_date"


def test_the_page_is_never_taken_from_the_answer(gh, tmp_path):
    publish(gh, "v0.4.0", html_url="https://evil.example/", name="Click here")
    out = look(gh, tmp_path)
    assert out["url"] == PAGE + "v0.4.0" and "evil" not in json.dumps(out)


def test_a_damaged_note_of_the_last_time_is_replaced(gh, tmp_path):
    (tmp_path / "data").mkdir()
    for junk in ("", "[]", '{"asked": "x"}', '{"asked": 1000000, "newest": "9.9.9 <b>"}'):
        (tmp_path / "data" / new_version.FILE_NAME).write_text(junk)
        assert look(gh, tmp_path)["status"] in ("up_to_date", "not_known")


def test_one_request_means_no_redirect_is_followed(monkeypatch, tmp_path):
    class Reply:
        status = 302

        def getheader(self, _name):
            return "https://github.com/elsewhere"

    sent = []

    class Conn:
        def __init__(self, host, *a, **k):
            sent.append(host)

        putrequest = putheader = endheaders = close = lambda *a, **k: None

        def getresponse(self):
            return Reply()

    monkeypatch.setattr(update.http.client, "HTTPSConnection", Conn)
    assert new_version.look("0.3.1", tmp_path, Feed())["status"] == "not_known"
    assert sent == ["api.github.com"]


def test_the_command_the_apps_run(gh, tmp_path, monkeypatch, capsys):
    publish(gh, "v99.0.0")
    monkeypatch.setenv(update.TEST_FEED_ENV, gh.base)
    monkeypatch.setenv("OPENPA_DATA_DIR", str(tmp_path / "data"))
    assert main(["update", "notice", "--json", "--current", "0.3.1"]) == 0
    assert json.loads(capsys.readouterr().out)["url"] == PAGE + "v99.0.0"
    # The switched-off updater stays off next to it.
    assert update.UPDATES_ENABLED is False
