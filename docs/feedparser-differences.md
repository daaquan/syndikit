# Differences from feedparser

`syndikit.compat.feedparser` is a drop-in for `feedparser.parse()`.  Parity is
asserted on every feed in the corpus by `tests/test_compat.py::test_parity_with_feedparser`:
same `version`, same entry count, same feed title, same entry titles, links and
ids.

Everything below is a deliberate divergence.  Anything not listed here is a bug.

## syndikit returns data where feedparser returns nothing

| Field | feedparser | syndikit | Why |
|---|---|---|---|
| `entry.published_parsed` on RSS 1.0 (RDF) | `None` | the parsed `dc:date` | Hatena's RDF feeds carry `dc:date` and nothing else; dropping it loses every timestamp in the feed. |
| `entry.id` when a feed ships no `<guid>` | unset | the entry link | A stable identifier is the point of the field, and the link is the one every feed has. |
| `feed.title` for a non-feed document | `None` | `""` | The shim always builds the feed dict, so the key exists with an empty value. |

## Repeated elements

feedparser flattens the document into one `prefix_localname` dict, so repeated
siblings overwrite each other (issues #139, #145, #190, #317, #409).  syndikit
keeps them:

* `entry.tags` holds every `<category>`, in both libraries.
* `entry.authors` holds every author; feedparser keeps the last one it saw.
* `entry.syndikit` is the full `Entry`, and `entry.syndikit.node` is the parsed
  element, so any repeated field the flat view cannot express is one attribute
  away.

## HTML sanitizing

Both sanitize by default, and `sanitize_html=False` turns it off in both.  The
allowlists differ:

| Markup | feedparser | syndikit |
|---|---|---|
| `style="..."` | kept, CSS filtered | dropped |
| `target="_blank"` | kept | dropped (reverse-tabnabbing) |
| `&amp;` in text | left as the source wrote it | always escaped, so the output is valid HTML |
| `&#45;` and friends | left encoded | decoded to the character |
| attribute order | reordered | source order |

## Errors

`bozo_exception` is a `syndikit.SyndikitError` carrying `Diagnostic` records,
not a live `SAXParseException`.  It holds the same line, column and message, and
unlike feedparser's it can be pickled — which is what feedparser issue #511
defect 2 is about.

`result.syndikit.diagnostics` lists everything noticed at every layer, including
warnings feedparser has no way to report (leading whitespace in the prolog,
encoding sources disagreeing, a guessed legacy encoding).

## Fetching

`parse()` fetches only when the argument looks like a URL, and it does so
through `syndikit.http`.  `syndikit.parse()` itself never touches the network.
