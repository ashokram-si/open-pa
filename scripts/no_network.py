"""Run a command with no network but this Mac's own loopback, and prove it.

  python scripts/no_network.py COMMAND...

macOS only (`sandbox-exec`): the block holds for every process the command
starts. `prove` makes calls that must be refused; it sends nothing when the
block is missing, because `connect` on a UDP socket only asks the kernel.
"""

from __future__ import annotations

import errno
import json
import os
import socket
import subprocess
import sys

# Not `(allow network* (local ip "localhost:*"))`: a socket that is not bound
# yet matches that, so every outgoing connection passes (OPA-voice-35).
RULES = """(deny network*)
(allow network-outbound (remote ip "localhost:*"))
(allow network-bind network-inbound (local ip "localhost:*"))
(deny mach-lookup (global-name "com.apple.dnssd.service") (global-name "com.apple.nsurlsessiond"))"""
# Addresses kept for documentation: nobody has them (RFC 5737, RFC 3849).
OUTSIDE = ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1"))


def quoted(path) -> str:
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def profile(*sockets, more: str = "") -> str:
    """`sockets`: folders whose Unix sockets may be used."""
    own = "".join(f"\n(allow network* (subpath {quoted(os.path.realpath(p))}))" for p in sockets)
    return f"(version 1)(allow default)\n{RULES}{own}\n{more}"


def leaks() -> list[str]:
    """What this process can reach outside this computer; [] when blocked."""
    out = []
    for family, host in OUTSIDE:
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            try:
                s.connect((host, 9))
                out.append(f"udp {host}")
            except OSError as exc:
                if exc.errno != errno.EPERM:  # no route is no proof
                    out.append(f"udp {host}: {errno.errorcode.get(exc.errno, exc)}, not refused")
    if out:
        return out  # open: send nothing
    for family, host in OUTSIDE:
        with socket.socket(family) as s:
            s.settimeout(2)
            try:
                s.connect((host, 443))
                out.append(f"tcp {host}")
            except OSError as exc:
                if exc.errno != errno.EPERM:
                    out.append(f"tcp {host}: {exc}, not refused")
    try:
        socket.getaddrinfo("example.com", 443)
        out.append("a name was looked up")
    except OSError:
        pass
    return out


def prove() -> None:
    """Raise unless this process and one it starts are blocked, and loopback works."""
    child = subprocess.run(
        [sys.executable, "-c", "import json, no_network; print(json.dumps(no_network.leaks()))"],
        cwd=os.path.dirname(os.path.abspath(__file__)),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if child.returncode:
        raise SystemExit("the network block could not be checked: " + child.stderr[-500:])
    if found := leaks() + json.loads(child.stdout):
        raise SystemExit("the network is not blocked: " + "; ".join(found))
    with socket.create_server(("127.0.0.1", 0)) as s, socket.create_connection(s.getsockname(), 2):
        pass


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    return subprocess.run(["sandbox-exec", "-p", profile(), *sys.argv[1:]]).returncode


if __name__ == "__main__":
    sys.exit(main())
