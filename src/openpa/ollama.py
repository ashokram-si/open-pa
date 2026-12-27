"""Models on this computer, through Ollama.

Asks Ollama what is installed, suggests one that fits this computer's memory,
and downloads it only when the user agreed to that model and its size.

`total_ram_gb` and `room_gb` are adapted from OpenJarvis, `installed` and
`pull` from Open Ultron (THIRD_PARTY_NOTICES.md). Changed here: only this
computer's Ollama, cloud models left out, async with cancel, no shell for the
Windows memory size, and a download needs a yes.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .config import Config
from .first_model import TEXT_ONLY, VISION_HINTS
from .providers._http import _safe_error_text, client

NOT_RUNNING = "Ollama isn't running on this computer. Start it, or get it at ollama.com/download."


@dataclass(frozen=True)
class LocalModel:
    name: str
    size_gb: float
    vision: bool


# Vision models we suggest, largest first, with their download size in GB. No 8B:
# it was slower than the 4B and no better (benchmarks/models/LOCAL-MODELS.md).
# (ollama.com/library/qwen3-vl/tags, checked 2026-12-27).
SUGGESTED = (
    LocalModel("qwen3-vl:30b-a3b-instruct", 20.0, True),
    LocalModel("qwen3-vl:4b-instruct", 3.3, True),
    LocalModel("qwen3-vl:2b-instruct", 1.9, True),
)


class OllamaError(RuntimeError):
    """In plain words, for the user."""


def total_ram_gb() -> float:
    """This computer's memory; 0 when it cannot be read."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
            return round(int(out.stdout.strip()) / 1024**3, 1)
        if sys.platform == "win32":
            import ctypes

            class MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / 1024**3, 1)
            return 0.0
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal"):
                return round(int(line.split()[1]) / 1024**2, 1)
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return 0.0


def room_gb(ram_gb: float) -> float:
    """What a model may take: 4 GB stay with the system, and a fifth of the
    rest is left free."""
    return max(0.0, (ram_gb - 4) * 0.8)


def fits(model: LocalModel, ram_gb: float) -> bool:
    """The model's file, plus room for the screenshot and the reply."""
    return model.size_gb * 1.2 + 0.8 <= room_gb(ram_gb)


def suggest(have: list[LocalModel], ram_gb: float) -> tuple[LocalModel | None, bool]:
    """(model, is it installed): the largest installed vision model that fits,
    one we suggest before any other, else the largest suggested one that fits,
    else None."""
    ready = [m for m in have if m.vision and fits(m, ram_gb)]
    if ready:
        ours = {m.name for m in SUGGESTED}
        return max(ready, key=lambda m: (m.name in ours, m.size_gb)), True
    return next((m for m in SUGGESTED if fits(m, ram_gb)), None), False


def _root(config: Config) -> str:
    # Config refuses an address that is not on this computer.
    return config.base_url("ollama").removesuffix("/v1")


def _is_vision(row: dict[str, Any]) -> bool:
    caps = row.get("capabilities")
    if isinstance(caps, list):
        return "vision" in caps
    name = str(row.get("name", "")).lower()
    return any(h in name for h in VISION_HINTS) and not TEXT_ONLY.search(name)


async def installed(config: Config) -> list[LocalModel] | None:
    """The models on this computer, or None when Ollama does not answer.
    Cloud models are left out: they run on Ollama's servers."""
    try:
        root = _root(config)
        r = await client(root).get(f"{root}/api/tags", timeout=3)
        r.raise_for_status()
        rows = r.json().get("models")
        return [
            LocalModel(row["name"], round(float(row.get("size") or 0) / 1e9, 1), _is_vision(row))
            for row in rows or []
            if isinstance(row, dict)
            and isinstance(row.get("name"), str)
            and not row["name"].lower().endswith((":cloud", "-cloud"))
            and not row.get("remote_host")
            and not row.get("remote_model")
        ]
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        return None


def size_warning(model: LocalModel, ram_gb: float) -> str:
    text = f"This downloads {model.size_gb:g} GB to this computer and uses about {model.size_gb * 1.2 + 0.8:.0f} GB of memory."
    if not fits(model, ram_gb):
        text += f" This computer has {ram_gb:g} GB, so it may be very slow or not start."
    return text


async def pull(config: Config, name: str, *, agreed_gb: float | None) -> AsyncIterator[tuple[str, float | None]]:
    """Download one suggested model: (what it is doing, share done). Closing
    the iterator cancels it; Ollama goes on from there the next time.
    `agreed_gb`: the size the user said yes to. Nothing starts without it."""
    model = next((m for m in SUGGESTED if m.name == name), None)
    if model is None:
        raise OllamaError(
            f"Open PA downloads only the models it suggests. For another one, run: ollama pull {name[:80]}"
        )
    if agreed_gb is None or agreed_gb < model.size_gb:
        raise OllamaError(f"{name} is {model.size_gb:g} GB. It is downloaded only after you agree to that size.")
    root = _root(config)
    try:
        timeout = httpx.Timeout(30.0, read=None)
        async with client(root).stream("POST", f"{root}/api/pull", json={"model": name}, timeout=timeout) as r:
            if r.status_code >= 400:
                raise OllamaError(f"Ollama could not download it: {_safe_error_text(await r.aread(), 200)}")
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError("not an object")
                if event.get("error"):
                    raise OllamaError(f"Ollama could not download it: {str(event['error'])[:200]}")
                total, got = event.get("total"), event.get("completed") or 0
                yield str(event.get("status") or "")[:100], min(1.0, got / total) if total else None
                if event.get("status") == "success":
                    return
    except httpx.ConnectError:
        raise OllamaError(NOT_RUNNING) from None
    except (httpx.HTTPError, ValueError, TypeError):
        raise OllamaError("The download stopped. Try again: it goes on from where it was.") from None
    raise OllamaError("The download ended early. Try again: it goes on from where it was.")
