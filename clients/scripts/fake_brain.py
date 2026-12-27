"""The real brain with the scripted fake model, for client tests.

Listens on a free loopback port, prints `PORT <n>`, and serves until stdin
closes. No model, no key, no network beyond 127.0.0.1; the task store is in
memory and nothing is written outside --data-dir.

    python clients/scripts/fake_brain.py --data-dir .scratch/fake-brain
"""

import argparse
import asyncio
import sys
from pathlib import Path

from websockets.asyncio.server import serve

from openpa.config import Config
from openpa.server import Hub, take_owner_token, undoing


async def main(args) -> None:
    if (Path(args.data_dir) / "all-changes-are-old").exists():  # a test of the question about an old undo
        undoing.OLD_S = -1
    cfg = Config(
        provider=args.provider,
        decider="fake",
        stt="whisper-local" if args.local_whisper else f"fake:{args.heard}",
        stt_language="en" if args.local_whisper else "",
        data_dir=args.data_dir,
    )
    # OPENPA_OWNER_TOKEN, as `serve` reads it: tests of the owner proof set it.
    hub = Hub(cfg, owner_token=take_owner_token())
    async with serve(hub.websocket, "127.0.0.1", 0, max_size=8 << 20, origins=[None]) as server:
        port = server.sockets[0].getsockname()[1]
        print(f"PORT {port}", flush=True)
        await asyncio.get_running_loop().run_in_executor(None, sys.stdin.read)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--provider", default="fake:demo")
    ap.add_argument("--local-whisper", action="store_true", help="use the loopback server for speech fixtures")
    ap.add_argument("--heard", default="search", help="what push to talk hears")
    ap.add_argument("--data-dir", required=True)
    asyncio.run(main(ap.parse_args()))
