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
from datetime import datetime, timedelta, timezone

from fetch_news import (
    MAX_AGE_DAYS, POLITICAL_RE, fetch, is_positive, normalize, parse_date, read_feed,
)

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
MAX_TRIES = 3                # tries per state before giving up
RETRY_SECONDS = 5            # wait before trying again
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


def read_state(state):
    """Return the feed items for a state, or None if every try fails."""
    for attempt in range(MAX_TRIES):
        if attempt:
            print("  trying again...")
            time.sleep(RETRY_SECONDS)
        data = fetch(feed_url(state))
        if data is None:
            continue
        try:
            items = read_feed(data)
        except ET.ParseError:
            print("  feed could not be read")
            continue
        if items:
            return items
        print("  feed was empty")
    return None


def load_previous():
    """Return the states saved by the last run, or {} if there are none."""
    try:
        with open(OUTPUT_FILE, encoding="utf-8") as file:
            return json.load(file).get("states", {})
    except (OSError, ValueError, AttributeError):
        return {}


def still_good(story, cutoff):
    """True if a story from the last run is recent and passes the filters."""
    date = parse_date(story["published"])
    if date is None or date < cutoff:
        return False
    return is_positive(story["title"]) and not POLITICAL_RE.search(story["title"])


def main():
    previous = load_previous()
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    result = {}
    for state in STATES:
        print(f"Reading {state}...")
        items = read_state(state)
        if items is None:
            stories = [s for s in previous.get(state, []) if still_good(s, cutoff)]
            print("  feed failed, keeping stories from the last run")
        else:
            stories = []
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
