"""A tiny in-process JSON-RPC server so connection tests need no network."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

import pytest
from eth_abi.abi import decode, encode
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
    {
        "type": "function",
        "name": "info",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "decimals", "type": "uint8"}, {"name": "symbol", "type": "string"}],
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
    _selector("info()"): "0x" + encode(["uint8", "string"], [18, "TKN"]).hex(),
}
REVERT_DATA = "0x08c379a0" + encode(["string"], ["nope"]).hex()
MULTICALL_ADDRESS = "0xcA11bde05977b3631167028862bE2a173976CA11"
AGGREGATE3 = _selector("aggregate3((address,bool,bytes)[])")
DEPLOYED = {CONTRACT_ADDRESS.lower(), MULTICALL_ADDRESS.lower()}


def _single_call(to, data):
    """Return (success, return_hex) for a call to the fake token."""
    if to.lower() == CONTRACT_ADDRESS.lower() and data[2:10] in CALL_RESULTS:
        return True, CALL_RESULTS[data[2:10]]
    return False, REVERT_DATA


def _aggregate3(data):
    """Emulate Multicall3.aggregate3; returns result hex, or None to revert the batch."""
    (calls,) = decode(["(address,bool,bytes)[]"], bytes.fromhex(data[10:]))
    out = []
    for target, allow_failure, call_data in calls:
        ok, ret = _single_call(target, "0x" + call_data.hex())
        if not ok and not allow_failure:
            return None
        out.append((ok, bytes.fromhex(ret[2:])))
    return "0x" + encode(["(bool,bytes)[]"], [out]).hex()


RESPONSES = {
    "eth_chainId": "0x1",
    "eth_blockNumber": "0x10",
    "web3_clientVersion": "FakeNode/v1.0",
    "eth_getBlockByNumber": {
        "number": "0x10",
        "hash": "0x" + "ab" * 32,
        "parentHash": "0x" + "cd" * 32,
        "timestamp": "0x0",
        "transactions": [],
    },
}
REQUEST_LOG = []  # (method, params) of every request, reset per test


class _Aggregate3Tracker:
    """Counts concurrent aggregate3 requests; tests can slow them down."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.delay = 0.0
        self.in_flight = 0
        self.max_in_flight = 0

    def __enter__(self):
        with self.lock:
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
        time.sleep(self.delay)

    def __exit__(self, *exc):
        with self.lock:
            self.in_flight -= 1


AGGREGATE3_TRACKER = _Aggregate3Tracker()


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = req["method"]
        REQUEST_LOG.append((method, req["params"]))
        result = None
        if method == "eth_getCode":
            result = "0x6080" if req["params"][0].lower() in DEPLOYED else "0x"
        elif method == "eth_call":
            tx = req["params"][0]
            data = tx.get("data") or tx.get("input")
            if tx["to"].lower() == MULTICALL_ADDRESS.lower() and data[2:10] == AGGREGATE3:
                with AGGREGATE3_TRACKER:
                    result = _aggregate3(data)
            else:
                ok, ret = _single_call(tx["to"], data)
                result = ret if ok else None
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
    REQUEST_LOG.clear()
    AGGREGATE3_TRACKER.reset()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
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
