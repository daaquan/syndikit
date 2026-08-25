"""One way in.

feedparser has separate code paths for ``str``, ``bytes``, file objects, and
URLs, which is how ``io.StringIO`` ended up raising an uncaught ``TypeError``
(kurtmckee/feedparser#427) while the docstring recommended exactly that.  Here
every accepted input is funnelled through a single function, so the documented
behaviour and the implemented behaviour cannot drift apart.

Note what is *not* accepted: a URL.  Fetching belongs to
:mod:`syndikit.http`, so the parser can never make a network request.
"""

from __future__ import annotations

import os
from typing import Any, Protocol, runtime_checkable

from .diagnostics import Diagnostic

__all__ = ["open_source"]


@runtime_checkable
class Readable(Protocol):
    def read(self, *args: Any) -> Any: ...


def open_source(source: object) -> tuple[bytes | str, tuple[Diagnostic, ...]]:
    """Return the raw document for ``source``.

    Accepts ``bytes``, ``str`` (document text, not a URL), a filesystem path,
    or any object with ``read()`` — text or binary, it makes no difference.
    """
    if isinstance(source, bytes | bytearray | memoryview):
        return bytes(source), ()

    if isinstance(source, Readable):
        data = source.read()
        if isinstance(data, bytes | bytearray | memoryview):
            return bytes(data), ()
        if isinstance(data, str):
            return data, ()
        return b"", (
            Diagnostic(
                "source.unreadable",
                "error",
                f"read() returned {type(data).__name__}, expected str or bytes",
            ),
        )

    if isinstance(source, os.PathLike):
        return _read_path(os.fspath(source))

    if isinstance(source, str):
        if _looks_like_a_path(source):
            return _read_path(source)
        return source, ()

    return b"", (
        Diagnostic(
            "source.unsupported",
            "error",
            f"cannot read a {type(source).__name__}; pass bytes, str, a path, or a file object",
        ),
    )


def _looks_like_a_path(value: str) -> bool:
    """A string is a document unless it plainly names a file that exists."""
    if "<" in value[:512] or "\n" in value or len(value) > 4096:
        return False
    try:
        return os.path.isfile(value)
    except (OSError, ValueError):
        return False


def _read_path(path: str) -> tuple[bytes, tuple[Diagnostic, ...]]:
    try:
        with open(path, "rb") as handle:
            return handle.read(), ()
    except OSError as error:
        return b"", (
            Diagnostic("source.unreadable", "error", f"{path}: {error.strerror or error}"),
        )
