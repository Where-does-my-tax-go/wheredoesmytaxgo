"""Pull federal spending news from Google News RSS and save the raw articles (Task 2, Phase 1).

Writes pipeline/news_raw.json. Each run adds new articles and keeps old ones (deduped by Google's
article id), so articles that drop out of the RSS feed are not lost. Phase 2 (Gemini extraction) reads this file.

Usage:
  python3 pipeline/fetch_news.py            # fetch all queries, update news_raw.json
  python3 pipeline/fetch_news.py --days 7   # only articles from the last 7 days (default 30)
"""

import argparse
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "news_raw.json"

QUERIES = [
    '"federal government" spent million Canada',
    '"federal government" contract million Canada',
    'Ottawa federal contract awarded million',
    '"Government of Canada" invests million',
    '"Department of National Defence" contract Canada',
    '"Public Services and Procurement Canada" contract',
    'federal funding announced million Canada',
]


# Google News refuses searches (429) when they come too fast. Pause between them, wait and retry a refused one,
# then skip it: articles from the other searches are kept, and later runs look back far enough to catch up.
PAUSE_S = 5
RETRY_WAITS_S = [15, 45]


def rss_url(query, days):
    q = urllib.parse.quote(f"{query} when:{days}d")
    return f"https://news.google.com/rss/search?q={q}&hl=en-CA&gl=CA&ceid=CA:en"


def clean(text):
    """Strip HTML tags and entities from the RSS description."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def fetch(query, days):
    req = urllib.request.Request(rss_url(query, days), headers={"User-Agent": "Mozilla/5.0 (Tally news pipeline)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for item in root.iter("item"):
        source = item.find("source")
        title = item.findtext("title", "")
        outlet = source.text if source is not None else ""
        # Google appends " - Outlet" to every title; drop it so headlines are clean.
        if outlet and title.endswith(f" - {outlet}"):
            title = title[: -len(f" - {outlet}")]
        pub = item.findtext("pubDate")
        yield {
            "id": item.findtext("guid", ""),
            "title": title,
            "link": item.findtext("link", ""),
            "outlet": outlet,
            "outlet_url": source.get("url", "") if source is not None else "",
            "published": parsedate_to_datetime(pub).date().isoformat() if pub else None,
            "snippet": clean(item.findtext("description", "")),
            "query": query,
            "fetched_at": now,
        }


def fetch_with_retry(query, days):
    """All articles for one search, or None if Google News kept refusing or stayed unreachable."""
    for wait in [*RETRY_WAITS_S, None]:
        try:
            return list(fetch(query, days))
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            problem = f"HTTP {e.code}"
        except OSError as e:  # dropped connection or timeout
            problem = type(e).__name__
        if wait is not None:
            print(f"  Google News unavailable ({problem}), retrying in {wait}s")
            time.sleep(wait)
    # ::warning:: shows up as a yellow note on the GitHub Actions run, without failing it.
    print(f"::warning::Google News unavailable ({problem}), skipped search: {query}")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    args = ap.parse_args()

    articles = json.loads(OUT.read_text()) if OUT.exists() else []
    seen = {a["id"] for a in articles}
    before = len(articles)

    skipped = 0
    for i, q in enumerate(QUERIES):
        if i:
            time.sleep(PAUSE_S)
        found = fetch_with_retry(q, args.days)
        if found is None:
            skipped += 1
            continue
        got = new = 0
        for a in found:
            got += 1
            if a["id"] and a["id"] not in seen:
                seen.add(a["id"])
                articles.append(a)
                new += 1
        print(f"{got:4d} found, {new:4d} new  | {q}")

    # Every search refused: fail, so a lasting block doesn't look like a quiet news day.
    if skipped == len(QUERIES):
        raise SystemExit("Google News refused every search")

    articles.sort(key=lambda a: a["published"] or "", reverse=True)
    OUT.write_text(json.dumps(articles, indent=2, ensure_ascii=False) + "\n")
    print(f"\n{len(articles) - before} new articles, {len(articles)} total -> {OUT.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
