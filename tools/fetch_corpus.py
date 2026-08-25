"""Fetch the real feeds this parser has to handle and freeze them as fixtures.

Run once, on purpose.  Everything afterwards runs offline against the frozen
copies, so a test failure always means the parser changed, never that a
publisher did.

    python tools/fetch_corpus.py            # fetch every URL in feed-urls.txt
    python tools/fetch_corpus.py --only nhk # fetch a subset
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URLS = Path(__file__).resolve().parent / "feed-urls.txt"
CORPUS = ROOT / "tests" / "corpus"
USER_AGENT = "syndikit-corpus/0.1 (+https://github.com/daaquan/syndikit)"
TIMEOUT = 20
MAX_BYTES = 8 << 20


def slug(url: str) -> str:
    """A stable, filesystem-safe name; the hash keeps near-identical URLs apart."""
    cleaned = re.sub(r"^https?://", "", url)
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", cleaned).strip("-").lower()[:60]
    return f"{cleaned}-{hashlib.sha256(url.encode()).hexdigest()[:8]}"


def fetch(url: str) -> dict[str, object]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read(MAX_BYTES)
            headers = {k.lower(): v for k, v in response.headers.items()}
            status = response.status
    except urllib.error.HTTPError as error:
        body, headers, status = error.read(MAX_BYTES), dict(error.headers), error.code
    except Exception as error:
        return {"url": url, "error": f"{type(error).__name__}: {error}"}

    # Stored gzipped: the fixtures are ~5x smaller and byte-identical once read.
    name = f"{slug(url)}.xml.gz"
    (CORPUS / name).write_bytes(gzip.compress(body, 9, mtime=0))
    return {
        "url": url,
        "file": name,
        "status": status,
        "content_type": headers.get("content-type"),
        "etag": headers.get("etag"),
        "last_modified": headers.get("last-modified"),
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "elapsed_s": round(time.monotonic() - started, 2),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", help="substring filter on the URL")
    args = parser.parse_args()

    CORPUS.mkdir(parents=True, exist_ok=True)
    urls = [
        line.strip()
        for line in URLS.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if args.only:
        urls = [u for u in urls if args.only in u]

    index_path = CORPUS / "index.json"
    index: dict[str, dict[str, object]] = {}
    if index_path.exists():
        index = {entry["url"]: entry for entry in json.loads(index_path.read_text())}

    for number, url in enumerate(urls, start=1):
        entry = fetch(url)
        index[url] = entry
        state = entry.get("error") or f"{entry.get('status')} {entry.get('bytes')}B"
        print(f"[{number:>2}/{len(urls)}] {state:<28} {url}", flush=True)

    ordered = [index[url] for url in sorted(index)]
    index_path.write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n")
    failed = [e for e in ordered if e.get("error") or e.get("status") != 200]
    print(f"\n{len(ordered) - len(failed)}/{len(ordered)} usable, {len(failed)} failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
