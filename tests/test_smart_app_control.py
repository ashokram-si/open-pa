"""A PC where Windows refuses files without a signature (Smart App Control).

No test can be that PC. These refuse the same files the way Windows does, as
an ImportError that names the file, and look at what is left: OPA-win-23.
"""

import subprocess
import sys
import textwrap
from unittest.mock import Mock

import pytest

from openpa import cli
from openpa.audio import local_speech

# Packages in scripts/brain-lock-windows.txt whose compiled files carry no
# signature. Not here: onnxruntime (signed by Microsoft) and Pillow.
UNSIGNED = "numpy cryptography _cffi_backend pydantic_core rpds msgpack google websockets win32 pywintypes".split()


def test_a_typed_task_runs_without_any_unsigned_file_but_pillows():
    code = """
    import asyncio, importlib.machinery, json, sys

    class Refuse:
        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] not in UNSIGNED:
                return None
            spec = importlib.machinery.PathFinder.find_spec(name, path)
            if spec and str(spec.origin).endswith((".so", ".pyd")):
                refused.append(name)
                raise ImportError("DLL load failed: a policy blocked this file", name=name, path=spec.origin)

    refused, UNSIGNED = [], set(sys.argv[1].split())
    sys.meta_path.insert(0, Refuse())
    from websockets.asyncio.client import connect
    from websockets.asyncio.server import serve
    from openpa.config import Config
    from openpa.server import Hub
    from openpa.server.session import HEADER
    from io import BytesIO
    from PIL import Image

    async def main():
        hub = Hub(Config(provider="fake:demo", decider="fake", stt="fake:x", data_dir=sys.argv[2]))
        async with serve(hub.websocket, "127.0.0.1", 0, origins=[None]) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(f"ws://127.0.0.1:{port}/v1/session", proxy=None) as ws, asyncio.timeout(20):
                say = lambda kind, **data: ws.send(json.dumps({"type": kind, "data": data}))
                await say("session.create", mode="dry-run", modes=["dry-run"])
                picture = BytesIO()
                Image.new("RGB", (128, 96), "white").save(picture, "JPEG")
                await ws.send(HEADER.pack(1, 0.5, 17) + picture.getvalue())
                await say("media.frame.meta", seq=17, display=7)
                await say("input.text.append", text="click search")
                while True:
                    event = json.loads(await ws.recv())
                    data = event["data"]
                    for c in data.get("cmds", []):
                        ok = {"cmd_id": c["cmd_id"], "at": 1, "ok": True, "error": ""}
                        await say("computer.command.results", results=[ok])
                    if event["type"] == "error" or data.get("state") in ("done", "failed", "stopped"):
                        print(event["type"], data.get("state"), *refused)
                        return
    asyncio.run(main())
    """
    import tempfile

    with tempfile.TemporaryDirectory() as data:
        done = subprocess.run(
            [sys.executable, "-c", textwrap.dedent(code), " ".join(UNSIGNED), data],
            capture_output=True,
            text=True,
            timeout=60,
        )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.startswith("task.updated done"), done.stdout


@pytest.mark.parametrize("code, blocked", [(4551, True), (1260, True), (126, False)])
def test_a_brain_windows_refuses_says_so_in_one_line(monkeypatch, capsys, code, blocked):
    refused = ImportError("DLL load failed while importing _imaging", path="C:/x/PIL/_imaging.cp313-win_amd64.pyd")
    monkeypatch.setattr(cli, "cmd_serve", Mock(side_effect=refused))
    monkeypatch.setattr(local_speech, "_dll_error", lambda path: code)
    monkeypatch.setattr(sys, "platform", "win32")
    if not blocked:
        with pytest.raises(ImportError):
            cli.main(["serve"])
        return
    assert cli.main(["serve"]) == cli.BLOCKED_EXIT
    said = capsys.readouterr().err
    assert "Windows blocked" in said and "_imaging.cp313-win_amd64.pyd" in said and "C:/x" not in said
    assert "Smart App Control" in said and len(said.splitlines()) == 1


def test_elsewhere_an_import_error_stays_an_import_error(monkeypatch):
    monkeypatch.setattr(cli, "cmd_serve", Mock(side_effect=ImportError("x", path="/x/_imaging.so")))
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(ImportError):
        cli.main(["serve"])
