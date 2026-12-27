"""`session.create` with purpose "settings": the AI list without a task
session, only for the app that started the brain."""

import asyncio
import json

import pytest
from jsonschema import Draft202012Validator
from test_protocol_spec import DEFS, FakeWS, client_says, drive, errors, jpeg
from websockets.exceptions import ConnectionClosed
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection

from openpa import route_settings
from openpa.config import Config
from openpa.server import Hub
from openpa.server.session import HEADER, Session


def config(tmp_path, **kw):
    kw = {"provider": "routes:", "decider": "local", "stt": "off", **kw}
    return Config(data_dir=str(tmp_path / "data"), runs_dir=str(tmp_path / "runs"), **kw)


def talk(hub, body, **fields):
    async def go():
        with socket_dir() as tmp:
            async with ws_connection(hub.websocket, tmp + "/ws") as ws:
                create = {"modes": ["dry-run"], "mode": "dry-run", "purpose": "settings", **fields}
                await ws.send(json.dumps({"type": "session.create", "data": create}))

                async def say(kind, **data):
                    await ws.send(json.dumps({"type": kind, "data": data}))

                async def hear():
                    async with asyncio.timeout(5):
                        event = json.loads(await ws.recv())
                    assert not errors(event), errors(event)
                    return event["type"], event["data"]

                await body(hub, say, hear)

    asyncio.run(go())


def test_the_list_can_be_changed_with_no_task_session(tmp_path):
    cfg = config(tmp_path)

    async def body(hub, say, hear):
        kind, created = await hear()
        assert kind == "session.created" and created["provider"] == "routes:" and created["owner_proof"]
        assert not hub.sessions  # the control channel still sees no app here
        await say("providers.list")
        kind, state = await hear()
        assert kind == "providers.state" and state["active"] and not state["routes"][0]["accepted"]
        # An old yes to the company alone does not cover training (test_training_consent.py).
        await say("providers.consent", id="openrouter", receiver="OpenRouter", accept=True)
        kind, wrong = await hear()
        assert kind == "error" and "has changed" in wrong["message"]
        await say("providers.consent", id="openrouter", receiver=state["routes"][0]["receiver"], accept=True)
        assert (await hear())[1]["routes"][0]["accepted"]
        await say("providers.consent", id="live:gemini", receiver="Google", accept=True)
        kind, wrong = await hear()
        assert kind == "error" and "has changed" in wrong["message"]
        live = next(v for v in state["voice"] if v["id"] == "live:gemini")
        await say("providers.consent", id="live:gemini", receiver=live["receiver"], accept=True)
        assert next(v for v in (await hear())[1]["voice"] if v["id"] == "live:gemini")["accepted"]
        await say("providers.consent", id="live:gemini", accept=False)
        assert not next(v for v in (await hear())[1]["voice"] if v["id"] == "live:gemini")["accepted"]

    talk(Hub(cfg, owner_token=APP_OWNER_TOKEN), body, **owner_fields())
    route = route_settings.one("openrouter", {}, cfg).route
    assert route_settings.open_ledger(cfg).accepted(route)


def test_it_takes_nothing_but_settings(tmp_path):
    async def body(hub, say, hear):
        await hear()
        for kind, data in [
            ("input.text.append", {"text": "open notes"}),
            ("live.start", {}),
            ("client.state", {"held": [], "frontmost_app": None, "pointer": {"x": 1, "y": 1}}),
            ("session.create", {"modes": [], "mode": "dry-run"}),
        ]:
            await say(kind, **data)
            assert (await hear())[1]["code"] == "bad_event"
        await say("providers.set", id="openrouter", api_key="x")
        assert (await hear())[1]["code"] == "providers"

    talk(Hub(config(tmp_path), owner_token=APP_OWNER_TOKEN), body, **owner_fields())


@pytest.mark.parametrize("token", [APP_OWNER_TOKEN, None])
def test_only_the_app_that_started_the_brain_gets_it(tmp_path, token):
    async def body(hub, say, hear):
        with pytest.raises(ConnectionClosed) as closed:
            await hear()
        assert closed.value.rcvd.code == 1008 and "the app that started" in closed.value.rcvd.reason

    talk(Hub(config(tmp_path), owner_token=token), body)


def test_an_instant_command_works_with_nothing_allowed(tmp_path):
    """The app's first look: "scroll down" asks no AI, so it needs no yes."""

    async def go():
        ws, sent = FakeWS(), []
        s = Session(config(tmp_path), ws)
        s.owner = True
        await s.create(DEFS["SessionCreate"]["examples"][0])
        s.media(HEADER.pack(1, 0.5, 17) + jpeg())
        await client_says(
            s, "media.frame.meta", sent, seq=17, width=128, height=96, display=1, scale=2.0, changed_rect=[]
        )
        await client_says(s, "client.state", sent, held=[], frontmost_app=None, pointer={"x": 10, "y": 10})
        await client_says(s, "input.text.append", sent, text="scroll down")
        await drive(s, ws, sent, lambda e: e["type"] == "task.updated" and e["data"]["state"] in ("done", "stopped"))
        await s.close()
        return ws.text

    frames = asyncio.run(go())
    assert [f for f in frames if f["type"] == "task.updated"][-1]["data"]["state"] == "done"
    assert not [f for f in frames if f["type"] == "error"]


def test_purpose_is_in_the_schema():
    assert Draft202012Validator(DEFS["SessionCreate"]["properties"]["purpose"]).is_valid("settings")
