import pytest

from web3_utils import InvalidAddressError, normalize_address

CHECKSUMMED = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"  # EIP-55 test vector


@pytest.mark.parametrize("value", [CHECKSUMMED, CHECKSUMMED.lower(), "0x" + CHECKSUMMED[2:].upper()])
def test_returns_checksum_form(value):
    assert normalize_address(value) == CHECKSUMMED


def test_strips_whitespace():
    assert normalize_address(f"  {CHECKSUMMED.lower()}\n") == CHECKSUMMED


@pytest.mark.parametrize("value", [
    "",
    "not-an-address",
    "0x1234",                                      # too short
    CHECKSUMMED + "00",                            # too long
    "0x" + "g" * 40,                               # non-hex
    CHECKSUMMED[:-1] + CHECKSUMMED[-1].swapcase(),  # bad checksum
])
def test_rejects_invalid_strings(value):
    with pytest.raises(InvalidAddressError):
        normalize_address(value)


@pytest.mark.parametrize("value", [None, 123, b"\x00" * 20, ["0x"]])
def test_rejects_non_strings(value):
    with pytest.raises(InvalidAddressError, match="must be a str"):
        normalize_address(value)
