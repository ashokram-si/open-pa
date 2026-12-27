"""No file command moves Open PA's own data away: that would turn undo off."""

import pytest

from openpa.undo.files import FileActions, Refused
from openpa.undo.journal import Journal


@pytest.mark.parametrize("where", [".openpa", ".config/openpa", ".OpenPA"])
def test_no_file_command_touches_open_pas_own_data(monkeypatch, tmp_path, where):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    own = tmp_path / where.replace("OpenPA", "openpa")
    own.mkdir(parents=True)
    (own / "undo.sqlite").write_text("history")
    other = tmp_path / "Desktop"
    other.mkdir()
    journal = Journal(other / "journal.sqlite")
    named = tmp_path / where
    with pytest.raises(Refused, match="own data"):
        FileActions(journal, [named])
    if where == ".config/openpa":  # its parent can be named, it still stays
        with pytest.raises(Refused, match="own data"):
            FileActions(journal, [own.parent]).move("t", str(own), str(own.parent / "gone"))
    files = FileActions(journal, [other])
    with pytest.raises(Refused, match="own data"):  # a history kept somewhere else
        files.trash("t", str(other / "journal.sqlite"))
    assert (own / "undo.sqlite").read_text() == "history"
