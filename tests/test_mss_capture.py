"""Exercise the MSS decoder with generated pixels and no desktop access."""

import sys
from contextlib import nullcontext
from types import SimpleNamespace

import mss
import pytest
from mss.screenshot import ScreenShot
from PIL import Image

from openpa.capture import backends
from openpa.capture.backends import MSSBackend
from openpa.capture.gate import downscale
from openpa.types import DisplayGeometry


@pytest.mark.parametrize("max_edge", [3, 2])
def test_mss_reads_raw_pixels_without_retaining_the_capture_buffer(monkeypatch, max_edge):
    class Shot(ScreenShot):
        @property
        def bgra(self):
            pytest.fail("bgra copies the entire screen buffer")

    # Two rows with distinct color channels and unused fourth bytes.
    raw = bytearray([1, 2, 3, 0, 4, 5, 6, 255, 7, 8, 9, 80, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21])
    shot = Shot.from_size(raw, 3, 2)
    expected = downscale(Image.frombytes("RGB", shot.size, bytes(raw), "raw", "BGRX"), max_edge)
    monkeypatch.setattr(mss, "MSS", lambda: nullcontext(SimpleNamespace(grab=lambda region: shot)))

    monkeypatch.setitem(sys.modules, "Quartz", SimpleNamespace(CGPreflightScreenCaptureAccess=lambda: True))
    image = MSSBackend().grab(DisplayGeometry(1, 0, 0, 3, 2, scale=1), max_edge)
    raw[:] = bytes(len(raw))  # A later grab can overwrite the buffer.
    assert image.mode == "RGB" and image.size == expected.size
    assert image.tobytes() == expected.tobytes()


@pytest.mark.parametrize("allowed", [True, False])
def test_mss_without_screen_recording_fails_instead_of_showing_the_wallpaper(monkeypatch, allowed):
    """freefall 3035: macOS hides every window from it and says nothing."""
    monkeypatch.setattr(backends.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "Quartz", SimpleNamespace(CGPreflightScreenCaptureAccess=lambda: allowed))
    if allowed:
        assert isinstance(backends.make_backend("mss"), MSSBackend)
    else:
        with pytest.raises(backends.CaptureError, match="Screen Recording"):
            backends.make_backend("mss")
