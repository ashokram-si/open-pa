"""`openpa models` into a redirected Windows stream (upstream #3106): a model
id the code page lacks is escaped, and every row is still printed."""

import io
from contextlib import redirect_stdout

import pytest

from openpa import catalog, cli


@pytest.mark.parametrize(("encoding", "shown"), [("cp1252", r"org/\u6a21\u578b"), ("utf-8", "org/模型")])
def test_models_prints_every_row_whatever_the_encoding(monkeypatch, encoding, shown):
    rows = [catalog.Model(name, name, True, True) for name in ("org/模型", "org/next")]
    cached = catalog.Catalog("openrouter", rows, 1700000000, "cache")
    monkeypatch.setattr(catalog, "load", lambda *a, **k: cached)
    buf = io.BytesIO()
    with redirect_stdout(io.TextIOWrapper(buf, encoding=encoding, write_through=True)) as out:
        assert cli.main(["models", "--provider", "openrouter"]) in (0, None)
        text = buf.getvalue().decode(encoding)
        out.detach()
    assert shown in text and "org/next" in text
