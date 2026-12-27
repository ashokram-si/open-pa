"""Every connection the brain makes in a test, seen at the socket, not in our
own HTTP helper. Names under example.com are answered by one stand-in server
on loopback; any other address is refused and kept in `refused`, so a test
that reaches for a real company fails and nothing leaves this computer."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import threading
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler

from fake_ai import KEY, KEY_ENVS, reply
from loopback_http import LoopbackHTTPServer
from openpa.config import Config
from openpa.providers import _http

# One name for each company, so that a request says who got it.
HOSTS = {
    "anthropic": "planner.example.com",
    "openai": "judge.example.com",
    "groq": "voice.example.com",
    "gemini": "grounder.example.com",
    "openrouter": "free.example.com",
    "deepseek": "second.example.com",
}
# Digits of made-up secrets (test_planted_secrets.py). The port is in every
# address that is logged or shown, and must not look like one of them.
PLANTED = ("417", "411", "111")
INET = (socket.AF_INET, socket.AF_INET6)


def local(host) -> bool:
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return host == "localhost"


@dataclass
class Request:
    host: str
    method: str
    path: str
    body: bytes

    @property
    def images(self) -> int:
        return len(re.findall(rb"/9j/", self.body))  # a base64 JPEG starts with this


@dataclass
class Traffic:
    names: Counter = field(default_factory=Counter)  # every name that was looked up
    connects: list = field(default_factory=list)  # every address a socket connected or sent to
    refused: list = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)
    programs: list = field(default_factory=list)  # started: they have sockets of their own
    turns: list = field(default_factory=list)  # what the planner answers: text or (status, body)
    said: str = "write hi"
    risk: float = 0.0
    port: int = 0

    def posts(self, company: str | None = None) -> list[Request]:
        return [r for r in self.requests if r.method == "POST" and company in (None, self.company(r))]

    @staticmethod
    def company(r: Request) -> str:
        return next(k for k, v in HOSTS.items() if v == r.host)

    def config(self, tmp_path, **kw) -> Config:
        cfg = Config(
            **{
                "provider": "anthropic:test-planner",
                "decider": "openai:gpt-6-luna",
                "stt": "groq:whisper-test",
                "data_dir": str(tmp_path / "data"),
                "runs_dir": str(tmp_path / "runs"),
                "log_sessions": True,
                **kw,
            }
        )
        cfg.app_response_timeout_s = 0.2
        cfg.key_envs["groq"] = ["GROQ_API_KEY"]
        for vendor, host in HOSTS.items():
            cfg.base_urls[vendor] = f"http://{host}:{self.port}/v1"
        return cfg

    def answer(self, r: Request):
        path = r.path.partition("?")[0]
        if path.endswith("/transcriptions"):
            return 200, {"text": self.said}
        if path.endswith("/decisions"):
            return 200, {"answers": [self._decide(q) for q in json.loads(r.body)["questions"]]}
        if r.method != "POST":
            return 200, {"data": []}
        return self.turns.pop(0) if self.turns else 'done "ok"\n'

    def _decide(self, q):
        out = {"name": q["name"], "type": q["type"]}
        if q["type"] == "predicate":
            risky = "risk" in q["name"] or "irreversible" in q["name"]
            return {**out, "probability": self.risk if risky else 1.0}
        if q["type"] == "choice":
            return {**out, "choice": q["choices"][0]["value"], "confidence": 0.99}
        return {**out, "score": 0}


@contextmanager
def recorded(monkeypatch):
    t = Traffic()
    for name in (*KEY_ENVS, "GROQ_API_KEY"):
        monkeypatch.setenv(name, KEY)
    monkeypatch.setenv("OPENPA_ALLOW_CLEARTEXT_BASE_URL", "1")
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _any(self):
            body = self.rfile.read(int(self.headers.get("content-length") or 0))
            r = Request(self.headers["Host"].rpartition(":")[0], self.command, self.path, body)
            t.requests.append(r)
            got = t.answer(r)
            if isinstance(got, tuple):
                raw, kind, status = json.dumps(got[1]).encode(), "application/json", got[0]
            else:
                events = reply(self.path.partition("?")[0], got)
                raw = b"".join(f"data: {json.dumps(e)}\n\n".encode() for e in events)
                kind, status = "text/event-stream", 200
            self.send_response(status)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)

        do_GET = do_POST = do_HEAD = _any

    server = LoopbackHTTPServer(("127.0.0.1", 0), Handler)
    turned_down = []  # kept open, so that the system gives another port
    while any(x in str(server.server_address[1]) for x in PLANTED):
        turned_down.append(server)
        server = LoopbackHTTPServer(("127.0.0.1", 0), Handler)
    for other in turned_down:
        other.server_close()
    server.daemon_threads = True
    t.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()

    look_up = socket.getaddrinfo

    def getaddrinfo(host, *args, **kw):
        host = host.decode() if isinstance(host, bytes) else host
        if host is None or local(host):
            return look_up(host, *args, **kw)
        t.names[host] += 1
        if host.endswith(".example.com"):
            return look_up("127.0.0.1", *args, **kw)
        t.refused.append(host)
        raise socket.gaierror(socket.EAI_NONAME, "not in a test")

    def guarded(name):
        real = getattr(socket.socket, name)

        def call(self, *args):
            address = args[-1] if name == "sendto" else args[0]
            if self.family in INET:
                t.connects.append(address)
                if not local(address[0]):
                    t.refused.append(address)
                    raise OSError("not in a test")
            return real(self, *args)

        return call

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, guarded(name))
    start = subprocess.Popen.__init__

    def popen(self, args, *a, **kw):
        t.programs.append(args)
        return start(self, args, *a, **kw)

    monkeypatch.setattr(subprocess.Popen, "__init__", popen)
    _http._clients.clear()
    try:
        yield t
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
        _http._clients.clear()
