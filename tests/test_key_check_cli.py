"""`openpa key-check`: the app's check of a pasted key before it is saved. The
key comes in the environment only and one free request goes out, without a
word about the screen. The answers here come from a server on this computer."""

import json
import threading
from http.server import BaseHTTPRequestHandler

import pytest
from loopback_http import LoopbackHTTPServer

from openpa.cli import main

KEY = "<TEST_KEY>"


@pytest.fixture
def server(monkeypatch, tmp_path):
    seen = []

    class H(BaseHTTPRequestHandler):
        status = 200

        def do_GET(self):  # noqa: N802
            seen.append((self.path, self.headers.get("authorization")))
            self.send_response(H.status)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass

    http = LoopbackHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{http.server_port}"
    monkeypatch.setenv("OPENPA_OPENAI_BASE_URL", base)
    monkeypatch.setenv("OPENPA_DATA_DIR", str(tmp_path))
    yield H, seen, base
    http.shutdown()
    http.server_close()


def run(capsys, *args):
    code = main(["key-check", *args])
    out = capsys.readouterr().out
    assert KEY not in out
    return code, json.loads(out)


def test_a_good_and_a_refused_key(server, monkeypatch, capsys):
    handler, seen, _ = server
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert run(capsys, "openai")[1]["status"] == "ok"
    assert seen == [("/models", f"Bearer {KEY}")]
    handler.status = 401
    code, said = run(capsys, "openai")
    assert (code, said["status"]) == (0, "invalid")


def test_the_users_own_address_is_checked_and_not_saved(server, monkeypatch, capsys, tmp_path):
    _, seen, base = server
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", KEY)
    assert run(capsys, "custom")[1]["status"] == "missing"
    assert run(capsys, "custom", "--address", f"{base}/v1")[1]["status"] == "ok"
    assert seen == [("/v1/models", f"Bearer {KEY}")]
    assert not (tmp_path / "providers.json").exists()
    # An address the brain itself would refuse never gets the key.
    code, said = run(capsys, "custom", "--address", "http://example.com/v1")
    assert (code, said["status"], len(seen)) == (0, "unknown", 1)


def test_no_key_and_an_unknown_ai(server, monkeypatch, capsys):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert run(capsys, "openai")[1]["status"] == "missing"
    assert server[1] == []
    with pytest.raises(SystemExit):
        main(["key-check", "--", "--config"])
