"""L2: an XML tree that keeps everything the document said.

This is the layer that makes the feedparser #409 cluster impossible.  Repeated
siblings stay siblings; nothing is projected into a flat ``prefix_localname``
dict, so no element can overwrite another.  Nodes remember where they came
from, so diagnostics and callers can point at real line numbers.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from .diagnostics import Diagnostic
from .pull import Event, Limits, events

__all__ = ["Node", "ParsedTree", "build"]


@dataclass(frozen=True, slots=True)
class Node:
    """One element.  Frozen, picklable, and aware of its own position."""

    local: str
    namespace: str | None = None
    attributes: tuple[tuple[str, str], ...] = ()
    children: tuple[Node, ...] = ()
    text: str = ""
    tail: str = ""
    line: int = 0
    column: int = 0

    @property
    def name(self) -> str:
        return f"{{{self.namespace}}}{self.local}" if self.namespace else self.local

    def attribute(self, name: str, default: str | None = None) -> str | None:
        for key, value in self.attributes:
            if key == name:
                return value
        return default

    def findall(self, path: str) -> tuple[Node, ...]:
        """Children matching a ``/``-separated path.

        A step of ``local`` matches that local name in *any* namespace, which is
        what feeds need when the same field is bare in RSS and namespaced in
        Atom.  ``{uri}local`` matches one namespace exactly, and ``{}local``
        matches only elements with no namespace.
        """
        nodes: tuple[Node, ...] = (self,)
        for step in _split_path(path):
            namespace, local = _parse_step(step)
            nodes = tuple(
                child
                for node in nodes
                for child in node.children
                if child.local == local and (namespace is _ANY or child.namespace == namespace)
            )
        return nodes

    def find(self, path: str) -> Node | None:
        found = self.findall(path)
        return found[0] if found else None

    def text_of(self, path: str, default: str | None = None) -> str | None:
        node = self.find(path)
        return node.text if node is not None else default

    def all_text(self) -> str:
        """Character data of this element and every descendant, in document order.

        ``text`` holds what precedes the first child and ``tail`` what follows
        the element, the same split ElementTree uses, so mixed content keeps its
        order instead of collapsing.
        """
        return self.text + "".join(child.all_text() + child.tail for child in self.children)

    def to_xml(self) -> str:
        """Serialise this element back to XML.

        Namespaces are written as ``xmlns`` attributes on the element that uses
        them, which is enough to round-trip Atom's XHTML content and to hand a
        fragment to another tool.
        """
        return _serialize(self)

    def inner_xml(self) -> str:
        """Serialise the children of this element, without the element itself."""
        return "".join(
            _serialize(child, self.namespace) + _escape(child.tail) for child in self.children
        )

    def iter(self) -> Iterator[Node]:
        yield self
        for child in self.children:
            yield from child.iter()


def _escape(text: str, *, quote: bool = False) -> str:
    out = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return out.replace('"', "&quot;") if quote else out


def _serialize(node: Node, inherited: str | None = None) -> str:
    tag = node.local
    attributes = "".join(f' {k}="{_escape(v, quote=True)}"' for k, v in node.attributes)
    # Declare the namespace only where it changes, so nested elements stay clean.
    namespace = ""
    if node.namespace and node.namespace != inherited:
        namespace = f' xmlns="{_escape(node.namespace, quote=True)}"'
    body = _escape(node.text) + "".join(
        _serialize(child, node.namespace) + _escape(child.tail) for child in node.children
    )
    if not body:
        return f"<{tag}{namespace}{attributes}/>"
    return f"<{tag}{namespace}{attributes}>{body}</{tag}>"


@dataclass(frozen=True, slots=True)
class ParsedTree:
    """A tree plus everything that was noticed while building it."""

    root: Node | None
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def ok(self) -> bool:
        return self.root is not None


class _Any:
    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "ANY"


_ANY = _Any()


# A step may carry a namespace URI full of slashes, so the separator cannot be
# a plain ``str.split("/")``.
_STEP_RE = re.compile(r"\{[^}]*\}[^/]+|[^/]+")


def _split_path(path: str) -> list[str]:
    return _STEP_RE.findall(path)


def _parse_step(step: str) -> tuple[object | str | None, str]:
    if step.startswith("{"):
        uri, _, local = step[1:].partition("}")
        return (uri or None, local)
    return (_ANY, step)


@dataclass(slots=True)
class _Building:
    """Mutable scaffolding; frozen :class:`Node` instances are built on close."""

    local: str
    namespace: str | None
    attributes: tuple[tuple[str, str], ...]
    line: int
    column: int
    text: list[str] = field(default_factory=list)
    children: list[Node] = field(default_factory=list)
    tails: list[list[str]] = field(default_factory=list)

    def add_text(self, data: str) -> None:
        # Before the first child the data is this element's text; after a child
        # it trails that child.  Keeping them apart preserves mixed content.
        (self.tails[-1] if self.children else self.text).append(data)

    def add_child(self, node: Node) -> None:
        self.children.append(node)
        self.tails.append([])

    def freeze(self) -> Node:
        return Node(
            local=self.local,
            namespace=self.namespace,
            attributes=self.attributes,
            children=tuple(
                replace(child, tail="".join(tail))
                for child, tail in zip(self.children, self.tails, strict=True)
            ),
            text="".join(self.text),
            line=self.line,
            column=self.column,
        )


def build(text: str, *, limits: Limits | None = None) -> ParsedTree:
    """Build a tree from ``text``.

    A document that breaks half way through still yields the part that parsed,
    together with the diagnostic explaining where it stopped.
    """
    stack: list[_Building] = []
    root: Node | None = None
    diagnostics: list[Diagnostic] = []

    for event in events(text, limits=limits):
        root, done = _apply(event, stack, root, diagnostics)
        if done:
            break

    while stack:  # unclosed elements: keep what we have
        node = stack.pop().freeze()
        if stack:
            stack[-1].add_child(node)
        elif root is None:
            root = node

    return ParsedTree(root=root, diagnostics=tuple(diagnostics))


def _apply(
    event: Event, stack: list[_Building], root: Node | None, diagnostics: list[Diagnostic]
) -> tuple[Node | None, bool]:
    if event.kind == "start":
        stack.append(
            _Building(
                local=event.local,
                namespace=event.namespace,
                attributes=event.attributes,
                line=event.line,
                column=event.column,
            )
        )
    elif event.kind == "text":
        if stack:
            stack[-1].add_text(event.text)
    elif event.kind == "end":
        if stack:
            node = stack.pop().freeze()
            if stack:
                stack[-1].add_child(node)
            else:
                root = node
    elif event.diagnostic is not None:
        diagnostics.append(event.diagnostic)
        return root, event.diagnostic.severity == "error"
    return root, False
