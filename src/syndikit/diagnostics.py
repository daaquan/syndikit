"""Picklable diagnostics.

feedparser stores the live ``SAXParseException`` in its result, which drags a
closed ``BytesIO`` into the reference graph and makes the result unpicklable
(kurtmckee/feedparser#511).  syndikit never puts an exception object in a
result: everything a caller needs is copied into these frozen dataclasses.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Severity = Literal["info", "warning", "error"]


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """One thing that was noticed while reading a document.

    Instances are frozen, contain only builtin types, and are therefore safe to
    pickle and to send across process boundaries.
    """

    code: str
    severity: Severity
    message: str
    line: int | None = None
    column: int | None = None

    def __str__(self) -> str:
        where = ""
        if self.line is not None:
            where = f" (line {self.line}"
            where += f", column {self.column})" if self.column is not None else ")"
        return f"[{self.severity}] {self.code}: {self.message}{where}"


class SyndikitError(Exception):
    """Raised only in ``strict=True`` mode.

    Carries diagnostics rather than a foreign exception object, so it stays
    picklable.
    """

    def __init__(self, diagnostics: tuple[Diagnostic, ...]) -> None:
        self.diagnostics = diagnostics
        super().__init__("; ".join(str(d) for d in diagnostics) or "unknown error")

    def __reduce__(self) -> tuple[type[SyndikitError], tuple[tuple[Diagnostic, ...]]]:
        return (self.__class__, (self.diagnostics,))
