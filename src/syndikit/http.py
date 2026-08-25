"""Fetching, kept deliberately outside the parser.

feedparser accepts a URL in ``parse()``, which means every caller of a parser
also owns a network client they did not ask for.  Here the two are separate:
this module returns bytes and headers, and :func:`syndikit.parse` reads them.

Conditional GET is the default because feeds are polled: send back the ``etag``
and ``last_modified`` from the previous :class:`FetchResult` and a well-behaved
server answers 304 with an empty body.
"""

from __future__ import annotations

import gzip
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field

from .diagnostics import Diagnostic

__all__ = ["FetchResult", "fetch"]

USER_AGENT = "syndikit/0.1 (+https://github.com/daaquan/syndikit)"
DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_BYTES = 16 << 20


@dataclass(frozen=True, slots=True)
class FetchResult:
    """One HTTP response, reduced to what a feed reader needs.

    Picklable like everything else: no socket, no exception object, just data.
    """

    url: str
    status: int = 0
    body: bytes = b""
    headers: tuple[tuple[str, str], ...] = ()
    etag: str | None = None
    last_modified: str | None = None
    diagnostics: tuple[Diagnostic, ...] = field(default=())

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def not_modified(self) -> bool:
        return self.status == 304

    def header(self, name: str, default: str | None = None) -> str | None:
        wanted = name.lower()
        for key, value in self.headers:
            if key == wanted:
                return value
        return default

    @property
    def charset(self) -> str | None:
        """The ``charset`` from ``Content-Type``, if the server sent one."""
        kind = self.header("content-type") or ""
        if "charset=" not in kind:
            return None
        return kind.split("charset=")[-1].split(";")[0].strip().strip("\"'") or None


def _decompress(body: bytes, encoding: str | None) -> bytes:
    if not body or not encoding:
        return body
    try:
        if encoding == "gzip":
            return gzip.decompress(body)
        if encoding == "deflate":
            return zlib.decompress(body, -zlib.MAX_WBITS)
    except (OSError, zlib.error):
        return body
    return body


def fetch(
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    user_agent: str = USER_AGENT,
) -> FetchResult:
    """GET ``url``.

    Never raises: a refused connection, a timeout, or a 500 all come back as a
    :class:`FetchResult` carrying diagnostics, because one dead feed must not
    take down a collector polling forty others.
    """
    request_headers = {
        "User-Agent": user_agent,
        "Accept": "application/atom+xml, application/rss+xml, application/xml;q=0.9, */*;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        **(headers or {}),
    }
    if etag:
        request_headers["If-None-Match"] = etag
    if last_modified:
        request_headers["If-Modified-Since"] = last_modified

    request = urllib.request.Request(url, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _result(url, response.status, response, response.read(max_bytes + 1), max_bytes)
    except urllib.error.HTTPError as error:
        if error.code == 304:
            return _result(url, 304, error, b"", max_bytes)
        return _result(url, error.code, error, error.read(max_bytes + 1), max_bytes)
    except Exception as error:
        return FetchResult(
            url=url,
            diagnostics=(
                Diagnostic("http.failed", "error", f"{type(error).__name__}: {error}"),
            ),
        )


def _result(url: str, status: int, response: object, body: bytes, max_bytes: int) -> FetchResult:
    raw = getattr(response, "headers", {})
    headers = tuple((k.lower(), v) for k, v in dict(raw).items())
    diagnostics: list[Diagnostic] = []

    if len(body) > max_bytes:
        body = body[:max_bytes]
        diagnostics.append(
            Diagnostic("http.truncated", "warning", f"body exceeded {max_bytes} bytes")
        )
    body = _decompress(body, dict(headers).get("content-encoding"))
    if not 200 <= status < 400:
        diagnostics.append(Diagnostic("http.status", "error", f"server returned {status}"))

    return FetchResult(
        url=getattr(response, "url", url) or url,
        status=status,
        body=body,
        headers=headers,
        etag=dict(headers).get("etag"),
        last_modified=dict(headers).get("last-modified"),
        diagnostics=tuple(diagnostics),
    )
