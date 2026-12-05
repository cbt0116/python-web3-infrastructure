import json

import pytest
from conftest import CONTRACT_ADDRESS, TOKEN_ABI

from web3_utils import (
    ContractCallError,
    InvalidABIError,
    InvalidAddressError,
    RPCConnectionError,
    call_view,
    load_contract,
    make_web3,
    validate_abi,
)

HOLDER = "0x" + "11" * 20


@pytest.fixture
def token(rpc_url):
    return load_contract(make_web3(rpc_url), CONTRACT_ADDRESS, TOKEN_ABI)


# --- validate_abi ---------------------------------------------------------


def test_accepts_list_and_json_string():
    assert validate_abi(TOKEN_ABI) == TOKEN_ABI
    assert validate_abi(json.dumps(TOKEN_ABI)) == TOKEN_ABI


def test_accepts_tuples_and_arrays():
    abi = [
        {
            "type": "function",
            "name": "f",
            "stateMutability": "view",
            "inputs": [{"name": "xs", "type": "uint8[3][]"}],
            "outputs": [
                {
                    "name": "p",
                    "type": "tuple[2]",
                    "components": [
                        {"name": "a", "type": "address"},
                        {"name": "b", "type": "bytes32"},
                    ],
                }
            ],
        }
    ]
    assert validate_abi(abi) == abi


@pytest.mark.parametrize(
    "abi, match",
    [
        ("{not json", "JSON"),
        ([], "non-empty"),
        ({"type": "function"}, "non-empty list"),
        (["x"], "object"),
        ([{"type": "banana", "name": "f"}], "unknown type"),
        ([{"type": "function", "inputs": []}], "name"),
        ([{"type": "function", "name": "bad name"}], "name"),
        ([{"type": "function", "name": "f", "inputs": "x"}], "must be a list"),
        ([{"type": "function", "name": "f", "inputs": [{"name": "a"}]}], "string 'type'"),
        ([{"type": "function", "name": "f", "inputs": [{"type": "uint7"}]}], "invalid type"),
        ([{"type": "function", "name": "f", "outputs": [{"type": "tuple"}]}], "components"),
        (
            [
                {
                    "type": "function",
                    "name": "f",
                    "inputs": [{"type": "tuple", "components": [{"type": "int3"}]}],
                }
            ],
            "invalid type",
        ),
    ],
)
def test_rejects_malformed_abi(abi, match):
    with pytest.raises(InvalidABIError, match=match):
        validate_abi(abi)


# --- load_contract --------------------------------------------------------


def test_load_contract_checksums_address(rpc_url):
    contract = load_contract(make_web3(rpc_url), CONTRACT_ADDRESS.lower(), TOKEN_ABI)
    assert contract.address == CONTRACT_ADDRESS


def test_load_contract_rejects_bad_address(rpc_url):
    with pytest.raises(InvalidAddressError):
        load_contract(make_web3(rpc_url), "0x1234", TOKEN_ABI)


def test_load_contract_rejects_bad_abi(rpc_url):
    with pytest.raises(InvalidABIError):
        load_contract(make_web3(rpc_url), CONTRACT_ADDRESS, [{"type": "banana"}])


def test_load_contract_requires_deployed_code(rpc_url):
    with pytest.raises(ContractCallError, match="No contract code"):
        load_contract(make_web3(rpc_url), HOLDER, TOKEN_ABI)


# --- call_view ------------------------------------------------------------


def test_calls_view_functions(token):
    assert call_view(token, "name") == "Token"
    assert call_view(token, "balanceOf", HOLDER) == 42


def test_accepts_block_identifier(token):
    assert call_view(token, "balanceOf", HOLDER, block_identifier=1) == 42


def test_refuses_state_changing_function(token):
    with pytest.raises(ContractCallError, match="not view/pure"):
        call_view(token, "transfer", HOLDER, 1)


def test_unknown_function(token):
    with pytest.raises(ContractCallError, match="not in the ABI"):
        call_view(token, "symbol")


def test_wrong_argument_count(token):
    with pytest.raises(ContractCallError, match="takes 1 argument"):
        call_view(token, "balanceOf")


def test_wrong_argument_type(token):
    with pytest.raises(ContractCallError, match="Invalid arguments"):
        call_view(token, "balanceOf", 123)


def test_revert_is_wrapped(token):
    with pytest.raises(ContractCallError, match="reverted") as info:
        call_view(token, "boom")
    assert info.value.__cause__ is not None


def test_legacy_constant_flag_counts_as_read_only(rpc_url):
    abi = [
        {
            "type": "function",
            "name": "name",
            "constant": True,
            "inputs": [],
            "outputs": [{"name": "", "type": "string"}],
        }
    ]
    contract = load_contract(make_web3(rpc_url), CONTRACT_ADDRESS, abi)
    assert call_view(contract, "name") == "Token"


def test_node_failure_is_connection_error(rpc_url, dead_url):
    contract = load_contract(make_web3(rpc_url), CONTRACT_ADDRESS, TOKEN_ABI)
    contract.w3.provider.endpoint_uri = dead_url
    with pytest.raises(RPCConnectionError):
        call_view(contract, "name")
