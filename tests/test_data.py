import hashlib
import io
from contextlib import nullcontext
from pathlib import Path

import pytest

from triagedesk.data import DataIntegrityError, MissingDataError, RemoteFile, fetch, require

GOOD = RemoteFile("r/x", "rev", "f.tar.gz", hashlib.sha256(b"hello").hexdigest(), "./x.csv")


def opener(data: bytes):  # type: ignore[no-untyped-def]
    return lambda _url: nullcontext(io.BytesIO(data))  # type: ignore[no-untyped-call]


def test_fetch_verifies_and_caches(tmp_path: Path) -> None:
    path = fetch(tmp_path, GOOD, opener(b"hello"))
    assert path.read_bytes() == b"hello"

    def no_network(_url: str) -> nullcontext[io.BytesIO]:
        raise AssertionError("cached file must not be downloaded again")

    assert fetch(tmp_path, GOOD, no_network) == path


def test_bad_download_leaves_nothing_behind(tmp_path: Path) -> None:
    with pytest.raises(DataIntegrityError):
        fetch(tmp_path, GOOD, opener(b"tampered"))
    assert not any(tmp_path.rglob("*.tar.gz*"))


def test_require_checks_presence_and_checksum(tmp_path: Path) -> None:
    with pytest.raises(MissingDataError, match="triagedesk fetch"):
        require(tmp_path, GOOD)
    path = fetch(tmp_path, GOOD, opener(b"hello"))
    path.write_bytes(b"changed")
    with pytest.raises(DataIntegrityError, match="mismatch"):
        require(tmp_path, GOOD)
