from unittest.mock import MagicMock, PropertyMock

import pytest

from web3_utils import RPCConnectionError, chain_summary, make_web3


def test_summary_from_live_endpoint(rpc_url):
    assert chain_summary(make_web3(rpc_url)) == {
        "chain_id": 1,
        "block_number": 16,
        "client": "FakeNode/v1.0",
    }


def test_rpc_failure_is_wrapped():
    w3 = MagicMock()
    type(w3.eth).block_number = PropertyMock(side_effect=TimeoutError("slow node"))
    with pytest.raises(RPCConnectionError) as info:
        chain_summary(w3)
    assert isinstance(info.value.__cause__, TimeoutError)
