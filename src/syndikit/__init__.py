"""syndikit: a layered feed parser.

Each layer stands on its own and depends only on the ones below it:

* :mod:`syndikit.encoding` (L0) turns bytes into a decoded document,
* :mod:`syndikit.pull` (L1) turns text into parse events,
* :mod:`syndikit.tree` (L2) turns events into a tree that keeps repeats,
* :mod:`syndikit.model` (L3) turns a tree into typed feeds and entries,
* :mod:`syndikit.compat.feedparser` (L4) mimics feedparser's dict.

:func:`parse` is the whole pipeline; reach for a layer directly whenever the
whole pipeline is more than you need.
"""

from __future__ import annotations

import json
from dataclasses import replace

from .adapters import jsonfeed, parse_tree
from .diagnostics import Diagnostic, SyndikitError
from .encoding import decode
from .model import Content, Enclosure, Entry, Feed, Link, Person, Result
from .pull import Limits
from .sources import open_source
from .tree import build

__all__ = [
    "Content",
    "Diagnostic",
    "Enclosure",
    "Entry",
    "Feed",
    "Limits",
    "Link",
    "Person",
    "Result",
    "SyndikitError",
    "__version__",
    "parse",
]

__version__ = "0.1.0.dev0"


def parse(
    source: object,
    *,
    http_charset: str | None = None,
    limits: Limits | None = None,
    strict: bool = False,
) -> Result:
    """Parse a feed from ``source``.

    ``source`` may be bytes, document text, a filesystem path, or any object
    with ``read()``.  It is never a URL: fetching lives in
    :mod:`syndikit.http`, so parsing cannot touch the network.

    Nothing raises by default.  A feed that is partly broken returns the part
    that parsed plus diagnostics saying what went wrong; ``strict=True`` turns
    error-severity diagnostics into :class:`SyndikitError` instead.
    """
    raw, diagnostics = open_source(source)
    collected = list(diagnostics)

    document = decode(raw, http_charset=http_charset)
    collected.extend(document.diagnostics)

    text = document.text
    result = _parse_json(text) if text.lstrip()[:1] == "{" else None

    if result is None:
        tree = build(text, limits=limits)
        collected.extend(_shift(d, document.line_offset) for d in tree.diagnostics)
        result = parse_tree(tree.root) if tree.root is not None else Result()
        if tree.root is not None and not result.version:
            collected.append(
                Diagnostic(
                    "feed.unrecognised",
                    "error",
                    f"root element <{tree.root.name}> is not a known feed format",
                    line=tree.root.line,
                )
            )

    result = replace(
        result,
        encoding=document.encoding,
        diagnostics=tuple(collected) + result.diagnostics,
    )
    if strict:
        fatal = tuple(d for d in result.diagnostics if d.severity == "error")
        if fatal:
            raise SyndikitError(fatal)
    return result


def _parse_json(text: str) -> Result | None:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not jsonfeed.is_json_feed(data):
        return None
    return jsonfeed.parse(data)


def _shift(diagnostic: Diagnostic, offset: int) -> Diagnostic:
    """Map a line number back onto the original document.

    The prolog was removed before parsing, so a line number from the parser is
    short by however many lines the prolog occupied.  Reporting the parser's
    number would point at the wrong line in the file the user actually has.
    """
    if offset == 0 or diagnostic.line is None:
        return diagnostic
    return replace(diagnostic, line=diagnostic.line + offset)
