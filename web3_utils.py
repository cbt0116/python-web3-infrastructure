"""Small, well-tested helpers for connecting to EVM JSON-RPC endpoints."""

from __future__ import annotations

import os
from typing import TypedDict
from urllib.parse import urlparse

from web3 import Web3

DEFAULT_TIMEOUT = 15.0


class Web3UtilsError(Exception):
    """Base class for all errors raised by this module."""


class ConfigError(Web3UtilsError, ValueError):
    """The RPC configuration is missing or malformed."""


class RPCConnectionError(Web3UtilsError, ConnectionError):
    """The RPC endpoint could not be reached or did not respond correctly."""


class InvalidAddressError(Web3UtilsError, ValueError):
    """The value is not a valid EVM address."""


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


def normalize_address(address: str) -> str:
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


__all__ = [
    "ChainSummary",
    "ConfigError",
    "InvalidAddressError",
    "RPCConnectionError",
    "Web3UtilsError",
    "chain_summary",
    "make_web3",
    "normalize_address",
]
