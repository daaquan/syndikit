"""HTML sanitizing, kept as its own layer.

Feed bodies are attacker-controlled: anyone who can publish a feed you poll can
put a ``<script>`` in your CMS.  This module is the allowlist that stops it.

It is separate on purpose.  Parsing does not sanitize, because a caller who
wants the original markup is entitled to it; the feedparser shim turns
sanitizing on by default, because that is what feedparser callers already
expect.
"""

from __future__ import annotations

from html import escape
from html.parser import HTMLParser

__all__ = ["ALLOWED_ATTRIBUTES", "ALLOWED_TAGS", "clean"]

ALLOWED_TAGS: frozenset[str] = frozenset(
    [
        "a", "abbr", "acronym", "address", "b", "big", "blockquote", "br", "caption", "cite",
        "code", "col", "colgroup", "dd", "del", "dfn", "div", "dl", "dt", "em", "figcaption",
        "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "ins", "kbd", "li", "ol",
        "p", "pre", "q", "s", "samp", "small", "span", "strike", "strong", "sub", "sup", "table",
        "tbody", "td", "tfoot", "th", "thead", "time", "tr", "tt", "u", "ul", "var"
    ]
)

ALLOWED_ATTRIBUTES: dict[str, frozenset[str]] = {
    "*": frozenset({"title", "lang", "dir"}),
    "a": frozenset({"href", "hreflang", "rel"}),
    "img": frozenset({"src", "alt", "width", "height"}),
    "time": frozenset({"datetime"}),
    "td": frozenset({"colspan", "rowspan"}),
    "th": frozenset({"colspan", "rowspan", "scope"}),
    "col": frozenset({"span"}),
    "colgroup": frozenset({"span"}),
    "ol": frozenset({"start", "reversed"}),
}

# Anything whose *content* is code or styling is dropped wholesale, not escaped.
_DROP_CONTENT: frozenset[str] = frozenset(
    {"script", "style", "template", "iframe", "object", "embed"}
)

_VOID: frozenset[str] = frozenset({"br", "hr", "img", "col"})

# HTML closes some elements implicitly.  Without this, a feed that writes
# "<p>a<p>b" leaves two <p> open and the output grows stray closing tags.
_IMPLICIT_CLOSE: dict[str, frozenset[str]] = {
    "p": frozenset({"p"}),
    "li": frozenset({"li"}),
    "dt": frozenset({"dt", "dd"}),
    "dd": frozenset({"dt", "dd"}),
    "tr": frozenset({"tr", "td", "th"}),
    "td": frozenset({"td", "th"}),
    "th": frozenset({"td", "th"}),
}

_SAFE_SCHEMES: frozenset[str] = frozenset({"http", "https", "mailto", "ftp", "ftps", "tel", "data"})

# ``data:`` is allowed only for images, and only for image media types.
_SAFE_DATA_PREFIXES = ("data:image/png", "data:image/jpeg", "data:image/gif", "data:image/webp")


def _safe_url(value: str) -> bool:
    url = value.strip().replace("\x00", "")
    # Control characters are how "java\nscript:" gets past naive checks.
    url = "".join(ch for ch in url if ch.isprintable() or ch == " ").strip()
    if ":" not in url.split("/")[0].split("?")[0].split("#")[0]:
        return True  # relative URL
    scheme = url.split(":", 1)[0].strip().lower()
    if scheme == "data":
        return url.lower().startswith(_SAFE_DATA_PREFIXES)
    return scheme in _SAFE_SCHEMES


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.open_tags: list[str] = []
        self.suppress = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_CONTENT:
            self.suppress += 1
            return
        if self.suppress or tag not in ALLOWED_TAGS:
            return
        allowed = ALLOWED_ATTRIBUTES["*"] | ALLOWED_ATTRIBUTES.get(tag, frozenset())
        kept = []
        for name, value in attrs:
            name = name.lower()
            if name not in allowed or value is None:
                continue
            if name in {"href", "src"} and not _safe_url(value):
                continue
            kept.append(f' {name}="{escape(value, quote=True)}"')
        for closing in _IMPLICIT_CLOSE.get(tag, frozenset()):
            if closing in self.open_tags:
                self.handle_endtag(closing)
                break
        if tag in _VOID:
            self.parts.append(f"<{tag}{''.join(kept)} />")
        else:
            self.parts.append(f"<{tag}{''.join(kept)}>")
            self.open_tags.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_CONTENT or self.suppress or tag not in ALLOWED_TAGS:
            return
        self.handle_starttag(tag, attrs)
        if tag not in _VOID and self.open_tags and self.open_tags[-1] == tag:
            self.open_tags.pop()
            self.parts.append(f"</{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_CONTENT:
            self.suppress = max(0, self.suppress - 1)
            return
        if self.suppress or tag not in ALLOWED_TAGS or tag in _VOID:
            return
        if tag in self.open_tags:
            # Close everything the document left dangling inside this tag.
            while self.open_tags:
                open_tag = self.open_tags.pop()
                self.parts.append(f"</{open_tag}>")
                if open_tag == tag:
                    break

    def handle_data(self, data: str) -> None:
        if not self.suppress:
            self.parts.append(escape(data, quote=False))

    def result(self) -> str:
        while self.open_tags:
            self.parts.append(f"</{self.open_tags.pop()}>")
        return "".join(self.parts)


def clean(html: str) -> str:
    """Return ``html`` with everything outside the allowlist removed.

    Unknown tags lose their markup but keep their text, dangerous elements lose
    both, and ``javascript:`` URLs are dropped rather than rewritten.
    """
    if not html:
        return html
    sanitizer = _Sanitizer()
    try:
        sanitizer.feed(html)
        sanitizer.close()
    except Exception:
        return escape(html, quote=False)
    return sanitizer.result()
