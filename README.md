# Python Web3 Infrastructure

[![CI](https://github.com/cbt0116/python-web3-infrastructure/actions/workflows/ci.yml/badge.svg)](https://github.com/cbt0116/python-web3-infrastructure/actions/workflows/ci.yml)

A lightweight Python utility module for connecting to EVM-compatible JSON-RPC endpoints, validating and normalizing wallet addresses, and retrieving basic network information.

This is a portfolio prototype focused on reusable Web3 setup helpers using `web3.py`.

## Features

`web3_utils.py` provides:

| Function | Purpose |
|---|---|
| `make_web3(rpc_url=None, *, timeout=15.0)` | Creates a Web3 HTTP client from an explicit URL or the `RPC_URL` environment variable, validates the URL scheme, and verifies the endpoint answers |
| `normalize_address(address)` | Validates an EVM address (rejecting mixed-case input with a bad EIP-55 checksum) and returns its checksum format |
| `chain_summary(w3)` | Returns the connected chain ID, current block number, and client version |
| `validate_abi(abi)` | Checks a contract ABI (list or JSON string): entry kinds, names, and every input/output type, including tuple components |
| `load_contract(w3, address, abi)` | Validates address and ABI, confirms contract code is deployed, returns a web3 contract |
| `call_view(contract, function, *args, block_identifier="latest")` | Calls a `view`/`pure` function only, checking argument count and wrapping reverts |
| `multicall_view(w3, calls, *, allow_failure=True, ...)` | Batches many read-only calls through [Multicall3](https://www.multicall3.com), in chunks of `batch_size` (default 100) per `eth_call`, all read at the same block |
| `make_async_web3`, `async_chain_summary`, `async_load_contract`, `async_call_view`, `async_multicall_view` | `AsyncWeb3` versions of the network helpers above, with the same arguments, checks and errors; `async_multicall_view` also runs chunks concurrently (`max_concurrency`, default 4) |

### Errors

All errors subclass `Web3UtilsError`, and also the matching built-in type, so existing `except ValueError` code keeps working:

| Exception | Also a | Raised when |
|---|---|---|
| `ConfigError` | `ValueError` | RPC URL missing, not http(s), or timeout not positive |
| `RPCConnectionError` | `ConnectionError` | The endpoint is unreachable or an RPC call fails (original error chained as `__cause__`) |
| `InvalidAddressError` | `ValueError` | Address is not a string, malformed, or has a bad checksum |
| `InvalidABIError` | `ValueError` | ABI is not valid JSON, has unknown entry kinds, missing names, or invalid types |
| `ContractCallError` | — | No code at the address, function missing or not read-only, wrong arguments, or the call reverted |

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

Read from a contract:

```python
from web3_utils import call_view, load_contract, make_web3

ERC20_ABI = [
    {
        "type": "function",
        "name": "symbol",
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
]

w3 = make_web3()
token = load_contract(w3, "0xTokenAddress...", ERC20_ABI)
print(call_view(token, "symbol"))
print(call_view(token, "balanceOf", "0xHolderAddress..."))
```

Batch reads into one request with Multicall3:

```python
from web3_utils import multicall_view

results = multicall_view(
    w3,
    [
        (token, "symbol", ()),
        (token, "balanceOf", ("0xHolderA...",)),
        (token, "balanceOf", ("0xHolderB...",)),
    ],
)
for r in results:
    print(r.value if r.success else f"failed: {r.error}")
```

Each result is a `CallResult(success, value, error)`; failed calls include the decoded revert reason. Pass `allow_failure=False` to raise `ContractCallError` if any call fails. Large batches are split into chunks of `batch_size` calls (default 100) so each `eth_call` stays under node gas and response-size limits. Multicall3 is deployed at `0xcA11bde05977b3631167028862bE2a173976CA11` on most EVM chains; pass `multicall_address=` for others.

### Async usage

```python
import asyncio

from web3_utils import async_call_view, async_load_contract, make_async_web3


async def main():
    w3 = await make_async_web3()
    try:
        token = await async_load_contract(w3, "0xTokenAddress...", ERC20_ABI)
        symbol, balance = await asyncio.gather(
            async_call_view(token, "symbol"),
            async_call_view(token, "balanceOf", "0xHolderAddress..."),
        )
        print(symbol, balance)
    finally:
        await w3.provider.disconnect()  # web3 7; closes the aiohttp session


asyncio.run(main())
```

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

**Contract calls are read-only by construction.** `call_view` refuses any function whose ABI entry is not `view` or `pure` (or the legacy `constant: true`), so a misused helper can never build a state-changing call. `load_contract` checks `eth_getCode` first, since calling an address with no code silently returns empty data instead of failing.

**Batched calls get the same safety checks.** `multicall_view` runs every call through the same lookup as `call_view` (exists, view/pure only, argument count, unambiguous overload) before sending anything, so one bad entry cannot slip a state-changing call into a batch. When a batch needs more than one chunk, a block tag such as `"latest"` is resolved to a concrete block number first, so all chunks read the same state even if a new block arrives mid-batch. Calls are encoded with eth-abi directly rather than web3's contract encoder, whose method name differs between web3 6 (`encodeABI`) and 7 (`encode_abi`).

**Sync and async share one implementation.** URL and timeout checks, address and ABI validation, view-function resolution, call encoding, block pinning and result decoding are plain functions used by both `multicall_view` and `async_multicall_view` (and the other pairs); only the RPC calls themselves differ. The async tests therefore focus on the I/O paths. One async-specific bug they caught: a failed `make_async_web3` left its aiohttp session open, so retrying in a loop would leak sessions; it now closes the session before raising.

**Concurrent chunks stay deterministic.** `async_multicall_view` runs chunks concurrently, at most `max_concurrency` at a time so large batches don't trip provider rate limits. All chunks read the same pinned block, results keep call order, and in strict mode chunks that haven't started are skipped after a failure, with the lowest-numbered failed chunk reported regardless of which request finished first. The fake test node counts in-flight requests, so tests assert the actual concurrency rather than timing.

**ABI types are validated, not just parsed.** eth-abi's type parser accepts syntactically valid but impossible types such as `uint7`; `validate_abi` also runs its semantic validation and recurses into tuple components.

**Tests need no network.** A real HTTP JSON-RPC server runs in-process during tests (including a fake token contract that answers `eth_getCode` and `eth_call`, and reverts on demand), so the actual `HTTPProvider` code path is exercised rather than a mock, and CI is fast and deterministic. CI runs the suite on Python 3.11–3.13 against both web3.py 6 and 7, plus `ruff` linting/formatting and `mypy --strict`.

## Tests

```bash
pytest
ruff check . && ruff format --check .
mypy
```

The suite needs no network access: `tests/conftest.py` starts a tiny in-process JSON-RPC server, plus one that drops connections to simulate an unreachable node. Tests cover ABI validation, contract loading, read-only calls and reverts, async variants, Multicall3 batching and chunking (emulated by the fake node, which logs requests so tests can assert chunk counts and block pinning), the example CLI, successful and failed connections, configuration errors, secret-free error messages, address validation (including EIP-55 checksum edge cases and non-string input), and `chain_summary` success and failure.

## Current scope and limitations

- The module provides connection, address-formatting, and network-summary helpers.
- Contract helpers are read-only; it does not implement transaction signing or submission.
- The connection check requires a reachable RPC endpoint.
- No private keys or seed phrases are required by the current implementation.
- The project is a prototype, not a production financial service or audited infrastructure library.

## Potential improvements

- Optional retry with backoff for individual failed multicall chunks

## Security

Never commit private keys, seed phrases, API credentials, or RPC URLs containing secrets. Use environment variables or a dedicated secrets manager for sensitive configuration. Review dependencies and behavior before using this code in a production environment.

## License

[MIT](LICENSE)
