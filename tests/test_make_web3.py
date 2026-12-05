import pytest

from web3_utils import ConfigError, RPCConnectionError, Web3UtilsError, make_web3


def test_connects_with_explicit_url(rpc_url):
    w3 = make_web3(rpc_url)
    assert w3.eth.chain_id == 1


def test_reads_rpc_url_from_env(rpc_url, monkeypatch):
    monkeypatch.setenv("RPC_URL", rpc_url)
    assert make_web3().eth.chain_id == 1


def test_explicit_url_overrides_env(rpc_url, monkeypatch):
    monkeypatch.setenv("RPC_URL", "http://invalid.example")
    assert make_web3(rpc_url).eth.chain_id == 1


@pytest.mark.parametrize("env", [None, "", "   "])
def test_missing_url_raises_config_error(env, monkeypatch):
    if env is None:
        monkeypatch.delenv("RPC_URL", raising=False)
    else:
        monkeypatch.setenv("RPC_URL", env)
    with pytest.raises(ConfigError, match="required"):
        make_web3()


@pytest.mark.parametrize(
    "url", ["wss://node.example", "ftp://x.example", "localhost:8545", "http://"]
)
def test_rejects_non_http_urls(url):
    with pytest.raises(ConfigError, match="http"):
        make_web3(url)


@pytest.mark.parametrize("timeout", [0, -1])
def test_rejects_non_positive_timeout(rpc_url, timeout):
    with pytest.raises(ConfigError, match="timeout"):
        make_web3(rpc_url, timeout=timeout)


def test_unreachable_endpoint_raises_with_cause(dead_url):
    with pytest.raises(RPCConnectionError) as info:
        make_web3(dead_url, timeout=2)
    assert info.value.__cause__ is not None


def test_error_message_does_not_leak_url_secret(dead_url):
    with pytest.raises(RPCConnectionError) as info:
        make_web3(dead_url, timeout=2)
    assert "SECRET_API_KEY" not in str(info.value)


def test_errors_are_catchable_as_builtins_and_base(dead_url):
    with pytest.raises(ConnectionError):
        make_web3(dead_url, timeout=2)
    with pytest.raises(ValueError):
        make_web3("wss://x")
    with pytest.raises(Web3UtilsError):
        make_web3("wss://x")
