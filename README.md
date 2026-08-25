# syndikit

A feed parser you can use at any granularity — from "just tell me the encoding"
up to a drop-in replacement for `feedparser.parse()`.

Pure standard library. No network in the parser. Every result is picklable.

## Why

[feedparser](https://github.com/kurtmckee/feedparser) is the incumbent, and its
best-known defects are not isolated bugs — they follow from two design choices:

1. **It rewrites the document text.** Regex-substituting the XML declaration is
   the root of [#511](https://github.com/kurtmckee/feedparser/issues/511) and
   [#508](https://github.com/kurtmckee/feedparser/issues/508); the split between
   the `str` and `bytes` paths is the root of
   [#427](https://github.com/kurtmckee/feedparser/issues/427).
2. **It flattens the tree into one dict** keyed by `prefix_localname`, so
   repeated sibling elements clobber each other
   ([#139](https://github.com/kurtmckee/feedparser/issues/139),
   [#145](https://github.com/kurtmckee/feedparser/issues/145),
   [#190](https://github.com/kurtmckee/feedparser/issues/190),
   [#317](https://github.com/kurtmckee/feedparser/issues/317),
   [#409](https://github.com/kurtmckee/feedparser/issues/409)).

syndikit does neither. The prolog is *recorded*, not rewritten, and the document
stays a tree that convenience views project from. Those defect classes cannot
occur here, rather than being patched one at a time.

syndikit contains no feedparser code. It is an independent implementation.

## Layers

| Layer | Module | In → out |
|---|---|---|
| L0 | `syndikit.encoding` | `bytes` → `Document` (text, encoding, prolog) |
| L1 | `syndikit.pull` | `str` → `Iterator[Event]` |
| L2 | `syndikit.tree` | events → `Node` tree with positions, repeats kept |
| L3 | `syndikit.model` | tree → `Feed` / `Entry` dataclasses |
| L4 | `syndikit.compat.feedparser` | anything → `feedparser`-shaped dict |
| — | `syndikit.http` | URL → `FetchResult` (conditional GET) |

Use any layer directly; each one only depends on the layers below it.

## Install

```bash
pip install syndikit
```

## Use

```python
import syndikit

result = syndikit.parse(raw_bytes)        # bytes | str | PathLike | file-like
result.feed.title
result.entries[0].published               # tz-aware datetime, always UTC
result.entries[0].categories              # every one of them, not just the last
result.diagnostics                        # parsing never raises by default
result.entries[0].node                    # escape hatch back to the tree
```

Only the encoding:

```python
from syndikit.encoding import decode

document = decode(raw_bytes, http_charset="shift_jis")
document.encoding, document.encoding_source, document.prolog.decl
```

Migrating from feedparser — change the import, keep the code:

```python
from syndikit.compat import feedparser
feed = feedparser.parse(url)
feed.bozo, feed.entries[0].title, feed.entries[0].published_parsed
```

## License

MIT
