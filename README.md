# Python Web3 Infrastructure

[![CI](https://github.com/cbt0116/python-web3-infrastructure/actions/workflows/ci.yml/badge.svg)](https://github.com/cbt0116/python-web3-infrastructure/actions/workflows/ci.yml)

A lightweight Python utility module for connecting to EVM-compatible JSON-RPC endpoints, validating and normalizing wallet addresses, and retrieving basic network information.

This is a portfolio prototype focused on reusable Web3 setup helpers using `web3.py`.

## Features

The current implementation in `web3_utils.py` provides three functions:

| Function | Purpose |
|---|---|
| `make_web3(rpc_url=None, *, timeout=15.0)` | Creates a Web3 HTTP client from an explicit URL or the `RPC_URL` environment variable, validates the URL scheme, and verifies the endpoint answers |
| `normalize_address(address)` | Validates an EVM address (rejecting mixed-case input with a bad EIP-55 checksum) and returns its checksum format |
| `chain_summary(w3)` | Returns the connected chain ID, current block number, and client version |

### Errors

All errors subclass `Web3UtilsError`, and also the matching built-in type, so existing `except ValueError` code keeps working:

| Exception | Also a | Raised when |
|---|---|---|
| `ConfigError` | `ValueError` | RPC URL missing, not http(s), or timeout not positive |
| `RPCConnectionError` | `ConnectionError` | The endpoint is unreachable or an RPC call fails (original error chained as `__cause__`) |
| `InvalidAddressError` | `ValueError` | Address is not a string, malformed, or has a bad checksum |

Error messages never include the full RPC URL, since provider URLs often embed API keys.

## Tech stack

- Python 3.11+
- web3.py
- pytest

## Requirements

- Python 3.11 or newer
- An HTTP JSON-RPC endpoint for an EVM-compatible network when using `make_web3`

## Installation

Clone the repository:

```bash
git clone https://github.com/cbt0116/python-web3-infrastructure.git
cd python-web3-infrastructure
```

Create and activate a virtual environment.

**Windows PowerShell**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

## Configuration

Set an RPC endpoint in your environment. Do not commit private endpoints containing credentials.

**Windows PowerShell**
```powershell
$env:RPC_URL="https://your-rpc-endpoint"
```

**macOS / Linux**
```bash
export RPC_URL="https://your-rpc-endpoint"
```

## Usage

Connect to a network and print a basic summary:

```python
from web3_utils import make_web3, chain_summary

w3 = make_web3()
print(chain_summary(w3))
```

You can also pass an RPC URL directly:

```python
from web3_utils import make_web3

w3 = make_web3("https://your-rpc-endpoint")
print("Connected:", w3.is_connected())
```

Validate and checksum-format an address:

```python
from web3_utils import normalize_address

wallet = normalize_address("0x0000000000000000000000000000000000000000")
print(wallet)
```

The zero address above is used only as a formatting example; it is not a valid user wallet for transactions.

### Command-line example

[`examples/chain_info.py`](examples/chain_info.py) wraps all three helpers in a small CLI:

```bash
python examples/chain_info.py --rpc-url https://your-rpc-endpoint 0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed
```

Sample output (values vary by network):

```text
chain id:     1
latest block: 21000000
client:       Geth/v1.14.0/...
address:      0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed
```

## Design decisions

**Checksums are enforced, not just parsed.** web3.py 7's `Web3.is_address` accepts mixed-case addresses whose EIP-55 checksum is wrong. A mixed-case address with a bad checksum almost always means a typo, and silently "fixing" it would send funds somewhere unintended. `normalize_address` rejects these explicitly; all-lowercase and all-uppercase input (which carry no checksum) are still accepted. This was found by a test, not by reading docs.

**Connection checks surface the real cause.** `Web3.is_connected()` swallows every exception and returns `False`, so DNS failures, timeouts and bad API keys all look the same. `make_web3` instead performs a real `eth_chainId` call and chains the original exception as `__cause__`.

**Error messages never contain the RPC URL.** Provider URLs commonly embed API keys (`.../v3/<key>`). Errors include only the hostname, and a test asserts the secret path never appears.

**Errors are specific but backward compatible.** Every error derives from `Web3UtilsError` and also from the built-in it replaces (`ValueError` or `ConnectionError`), so callers can catch narrowly or keep existing handlers.

**Tests need no network.** A real HTTP JSON-RPC server runs in-process during tests, so the actual `HTTPProvider` code path is exercised rather than a mock, and CI is fast and deterministic. CI runs the suite on Python 3.11–3.13 against both web3.py 6 and 7, plus `ruff` linting/formatting and `mypy --strict`.

## Tests

```bash
pytest
ruff check . && ruff format --check .
mypy
```

The suite needs no network access: `tests/conftest.py` starts a tiny in-process JSON-RPC server, plus one that drops connections to simulate an unreachable node. Tests cover the example CLI, successful and failed connections, configuration errors, secret-free error messages, address validation (including EIP-55 checksum edge cases and non-string input), and `chain_summary` success and failure.

## Current scope and limitations

- The module provides connection, address-formatting, and network-summary helpers.
- It does not currently implement contract-call wrappers, transaction signing, or transaction submission.
- The connection check requires a reachable RPC endpoint.
- No private keys or seed phrases are required by the current implementation.
- The project is a prototype, not a production financial service or audited infrastructure library.

## Potential improvements

- Add optional read-only contract-call helpers with ABI validation

## Security

Never commit private keys, seed phrases, API credentials, or RPC URLs containing secrets. Use environment variables or a dedicated secrets manager for sensitive configuration. Review dependencies and behavior before using this code in a production environment.

## License

[MIT](LICENSE)
