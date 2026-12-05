"""Small, well-tested helpers for connecting to EVM JSON-RPC endpoints."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, TypedDict
from urllib.parse import urlparse

from eth_abi.abi import decode as abi_decode
from eth_abi.abi import encode as abi_encode
from eth_abi.grammar import parse as parse_abi_type
from eth_typing import ChecksumAddress
from web3 import Web3
from web3.contract import Contract
from web3.exceptions import ContractLogicError
from web3.types import BlockIdentifier

DEFAULT_TIMEOUT = 15.0


class Web3UtilsError(Exception):
    """Base class for all errors raised by this module."""


class ConfigError(Web3UtilsError, ValueError):
    """The RPC configuration is missing or malformed."""


class RPCConnectionError(Web3UtilsError, ConnectionError):
    """The RPC endpoint could not be reached or did not respond correctly."""


class InvalidAddressError(Web3UtilsError, ValueError):
    """The value is not a valid EVM address."""


class InvalidABIError(Web3UtilsError, ValueError):
    """The contract ABI is malformed."""


class ContractCallError(Web3UtilsError):
    """A read-only contract call was refused, misused, or reverted."""


class ChainSummary(TypedDict):
    chain_id: int
    block_number: int
    client: str


def make_web3(rpc_url: str | None = None, *, timeout: float = DEFAULT_TIMEOUT) -> Web3:
    """Create a connected Web3 HTTP client.

    Uses ``rpc_url`` or, if omitted, the ``RPC_URL`` environment variable.
    Raises ConfigError for missing/invalid URLs and RPCConnectionError if the
    endpoint does not answer. The URL is never included in error messages,
    because RPC URLs often embed API keys.
    """
    url = (rpc_url or os.getenv("RPC_URL") or "").strip()
    if not url:
        raise ConfigError("RPC URL is required (pass rpc_url or set RPC_URL)")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigError("RPC URL must be an http(s) URL with a host")
    if timeout <= 0:
        raise ConfigError("timeout must be positive")

    w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": timeout}))
    try:
        # A real call (unlike is_connected()) surfaces the underlying cause.
        _ = w3.eth.chain_id
    except Exception as exc:
        raise RPCConnectionError(
            f"Unable to connect to EVM RPC at host {parsed.hostname!r}: {type(exc).__name__}"
        ) from exc
    return w3


def normalize_address(address: str) -> ChecksumAddress:
    """Validate an EVM address and return it in EIP-55 checksum form.

    Leading/trailing whitespace is ignored. Mixed-case input must carry a
    valid checksum; all-lowercase or all-uppercase hex is accepted.
    """
    if not isinstance(address, str):
        raise InvalidAddressError(f"Address must be a str, got {type(address).__name__}")
    address = address.strip()
    if not Web3.is_address(address):
        raise InvalidAddressError("Invalid EVM address")
    hex_part = address[2:] if address[:2].lower() == "0x" else address
    is_mixed_case = hex_part != hex_part.lower() and hex_part != hex_part.upper()
    # web3.py 7 accepts mixed-case addresses with a wrong checksum; reject them
    # explicitly, since a bad checksum usually means a typo.
    if is_mixed_case and not Web3.is_checksum_address(address):
        raise InvalidAddressError("Address has an invalid EIP-55 checksum")
    return Web3.to_checksum_address(address)


def chain_summary(w3: Web3) -> ChainSummary:
    """Return chain ID, latest block number and client version.

    Makes three separate RPC calls, so values are not guaranteed to be from
    the same instant. Raises RPCConnectionError if any call fails.
    """
    try:
        return ChainSummary(
            chain_id=w3.eth.chain_id,
            block_number=w3.eth.block_number,
            client=w3.client_version,
        )
    except Exception as exc:
        raise RPCConnectionError(f"Failed to fetch chain summary: {type(exc).__name__}") from exc


_ABI_ENTRY_TYPES = {"function", "constructor", "event", "fallback", "receive", "error"}
_READ_ONLY = {"view", "pure"}


def _validate_abi_params(params: Any, where: str) -> None:
    if not isinstance(params, list):
        raise InvalidABIError(f"{where} must be a list")
    for i, param in enumerate(params):
        if not isinstance(param, dict) or not isinstance(param.get("type"), str):
            raise InvalidABIError(f"{where}[{i}] must be an object with a string 'type'")
        abi_type = param["type"]
        if abi_type.startswith("tuple"):
            # e.g. "tuple" or "tuple[2]": element types live in "components".
            _validate_abi_params(param.get("components"), f"{where}[{i}].components")
            abi_type = "uint256" + abi_type[len("tuple") :]  # check the array suffix only
        try:
            parse_abi_type(abi_type).validate()  # parse() alone accepts e.g. uint7
        except Exception as exc:
            raise InvalidABIError(f"{where}[{i}] has invalid type {param['type']!r}") from exc


def validate_abi(abi: str | Sequence[Any]) -> list[dict[str, Any]]:
    """Check that ``abi`` (a list or JSON string) is a well-formed contract ABI.

    Verifies entry types, function names, and every input/output type
    (including tuple components). Returns the ABI as a list.
    """
    if isinstance(abi, str):
        try:
            abi = json.loads(abi)
        except json.JSONDecodeError as exc:
            raise InvalidABIError("ABI is not valid JSON") from exc
    if not isinstance(abi, list) or not abi:
        raise InvalidABIError("ABI must be a non-empty list")
    for i, entry in enumerate(abi):
        if not isinstance(entry, dict):
            raise InvalidABIError(f"ABI entry {i} must be an object")
        kind = entry.get("type", "function")  # "type" defaults to function per the spec
        if kind not in _ABI_ENTRY_TYPES:
            raise InvalidABIError(f"ABI entry {i} has unknown type {kind!r}")
        if kind in ("function", "event", "error") and not (
            isinstance(entry.get("name"), str) and entry["name"].isidentifier()
        ):
            raise InvalidABIError(f"ABI entry {i} ({kind}) needs a valid 'name'")
        for key in ("inputs", "outputs"):
            if key in entry:
                _validate_abi_params(entry[key], f"ABI entry {i} {key}")
    return list(abi)


def load_contract(w3: Web3, address: str, abi: str | Sequence[Any]) -> Contract:
    """Validate the address and ABI and return a contract bound to ``w3``.

    Raises InvalidAddressError, InvalidABIError, or ContractCallError if no
    contract code is deployed at the address.
    """
    checksummed = normalize_address(address)
    abi_list = validate_abi(abi)
    try:
        code = w3.eth.get_code(checksummed)
    except Exception as exc:
        raise RPCConnectionError(f"Failed to fetch code: {type(exc).__name__}") from exc
    if not code:
        raise ContractCallError(f"No contract code at {checksummed}")
    return w3.eth.contract(address=checksummed, abi=abi_list)


def _is_read_only(entry: dict[str, Any]) -> bool:
    mutability = entry.get("stateMutability")
    if mutability is not None:
        return mutability in _READ_ONLY
    return bool(entry.get("constant"))  # pre-0.4.16 ABIs


def _resolve_view_function(
    contract: Contract, function: str, args: Sequence[Any]
) -> dict[str, Any]:
    """Return the read-only ABI entry for ``function`` matching ``len(args)``."""
    abi: list[dict[str, Any]] = [dict(e) for e in contract.abi]
    entries = [
        e for e in abi if e.get("type", "function") == "function" and e.get("name") == function
    ]
    if not entries:
        raise ContractCallError(f"Function {function!r} is not in the ABI")
    if not all(_is_read_only(e) for e in entries):
        raise ContractCallError(f"Function {function!r} is not view/pure; refusing to call it")
    matching = [e for e in entries if len(e.get("inputs", [])) == len(args)]
    if not matching:
        expected = sorted({len(e.get("inputs", [])) for e in entries})
        raise ContractCallError(
            f"{function}() takes {' or '.join(map(str, expected))} argument(s), got {len(args)}"
        )
    if len(matching) > 1:
        raise ContractCallError(f"{function}() is overloaded with {len(args)} argument(s)")
    return matching[0]


def call_view(
    contract: Contract, function: str, *args: Any, block_identifier: BlockIdentifier = "latest"
) -> Any:
    """Call a ``view``/``pure`` function and return its decoded result.

    Refuses functions that could change state, checks the argument count,
    and raises ContractCallError on revert or bad arguments, and
    RPCConnectionError if the node cannot be reached.
    """
    _resolve_view_function(contract, function, args)
    try:
        fn = contract.functions[function](*args)
    except Exception as exc:  # web3 rejects argument types here
        raise ContractCallError(f"Invalid arguments for {function}(): {exc}") from exc
    try:
        return fn.call(block_identifier=block_identifier)
    except ContractLogicError as exc:
        raise ContractCallError(f"{function}() reverted: {exc}") from exc
    except Exception as exc:
        raise RPCConnectionError(f"{function}() call failed: {type(exc).__name__}") from exc


# --- Multicall3 -------------------------------------------------------------

# Deployed at the same address on most EVM chains; see https://www.multicall3.com
MULTICALL3_ADDRESS = "0xcA11bde05977b3631167028862bE2a173976CA11"
_AGGREGATE3_ABI = [
    {
        "type": "function",
        "name": "aggregate3",
        # Multicall3 marks this payable; it is only ever used here via eth_call.
        "stateMutability": "payable",
        "inputs": [
            {
                "name": "calls",
                "type": "tuple[]",
                "components": [
                    {"name": "target", "type": "address"},
                    {"name": "allowFailure", "type": "bool"},
                    {"name": "callData", "type": "bytes"},
                ],
            }
        ],
        "outputs": [
            {
                "name": "returnData",
                "type": "tuple[]",
                "components": [
                    {"name": "success", "type": "bool"},
                    {"name": "returnData", "type": "bytes"},
                ],
            }
        ],
    }
]
_ERROR_STRING_SELECTOR = bytes.fromhex("08c379a0")  # Error(string)
DEFAULT_BATCH_SIZE = 100


@dataclass(frozen=True)
class CallResult:
    """Outcome of one call in a multicall batch."""

    success: bool
    value: Any = None
    error: str | None = None


def _canonical_type(param: dict[str, Any]) -> str:
    abi_type: str = param["type"]
    if abi_type.startswith("tuple"):
        inner = ",".join(_canonical_type(c) for c in param["components"])
        return f"({inner}){abi_type[len('tuple') :]}"
    return abi_type


def _revert_reason(data: bytes) -> str:
    if data.startswith(_ERROR_STRING_SELECTOR):
        try:
            (reason,) = abi_decode(["string"], data[4:])
            return f"reverted: {reason}"
        except Exception:
            pass
    return "reverted" if not data else f"reverted with data 0x{data.hex()}"


def multicall_view(
    w3: Web3,
    calls: Sequence[tuple[Contract, str, Sequence[Any]]],
    *,
    allow_failure: bool = True,
    block_identifier: BlockIdentifier = "latest",
    multicall_address: str = MULTICALL3_ADDRESS,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[CallResult]:
    """Run many ``view``/``pure`` calls through Multicall3 ``aggregate3``.

    ``calls`` holds ``(contract, function_name, args)`` tuples. Every call is
    checked like ``call_view`` before anything is sent. Calls are sent in
    chunks of at most ``batch_size`` per ``eth_call`` to stay under node gas
    and response-size limits. Results come back in order, and all are read at
    the same block: if more than one chunk is needed, a block tag such as
    ``"latest"`` is first resolved to a fixed block number.

    With ``allow_failure=True`` a failing call yields
    ``CallResult(success=False, error=...)``; with ``False`` any failure
    raises ContractCallError for the whole batch.
    """
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ConfigError("batch_size must be a positive integer")
    if not calls:
        return []

    encoded: list[tuple[ChecksumAddress, bool, bytes]] = []
    output_types: list[list[str]] = []
    for contract, function, args in calls:
        entry = _resolve_view_function(contract, function, args)
        inputs = [_canonical_type(p) for p in entry.get("inputs", [])]
        selector = Web3.keccak(text=f"{function}({','.join(inputs)})")[:4]
        try:
            call_data = selector + abi_encode(inputs, list(args))
        except Exception as exc:
            raise ContractCallError(f"Invalid arguments for {function}(): {exc}") from exc
        encoded.append((contract.address, allow_failure, call_data))
        output_types.append([_canonical_type(p) for p in entry.get("outputs", [])])

    multicall = load_contract(w3, multicall_address, _AGGREGATE3_ABI)
    chunks = [encoded[i : i + batch_size] for i in range(0, len(encoded), batch_size)]
    if (
        len(chunks) > 1
        and isinstance(block_identifier, str)
        and not block_identifier.startswith("0x")
    ):
        # Pin "latest"/"safe"/... so every chunk reads the same block.
        try:
            block_identifier = w3.eth.get_block(block_identifier)["number"]
        except Exception as exc:
            raise RPCConnectionError(f"Failed to resolve block: {type(exc).__name__}") from exc

    raw: list[tuple[bool, bytes]] = []
    for n, chunk in enumerate(chunks, 1):
        try:
            raw += multicall.functions.aggregate3(chunk).call(block_identifier=block_identifier)
        except ContractLogicError as exc:
            raise ContractCallError(f"Multicall chunk {n}/{len(chunks)} reverted: {exc}") from exc
        except Exception as exc:
            raise RPCConnectionError(
                f"Multicall chunk {n}/{len(chunks)} failed: {type(exc).__name__}"
            ) from exc

    results: list[CallResult] = []
    for (ok, data), types, (_, function, _) in zip(raw, output_types, calls, strict=True):
        if not ok:
            results.append(CallResult(False, error=f"{function}() {_revert_reason(data)}"))
            continue
        try:
            decoded = abi_decode(types, data)
        except Exception as exc:
            results.append(
                CallResult(False, error=f"{function}() returned undecodable data: {exc}")
            )
            continue
        value = None if not decoded else decoded[0] if len(decoded) == 1 else decoded
        results.append(CallResult(True, value=value))
    return results


__all__ = [
    "CallResult",
    "DEFAULT_BATCH_SIZE",
    "ChainSummary",
    "ConfigError",
    "ContractCallError",
    "InvalidABIError",
    "InvalidAddressError",
    "MULTICALL3_ADDRESS",
    "RPCConnectionError",
    "Web3UtilsError",
    "call_view",
    "chain_summary",
    "load_contract",
    "make_web3",
    "multicall_view",
    "normalize_address",
    "validate_abi",
]
