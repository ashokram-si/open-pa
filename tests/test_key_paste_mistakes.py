"""Small mistakes with a pasted key get fixed or named, not a riddle.

Seen in other projects: OpenJarvis 1192 (quotes kept around a key), OpenJarvis
pull request 1133 (a space after a key), OpenUltron 355 and 364 (Google answers
400, not 401, to a wrong key).
"""

import pytest

from openpa.config import Config
from openpa.providers.base import ProviderError, next_step


@pytest.mark.parametrize("pasted", ["sk-abc123def456 ", " sk-abc123def456", "sk-abc123def456\r\n", '"sk-abc123def456"', "'sk-abc123def456'\n"])  # fmt: skip
def test_spaces_and_quotes_around_a_key_are_dropped(monkeypatch, pasted):
    monkeypatch.setenv("OPENAI_API_KEY", pasted)
    assert Config().api_key("openai") == "sk-abc123def456"


def test_a_blank_key_is_no_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", " \n")
    assert Config().api_key("openai") is None
    assert Config().api_key_source("openai") is None


def test_googles_answer_to_a_wrong_key_says_to_enter_it_again():
    wrong = ProviderError("HTTP 400 from generativelanguage.googleapis.com: API key not valid. Please pass a valid API key. (INVALID_ARGUMENT)", status=400)  # fmt: skip
    assert "Re-enter the key" in next_step(wrong)
    assert next_step(ProviderError("HTTP 400 from example.test: image too large", status=400)) is None


def test_a_key_saved_with_quotes_is_still_hidden_in_errors(monkeypatch):
    from openpa.redact import redact

    monkeypatch.setenv("OPENAI_API_KEY", '"plainkey0123456789abcdef"')
    assert "plainkey" not in redact("server said: bad key plainkey0123456789abcdef")
