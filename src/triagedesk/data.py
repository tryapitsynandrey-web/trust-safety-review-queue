"""Download, verify and load the pinned CivilComments-WILDS release."""

from __future__ import annotations

import hashlib
import io
import os
import tarfile
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import polars as pl


@dataclass(frozen=True)
class RemoteFile:
    repo: str
    revision: str
    path: str
    sha256: str
    member: str

    @property
    def url(self) -> str:
        return f"https://huggingface.co/datasets/{self.repo}/resolve/{self.revision}/{self.path}"

    @property
    def filename(self) -> str:
        return self.path.rsplit("/", 1)[-1]


CIVIL_COMMENTS = RemoteFile(
    repo="pangwei/wilds-civilcomments",
    revision="9f6125cf264d61ea1ea19937f430900077b6bdfb",
    path="civilcomments_v1.0.tar.gz",
    sha256="cfc65ff0cfc9e91f9afd2856d2212076ebb94deebfb6c5a1b2a32ccd97149b5f",
    member="./all_data_with_identities.csv",
)

ATTRIBUTES = (
    "toxicity",
    "severe_toxicity",
    "obscene",
    "sexual_explicit",
    "identity_attack",
    "insult",
    "threat",
)
IDENTITIES = (
    "male",
    "female",
    "LGBTQ",
    "christian",
    "muslim",
    "other_religions",
    "black",
    "white",
    "identity_any",
)
COLUMNS = ("id", "comment_text", "split", *ATTRIBUTES, *IDENTITIES)


class DataIntegrityError(RuntimeError):
    """A file did not match its pinned checksum."""


class MissingDataError(FileNotFoundError):
    def __init__(self, path: Path) -> None:
        super().__init__(f"dataset is not cached at {path}; run `triagedesk fetch` first")


class Readable(Protocol):
    def read(self, size: int = -1) -> bytes: ...


type Opener = Callable[[str], AbstractContextManager[Readable]]

_CHUNK = 1024 * 1024


def archive_path(cache_dir: Path, remote: RemoteFile = CIVIL_COMMENTS) -> Path:
    return cache_dir / "civilcomments" / remote.filename


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(
    cache_dir: Path,
    remote: RemoteFile = CIVIL_COMMENTS,
    opener: Opener = urllib.request.urlopen,
) -> Path:
    path = archive_path(cache_dir, remote)
    if path.is_file() and _sha256(path) == remote.sha256:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    try:
        digest = hashlib.sha256()
        with opener(remote.url) as source, part.open("wb") as target:
            while chunk := source.read(_CHUNK):
                target.write(chunk)
                digest.update(chunk)
        if (actual := digest.hexdigest()) != remote.sha256:
            raise DataIntegrityError(f"checksum mismatch: expected {remote.sha256}, got {actual}")
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return path


def require(cache_dir: Path, remote: RemoteFile = CIVIL_COMMENTS) -> Path:
    path = archive_path(cache_dir, remote)
    if not path.is_file():
        raise MissingDataError(path)
    if (actual := _sha256(path)) != remote.sha256:
        raise DataIntegrityError(
            f"cached archive checksum mismatch: expected {remote.sha256}, got {actual}; "
            "delete it and run `triagedesk fetch`"
        )
    return path


def load_comments(cache_dir: Path, remote: RemoteFile = CIVIL_COMMENTS) -> pl.DataFrame:
    """All comments with crowd labels and identity mentions, as one frame.

    The CSV is read from the verified archive once and cached as Parquet next to it.
    """
    archive = require(cache_dir, remote)
    parquet = archive.with_name(f"comments-{remote.sha256[:12]}.parquet")
    if parquet.is_file():
        return pl.read_parquet(parquet)
    with tarfile.open(archive, "r:gz") as tar:
        member = tar.extractfile(remote.member)
        if member is None:
            raise DataIntegrityError(f"{remote.member} not found in {archive}")
        raw = member.read()
    df = pl.read_csv(
        io.BytesIO(raw), columns=list(COLUMNS), infer_schema_length=10_000
    ).with_columns(
        pl.col("id").cast(pl.Int64),
        pl.col("comment_text").fill_null(""),
        *(pl.col(c).cast(pl.Float32) for c in (*ATTRIBUTES, *IDENTITIES)),
    )
    df.write_parquet(parquet)
    return df
