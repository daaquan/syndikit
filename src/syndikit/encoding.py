"""L0: bytes in, decoded document out.

This layer is usable on its own when all you want is "what encoding is this
feed, really?".  It also owns the *prolog*: the BOM, any whitespace before the
XML declaration, and the declaration itself.

Two rules shape this module, both learned from feedparser's bug clusters:

1. The source text is never rewritten by regex substitution.  The prolog is
   *removed and recorded* (see :class:`Prolog`), so nothing is lost and
   nothing is invented.  feedparser's ``RE_XML_DECLARATION`` rewrite is the
   root of kurtmckee/feedparser#511 and #508.
2. Multi-byte bytes never reach the XML parser.  ``pyexpat`` raises
   ``ValueError: multi-byte encodings are not supported`` on Shift_JIS bytes,
   so decoding here is mandatory rather than optional.
"""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass, field

from .diagnostics import Diagnostic, SyndikitError

__all__ = ["Document", "EncodingResult", "Prolog", "XmlDecl", "decode", "detect"]

# Byte-order marks, longest first: the UTF-32-LE mark starts with the UTF-16-LE mark.
_BOMS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
)

# BOM-less UTF-16/32, recognised from how "<?xm" is padded with NULs.
_SNIFF: tuple[tuple[bytes, str], ...] = (
    (b"\x00\x00\x00<", "utf-32-be"),
    (b"<\x00\x00\x00", "utf-32-le"),
    (b"\x00<\x00?", "utf-16-be"),
    (b"<\x00?\x00", "utf-16-le"),
)

# Tried in order when nothing declares an encoding and UTF-8 fails.  The first
# four reject invalid byte sequences, so a successful decode is real evidence;
# cp1252 accepts every byte and is therefore the last resort.
_LEGACY_GUESSES: tuple[str, ...] = ("cp932", "euc_jp", "gb18030", "big5hkscs", "cp1252")

# Real-world labels that name a strict subset of what the bytes actually use.
# Substituting the superset decodes more documents and never decodes fewer.
_SUPERSETS: dict[str, str] = {
    "ascii": "cp1252",
    "iso8859-1": "cp1252",
    "latin-1": "cp1252",
    "shift_jis": "cp932",
    "gb2312": "gb18030",
    "gbk": "gb18030",
}

_DECL_RE = re.compile(r"\A<\?xml(?P<body>[^>]*?)\?>")
_PSEUDO_ATTR_RE = re.compile(r"""(?P<name>[\w.:-]+)\s*=\s*(?P<q>["'])(?P<value>.*?)(?P=q)""")
_META_CHARSET_RE = re.compile(
    r"""<meta[^>]+?charset\s*=\s*["']?\s*(?P<value>[\w.:-]+)""", re.I
)


@dataclass(frozen=True, slots=True)
class XmlDecl:
    """An XML declaration, as it actually appeared in the document."""

    raw: str
    version: str | None = None
    encoding: str | None = None
    standalone: str | None = None


@dataclass(frozen=True, slots=True)
class Prolog:
    """Everything that was stripped from the front of the document.

    ``Document.text`` starts immediately after this, so ``bom + whitespace +
    (decl.raw if decl else "") + text`` reconstructs the decoded original.
    """

    bom: str | None = None
    whitespace: str = ""
    decl: XmlDecl | None = None

    @property
    def line_offset(self) -> int:
        """Newlines removed from the front, for mapping line numbers back."""
        head = self.whitespace + (self.decl.raw if self.decl else "")
        return head.count("\n")


@dataclass(frozen=True, slots=True)
class EncodingResult:
    """What :func:`detect` concluded, and what it had to choose between."""

    encoding: str
    source: str
    candidates: tuple[tuple[str, str], ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True, slots=True)
class Document:
    """A decoded document with its prolog removed and recorded."""

    text: str
    encoding: str
    encoding_source: str
    prolog: Prolog = field(default_factory=Prolog)
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def line_offset(self) -> int:
        return self.prolog.line_offset


def _normalize(label: str | None) -> str | None:
    """Map an encoding label to a canonical codec name, or ``None`` if unknown."""
    if not label:
        return None
    try:
        name = codecs.lookup(label.strip().strip("\"'")).name
    except (LookupError, ValueError):
        return None
    return name


def _sniff_bom(data: bytes) -> tuple[str, int] | None:
    """Return ``(codec, mark_length)``; the utf-8-sig codec eats its own mark."""
    for mark, name in _BOMS:
        if data.startswith(mark):
            return (name, len(mark))
    return None


def _provisional(data: bytes) -> str:
    """Decode enough of the head to read a declaration, without ever failing."""
    for mark, name in _SNIFF:
        if data.startswith(mark):
            return data[:4096].decode(name, errors="replace")
    return data[:4096].decode("latin-1", errors="replace")


def _parse_decl(text: str) -> XmlDecl | None:
    match = _DECL_RE.match(text)
    if match is None:
        return None
    attrs = {m["name"]: m["value"] for m in _PSEUDO_ATTR_RE.finditer(match["body"])}
    return XmlDecl(
        raw=match.group(0),
        version=attrs.get("version"),
        encoding=attrs.get("encoding"),
        standalone=attrs.get("standalone"),
    )


def detect(data: bytes, *, http_charset: str | None = None) -> EncodingResult:
    """Work out how to decode ``data``.

    Precedence is BOM, then the XML declaration, then the HTTP ``charset``,
    then an HTML ``<meta charset>``, then UTF-8.  Every candidate that was
    considered is reported, and disagreements are recorded as diagnostics
    rather than silently resolved.
    """
    diagnostics: list[Diagnostic] = []
    candidates: list[tuple[str, str]] = []

    bom = _sniff_bom(data)
    if bom is not None:
        candidates.append(("bom", bom[0]))

    head = _provisional(data[bom[1] :] if bom is not None else data)
    stripped = head.lstrip(" \t\r\n﻿")
    decl = _parse_decl(stripped)
    if decl is not None and decl.encoding:
        declared = _normalize(decl.encoding)
        if declared is None:
            diagnostics.append(
                Diagnostic(
                    "encoding.unknown-label",
                    "warning",
                    f"XML declaration names an unknown encoding {decl.encoding!r}",
                )
            )
        else:
            candidates.append(("xml-declaration", declared))

    for label, source in ((http_charset, "http-charset"),):
        normalized = _normalize(label)
        if label and normalized is None:
            diagnostics.append(
                Diagnostic(
                    "encoding.unknown-label",
                    "warning",
                    f"{source} names an unknown encoding {label!r}",
                )
            )
        elif normalized is not None:
            candidates.append((source, normalized))

    if not any(source == "xml-declaration" for source, _ in candidates):
        meta = _META_CHARSET_RE.search(stripped)
        normalized = _normalize(meta["value"]) if meta else None
        if normalized is not None:
            candidates.append(("html-meta", normalized))

    if not candidates:
        candidates.append(("fallback", "utf-8"))

    distinct = {name for _, name in candidates}
    if len(distinct) > 1:
        diagnostics.append(
            Diagnostic(
                "encoding.disagreement",
                "info",
                "sources disagree: " + ", ".join(f"{s}={n}" for s, n in candidates),
            )
        )

    source, encoding = candidates[0]
    return EncodingResult(
        encoding=encoding,
        source=source,
        candidates=tuple(candidates),
        diagnostics=tuple(diagnostics),
    )


# Mojibake fingerprints: half-width katakana and C1 controls are what a legacy
# CJK document looks like when it is decoded with the wrong legacy codec.
def _mojibake_score(text: str) -> int:
    return sum(1 for ch in text if "\uff61" <= ch <= "\uff9f" or "\x80" <= ch <= "\x9f")


def _guess_legacy(data: bytes) -> tuple[str, str, int] | None:
    """Pick the legacy codec that yields the least mojibake, or ``None``.

    Several legacy codecs happily decode each other's bytes, so "it decoded"
    is not evidence on its own; the character mix is.  This separates Japanese
    codecs reliably but cannot tell undeclared Chinese from undeclared
    Japanese, so the caller always gets an ``encoding.guessed`` warning and can
    re-decode with an explicit ``http_charset``.
    """
    scored: list[tuple[int, int, str, str]] = []
    for rank, name in enumerate(_LEGACY_GUESSES):
        try:
            text = data.decode(name)
        except (UnicodeDecodeError, LookupError):
            continue
        scored.append((_mojibake_score(text), rank, name, text))
    if not scored:
        return None
    score, _, name, text = min(scored)
    return text, name, score


def _decode_with_fallbacks(
    data: bytes, result: EncodingResult, diagnostics: list[Diagnostic]
) -> tuple[str, str, str]:
    """Return ``(text, encoding, source)``, degrading rather than raising."""
    tried: list[str] = []
    for source, name in (*result.candidates, ("fallback", "utf-8")):
        for candidate in (_SUPERSETS.get(name, name), name):
            if candidate in tried:
                continue
            tried.append(candidate)
            try:
                text = data.decode(candidate)
            except (UnicodeDecodeError, LookupError):
                continue
            if candidate != name:
                diagnostics.append(
                    Diagnostic(
                        "encoding.superset",
                        "info",
                        f"decoded as {candidate} because it is a superset of the declared {name}",
                    )
                )
            elif source != result.source:
                diagnostics.append(
                    Diagnostic(
                        "encoding.fallback",
                        "warning",
                        f"{result.encoding} failed to decode; used {candidate} from {source}",
                    )
                )
            return text, candidate, source

    guess = _guess_legacy(data)
    if guess is not None:
        text, candidate, score = guess
        diagnostics.append(
            Diagnostic(
                "encoding.guessed",
                "warning",
                f"nothing declared a usable encoding and UTF-8 failed; guessed {candidate}"
                + (f" ({score} suspicious characters)" if score else ""),
            )
        )
        return text, candidate, "guess"

    diagnostics.append(
        Diagnostic(
            "encoding.undecodable",
            "error",
            f"no candidate encoding decoded the document (tried {', '.join(tried)}); "
            "replaced undecodable bytes",
        )
    )
    return data.decode("utf-8", errors="replace"), "utf-8", "replacement"


def decode(
    data: bytes | str, *, http_charset: str | None = None, strict: bool = False
) -> Document:
    """Decode ``data`` and split off its prolog.

    Passing a ``str`` is allowed and simply skips detection: the caller already
    made the encoding decision.
    """
    diagnostics: list[Diagnostic] = []

    if isinstance(data, str):
        text, encoding, source = data, "unicode", "caller"
    else:
        result = detect(data, http_charset=http_charset)
        diagnostics.extend(result.diagnostics)
        text, encoding, source = _decode_with_fallbacks(data, result, diagnostics)

    bom: str | None = None
    if text.startswith("﻿"):
        bom, text = "﻿", text[1:]
    elif encoding == "utf-8-sig":
        bom = "﻿"  # the codec consumed the mark; record that it was there

    whitespace_len = len(text) - len(text.lstrip(" \t\r\n"))
    whitespace, rest = text[:whitespace_len], text[whitespace_len:]
    decl = _parse_decl(rest)
    if decl is not None:
        rest = rest[len(decl.raw) :]
    if whitespace and decl is not None:
        # Well-formed XML forbids anything before the declaration.  Recording it
        # here is what keeps the parser from seeing a malformed prolog at all.
        diagnostics.append(
            Diagnostic(
                "prolog.leading-whitespace",
                "warning",
                f"{whitespace_len} characters of whitespace precede the XML declaration",
                line=1,
                column=0,
            )
        )

    document = Document(
        text=rest,
        encoding=encoding,
        encoding_source=source,
        prolog=Prolog(bom=bom, whitespace=whitespace, decl=decl),
        diagnostics=tuple(diagnostics),
    )
    if strict:
        fatal = tuple(d for d in document.diagnostics if d.severity == "error")
        if fatal:
            raise SyndikitError(fatal)
    return document
