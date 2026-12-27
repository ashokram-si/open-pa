"""The name "Open PA" is read as a name, however speech to text writes it,
and never swallows a request that only starts the same way."""

import pytest

from openpa.wake import one_word


@pytest.mark.parametrize(
    "text, want",
    [
        ("Open PA, stop", "openpa, stop"),
        ("hey open pa open my mail", "hey openpa open my mail"),
        ("OpenPA stop", "openpa stop"),
        ("open-pa stop", "openpa stop"),
        ("Open P.A., stop", "openpa, stop"),
        ("Open P. A. stop", "openpa stop"),
        ("open p a stop", "openpa stop"),
        ("Close it, Open PA.", "Close it, openpa."),
    ],
)
def test_the_name_becomes_one_word(text, want):
    assert one_word(text) == want


@pytest.mark.parametrize(
    "text",
    ["open pages", "open Pandora", "open Paint", "open a PA system page", "reopen pa", "open p.aspx", "open the PA"],
)
def test_other_requests_are_left_alone(text):
    assert one_word(text) == text
