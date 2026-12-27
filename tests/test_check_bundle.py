"""scripts/check_bundle.py on made-up apps: each check fails for its own reason
(OPA-rel-5). The real bundle is checked by scripts/build_dmg.sh."""

import importlib.util
import plistlib
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_bundle", ROOT / "scripts/check_bundle.py")
cb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cb)


@pytest.fixture
def app(tmp_path):
    a = tmp_path / "OpenPA.app"
    site = a / "Contents/Resources/brain/python/lib/python3.13/site-packages"
    texts = a / "Contents/Resources/Licences"
    for d in (
        a / "Contents/MacOS",
        site / "openpa",
        site / "openpa-1.dist-info",
        site / "pyobjc_core-1.dist-info",
        texts / "LICENSES/python-runtime",
    ):
        d.mkdir(parents=True)
    info = {"CFBundleName": "Open PA", "NSHumanReadableCopyright": "Based on Freefall (MIT)"}
    (a / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    (a / "Contents/MacOS/OpenPA").write_bytes(b"program")
    (site / "openpa/x.py").write_text('"""From freefall 12."""\nSAY = "Open PA"  # freefall 13\n')
    (site / "openpa-1.dist-info/LICENSE").write_text("text")
    for n in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"):
        (texts / n).write_text("text")
    for n in cb.RUNTIME_TEXTS:
        (texts / f"LICENSES/python-runtime/{n}.txt").write_text("text")
    (texts / "LICENSES/Freefall-MIT.txt").write_text("text")
    return a


def test_credit_is_not_an_old_name(app):
    assert cb.old_names(app) == [] and cb.licences(app) == []


@pytest.mark.parametrize("where", ["plist", "program", "file", "words"])
def test_an_old_name_is_found(app, where):
    site = app / "Contents/Resources/brain/python/lib/python3.13/site-packages/openpa"
    if where == "plist":
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "ai.freefall.app"}))
    elif where == "program":
        (app / "Contents/MacOS/OpenPA").write_bytes(b"\0Freefall\0")
    elif where == "file":
        (app / "Contents/Resources/freefall.icns").write_bytes(b"")
    else:
        (site / "x.py").write_text('SAY = "Freefall is ready"\n')
    assert len(cb.old_names(app)) == 1


def test_a_missing_licence_is_found(app):
    (app / "Contents/Resources/Licences/LICENSES/python-runtime/openssl-3.txt").unlink()
    next(app.rglob("openpa-1.dist-info/LICENSE")).unlink()
    assert cb.licences(app) == [
        "Licences/LICENSES/python-runtime/openssl-3.txt: missing",
        "openpa-1.dist-info: no licence text",
    ]


def test_a_path_of_this_computer_is_found_in_any_file(app, monkeypatch):
    monkeypatch.setenv("HOME", "/somewhere/jo")
    assert cb.paths(app) == []
    (app / "Contents/Resources/x.so").write_bytes(b"\0/somewhere/jo/build/x.c\0")
    assert cb.paths(app) == ["Contents/Resources/x.so: a path of this computer"]


@pytest.mark.skipif(sys.platform != "darwin", reason="lipo is a Mac tool")
def test_a_program_for_another_chip_is_found(app):
    (app / "Contents/MacOS/OpenPA").write_bytes(b"\xcf\xfa\xed\xfe" + b"\0" * 60)
    assert cb.chips(app)[0].startswith("Contents/MacOS/OpenPA: built for")


def test_the_brain_check_shuts_out_the_home_folder_and_the_network(tmp_path):
    text = cb.sandbox(tmp_path / "A.app", tmp_path / "s", "/somewhere/jo")
    assert '(deny file-read* file-write* (subpath "/somewhere/jo"))' in text
    assert text.index("(deny network*)") < text.index('(remote ip "localhost:*")')
    assert "allow network* (local ip" not in text  # that lets every connection out (OPA-voice-35)
    assert re.search(r"deny mach-lookup .*SecurityServer", text)  # the Keychain


def test_the_scripts_use_it_and_can_leave_the_app_alone():
    check = (ROOT / "scripts/check_dmg.sh").read_text()
    assert check.index("check_bundle.py") < check.index("--self-test") and check.index("exit 0") < check.index(
        '--self-test "$OUT"'
    )
    assert "check_bundle.py" in (ROOT / "scripts/build_dmg.sh").read_text()


def test_nobody_is_told_to_switch_protection_off():
    """docs/install-mac.md and the build script follow Apple's own steps."""
    page = (ROOT / "docs/install-mac.md").read_text()
    told = page + (ROOT / "scripts/build_dmg.sh").read_text()
    for bad in ("xattr", "spctl --master", "spctl --global", "right-click", "com.apple.quarantine"):
        assert bad not in told
    for step in (
        "Privacy & Security",
        "Open Anyway",
        "Move to Trash",
        "about an hour",
        "password",
        "support.apple.com",
    ):
        assert step in page
    assert "—" not in page


def test_the_dmg_is_packed_in_two_steps():
    """In one step hdiutil leaves the file twice as large (OPA-rel-8)."""
    text = (ROOT / "scripts/build_dmg.sh").read_text()
    assert "-format UDRO" in text and 'hdiutil convert -quiet "$PLAIN" -format ULMO' in text
