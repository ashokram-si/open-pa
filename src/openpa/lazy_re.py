"""Search patterns that are built when they are first used.

Building one takes up to a few milliseconds, and most runs never use most of
them, so building them all at start only made the start slower.
"""

from __future__ import annotations

import re


class LazyPattern:
    """Used like the compiled pattern it stands for."""

    def __init__(self, pattern: str, flags: int = 0):
        self._source = pattern, flags

    def __getattr__(self, name: str):
        # Only reached for what is not set yet: the first use builds the pattern.
        if name.startswith("__") or name in ("_source", "_built"):
            raise AttributeError(name)
        built = self.__dict__.get("_built")
        if built is None:
            built = self.__dict__["_built"] = re.compile(*self._source)
        return getattr(built, name)


def lazy(pattern: str, flags: int = 0) -> LazyPattern:
    return LazyPattern(pattern, flags)
