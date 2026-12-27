"""Ordinary words must not ask, and a busy journal is not a damaged one."""

import threading

import pytest

from openpa.undo import journal as j
from openpa.undo.boundary import Boundary
from openpa.undo.classify import classify
from openpa.undo.journal import Journal

limits = Boundary.from_request


@pytest.mark.parametrize(
    "text", ["12/03/2026 at 10:30", "2026-12-03", "$1,250.00", "1 000 000", "10 20 30 40 50 60 70", "1200\n3400\n5600"]
)
def test_dates_prices_and_columns_are_not_phone_numbers(text):
    assert limits("tidy the title").content(text) == ""


def test_a_phone_number_still_asks():
    assert limits("tidy the title").content("call +44 20 7946 0958")


def test_a_quoted_folder_keeps_its_space():
    b = limits('sort "~/My Files"')
    assert not b.folder("~/My Files/a") and b.folder("~/My")


def test_an_app_by_its_short_name():
    b = limits("open Chrome")
    assert not b.app("Google Chrome") and b.app("Mail")


@pytest.mark.parametrize("key", ["shift", "cmd", "option", "control"])
def test_a_held_modifier_alone_changes_nothing(key):
    assert classify("hold", {"key": key}) == j.NO_EFFECT


def test_the_check_is_steady_while_another_action_is_saved(tmp_path):
    book = Journal(tmp_path / "undo.sqlite")
    writer = Journal(tmp_path / "undo.sqlite")
    end = threading.Event()

    def write():
        while not end.is_set():
            writer.prepare("t", "ui.type", j.UNSURE, {"label": "x"})

    thread = threading.Thread(target=write)
    thread.start()
    try:
        for _ in range(150):
            book.verify()  # raises when it finds damage
    finally:
        end.set()
        thread.join()


def test_volume_music_and_a_screenshot_change_nothing_to_undo():
    """OPA-ai-47: said out loud, they ran only after a question."""
    for key in ("volumeup", "volumedown", "mute", "playpause", "nexttrack", "previoustrack"):
        assert classify("press", {"keys": [key]}) == j.NO_EFFECT
    for keys in (["cmd", "shift", "3"], ["cmd", "printscreen"]):
        assert classify("press", {"keys": keys, "said": True}) == j.NO_EFFECT
        assert classify("press", {"keys": keys}) == j.UNSURE
    assert classify("press", {"keys": ["cmd", "volumeup"]}) == j.UNSURE


@pytest.mark.parametrize(
    "said",
    [
        "Turn on dark mode",
        "turn Bluetooth off",
        "connect to the Wi-Fi",
        "change my wallpaper",
        "make the text size bigger",
    ],
)
def test_naming_a_setting_names_the_settings_app(said):
    """OPA-ai-49: these ask for System Settings without saying so."""
    b = Boundary.from_request(said, front_app="Finder")
    for app in ("System Settings", "System Preferences", "Settings"):
        assert b.app(app) == "", app
    assert b.app("Terminal") and b.app("Mail")


@pytest.mark.parametrize("said", ["", "Write to Ana", "tidy my Downloads", "read this page about dark chocolate"])
def test_other_requests_still_ask_before_settings_open(said):
    assert Boundary.from_request(said, front_app="Safari").app("System Settings")
