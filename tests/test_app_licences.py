"""The licence list for the Windows app names every package and carries its text."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import app_licences  # noqa: E402


def package(tmp_path, name, text=None, licence="MIT"):
    folder = tmp_path / name
    folder.mkdir()
    if text:
        (folder / "LICENSE-MIT").write_text(text, encoding="utf-8")
    return {"name": name, "version": "1.0", "licence": licence, "source": "https://example.com", "folder": folder}


def test_a_shared_text_is_printed_once_with_all_its_packages(tmp_path):
    out, problems = app_licences.collect([package(tmp_path, "a", "Same text"), package(tmp_path, "b", "Same text")])
    assert problems == []
    assert out.count("Same text") == 1
    assert "Used by: a 1.0, b 1.0" in out


def test_a_package_without_text_or_licence_is_reported(tmp_path):
    _, problems = app_licences.collect([package(tmp_path, "new"), package(tmp_path, "none", "Text", licence=None)])
    assert len(problems) == 2


def test_a_reviewed_package_without_a_file_gets_its_licence_and_owner(tmp_path):
    out, problems = app_licences.collect([package(tmp_path, "tts")])
    assert problems == []
    assert "Copyright: Nolan Darilek" in out
    assert "Permission is hereby granted" in out


def test_every_reviewed_entry_has_a_licence_text():
    assert all(len(text) > 500 for text in app_licences.known_without_text().values())
