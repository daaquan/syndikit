"""L1: a namespace-aware pull parser over ``xml.parsers.expat``.

Events carry the namespace URI, the local name, the depth, and the source
position.  Nothing is merged, renamed, or flattened here — that is L2's job,
and keeping the two apart is what makes repeated elements survive.

The parser is fed ``str``, never ``bytes``: pyexpat refuses multi-byte byte
strings outright (``ValueError: multi-byte encodings are not supported``), so
:mod:`syndikit.encoding` has to run first.
"""

from __future__ import annotations

import xml.parsers.expat as expat
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal

from .diagnostics import Diagnostic

__all__ = ["Event", "EventKind", "events"]

EventKind = Literal["start", "end", "text", "diagnostic"]

# expat reports namespaces as "uri<sep>local"; a character that cannot appear in
# either half keeps the split unambiguous.
_SEP = "\x01"


@dataclass(frozen=True, slots=True)
class Event:
    """One parse event, with everything needed to place it in the document."""

    kind: EventKind
    namespace: str | None = None
    local: str = ""
    attributes: tuple[tuple[str, str], ...] = ()
    text: str = ""
    depth: int = 0
    line: int = 0
    column: int = 0
    diagnostic: Diagnostic | None = None

    @property
    def name(self) -> str:
        """``{uri}local`` for namespaced elements, ``local`` otherwise."""
        return f"{{{self.namespace}}}{self.local}" if self.namespace else self.local

    def attribute(self, name: str, default: str | None = None) -> str | None:
        for key, value in self.attributes:
            if key == name:
                return value
        return default


@dataclass(slots=True)
class Limits:
    """Ceilings that stop a hostile or broken feed from exhausting the process."""

    max_depth: int = 256
    max_events: int = 2_000_000
    max_text: int = 32 * 1024 * 1024
    expand_entities: bool = False
    fetch_external: bool = False

    _text_seen: int = field(default=0, repr=False)


class _Stop(Exception):
    """Internal signal that a limit was hit; never escapes this module."""


def _split(name: str) -> tuple[str | None, str]:
    namespace, separator, local = name.rpartition(_SEP)
    return (namespace, local) if separator else (None, name)


def events(text: str, *, limits: Limits | None = None) -> Iterator[Event]:
    """Yield parse events for ``text``.

    Malformed input ends the stream with a ``diagnostic`` event instead of
    raising, so a caller can keep whatever was parsed before the break — which
    is how tolerant feed reading has to work.
    """
    limits = limits or Limits()
    parser = expat.ParserCreate(namespace_separator=_SEP)
    parser.buffer_text = True
    # No DTD loading, no external entities: a feed must never make us fetch.
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    if hasattr(parser, "DefaultHandler"):
        parser.DefaultHandler = lambda _data: None

    queue: list[Event] = []
    depth = 0
    seen = 0

    def on_start(name: str, attributes: dict[str, str]) -> None:
        nonlocal depth
        namespace, local = _split(name)
        queue.append(
            Event(
                kind="start",
                namespace=namespace,
                local=local,
                attributes=tuple(
                    (_split(k)[1] if _SEP in k else k, v) for k, v in attributes.items()
                ),
                depth=depth,
                line=parser.CurrentLineNumber,
                column=parser.CurrentColumnNumber,
            )
        )
        depth += 1

    def on_end(name: str) -> None:
        nonlocal depth
        depth = max(0, depth - 1)
        namespace, local = _split(name)
        queue.append(
            Event(
                kind="end",
                namespace=namespace,
                local=local,
                depth=depth,
                line=parser.CurrentLineNumber,
                column=parser.CurrentColumnNumber,
            )
        )

    def on_text(data: str) -> None:
        queue.append(
            Event(
                kind="text",
                text=data,
                depth=depth,
                line=parser.CurrentLineNumber,
                column=parser.CurrentColumnNumber,
            )
        )

    parser.StartElementHandler = on_start
    parser.EndElementHandler = on_end
    parser.CharacterDataHandler = on_text

    def drain() -> Iterator[Event]:
        nonlocal seen
        for event in queue:
            seen += 1
            if seen > limits.max_events or event.depth > limits.max_depth:
                yield Event(
                    kind="diagnostic",
                    depth=event.depth,
                    line=event.line,
                    column=event.column,
                    diagnostic=Diagnostic(
                        "limits.exceeded",
                        "error",
                        "document exceeds the configured parse limits",
                        line=event.line,
                        column=event.column,
                    ),
                )
                raise _Stop
            yield event
        queue.clear()

    # Feed expat in chunks so callers see events while a large feed is still
    # being parsed, instead of after it.
    chunk_size = 64 * 1024
    try:
        for start in range(0, max(len(text), 1), chunk_size):
            chunk = text[start : start + chunk_size]
            final = start + chunk_size >= len(text)
            try:
                parser.Parse(chunk, final)
            except expat.ExpatError as error:
                # Copy the position out now: the exception object is never kept,
                # which is what keeps every syndikit result picklable.
                queue.append(
                    Event(
                        kind="diagnostic",
                        depth=depth,
                        line=error.lineno,
                        column=error.offset,
                        diagnostic=Diagnostic(
                            "xml.not-well-formed",
                            "error",
                            expat.ErrorString(error.code),
                            line=error.lineno,
                            column=error.offset,
                        ),
                    )
                )
                yield from drain()
                return
            yield from drain()
    except _Stop:
        return
