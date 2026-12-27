"""OPA-sec-27: Finder's own file in a folder Open PA created."""

import pytest

from openpa.undo.engine import Conflict
from openpa.undo.files import FileActions
from openpa.undo.journal import Journal


@pytest.fixture
def made(tmp_path):
    root = tmp_path.resolve() / "Documents"
    root.mkdir()
    files = FileActions(Journal(tmp_path / "undo.sqlite"), [root])
    return files, files.create_folder("t", root / "New"), root / "New"


def test_a_folder_finder_looked_at_is_removed(made):
    files, action, folder = made
    (folder / ".DS_Store").write_bytes(b"x")
    files.undo(action)
    assert not folder.exists()


def test_a_folder_with_the_users_file_stays_whole(made):
    files, action, folder = made
    (folder / ".DS_Store").write_bytes(b"x")
    (folder / "mine.txt").write_text("x")
    with pytest.raises(Conflict):
        files.undo(action)
    assert sorted(p.name for p in folder.iterdir()) == [".DS_Store", "mine.txt"]


def test_a_folder_of_that_name_is_not_finders(made):
    files, action, folder = made
    (folder / ".DS_Store").mkdir()
    with pytest.raises(Conflict):
        files.undo(action)
    assert (folder / ".DS_Store").is_dir()
