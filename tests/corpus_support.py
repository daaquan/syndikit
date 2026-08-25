"""Loader for the frozen real-world feed fixtures.

Fetched once by ``tools/fetch_corpus.py``; every test run reads these copies so
results never depend on what a publisher did today.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from pathlib import Path

CORPUS = Path(__file__).parent / "corpus"


@dataclass(frozen=True)
class Fixture:
    url: str
    file: str
    status: int
    content_type: str | None

    @property
    def body(self) -> bytes:
        return gzip.decompress((CORPUS / self.file).read_bytes())

    @property
    def http_charset(self) -> str | None:
        kind = self.content_type or ""
        return kind.split("charset=")[-1].strip() if "charset=" in kind else None

    def __str__(self) -> str:
        return self.url


def fixtures(*, status: int | None = 200) -> list[Fixture]:
    entries = json.loads((CORPUS / "index.json").read_text())
    return [
        Fixture(
            url=e["url"],
            file=e["file"],
            status=e["status"],
            content_type=e.get("content_type"),
        )
        for e in entries
        if "file" in e and (status is None or e["status"] == status)
    ]
