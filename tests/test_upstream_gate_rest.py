"""Freefall gate issues 2684 (fixed) and 2048 and 3417 (open: they ask too often)."""

import asyncio

import pytest
from brain_host import as_brain_host
from test_repeat_sends import _brain

from openpa.safety.gate import search_or_address_field


@pytest.mark.parametrize(
    "name",
    [
        "Address and search bar",
        "Barre d'adresse et de recherche",
        "Barre d\u2019adresse et de recherche",
        "Adress- und Suchleiste",
        "Barra de direcciones y de búsqueda",
    ],
)
def test_chromes_address_bar_is_known_in_other_languages(name):
    assert search_or_address_field({"role": "AXTextField", "title": name})
    assert not search_or_address_field({"role": "AXTextArea", "title": name})
    assert not search_or_address_field({"role": "AXTextField", "title": f"{name} de livraison"})


@pytest.mark.xfail(strict=True, reason="freefall 3417: a click to the next form field counts as a send in Drive")
def test_filling_in_a_form_over_two_turns_does_not_ask(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    turns = ['click 20 20\ntype "Sam Lee"\nclick 20 30\ntype "sam@example.com"\n', 'click 20 40\ntype "Friday"\n']
    brain, _, asked, _ = _brain(turns, max_turns=2)
    asyncio.run(
        brain.run("Fill in the form: name Sam Lee, email sam@example.com, message Friday. Then save the draft.")
    )
    assert asked == []


@pytest.mark.xfail(strict=True, reason="freefall 2048: Return after `type` in the address bar asks in the same reply")
def test_return_after_typing_an_address_does_not_ask(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    brain, backend, asked, _ = _brain(['type "example.com"\npress return\n'], max_turns=1, confirmations=True)
    bar = {"role": "AXTextField", "title": "Address and search bar"}
    monkeypatch.setattr(brain, "client_focus", lambda: bar)
    asyncio.run(brain.run("go to the site"))
    assert asked == []
