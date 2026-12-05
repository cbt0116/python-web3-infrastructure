"""A tiny in-process JSON-RPC server so connection tests need no network."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from eth_abi import encode
from web3 import Web3

# A fake read-only token contract served by the in-process node.
CONTRACT_ADDRESS = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"
TOKEN_ABI = [
    {
        "type": "function",
        "name": "name",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "string"}],
    },
    {
        "type": "function",
        "name": "balanceOf",
        "stateMutability": "view",
        "inputs": [{"name": "owner", "type": "address"}],
        "outputs": [{"name": "", "type": "uint256"}],
    },
    {"type": "function", "name": "boom", "stateMutability": "pure", "inputs": [], "outputs": []},
    {
        "type": "function",
        "name": "transfer",
        "stateMutability": "nonpayable",
        "inputs": [{"name": "to", "type": "address"}, {"name": "amount", "type": "uint256"}],
        "outputs": [{"name": "", "type": "bool"}],
    },
]


def _selector(signature):
    return Web3.keccak(text=signature)[:4].hex().removeprefix("0x")


CALL_RESULTS = {
    _selector("name()"): "0x" + encode(["string"], ["Token"]).hex(),
    _selector("balanceOf(address)"): "0x" + encode(["uint256"], [42]).hex(),
}
REVERT_DATA = "0x08c379a0" + encode(["string"], ["nope"]).hex()

RESPONSES = {
    "eth_chainId": "0x1",
    "eth_blockNumber": "0x10",
    "web3_clientVersion": "FakeNode/v1.0",
}


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = req["method"]
        result = None
        if method == "eth_getCode":
            result = "0x6080" if req["params"][0].lower() == CONTRACT_ADDRESS.lower() else "0x"
        elif method == "eth_call":
            data = req["params"][0].get("data") or req["params"][0].get("input")
            result = CALL_RESULTS.get(data[2:10])
            if result is None:
                body = {
                    "jsonrpc": "2.0",
                    "id": req["id"],
                    "error": {
                        "code": 3,
                        "message": "execution reverted: nope",
                        "data": REVERT_DATA,
                    },
                }
        if result is not None:
            body = {"jsonrpc": "2.0", "id": req["id"], "result": result}
        elif method in ("eth_getCode", "eth_call"):
            pass
        elif method in RESPONSES:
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
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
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
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    # Skip web3.py 7's retry backoff so these tests stay fast.
    monkeypatch.setattr("time.sleep", lambda _s: None)
    yield f"http://127.0.0.1:{server.server_port}/v3/SECRET_API_KEY"
    server.shutdown()
    server.server_close()
