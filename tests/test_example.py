import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "chain_info", Path(__file__).parent.parent / "examples" / "chain_info.py"
)
chain_info = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chain_info)

GOOD = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"


def test_prints_summary_and_address(rpc_url, capsys):
    assert chain_info.main(["--rpc-url", rpc_url, GOOD.lower()]) == 0
    out = capsys.readouterr().out
    assert "chain id:     1" in out and GOOD in out


def test_invalid_address_sets_exit_code(rpc_url, capsys):
    assert chain_info.main(["--rpc-url", rpc_url, "0xbad"]) == 1
    assert "invalid" in capsys.readouterr().err


def test_bad_url_reports_error(capsys):
    assert chain_info.main(["--rpc-url", "wss://x"]) == 1
    assert capsys.readouterr().err.startswith("error:")
