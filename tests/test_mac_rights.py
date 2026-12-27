"""The Mac app asks for no right it does not use (OPA-sec-80)."""

import plistlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "app/Resources"
# Quitting an app Open PA opened is NSRunningApplication.terminate(), which needs no such right.
SENDS = re.compile(
    r"NSAppleScript|NSAppleEvent|NSUserAppleScriptTask|AESend|AECreate|ScriptingBridge|SBApplication|osascript"
)


def test_the_app_has_only_the_rights_it_uses():
    rights = plistlib.loads((RESOURCES / "OpenPA.entitlements").read_bytes())
    assert {k for k, v in rights.items() if v} == {"com.apple.security.device.audio-input"}


def test_the_app_does_not_ask_to_control_other_apps_by_apple_events():
    assert "NSAppleEventsUsageDescription" not in plistlib.loads((RESOURCES / "OpenPA-Info.plist").read_bytes())


def test_no_code_of_the_app_or_the_brain_sends_apple_events():
    app = [p for p in (ROOT / "app/Sources").rglob("*.swift") if SENDS.search(p.read_text())]
    # The rules in safety/ name osascript to refuse it.
    brain = [
        p
        for p in (ROOT / "src/openpa").rglob("*.py")
        if "safety" not in p.parts and SENDS.search(p.read_text(encoding="utf-8"))
    ]
    assert app + brain == []
