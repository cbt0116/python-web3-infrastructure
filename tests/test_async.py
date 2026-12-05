"""The async helpers share validation/encoding with the sync ones (tested
elsewhere); these tests cover their own I/O paths end to end."""

import asyncio

import pytest
from conftest import AGGREGATE3_TRACKER, CONTRACT_ADDRESS, REQUEST_LOG, TOKEN_ABI
from web3 import AsyncHTTPProvider

from web3_utils import (
    CallResult,
    ConfigError,
    ContractCallError,
    RPCConnectionError,
    async_call_view,
    async_chain_summary,
    async_load_contract,
    async_multicall_view,
    make_async_web3,
)

HOLDER = "0x" + "11" * 20


def run(coro_fn, *args, **kwargs):
    """Run an async helper against a fresh client, closing its session afterwards."""

    async def main():
        w3 = await make_async_web3(*args, **kwargs)
        try:
            return await coro_fn(w3)
        finally:
            disconnect = getattr(w3.provider, "disconnect", None)  # web3 7 only
            if disconnect:
                await disconnect()

    return asyncio.run(main())


@pytest.fixture
def fast_async_retries(monkeypatch):
    real_sleep = asyncio.sleep

    async def no_wait(_delay, *args, **kwargs):
        await real_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", no_wait)


# --- connection -------------------------------------------------------------


def test_connects_and_summarizes(rpc_url):
    assert run(async_chain_summary, rpc_url) == {
        "chain_id": 1,
        "block_number": 16,
        "client": "FakeNode/v1.0",
    }


def test_reads_rpc_url_from_env(rpc_url, monkeypatch):
    monkeypatch.setenv("RPC_URL", rpc_url)

    async def chain_id(w3):
        return await w3.eth.chain_id

    assert run(chain_id) == 1


@pytest.mark.parametrize("url, kwargs", [("wss://x.example", {}), ("http://x", {"timeout": 0})])
def test_config_errors(url, kwargs):
    with pytest.raises(ConfigError):
        asyncio.run(make_async_web3(url, **kwargs))


def test_unreachable_endpoint(dead_url, fast_async_retries):
    with pytest.raises(RPCConnectionError) as info:
        asyncio.run(make_async_web3(dead_url, timeout=2))
    assert info.value.__cause__ is not None
    assert "SECRET_API_KEY" not in str(info.value)


@pytest.mark.skipif(
    not hasattr(AsyncHTTPProvider, "disconnect"), reason="web3 6 has no provider.disconnect"
)
def test_failed_connect_closes_session(dead_url, fast_async_retries, monkeypatch):
    closed = []
    real_disconnect = AsyncHTTPProvider.disconnect

    async def spy(self):
        closed.append(self)
        await real_disconnect(self)

    monkeypatch.setattr(AsyncHTTPProvider, "disconnect", spy)
    with pytest.raises(RPCConnectionError):
        asyncio.run(make_async_web3(dead_url, timeout=2))
    assert len(closed) == 1


# --- contracts --------------------------------------------------------------


def test_load_and_call(rpc_url):
    async def go(w3):
        token = await async_load_contract(w3, CONTRACT_ADDRESS.lower(), TOKEN_ABI)
        return token.address, await async_call_view(token, "balanceOf", HOLDER)

    assert run(go, rpc_url) == (CONTRACT_ADDRESS, 42)


def test_load_requires_code(rpc_url):
    async def go(w3):
        await async_load_contract(w3, HOLDER, TOKEN_ABI)

    with pytest.raises(ContractCallError, match="No contract code"):
        run(go, rpc_url)


@pytest.mark.parametrize(
    "function, args, match",
    [
        ("boom", (), "reverted"),
        ("transfer", (HOLDER, 1), "not view/pure"),
        ("balanceOf", (123,), "Invalid arguments"),
    ],
)
def test_call_errors(rpc_url, function, args, match):
    async def go(w3):
        token = await async_load_contract(w3, CONTRACT_ADDRESS, TOKEN_ABI)
        await async_call_view(token, function, *args)

    with pytest.raises(ContractCallError, match=match):
        run(go, rpc_url)


# --- multicall --------------------------------------------------------------


def test_multicall_chunks_and_decodes(rpc_url):
    async def go(w3):
        token = await async_load_contract(w3, CONTRACT_ADDRESS, TOKEN_ABI)
        calls = [(token, "name", ()), (token, "info", ()), (token, "boom", ())]
        return await async_multicall_view(w3, calls, batch_size=2)

    assert run(go, rpc_url) == [
        CallResult(True, "Token"),
        CallResult(True, (18, "TKN")),
        CallResult(False, error="boom() reverted: nope"),
    ]


def test_multicall_strict_mode(rpc_url):
    async def go(w3):
        token = await async_load_contract(w3, CONTRACT_ADDRESS, TOKEN_ABI)
        calls = [(token, "name", ()), (token, "boom", ())]
        await async_multicall_view(w3, calls, batch_size=1, allow_failure=False)

    with pytest.raises(ContractCallError, match="chunk 2/2 reverted"):
        run(go, rpc_url)


def test_multicall_empty_and_bad_batch_size(rpc_url):
    async def go(w3):
        assert await async_multicall_view(w3, []) == []
        await async_multicall_view(w3, [], batch_size=0)

    with pytest.raises(ConfigError, match="batch_size"):
        run(go, rpc_url)


# --- concurrent chunks ------------------------------------------------------


def _multicall(rpc_url, calls_spec, **kwargs):
    async def go(w3):
        token = await async_load_contract(w3, CONTRACT_ADDRESS, TOKEN_ABI)
        calls = [(token, name, args) for name, args in calls_spec]
        return await async_multicall_view(w3, calls, **kwargs)

    return run(go, rpc_url)


def test_chunks_run_concurrently(rpc_url):
    AGGREGATE3_TRACKER.delay = 0.2
    results = _multicall(rpc_url, [("name", ())] * 4, batch_size=1, max_concurrency=4)
    assert [r.value for r in results] == ["Token"] * 4
    assert AGGREGATE3_TRACKER.max_in_flight == 4


@pytest.mark.parametrize("limit", [1, 2])
def test_concurrency_is_limited(rpc_url, limit):
    AGGREGATE3_TRACKER.delay = 0.1
    _multicall(rpc_url, [("name", ())] * 5, batch_size=1, max_concurrency=limit)
    assert AGGREGATE3_TRACKER.max_in_flight == limit


def test_concurrent_results_keep_call_order(rpc_url):
    AGGREGATE3_TRACKER.delay = 0.05
    spec = [("name", ()), ("balanceOf", (HOLDER,)), ("info", ()), ("boom", ())] * 3
    results = _multicall(rpc_url, spec, batch_size=1, max_concurrency=6)
    expected = [CallResult(True, "Token"), CallResult(True, 42), CallResult(True, (18, "TKN"))]
    expected.append(CallResult(False, error="boom() reverted: nope"))
    assert results == expected * 3


def test_concurrent_chunks_share_pinned_block(rpc_url):
    _multicall(rpc_url, [("name", ())] * 4, batch_size=1)
    blocks = {
        p[1]
        for m, p in REQUEST_LOG
        if m == "eth_call" and p[0]["to"].lower() != CONTRACT_ADDRESS.lower()
    }
    assert blocks == {"0x10"}


def test_strict_failure_skips_unstarted_chunks(rpc_url):
    spec = [("boom", ())] + [("name", ())] * 5
    with pytest.raises(ContractCallError, match="chunk 1/6 reverted"):
        _multicall(rpc_url, spec, batch_size=1, max_concurrency=1, allow_failure=False)
    aggregate_calls = [m for m, p in REQUEST_LOG if m == "eth_call"]
    assert len(aggregate_calls) == 1


def test_reports_lowest_failing_chunk(rpc_url):
    spec = [("name", ()), ("boom", ()), ("boom", ())]
    with pytest.raises(ContractCallError, match="chunk 2/3 reverted"):
        _multicall(rpc_url, spec, batch_size=1, max_concurrency=3, allow_failure=False)


@pytest.mark.parametrize("limit", [0, -1, 1.5, True])
def test_rejects_invalid_max_concurrency(rpc_url, limit):
    with pytest.raises(ConfigError, match="max_concurrency"):
        _multicall(rpc_url, [("name", ())], max_concurrency=limit)
