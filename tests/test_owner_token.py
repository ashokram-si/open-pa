"""Drive consent, confirmations and the Live provider are the brain's own
settings (public #958). Only the app that started the brain, which presents
the owner token it handed the brain, may loosen them; any other client (openpa
connect, the Rust clients, a remote client) can only make them stricter."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from websockets.exceptions import ConnectionClosed
from test_server import client, send
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection

from openpa.config import Config
from openpa.server import OWNER_APP_ROLE, OWNER_BRAIN_ROLE, OWNER_TOKEN_ENV, Hub, owner_proof, take_owner_token
from openpa.server.session import LiveStartError, Session

STRANGERS = [
    {},  # no proof: another local process or user
    {"owner_token": APP_OWNER_TOKEN},  # the old raw token is no longer accepted
    owner_fields("wrong-token-" + "0" * 32),
    {**owner_fields(), "owner_proof": "0" * 64},
    {"owner_nonce": "short", "owner_proof": owner_proof(APP_OWNER_TOKEN, OWNER_APP_ROLE, "short")},
    # The brain's own answer replayed as the app's proof.
    {"owner_nonce": "a" * 64, "owner_proof": owner_proof(APP_OWNER_TOKEN, OWNER_BRAIN_ROLE, "a" * 64)},
    {"owner_nonce": 12345, "owner_proof": None},
]


async def _create(hub, **data):
    """session.create on `hub`; the brain's first answer, or the close."""
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            await ws.send(json.dumps({"type": "session.create", "data": {"modes": ["dry-run"], **data}}))
            try:
                async with asyncio.timeout(3):
                    return json.loads(await ws.recv())
            except ConnectionClosed as exc:
                return exc.rcvd


@pytest.mark.parametrize("fields", STRANGERS)
def test_the_apps_brain_gives_another_local_client_no_session(fields):
    """A brain the app started serves that app only. Any other
    local process gets the socket closed before a session exists, so it
    cannot plan on the user's keys or read the per-app notes."""

    async def run():
        hub = Hub(Config(provider="fake", decider="fake"), owner_token=APP_OWNER_TOKEN)
        answer = await _create(hub, **fields)
        assert answer.code == 1008 and "only the app that started it" in answer.reason
        assert not hub.sessions

    asyncio.run(run())


def test_the_brain_proves_the_owner_token_only_to_the_app():
    async def run():
        hub = Hub(Config(provider="fake", decider="fake"), owner_token=APP_OWNER_TOKEN)
        fields = owner_fields()
        created = await _create(hub, **fields)
        assert created["type"] == "session.created"
        assert created["data"]["owner_proof"] == owner_proof(APP_OWNER_TOKEN, OWNER_BRAIN_ROLE, fields["owner_nonce"])
        assert APP_OWNER_TOKEN not in json.dumps(created)
        # The same proof a second time (a replay of what the app sent) is refused.
        again = await _create(hub, **fields)
        assert again.code == 1008
        # A brain started by hand has no token: it proves nothing, so the app
        # never treats it as the brain it started.
        plain = await _create(Hub(Config(provider="fake", decider="fake")), **owner_fields())
        assert plain["type"] == "session.created" and "owner_proof" not in plain["data"]

    asyncio.run(run())


def test_mcp_control_still_reaches_the_apps_session(monkeypatch, tmp_path):
    """MCP reaches the app's brain over the owner-only control channel, not a
    WebSocket session, so closing every other session leaves it working."""
    from openpa import mcp, server

    async def run():
        cfg = Config(provider="fake", decider="fake", data_dir=str(tmp_path))
        hub = Hub(cfg, owner_token=APP_OWNER_TOKEN)
        with socket_dir() as tmp:
            path = Path(tmp) / "control"
            if sys.platform == "win32":
                control = await server._start_windows_control(hub, path)
            else:
                control = await asyncio.start_unix_server(hub.control, str(path))
            monkeypatch.setattr(mcp, "socket_path", lambda _port: path)
            async with control, ws_connection(hub.websocket, tmp + "/ws") as app:
                create = {"modes": ["dry-run"], "capabilities": ["undo"], **owner_fields()}
                await app.send(json.dumps({"type": "session.create", "data": create}))
                async with asyncio.timeout(3):
                    assert json.loads(await app.recv())["type"] == "session.created"
                assert (await _create(hub)).code == 1008  # a stranger is refused; the app stays the only session
                bridge = mcp.Bridge()
                asked = asyncio.create_task(bridge.call("tasks"))
                async with asyncio.timeout(3):  # the user lets the program in first (test_claude_tool.py)
                    while (event := json.loads(await app.recv()))["type"] != "confirm.request":
                        pass
                yes = {"confirm_id": event["data"]["confirm_id"], "approved": True, "by": "click"}
                await app.send(json.dumps({"type": "confirm.reply", "data": yes}))
                assert await asked == []
                assert bridge.local is None  # the app's session answered, not a local fallback
                with pytest.raises(ValueError, match="Only the user"):
                    await bridge.call("set_mode", mode="dry-run")
                assert len(hub.sessions) == 1

    asyncio.run(run())


@pytest.mark.parametrize("token", [None])
def test_another_client_cannot_turn_confirmations_off_or_allow_drive(token):
    """On a brain started by hand any local client may connect, but only to
    make the brain's own settings stricter."""

    async def run():
        async with client("background", owner_token=token, drive_consent=True, confirmations=False) as (ws, s):
            assert not s.owner
            assert s.confirmations is True
            assert s.consent is False
            with pytest.raises(ValueError):
                s.validate_mode("drive")
            # A later client.state cannot grant Drive either.
            await send(ws, "client.state", drive_consent=True)
            await asyncio.sleep(0.05)
            assert s.consent is False

    asyncio.run(run())


def test_another_client_asking_for_drive_at_session_create_is_refused():
    async def run():
        # The brain closes the socket: Drive without consent (policy violation).
        with pytest.raises(ConnectionClosed):
            async with client("drive", owner_token=None, drive_consent=True):
                pass

    asyncio.run(run())


def test_the_app_that_started_the_brain_sets_the_users_settings():
    async def run():
        async with client("background", drive_consent=True, confirmations=False) as (ws, s):
            assert s.owner
            assert s.confirmations is False
            assert s.consent is True
            s.validate_mode("drive")
            await send(ws, "client.state", drive_consent=False)  # the user turned it off
            await asyncio.sleep(0.05)
            assert s.consent is False

    asyncio.run(run())


def test_any_client_may_make_a_session_stricter():
    async def run():
        s = Session(Config(confirmations=False, drive_allowed=True))
        try:
            await s.create({"modes": ["dry-run", "drive"], "confirmations": True, "drive_consent": False})
            assert s.confirmations is True and s.consent is False
        finally:
            await s.close()

    asyncio.run(run())


def test_drive_allowed_in_the_brains_config_lets_other_clients_ask_for_drive():
    async def run():
        s = Session(Config(drive_allowed=True))
        try:
            await s.create({"modes": ["dry-run", "drive"], "drive_consent": True, "confirmations": False})
            assert s.consent is True
            assert s.confirmations is True  # confirmations stay the brain's: on
        finally:
            await s.close()
        s = Session(Config())  # drive_allowed is off by default
        try:
            await s.create({"modes": ["dry-run", "drive"], "drive_consent": True})
            assert s.consent is False
        finally:
            await s.close()

    asyncio.run(run())


def test_the_brains_own_confirmations_off_applies_to_every_client():
    async def run():
        s = Session(Config(confirmations=False))
        try:
            await s.create({"modes": ["dry-run"]})
            assert s.confirmations is False
        finally:
            await s.close()

    asyncio.run(run())


def test_another_client_cannot_pick_a_cloud_live_provider():
    async def run():
        async with client("dry-run", owner_token=None) as (_, s):
            with pytest.raises(LiveStartError, match="not allowed"):
                await s.live_start("openai-realtime:gpt-realtime")
            assert s.live is None

    asyncio.run(run())


def test_the_owner_token_leaves_the_environment_and_the_session_data(monkeypatch):
    monkeypatch.setenv(OWNER_TOKEN_ENV, APP_OWNER_TOKEN)
    assert take_owner_token() == APP_OWNER_TOKEN
    assert OWNER_TOKEN_ENV not in __import__("os").environ  # programs the brain starts never see it
    monkeypatch.setenv(OWNER_TOKEN_ENV, "short")
    assert take_owner_token() is None  # too short to be the app's random token
    hub = Hub(Config(), owner_token=APP_OWNER_TOKEN)
    data = {**owner_fields(), "owner_token": APP_OWNER_TOKEN, "modes": ["dry-run"]}
    assert hub.is_owner(data)
    assert data == {"modes": ["dry-run"]}  # never stored or logged with the rest


def test_without_an_owner_token_no_client_is_the_owner():
    hub = Hub(Config())
    for fields in [owner_fields(), {"owner_token": APP_OWNER_TOKEN}, {}]:
        assert not hub.is_owner(fields)
    assert not hub.owner_only


# freefall 2275: other programs of this user can read the environment a process
# was started with, also after it removed a value from os.environ.


def _pipe(data):
    read, write = os.pipe()
    os.write(write, data)
    return read, write


def test_the_token_can_come_on_stdin_and_leaves_the_rest_there(monkeypatch):
    from openpa.server import read_owner_token

    monkeypatch.setenv(OWNER_TOKEN_ENV, "e" * 64)
    read, write = _pipe(b"a" * 64 + b"\r\nrest")
    try:
        assert read_owner_token(read) == "a" * 64
        assert os.read(read, 99) == b"rest"  # exit_with_app watches the same pipe
        assert OWNER_TOKEN_ENV not in os.environ
    finally:
        os.close(read)
        os.close(write)


@pytest.mark.parametrize("line", [b"", b"\n", b"short\n", b"\xff" * 64 + b"\n", b"a" * 5000, b" " * 64 + b"\n"])
def test_a_missing_or_broken_token_on_stdin_starts_no_brain(line, monkeypatch, capsys):
    import types

    from openpa import cli, server

    read, write = _pipe(line)
    os.close(write)
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(fileno=lambda: read))
    monkeypatch.setattr(server, "serve", lambda *a, **k: pytest.fail("a brain without its owner started"))
    try:
        assert cli.main(["serve", "--provider", "fake:demo", "--owner-token-stdin"]) == 2
    finally:
        os.close(read)
    assert "owner token" in capsys.readouterr().err


def test_a_brain_started_with_the_token_on_stdin_serves_only_its_owner():
    """The real `serve`: the token is in no environment and no argument, and
    the brain still stops when its stdin closes."""
    import socket
    import subprocess

    import websockets

    home = socket_dir()  # short: the control socket lives in it
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    env |= {"HOME": home.name, "USERPROFILE": home.name, "OPENPA_EXIT_WITH_APP": "1"}
    argv = ["serve", "--host", "127.0.0.1", "--port", str(port), "--provider", "fake:demo", "--owner-token-stdin"]
    brain = subprocess.Popen(
        [sys.executable, "-m", "openpa.cli", *argv], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True
    )
    try:
        brain.stdin.write(APP_OWNER_TOKEN + "\n")
        brain.stdin.flush()
        for line in brain.stdout:
            if line.startswith("brain listening"):
                break
        else:
            pytest.fail("the brain did not start")

        async def create(fields):
            async with websockets.connect(f"ws://127.0.0.1:{port}/v1/session") as ws:
                await ws.send(json.dumps({"type": "session.create", "data": {"client": {}, **fields}}))
                try:
                    return json.loads(await asyncio.wait_for(ws.recv(), 10))["type"]
                except websockets.ConnectionClosed as exc:
                    return exc.rcvd.reason

        assert "only the app that started it" in asyncio.run(create({}))
        assert asyncio.run(create(owner_fields())) == "session.created"
        brain.stdin.close()
        assert brain.wait(20) is not None
    finally:
        brain.kill()
        brain.stdout.close()
        brain.wait()
        home.cleanup()
