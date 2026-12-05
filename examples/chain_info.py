"""Print a summary of an EVM network and checksum any addresses given.

Usage:
    python examples/chain_info.py [--rpc-url URL] [ADDRESS ...]

Without --rpc-url, the RPC_URL environment variable is used.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web3_utils import Web3UtilsError, chain_summary, make_web3, normalize_address  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rpc-url", help="HTTP(S) JSON-RPC endpoint (default: $RPC_URL)")
    parser.add_argument("--timeout", type=float, default=15.0, help="request timeout in seconds")
    parser.add_argument("addresses", nargs="*", help="addresses to validate and checksum")
    args = parser.parse_args(argv)

    try:
        summary = chain_summary(make_web3(args.rpc_url, timeout=args.timeout))
    except Web3UtilsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"chain id:     {summary['chain_id']}")
    print(f"latest block: {summary['block_number']}")
    print(f"client:       {summary['client']}")

    status = 0
    for address in args.addresses:
        try:
            print(f"address:      {normalize_address(address)}")
        except Web3UtilsError as exc:
            print(f"invalid:      {address} ({exc})", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
