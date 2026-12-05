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

## Tests

```bash
pytest
```

The suite needs no network access: `tests/conftest.py` starts a tiny in-process JSON-RPC server, plus one that drops connections to simulate an unreachable node. Tests cover successful and failed connections, configuration errors, secret-free error messages, address validation (including EIP-55 checksum edge cases and non-string input), and `chain_summary` success and failure.

## Current scope and limitations

- The module provides connection, address-formatting, and network-summary helpers.
- It does not currently implement contract-call wrappers, transaction signing, or transaction submission.
- The connection check requires a reachable RPC endpoint.
- No private keys or seed phrases are required by the current implementation.
- The project is a prototype, not a production financial service or audited infrastructure library.

## Potential improvements

- Add optional read-only contract-call helpers with ABI validation
- Add CI for linting and tests across supported Python versions

## Security

Never commit private keys, seed phrases, API credentials, or RPC URLs containing secrets. Use environment variables or a dedicated secrets manager for sensitive configuration. Review dependencies and behavior before using this code in a production environment.

## License

No repository-level LICENSE file is currently documented. Add one to clarify reuse and distribution terms.
