"""A stand-in for every AI company's HTTP server, on loopback, for tests.

`FakeAI` answers all the paths Open PA uses with the next answer of a script
and keeps what it was asked. No test here reaches a real company.
"""

from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler

from loopback_http import LoopbackHTTPServer
from openpa.config import Config
from openpa.providers import _http

KEY = "sk-test-SECRETSECRET1234567890"
KEY_ENVS = ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY")
VENDOR_URLS = {
    "openrouter": "/api/v1",
    "anthropic": "/v1",
    "openai": "/v1",
    "gemini": "/v1beta",
    "deepseek": "",
    "ollama": "/v1",
}

BUSY = (429, {"error": {"message": f"Rate limit exceeded, key {KEY}", "code": 429}})
DOWN = (503, {"error": {"message": "overloaded"}})
BAD_KEY = (401, {"error": {"message": f"Incorrect API key provided: {KEY}", "code": 401}})
NO_CREDIT = (402, {"error": {"message": "Insufficient credits", "code": 402}})
DAY_OVER = (429, {"error": {"message": "Rate limit exceeded: free-models-per-day", "code": 429}})
DROP = "drop"  # the connection closes with no answer
HALF = "half"  # a good start, then the connection closes
ERROR_LATE = "error late"  # HTTP 200, then an error event before any text


def reply(path: str, text: str, tokens=(100, 10)) -> list[dict]:
    """`text` as this path's API streams it."""
    if path.endswith("/messages"):
        return [
            {"type": "message_start", "message": {"usage": {"input_tokens": tokens[0]}}},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": tokens[1]}},
            {"type": "message_stop"},
        ]
    if "streamGenerateContent" in path:
        usage = {"promptTokenCount": tokens[0], "candidatesTokenCount": tokens[1]}
        part = {"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}
        return [{"candidates": [part], "usageMetadata": usage}]
    if path.endswith("/responses"):
        usage = {"input_tokens": tokens[0], "output_tokens": tokens[1]}
        return [
            {"type": "response.output_text.delta", "delta": text},
            {"type": "response.completed", "response": {"status": "completed", "usage": usage}},
        ]
    usage = {"prompt_tokens": tokens[0], "completion_tokens": tokens[1]}
    return [
        {"choices": [{"delta": {"content": text}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": usage},
    ]


def late_error(path: str) -> dict:
    if "streamGenerateContent" in path:
        return {"error": {"code": 503, "message": f"overloaded {KEY}", "status": "UNAVAILABLE"}}
    if path.endswith("/messages"):
        return {"type": "error", "error": {"type": "overloaded_error", "message": f"overloaded {KEY}"}}
    if path.endswith("/responses"):
        return {"type": "error", "error": {"code": "server_error", "message": f"overloaded {KEY}"}}
    return {"error": {"code": 503, "message": f"overloaded {KEY}"}}


class FakeAI:
    def __init__(self):
        self.asked: list[tuple[str, str, dict, dict]] = []  # method, path, headers, body
        self.script: list = []  # str: a reply; (status, body); DROP; HALF; ERROR_LATE; callable(path) -> one of them
        self.default = 'done "ok"\n'
        self.waiting, self.go_on, self.hung_up = threading.Event(), threading.Event(), threading.Event()
        self.gets: dict[str, tuple[int, object]] = {}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _plain(self, status, body):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_HEAD(self):
                self.send_response(200)
                self.send_header("content-length", "0")
                self.end_headers()

            def do_GET(self):
                fake.asked.append(("GET", self.path, dict(self.headers), {}))
                status, body = fake.gets.get(self.path, (404, {"error": "no such path"}))
                self._plain(status, body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                fake.asked.append(("POST", self.path, dict(self.headers), json.loads(raw or b"{}")))
                answer = fake.script.pop(0) if fake.script else fake.default
                if callable(answer):
                    answer = answer(self.path)
                if answer == DROP:
                    self.close_connection = True
                    return
                if isinstance(answer, tuple):
                    return self._plain(*answer)
                if self.path == "/api/pull":  # Ollama: a list of objects, one a line, None waits
                    self.send_response(200)
                    self.send_header("connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    for event in answer:
                        if event is None:
                            fake.waiting.set()
                            fake.go_on.wait(10)
                            continue
                        try:
                            self.wfile.write(json.dumps(event).encode() + b"\n")
                            self.wfile.flush()
                        except OSError:
                            fake.hung_up.set()
                            return
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("transfer-encoding", "chunked")
                self.end_headers()
                path = self.path.partition("?")[0]
                if answer == ERROR_LATE:
                    events = [late_error(path)]
                elif answer == HALF:
                    events = reply(path, "click 100 200\n")[: 2 if path.endswith("/messages") else 1]
                    for e in events:
                        e.pop("usageMetadata", None)
                        for c in e.get("candidates", []):
                            c.pop("finishReason", None)
                else:
                    events = reply(path, answer)
                for e in events:
                    line = f"data: {json.dumps(e)}\n\n".encode()
                    self.wfile.write(f"{len(line):x}\r\n".encode() + line + b"\r\n")
                    self.wfile.flush()
                if answer == HALF:
                    self.close_connection = True  # no last chunk: the connection broke
                    return
                self.wfile.write(b"0\r\n\r\n")

        self.server = LoopbackHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    @property
    def posts(self) -> list[tuple[str, dict, dict]]:
        return [(p, h, b) for m, p, h, b in self.asked if m == "POST"]

    def config(self, tmp_path, **kw) -> Config:
        cfg = Config(data_dir=str(tmp_path / "data"), runs_dir=str(tmp_path / "runs"), **kw)
        for vendor, path in VENDOR_URLS.items():
            cfg.base_urls[vendor] = self.url + path
        return cfg


@contextmanager
def fake_ai():
    fake = FakeAI()
    thread = threading.Thread(target=fake.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    # Pooled connections of an earlier test belong to its closed event loop.
    _http._clients.clear()
    try:
        yield fake
    finally:
        fake.go_on.set()
        fake.server.shutdown()
        fake.server.server_close()
        thread.join(5)
        _http._clients.clear()
