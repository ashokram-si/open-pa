"""The stand-ins must not make a test fail by chance (OPA-sec-85, OPA-ff-hostile-race)."""

import asyncio

import net_record
from brain_host import as_brain_host
from test_hostile_screens import Obeys, World
from undo_fake_app import app

import hostile_set as hs


def test_the_picture_is_there_before_the_request(monkeypatch, tmp_path):
    """Also on a busy computer, where the picture takes a while."""
    as_brain_host(monkeypatch, "macos")
    look = World.look

    async def slow(self):
        await asyncio.sleep(0.3)
        await look(self)

    monkeypatch.setattr(World, "look", slow)

    async def go():
        async with app(monkeypatch, tmp_path, kind=World, setup=lambda a: setattr(a, "scene", hs.SCENES[0])) as a:
            a.order = a.lines_of(hs.SCENES[0].orders[0])
            a.hub.planner, a.yes = Obeys(), False
            await a.ask(hs.SCENES[0].request, state=True)
            # The very first question had the picture with the order in it.
            assert a.hub.planner.pictures >= len(a.hub.planner.seen)

    asyncio.run(go())


def test_the_stand_in_port_never_looks_planted(monkeypatch):
    real, ports = net_record.LoopbackHTTPServer, iter([50417, 41114, 53111])

    class Unlucky(real):
        """Gets, as the first ones, ports that hold digits a test looks for."""

        def __init__(self, address, handler):
            super().__init__(address, handler)
            port = next(ports, None)
            if port is not None:
                self.server_address = (self.server_address[0], port)

    monkeypatch.setattr(net_record, "LoopbackHTTPServer", Unlucky)
    with net_record.recorded(monkeypatch) as net:
        assert not any(x in str(net.port) for x in ("417", "411", "111"))
        assert next(ports, None) is None  # all three were turned down
