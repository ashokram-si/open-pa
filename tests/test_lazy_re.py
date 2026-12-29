import re
import subprocess
import sys

import pytest

from openpa.lazy_re import lazy


def test_a_lazy_pattern_works_like_a_compiled_one_and_is_built_once():
    p = lazy(r"(?P<n>\d+) files", re.I)
    assert "_built" not in vars(p)
    assert p.fullmatch("12 FILES")["n"] == "12" and p.search("none") is None
    built = vars(p)["_built"]
    assert p.sub("x", "3 files") == "x" and p.pattern == r"(?P<n>\d+) files" and p.flags & re.I
    assert vars(p)["_built"] is built


def test_a_wrong_pattern_still_fails_loudly():
    with pytest.raises(re.error):
        lazy("(").search("x")


# Every lazy pattern in the program, so one with a mistake can't wait for a user to find it.
_ALL = """
import importlib, sys
from openpa.lazy_re import LazyPattern
import openpa.cli, openpa.server.session
def found(v):
    if isinstance(v, LazyPattern): yield v
    elif isinstance(v, (list, tuple)):
        for x in v: yield from found(x)
    elif isinstance(v, dict):
        for x in v.values(): yield from found(x)
every = [(m, p) for m, mod in list(sys.modules.items()) if m.startswith("openpa") for v in list(vars(mod).values()) for p in found(v)]
early = sorted({m for m, p in every if "_built" in vars(p)})
for _, p in every: p.pattern
print(len(every), early)
"""


def test_the_start_builds_none_of_them_and_each_one_is_valid():
    out = subprocess.run([sys.executable, "-c", _ALL], capture_output=True, text=True, check=True).stdout.split(" ", 1)
    assert int(out[0]) > 40
    assert out[1].strip() == "[]"
