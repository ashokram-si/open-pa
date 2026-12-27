"""docs/network.md lists every host the app or the brain names (X04)."""

import json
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
    # Shell lines the gate refuses, and addresses the link check refuses.
    "clients/brain/gate/src/deny.rs": None,
    "clients/brain/lines/src/links.rs": None,
    # Private addresses in tests and in a help text.
    "clients/core/src/transport.rs": {"10.0.0.2", "8.8.8.8"},
    "clients/core/src/disclosure.rs": {"gpu-box.lan"},
    "clients/app/core/src/bridge.rs": {"10.0.0.2"},
    "clients/windows/src/keys.rs": {"github.com"},
}
# The programs of the Windows app. Its build scripts run on our own computer.
WINDOWS = ("**/src/**/*.rs", "app/ui/src/**/*.ts", "app/ui/src/**/*.vue", "app/shell/tauri.conf.json")
HOST = re.compile(r"(?:https?|wss?)://([a-z0-9-]+(?:\.[a-z0-9-]+)+)", re.I)
OWN = re.compile(
    r"127\.0\.0\.1|ipc\.localhost|schema\.tauri\.app|.*\.?example(\.\w+)?|www\.w3\.org|www\.apple\.com", re.I
)


def named():
    windows = {p for g in WINDOWS for p in (ROOT / "clients").glob(g)}
    windows = {p for p in windows if not {"target", "node_modules"} & set(p.parts)}
    assert len(windows) > 50
    for p in (*(ROOT / "src/openpa").rglob("*.py"), *(ROOT / "app/Sources").rglob("*.swift"), *windows):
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
    # Only the notice of a new version asks anything, one host, after a yes.
    (notice,) = [line for line in listed.splitlines() if "`api.github.com`" in line]
    assert "Off until you say yes" in notice and "one request a day" in notice
    assert not any(f"`{h}`" in notice for h in update.GITHUB_HOSTS - {"api.github.com"})
    assert all(f"`{h}`" in listed for h in update.GITHUB_HOSTS)
    assert update.UPDATES_ENABLED is False


def test_what_the_windows_installer_downloads_is_listed():
    conf = json.loads((ROOT / "clients/app/shell/tauri.conf.json").read_text(encoding="utf-8"))
    assert conf["bundle"]["windows"]["webviewInstallMode"] == {"type": "downloadBootstrapper"}
    assert "WebView2" in (ROOT / "docs/network.md").read_text(encoding="utf-8")
