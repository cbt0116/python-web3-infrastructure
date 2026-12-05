import pytest
from conftest import AGGREGATE3, CONTRACT_ADDRESS, REQUEST_LOG, TOKEN_ABI

from web3_utils import (
    MULTICALL3_ADDRESS,
    CallResult,
    ConfigError,
    ContractCallError,
    RPCConnectionError,
    load_contract,
    make_web3,
    multicall_view,
)

HOLDER = "0x" + "11" * 20


@pytest.fixture
def w3(rpc_url):
    return make_web3(rpc_url)


@pytest.fixture
def token(w3):
    return load_contract(w3, CONTRACT_ADDRESS, TOKEN_ABI)


def test_batches_calls_in_order(w3, token):
    results = multicall_view(
        w3, [(token, "name", ()), (token, "balanceOf", (HOLDER,)), (token, "info", ())]
    )
    assert results == [
        CallResult(True, "Token"),
        CallResult(True, 42),
        CallResult(True, (18, "TKN")),
    ]


def test_empty_batch_makes_no_request(token):
    broken = token.w3  # would fail if any request were made
    broken.provider.endpoint_uri = "http://127.0.0.1:1"
    assert multicall_view(broken, []) == []


def test_failed_call_reported_with_reason(w3, token):
    results = multicall_view(w3, [(token, "boom", ()), (token, "name", ())])
    assert results[0] == CallResult(False, error="boom() reverted: nope")
    assert results[1] == CallResult(True, "Token")


def test_strict_mode_raises_on_any_failure(w3, token):
    with pytest.raises(ContractCallError, match="chunk 1/1 reverted"):
        multicall_view(w3, [(token, "name", ()), (token, "boom", ())], allow_failure=False)


def test_strict_mode_succeeds_when_all_pass(w3, token):
    results = multicall_view(w3, [(token, "name", ())], allow_failure=False)
    assert results == [CallResult(True, "Token")]


@pytest.mark.parametrize(
    "call, match",
    [
        (("transfer", (HOLDER, 1)), "not view/pure"),
        (("symbol", ()), "not in the ABI"),
        (("balanceOf", ()), "takes 1 argument"),
        (("balanceOf", (123,)), "Invalid arguments"),
    ],
)
def test_validates_every_call_before_sending(w3, token, call, match):
    with pytest.raises(ContractCallError, match=match):
        multicall_view(w3, [(token, "name", ()), (token, *call)])


def test_missing_multicall_contract(w3, token):
    with pytest.raises(ContractCallError, match="No contract code"):
        multicall_view(w3, [(token, "name", ())], multicall_address=HOLDER)


def test_node_failure_is_connection_error(w3, token, dead_url):
    load_contract(w3, MULTICALL3_ADDRESS, TOKEN_ABI)  # node is up for setup
    w3.provider.endpoint_uri = dead_url
    with pytest.raises(RPCConnectionError):
        multicall_view(w3, [(token, "name", ())])


# --- chunking ---------------------------------------------------------------


def _aggregate_calls():
    return [
        params
        for method, params in REQUEST_LOG
        if method == "eth_call" and params[0]["data"][2:10] == AGGREGATE3
    ]


def test_splits_into_chunks_and_keeps_order(w3, token):
    calls = [(token, "name", ()), (token, "balanceOf", (HOLDER,)), (token, "info", ())] * 3
    results = multicall_view(w3, calls, batch_size=4)
    assert [r.value for r in results] == ["Token", 42, (18, "TKN")] * 3
    assert len(_aggregate_calls()) == 3  # 4 + 4 + 1


def test_chunks_pin_latest_to_one_block(w3, token):
    multicall_view(w3, [(token, "name", ())] * 3, batch_size=2)
    assert {params[1] for params in _aggregate_calls()} == {"0x10"}


def test_single_chunk_keeps_block_tag(w3, token):
    multicall_view(w3, [(token, "name", ())] * 3)
    assert [params[1] for params in _aggregate_calls()] == ["latest"]
    assert not any(method == "eth_getBlockByNumber" for method, _ in REQUEST_LOG)


def test_explicit_block_number_is_not_resolved(w3, token):
    multicall_view(w3, [(token, "name", ())] * 3, batch_size=1, block_identifier=7)
    assert {params[1] for params in _aggregate_calls()} == {"0x7"}
    assert not any(method == "eth_getBlockByNumber" for method, _ in REQUEST_LOG)


def test_failures_reported_across_chunks(w3, token):
    results = multicall_view(w3, [(token, "name", ()), (token, "boom", ())] * 2, batch_size=3)
    assert [r.success for r in results] == [True, False, True, False]


def test_strict_mode_names_failing_chunk(w3, token):
    calls = [(token, "name", ())] * 2 + [(token, "boom", ())]
    with pytest.raises(ContractCallError, match="chunk 2/2 reverted"):
        multicall_view(w3, calls, batch_size=2, allow_failure=False)


@pytest.mark.parametrize("size", [0, -1, 1.5, True, "10"])
def test_rejects_invalid_batch_size(w3, token, size):
    with pytest.raises(ConfigError, match="batch_size"):
        multicall_view(w3, [(token, "name", ())], batch_size=size)
