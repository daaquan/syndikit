"""syndikit: a layered feed parser.

Each layer stands on its own:

* :mod:`syndikit.encoding` (L0) turns bytes into a decoded document,
* :mod:`syndikit.pull` (L1) turns text into parse events,
* :mod:`syndikit.tree` (L2) turns events into a tree that keeps repeats,
* :mod:`syndikit.model` (L3) turns a tree into typed feeds and entries,
* :mod:`syndikit.compat.feedparser` (L4) mimics feedparser's dict.
"""

from __future__ import annotations

from .diagnostics import Diagnostic, SyndikitError

__all__ = ["Diagnostic", "SyndikitError", "__version__"]

__version__ = "0.1.0.dev0"
