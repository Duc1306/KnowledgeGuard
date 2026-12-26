from collections.abc import Iterator

import pytest

from knowledgeguard import accounts

PRODUCTION_SCRYPT = accounts._SCRYPT


@pytest.fixture(scope="session", autouse=True)
def cheap_password_hashing() -> Iterator[None]:
    """Mức băm thật cố ý chậm, và hàng trăm test đăng nhập. Chỉ giảm chi phí, đường chạy giữ nguyên."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(accounts, "_SCRYPT", (2**4, 8, 1))
        patch.setattr(accounts, "_NO_ACCOUNT", accounts._encode_hash(b"\0" * 16, b"\0" * 32))
        yield


@pytest.fixture
def production_scrypt() -> tuple[int, int, int]:
    return PRODUCTION_SCRYPT
