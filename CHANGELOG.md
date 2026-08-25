# Changelog

## 0.1.0 — 2026-08-25

First release.

* **L0 `syndikit.encoding`** — BOM, XML declaration, HTTP charset and HTML meta
  resolved in that order, with legacy CJK encodings guessed by character mix
  rather than by codec order. The prolog is recorded, never rewritten.
* **L1 `syndikit.pull`** — namespace-aware pull parser with positions, chunked
  so events arrive while a large feed is still parsing. External entities and
  DTD loading are off.
* **L2 `syndikit.tree`** — a real tree: repeated siblings survive, mixed content
  keeps its order, and every node knows its line and column.
* **L3 `syndikit.model`** — RSS 0.9x/2.0, RSS 1.0 (RDF), Atom 0.3/1.0 and JSON
  Feed projected onto frozen dataclasses, each keeping a reference to its node.
* **L4 `syndikit.compat.feedparser`** — drop-in for `feedparser.parse()`,
  including `prefix_localname` keys, resolved from the tree on demand.
* `syndikit.http` for conditional GET, `syndikit.sanitize` for untrusted feed
  HTML, `syndikit.loose` for documents that are not well-formed.
* Every result is picklable: diagnostics are frozen dataclasses, never live
  exception objects.
