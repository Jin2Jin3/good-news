"""
fetch_local.py - collects positive STATE news and saves local.json.

Run it with:  python fetch_local.py
It reuses the positive filter from fetch_news.py (keep both files together).
Only headline + link + source are saved.
"""

import json
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from fetch_news import POLITICAL_RE, fetch, is_positive, normalize, read_feed

STATES = [
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
    "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho",
    "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana",
    "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
    "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada",
    "New Hampshire", "New Jersey", "New Mexico", "New York",
    "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon",
    "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota",
    "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington",
    "West Virginia", "Wisconsin", "Wyoming",
]

MAX_PER_STATE = 10
PAUSE_SECONDS = 1.5          # wait between requests to be polite
OUTPUT_FILE = "local.json"

# Words added to the search so the results lean positive.
# The positive filter still checks every headline afterwards.
LEAN_POSITIVE = (
    "(celebrate OR volunteers OR donates OR rescued OR reunited OR wins "
    "OR breakthrough OR \"grand opening\" OR community OR honored OR record)"
)


def feed_url(state):
    query = f'"{state}" {LEAN_POSITIVE} when:7d'
    return ("https://news.google.com/rss/search?q=" + urllib.parse.quote_plus(query)
            + "&hl=en-US&gl=US&ceid=US:en")


def split_source(title):
    """Google News titles look like 'Headline - Source Name'."""
    if " - " in title:
        headline, source = title.rsplit(" - ", 1)
        return headline.strip(), source.strip()
    return title, "Google News"


def main():
    result = {}
    for state in STATES:
        print(f"Reading {state}...")
        data = fetch(feed_url(state))
        stories = []
        if data is not None:
            try:
                items = read_feed(data)
            except ET.ParseError:
                items = []
            seen = set()
            for raw_title, link, date in items:
                title, source = split_source(raw_title)
                if not title or not link.startswith("https://"):
                    continue
                if POLITICAL_RE.search(title) or not is_positive(title):
                    continue
                key = normalize(title)
                if key in seen:
                    continue
                seen.add(key)
                stories.append({
                    "title": title,
                    "link": link,
                    "source": source,
                    "published": date.isoformat() if date else None,
                })
                if len(stories) >= MAX_PER_STATE:
                    break
        stories.sort(key=lambda s: s["published"] or "", reverse=True)
        result[state] = stories
        print(f"  kept {len(stories)} stories")
        time.sleep(PAUSE_SECONDS)

    output = {"updated": datetime.now(timezone.utc).isoformat(), "states": result}
    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)
    print(f"Saved {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
