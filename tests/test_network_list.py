"""docs/network.md lists every host the app or the brain names (X04)."""

import re
from pathlib import Path

from openpa import update

ROOT = Path(__file__).parent.parent
# Only opened in the user's browser, in a comment, or made up for an example.
NOT_CONTACTED = {
    "src/openpa/open_sites.py": None,
    "src/openpa/tlds.py": {"data.iana.org"},
    "src/openpa/server/dispatch.py": {"www.claude.ai"},
    "src/openpa/server/session.py": {"www.youtube.com"},
    "src/openpa/brain/loop.py": {"www.youtube.com"},
    "src/openpa/safety/gate.py": {"e.x"},
}
HOST = re.compile(r"(?:https?|wss?)://([a-z0-9-]+(?:\.[a-z0-9-]+)+)", re.I)
OWN = re.compile(r"127\.0\.0\.1|.*\.?example(\.\w+)?|www\.w3\.org|www\.apple\.com", re.I)


def named():
    for p in (*(ROOT / "src/openpa").rglob("*.py"), *(ROOT / "app/Sources").rglob("*.swift")):
        rel = p.relative_to(ROOT).as_posix()
        skip = NOT_CONTACTED.get(rel, set())
        if skip is None:
            continue
        for host in HOST.findall(p.read_text(encoding="utf-8")):
            host = host.lower()
            if host not in skip and not OWN.fullmatch(host):
                yield rel, host


def test_every_host_in_the_code_is_in_the_list():
    listed = (ROOT / "docs/network.md").read_text(encoding="utf-8")
    assert sorted({(rel, h) for rel, h in named() if f"`{h}`" not in listed}) == []


def test_the_update_hosts_are_listed_and_off():
    listed = (ROOT / "docs/network.md").read_text(encoding="utf-8")
    assert all(f"`{h}`" in listed for h in update.GITHUB_HOSTS)
    assert update.UPDATES_ENABLED is False
