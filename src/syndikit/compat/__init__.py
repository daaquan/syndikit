"""Compatibility shims.

``from syndikit.compat import feedparser`` is meant to be the only line an
existing codebase has to change.
"""

from __future__ import annotations

from . import feedparser

__all__ = ["feedparser"]
