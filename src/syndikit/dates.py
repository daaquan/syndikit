"""Date parsing for feeds, which agree on almost nothing.

Every successful parse returns a timezone-aware :class:`datetime` in UTC.  A
naive timestamp is read as UTC, which is what the RSS and Atom specs say to do
with a missing zone, and unparseable input returns ``None`` rather than raising.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

__all__ = ["parse_date"]

# W3CDTF/RFC3339 with the sloppiness real feeds ship: a space instead of "T",
# a lowercase "z", fractional seconds, or a missing zone entirely.
_ISO_RE = re.compile(
    r"""
    ^\s*
    (?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})
    (?:[Tt ](?P<hour>\d{2}):(?P<minute>\d{2})
        (?::(?P<second>\d{2})(?:\.(?P<fraction>\d+))?)?
        \s*(?P<zone>[Zz]|[+-]\d{2}:?\d{2})?
    )?
    \s*$
    """,
    re.VERBOSE,
)

# ``email.utils`` treats every unknown alphabetic zone as UTC, which silently
# shifts Asian feeds by nine hours.  Only unambiguous abbreviations are listed:
# CST and IST name more than one zone, so they stay unknown on purpose.
_ALPHA_ZONES: dict[str, str] = {
    "JST": "+0900", "KST": "+0900", "HKT": "+0800", "SGT": "+0800",
    "AEST": "+1000", "AEDT": "+1100", "NZST": "+1200",
    "CET": "+0100", "CEST": "+0200", "BST": "+0100", "EET": "+0200",
    "EEST": "+0300", "MSK": "+0300",
    "EST": "-0500", "EDT": "-0400", "CDT": "-0500",
    "MST": "-0700", "MDT": "-0600", "PST": "-0800", "PDT": "-0700",
}

_ALPHA_ZONE_RE = re.compile(r"\s(?P<zone>[A-Z]{3,4})\s*$")

_ASCTIME_FORMATS = (
    "%a %b %d %H:%M:%S %Y",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%d %b %Y %H:%M:%S",
    "%b %d, %Y %H:%M %p",
)


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _zone(raw: str | None) -> timezone | None:
    if raw is None:
        return None
    if raw in {"Z", "z"}:
        return timezone.utc
    sign = -1 if raw[0] == "-" else 1
    digits = raw[1:].replace(":", "")
    return timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:4])))


def _from_iso(value: str) -> datetime | None:
    match = _ISO_RE.match(value)
    if match is None:
        return None
    parts = match.groupdict()
    fraction = parts["fraction"] or "0"
    try:
        return datetime(
            int(parts["year"]),
            int(parts["month"]),
            int(parts["day"]),
            int(parts["hour"] or 0),
            int(parts["minute"] or 0),
            int(parts["second"] or 0),
            int(float(f"0.{fraction}") * 1_000_000),
            tzinfo=_zone(parts["zone"]) or timezone.utc,
        )
    except ValueError:
        return None


def parse_date(value: str | None) -> datetime | None:
    """Parse a feed timestamp, or return ``None``.

    Tries RFC 3339 first because Atom and Dublin Core dominate, then RFC 2822
    for RSS ``pubDate``, then a short list of formats seen in the wild.
    """
    if not value:
        return None
    text = value.strip()
    if not text:
        return None

    parsed = _from_iso(text)
    if parsed is not None:
        return _to_utc(parsed)

    match = _ALPHA_ZONE_RE.search(text)
    if match is not None and match["zone"] in _ALPHA_ZONES:
        text = text[: match.start()] + " " + _ALPHA_ZONES[match["zone"]]

    try:
        return _to_utc(parsedate_to_datetime(text))
    except (TypeError, ValueError):
        pass

    for pattern in _ASCTIME_FORMATS:
        try:
            return _to_utc(datetime.strptime(text, pattern))
        except ValueError:
            continue
    return None
