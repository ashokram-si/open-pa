"""Keys and passwords Open PA was not told about are hidden too.

Seen in OpenUltron pull request 246 (cookies, tokens and passwords left in saved text). The
second test is OpenJarvis pull request 1069 and NOCA 65: hiding must not
damage ordinary text.
"""

import pytest

from openpa.redact import MARK, redact

# Built from parts, so no secret scanner takes them for real ones.
FILL = "abcDEF0123456789" * 3
KEYS = ["gsk" + "_" + FILL, "AQ" + ".Ab8RN6" + FILL, "hf" + "_" + FILL[:34], "ghp" + "_" + FILL[:36],
        "github" + "_pat_" + FILL, "AKIA" + "IOSFODNN7" + "EXAMPLE"]  # fmt: skip


@pytest.mark.parametrize("key", KEYS)
def test_a_key_of_a_known_shape_is_hidden(key):
    assert redact(f"use {key}, then go on") == f"use {MARK}, then go on"


@pytest.mark.parametrize("end", ["\n-----END OPENSSH PRIVATE KEY-----", ""])
def test_a_private_key_is_hidden_even_when_cut(end):
    text = redact("key:\n-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1r\nQUJD" + end)
    assert "b3Blbn" not in text and "QUJD" not in text


@pytest.mark.parametrize("text", [
    "Cookie: session=abcdef123456; other=zzzzzzzz1",
    "set-cookie: other=zzzzzzzz1; Path=/; session=abcdef123456",
    "password=abcdef123456 other=x",
    "PGPASSWORD=abcdef123456 psql",
])  # fmt: skip
def test_cookies_and_passwords_are_hidden(text):
    assert "abcdef123456" not in redact(text)


@pytest.mark.parametrize("text", [
    "Version 2.10.33.4 at 192.168.1.20", "Type your password: then press Return", "Forgot password?",
    "Cookie: the dough needs an hour", "open hf_docs and gsk_notes.txt", "AKIA is a kind of ship", "AQ.NET",
])  # fmt: skip
def test_ordinary_text_stays_as_it_was(text):
    assert redact(text) == text
