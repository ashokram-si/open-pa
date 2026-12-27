"""Tell people that there is a new version of Open PA, and nothing more.

The app runs this only after the user said yes in Settings. It asks GitHub's
public list of releases with one plain GET, at most once in 24 hours, and says
which version is the newest and where its page is. No download, no install.

What goes out: the address, `Accept` and `User-Agent: OpenPA-update-check`. Not
the version in use, not the system, no id. GitHub sees the internet address,
as every site does.

The built-in updater (update.py) stays switched off: it needs signed releases.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from .private_dir import make_private_dir
from .update import (
    FEED_REPO,
    MAX_API_BYTES,
    Feed,
    UpdateError,
    default_feed,
    fetch,
    parse_version,
    tag_version,
)

FILE_NAME = "new-version.json"  # when GitHub was last asked, and its newest version
EVERY_S = 24 * 3600
PAGE = f"https://github.com/{FEED_REPO}/releases/tag/v"


def _read(path: Path) -> tuple[float | None, str | None]:
    """(last asked, newest version it gave). Damaged: as if never asked."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        asked, newest = float(data["asked"]), data.get("newest")
        if newest is not None:
            parse_version(newest)
        return asked, newest
    except (OSError, ValueError, TypeError, KeyError, AttributeError, UpdateError):
        return None, None


def _write(path: Path, asked: float, newest: str | None) -> None:
    make_private_dir(path.parent)
    fd, tmp = tempfile.mkstemp(prefix=".new-version-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"asked": asked, "newest": newest}, fh)
        os.replace(tmp, path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def _newest(feed: Feed) -> str:
    """The highest published version, or "0.0.0" when there is none."""
    rows = json.loads(fetch(feed, feed.releases_api, MAX_API_BYTES, "application/vnd.github+json", notice=True))
    if not isinstance(rows, list):
        raise ValueError("not a list")
    found = [(0, 0, 0)]
    for r in rows:
        if isinstance(r, dict) and r.get("draft") is False and r.get("prerelease") is False:
            tag = r.get("tag_name")
            found.append((tag_version(tag) if isinstance(tag, str) else None) or (0, 0, 0))
    return ".".join(map(str, max(found)))


def look(current: str, data_dir: str | Path, feed: Feed | None = None, now: float | None = None) -> dict:
    """`status`: available (with `version` and `url`), up_to_date or not_known."""
    now = time.time() if now is None else now
    path = Path(data_dir).expanduser() / FILE_NAME
    asked, newest = _read(path)
    if asked is None or not 0 <= now - asked < EVERY_S:
        try:
            # Written down first: a request that fails counts for the day too,
            # and one that can't be written down is not made.
            _write(path, now, None)
            newest = None
            newest = _newest(feed or default_feed())
            _write(path, now, newest)
        except (OSError, ValueError, UpdateError):
            pass
    if newest is None:
        return {"status": "not_known", "current": current}
    if parse_version(newest) <= parse_version(current):
        return {"status": "up_to_date", "current": current}
    # Our own address with a checked number in it, nothing GitHub sent.
    return {"status": "available", "current": current, "version": newest, "url": PAGE + newest}
