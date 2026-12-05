"""A tiny in-process JSON-RPC server so connection tests need no network."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

RESPONSES = {
    "eth_chainId": "0x1",
    "eth_blockNumber": "0x10",
    "web3_clientVersion": "FakeNode/v1.0",
}


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = req["method"]
        if method in RESPONSES:
            body = {"jsonrpc": "2.0", "id": req["id"], "result": RESPONSES[method]}
        else:
            body = {
                "jsonrpc": "2.0",
                "id": req["id"],
                "error": {"code": -32601, "message": "method not found"},
            }
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def rpc_url():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


class _DropHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.close_connection = True  # hang up without a response


@pytest.fixture
def dead_url(monkeypatch):
    """An endpoint that drops every connection; the path holds a fake API key."""
    server = HTTPServer(("127.0.0.1", 0), _DropHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Skip web3.py 7's retry backoff so these tests stay fast.
    monkeypatch.setattr("time.sleep", lambda _s: None)
    yield f"http://127.0.0.1:{server.server_port}/v3/SECRET_API_KEY"
    server.shutdown()
    server.server_close()
