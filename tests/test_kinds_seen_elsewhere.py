"""Kinds of failure other projects had, checked here so they stay out.

Each test names the issue it comes from (docs/other-projects-bugs.md). All of
them passed when they were written: these guard behaviour that was already
right and had no test of its own.
"""

import ast
import asyncio
import json
import socket
import sqlite3
import threading
from pathlib import Path

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

import openpa
from openpa import server
from openpa.config import Config, ConfigError
from openpa.providers import get_provider
from openpa.server import Hub
from openpa.tasks import TaskStore

SOURCES = sorted(Path(openpa.__file__).parent.rglob("*.py"))


def test_a_web_page_cannot_connect_to_the_brain(tmp_path, monkeypatch):
    """OpenJarvis 217 and 222, OpenUltron pull request 259: a page open in the
    browser could talk to the local server. Browsers always send an Origin."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    # A short path: a Unix socket's name may be about 100 letters at most.
    monkeypatch.setattr(server, "socket_path", lambda _: Path("/tmp") / f"openpa-test-{port}.sock")
    url = f"ws://127.0.0.1:{port}/v1/session"

    async def go():
        ready = asyncio.Event()
        run = asyncio.create_task(server.serve("127.0.0.1", port, Config(), on_listening=ready.set))
        try:
            await asyncio.wait_for(ready.wait(), 10)
            for origin in ("https://example.test", f"http://127.0.0.1:{port}", "null"):
                with pytest.raises(InvalidStatus) as e:
                    await connect(url, origin=origin)
                assert e.value.response.status_code == 403
            async with connect(url):
                pass  # the app sends no Origin
        finally:
            run.cancel()
            await asyncio.gather(run, return_exceptions=True)

    asyncio.run(go())


@pytest.mark.parametrize("token", ["clé-secrète", "", None, 7, "wrong"])
def test_a_wrong_token_of_any_kind_is_refused(token):
    """OpenJarvis pull request 866: comparing a token with letters outside
    ASCII raised an error instead of refusing it."""
    answer = []

    class Writer:
        def write(self, data):
            answer.append(json.loads(data))

        async def drain(self):
            pass

        def close(self):
            pass

    async def go():
        reader = asyncio.StreamReader()
        reader.feed_data(json.dumps({"method": "tasks", "token": token}).encode() + b"\n")
        reader.feed_eof()
        await Hub(Config()).control(reader, Writer(), token="right")

    asyncio.run(go())
    assert list(answer[0]) == ["error"]


def test_two_programs_can_use_the_task_history_at_once(tmp_path):
    """OpenJarvis 560 and 756: "database is locked" when two runs wrote."""
    path = tmp_path / "tasks.sqlite"
    ours = TaskStore(path)
    other = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    let_go = threading.Timer(0.4, lambda: other.execute("COMMIT"))
    let_go.start()
    try:
        assert ours.add("tidy my desktop").title == "tidy my desktop"
    finally:
        let_go.join()
        other.close()
        ours.close()


@pytest.mark.parametrize("model", ["gpt-oss:20b", "qwen/qwen3-vl:8b", "claude-like", "gemini-like:latest"])
def test_a_local_model_is_never_sent_elsewhere_by_its_name(model):
    """OpenJarvis 1187, 1226 and 1328: a local model whose name looked like a
    hosted one was sent to a paid provider."""
    p = get_provider(f"ollama:{model}", Config())
    assert (p.vendor, p.model) == ("ollama", model)
    assert p.base_url.startswith("http://127.0.0.1:11434") or p.base_url.startswith("http://localhost:11434")


@pytest.mark.parametrize("spec", ["gpt-oss:20b", "nobody:model", "", "ollama:"])
def test_an_unknown_provider_is_an_error_not_another_provider(spec):
    """OpenJarvis 773: a missing engine was replaced by another, even a paid one."""
    with pytest.raises(ConfigError):
        get_provider(spec, Config())


def _calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            yield node, f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""), {k.arg for k in node.keywords}


def test_text_files_name_their_encoding():
    """OpenJarvis 660, 769 and 1192: text read or written in the Windows code page."""
    bad = [
        f"{path.name}:{node.lineno}"
        for path in SOURCES
        for node, name, words in _calls(ast.parse(path.read_text(encoding="utf-8")))
        if name in ("read_text", "write_text") and "encoding" not in words and path.name != "local_speech.py"
    ]
    assert not bad  # local_speech.py reads package metadata, whose read_text takes no encoding


def test_no_shell_and_no_eval():
    """OpenJarvis 216, 1002 and 1004, OpenUltron pull request 258: text from a
    model or a setting became code."""
    bad = []
    for path in SOURCES:
        for node, name, _words in _calls(ast.parse(path.read_text(encoding="utf-8"))):
            shell = [k.value for k in node.keywords if k.arg == "shell"]
            plain = isinstance(node.func, ast.Name) and name in ("eval", "exec")
            if plain or ast.unparse(node.func) == "os.system" or name in ("popen", "create_subprocess_shell") or shell:
                bad.append(f"{path.name}:{node.lineno} {name}")
    assert not bad
