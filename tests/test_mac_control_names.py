"""Every control in the Mac app has a name for VoiceOver (freefall 2500).

SwiftUI gives a test no accessibility tree, so this reads the source: a
control with an empty title, or a button that shows only a picture, must set
its name itself. An icon's own name ("xmark") is no name.
"""

import re
from pathlib import Path

import pytest

APP = Path(__file__).parent.parent / "app" / "Sources"
FILES = [*sorted((APP / "OpenPAApp").glob("*.swift")), *sorted((APP / "OpenPAClient" / "UI").glob("*.swift"))]
CONTROL = re.compile(
    r"\b(Button|Toggle|Slider|Picker|TextField|SecureField|TextEditor|Stepper|Menu)\b *[({]|\.onTapGesture"
)
EMPTY = re.compile(r'(Button|Toggle|Slider|Picker|TextField|SecureField|Stepper|Menu)\("" *,|\{ *EmptyView\(\) *\}')
NAMED = re.compile(r"accessibilityLabel|obControl|obLabel|accessibilityHidden\(true\)|accessibilityRepresentation")
WORDS = re.compile(r'\b(Text|Label|TextField)\(|(Button|Toggle|Picker|Menu)\([a-zA-Z"]')


def nameless(source: str) -> list[int]:
    rows, found = source.split("\n"), []
    for i, row in enumerate(rows):
        if row.strip().startswith("//") or not CONTROL.search(row):
            continue
        deep = len(row) - len(row.lstrip())
        chunk = [row]
        for later in rows[i + 1 : i + 60]:
            k = len(later) - len(later.lstrip())
            if later.strip() and (k < deep or (k == deep and later.strip()[0] not in "}.)")):
                break
            chunk.append(later)
        text = "\n".join(chunk)
        only_picture = "Image(" in text and not WORDS.search(text.replace("Button(action:", ""))
        if (EMPTY.search(row) or only_picture) and not NAMED.search(text):
            found.append(i + 1)
    return found


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_control_has_a_name(path):
    assert nameless(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "bad, good",
    [
        ('TextField("", text: $x).font(f)', 'TextField("Address", text: $x).labelsHidden()'),
        ('Toggle("", isOn: $x)\n    .labelsHidden()', 'Toggle("", isOn: $x)\n    .accessibilityLabel("Live")'),
        (
            'Button(action: close) {\n    Image(systemName: "xmark")\n}',
            'Button(action: close) {\n    Image(systemName: "xmark")\n}\n.accessibilityLabel("Close")',
        ),
        ('Button { go() } label: { Image(systemName: "arrow.up") }', 'Button { go() } label: { Text("Up") }'),
    ],
)
def test_the_check_finds_one_without(bad, good):
    assert nameless(bad) == [1] and nameless(good) == []
