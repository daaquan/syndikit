"""A tolerant parser for feeds that are not well-formed XML.

Publishers ship raw ``&`` characters, mismatched tags, and stray markup, and a
conforming XML parser is right to stop.  Stopping is still the wrong answer for
a reader, so when the strict path breaks, the document is re-read with the
standard library's HTML parser and turned into the same :class:`~syndikit.tree.Node`
structure the rest of the library already understands.

Namespaces need rebuilding by hand here: ``html.parser`` has no idea what a
namespace is and reports ``<dc:date>`` as a tag literally named ``dc:date``.
The ``xmlns`` attributes are collected as they appear and used to resolve those
prefixes, which is enough for every feed module in practice.
"""

from __future__ import annotations

from html.parser import HTMLParser

from .diagnostics import Diagnostic
from .tree import Node, ParsedTree, _Building

__all__ = ["build_loose"]

# A feed that drops a closing tag usually drops an item's.  Treating a repeated
# item/entry as implicitly closing the previous one is what turns "we recovered
# the first article" into "we recovered all of them".
_CLOSES_ITSELF = frozenset({"item", "entry"})


class _LooseBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[_Building] = []
        self.root: Node | None = None
        self.prefixes: dict[str, str] = {}
        self.default_namespace: str | None = None

    def _resolve(self, tag: str) -> tuple[str, str | None]:
        prefix, separator, local = tag.partition(":")
        if separator:
            return local, self.prefixes.get(prefix)
        return tag, self.default_namespace

    def _learn_namespaces(self, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if value is None:
                continue
            if name == "xmlns":
                self.default_namespace = value
            elif name.startswith("xmlns:"):
                self.prefixes[name[6:]] = value

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._learn_namespaces(attrs)
        local, namespace = self._resolve(tag)
        if local in _CLOSES_ITSELF and any(
            open_tag.local == local and open_tag.namespace == namespace
            for open_tag in self.stack
        ):
            self.handle_endtag(tag)
        line, column = self.getpos()
        self.stack.append(
            _Building(
                local=local,
                namespace=namespace,
                attributes=tuple((k, v) for k, v in attrs if v is not None and ":" not in k),
                line=line,
                column=column,
            )
        )

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        local, namespace = self._resolve(tag)
        # Close the innermost matching element, discarding anything left open
        # inside it: that is exactly the recovery a broken document needs.
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].local == local and self.stack[index].namespace == namespace:
                while len(self.stack) > index:
                    node = self.stack.pop().freeze()
                    if self.stack:
                        self.stack[-1].add_child(node)
                    else:
                        self.root = node
                return

    def handle_data(self, data: str) -> None:
        if self.stack:
            self.stack[-1].add_text(data)

    def finish(self) -> Node | None:
        while self.stack:
            node = self.stack.pop().freeze()
            if self.stack:
                self.stack[-1].add_child(node)
            else:
                self.root = node
        return self.root


def build_loose(text: str) -> ParsedTree:
    """Build a tree from ``text`` without requiring it to be well-formed."""
    builder = _LooseBuilder()
    diagnostics: list[Diagnostic] = []
    try:
        builder.feed(text)
        builder.close()
    except Exception as error:
        diagnostics.append(
            Diagnostic("loose.failed", "warning", f"{type(error).__name__}: {error}")
        )
    root = builder.finish()
    if root is not None:
        diagnostics.append(
            Diagnostic(
                "xml.recovered",
                "warning",
                "document is not well-formed XML; recovered with the tolerant parser",
            )
        )
    return ParsedTree(root=root, diagnostics=tuple(diagnostics))
