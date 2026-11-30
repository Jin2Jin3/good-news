"""
fetch_news.py - collects positive news headlines from RSS feeds and saves news.json.

Run it with: python fetch_news.py
It only uses Python's built-in tools, so nothing to install.
It saves headline + link + source only (no article text).
"""

import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

SOURCES = [
    {"name": "Good News Network", "url": "https://www.goodnewsnetwork.org/feed/", "kind": "positive"},
    {"name": "Reasons to be Cheerful", "url": "https://reasonstobecheerful.world/feed/", "kind": "positive"},
    {"name": "The Optimist Daily", "url": "https://www.optimistdaily.com/feed/", "kind": "positive"},
    {"name": "Sunny Skyz", "url": "https://feeds.feedburner.com/SunnySkyz", "kind": "positive"},
    {"name": "The Good News Movement", "url": "https://www.thegoodnewsmovement.com/feed/", "kind": "positive"},
    {"name": "Good Good Good", "url": "https://www.goodgoodgood.co/articles/rss.xml", "kind": "positive"},
    {"name": "Fix The News", "url": "https://fixthenews.com/feed", "kind": "positive"},
    {"name": "BBC News", "url": "https://feeds.bbci.co.uk/news/rss.xml", "kind": "general"},
    {"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "kind": "general"},
    {"name": "PBS NewsHour", "url": "https://www.pbs.org/newshour/feeds/rss/headlines", "kind": "general"},
    {"name": "BBC Science", "url": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "kind": "general"},
    {"name": "BBC Health", "url": "https://feeds.bbci.co.uk/news/health/rss.xml", "kind": "general"},
    {"name": "NPR", "url": "https://feeds.npr.org/1001/rss.xml", "kind": "general"},
    {"name": "Nice News", "url": "https://nicenews.com/feed/", "kind": "general"},
    {"name": "Smithsonian", "url": "https://www.smithsonianmag.com/rss/latest_articles/", "kind": "general"},
    {"name": "ScienceDaily", "url": "https://www.sciencedaily.com/rss/top/science.xml", "kind": "general"},
]

MAX_AGE_DAYS = 7
MAX_PER_SOURCE = 15
MAX_TOTAL = 80
OUTPUT_FILE = "news.json"

POSITIVE_STEMS = [
    "breakthrough", "celebrat", "rescu", "recover", "reunit", "volunteer",
    "donat", "charit", "kindness", "generous", "inspir", "hopeful",
    "milestone", "achiev", "triumph", "thriv", "flourish",
    "restor", "reforest", "reviv", "innovat", "discover", "invent",
    "renewable", "reopen", "grateful", "gratitude", "heroic",
    "improv", "cleanup", "pioneer",
]

POSITIVE_WORDS = [
    "win", "wins", "won", "winning", "victory", "victories", "cure", "cures", "cured", "saved",
    "saves", "hero", "heroes", "joy", "happy", "happiest", "smile",
    "smiles", "proud", "award", "awarded", "honored", "honoured", "peace",
    "ceasefire", "healed", "healing", "solar",
    "boost", "boosts", "cheer", "friendship", "thanks",
    "thank", "puppy", "puppies", "kitten", "kittens", "record-breaking",
    "first-ever", "affordable", "cleaner", "greener", "healthier",
    "wedding", "reunion", "graduation", "graduations", "hope", "born",
    "cheaper", "bravery",
]

NEGATIVE_STEMS = ["massacre", "tortur", "kidnap", "evacuat", "terror", "tragic", "tragedy", "disaster"]
NEGATIVE_WORDS = [
    "kill", "kills", "killed", "murder", "murdered", "shooting", "shot",
    "stabbing", "attack", "attacks", "bomb", "bombing", "war", "airstrike",
    "crash", "crisis", "scandal", "arrest", "arrested", "charged", "indicted",
    "convicted", "lawsuit", "sues", "collapse", "explosion", "fire",
    "wildfire", "threat", "threatens", "warns", "fears", "layoffs",
    "recession", "hostage", "hostages", "assault", "flood", "floods",
    "earthquake", "hurricane", "storm", "missing", "body", "shutdown",
    "bars",
]

REVERSIBLE_WORDS = [
    "dead", "death", "deaths", "dies", "died", "victim", "victims",
    "injured", "injury", "injuries", "outbreak", "famine", "scam", "fraud",
    "abuse", "trafficking", "cancer", "toll", "crime", "poverty", "pollution",
]

REVERSAL_WORDS = [
    "fall", "falls", "fell", "drop", "drops", "dropped", "decline", "declines",
    "declined", "lowest", "low", "cut", "cuts", "reduced", "reduce", "down",
    "ends", "ended", "stops", "stopped", "survive", "survives", "survived",
    "beats", "beat", "defeat", "defeats", "eradicated", "eliminated",
]

# Headlines with these terms are skipped for every source, even positive ones.
POLITICAL_WORDS = [
    "maga", "make america great again", "far-right", "far right", "hard-right",
    "hard right", "alt-right", "right-wing", "right wing", "right-winger",
    "right-wingers", "ultraconservative", "ultra-conservative",
    "republican", "republicans", "gop",
]

# "volunteer" doesn't count as good news next to one of these.
DISPUTE_WORDS = ["row", "closure", "closures"]

# "cancer" is fine next to one of these.
CANCER_HOPE_WORDS = [
    "could help", "blood test", "blood tests", "donates", "donate", "donation",
    "celebrates", "reunited", "cancer free", "cancer-free",
]

# These are fine in a rescue story, as long as nobody died.
SOFT_WORDS = {"fire", "missing", "flood", "floods", "injured", "injury", "injuries"}
RESCUE_WORDS = [
    "rescue", "rescued", "rescues", "rescuing", "reunited", "reunites", "saved",
    "saves", "saving", "hero", "heroes", "honored", "honoured", "survives", "survived",
]
DEATH_WORDS = [
    "dead", "death", "deaths", "dies", "died", "die", "killed", "kills", "deadly",
    "fatal", "fatally", "victim", "victims", "fallen", "late", "remembered", "memorial",
]

# A bravery story may mention a shooting, unless it also has one of these
# signs that the shooting was severe.
BRAVERY_WORDS = ["bravery", "brave", "hero", "heroes", "heroic", "heroism"]
SEVERE_WORDS = ["mass", "deadly", "fatal", "fatally", "school", "critical", "critically", "bondi"]


def _make_pattern(stems, words):
    parts = [r"\b" + re.escape(s) + r"\w*" for s in stems]
    # The last part stops "won" from matching "won't".
    parts += [r"\b" + re.escape(w) + r"\b(?!['\u2019]t\b)" for w in words]
    return re.compile("|".join(parts), re.IGNORECASE)


POSITIVE_RE = _make_pattern(POSITIVE_STEMS, POSITIVE_WORDS)
NEGATIVE_RE = _make_pattern(NEGATIVE_STEMS, NEGATIVE_WORDS)
REVERSIBLE_RE = _make_pattern([], REVERSIBLE_WORDS)
REVERSAL_RE = _make_pattern([], REVERSAL_WORDS)
POLITICAL_RE = _make_pattern([], POLITICAL_WORDS)
DISPUTE_RE = _make_pattern([], DISPUTE_WORDS)
CANCER_HOPE_RE = _make_pattern([], CANCER_HOPE_WORDS)
RESCUE_RE = _make_pattern([], RESCUE_WORDS)
DEATH_RE = _make_pattern([], DEATH_WORDS)
WORLD_WAR_RE = re.compile(r"\b(world war (ii|i|2|1|two|one)|wwii)\b", re.IGNORECASE)
BRAVERY_RE = _make_pattern([], BRAVERY_WORDS)
SEVERE_RE = _make_pattern([], SEVERE_WORDS)


def is_rescue(title):
    """True if a headline is about a rescue or a hero, with no deaths."""
    return bool(RESCUE_RE.search(title)) and not DEATH_RE.search(title)


def is_positive(title):
    """True if a headline looks like good news."""
    title = WORLD_WAR_RE.sub(" ", title)      # veterans, not the war itself
    rescue = is_rescue(title)
    negative = {m.lower() for m in NEGATIVE_RE.findall(title)}
    if rescue:
        negative -= SOFT_WORDS
    if negative:
        mild_shooting = negative <= {"shooting", "shot"} and not (
            SEVERE_RE.search(title) or REVERSIBLE_RE.search(title))
        return bool(mild_shooting and BRAVERY_RE.search(title))
    reversible = {m.lower() for m in REVERSIBLE_RE.findall(title)}
    if rescue:
        reversible -= SOFT_WORDS
    if reversible:
        if reversible == {"cancer"} and CANCER_HOPE_RE.search(title):
            return True
        return bool(REVERSAL_RE.search(title))
    matches = [m.lower() for m in POSITIVE_RE.findall(title)]
    if DISPUTE_RE.search(title):
        matches = [m for m in matches if not m.startswith("volunteer")]
    return bool(matches)


ATOM = "{http://www.w3.org/2005/Atom}"


def fetch(url):
    """Download a feed. Returns bytes, or None if it fails."""
    request = urllib.request.Request(url, headers={"User-Agent": "GoodNewsDaily/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.read()
    except Exception as error:
        print(f"  could not fetch {url}: {error}")
        return None


def parse_date(text):
    """Turn a feed date into a datetime, or None if it can't be read."""
    if not text:
        return None
    try:
        date = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            date = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date


def child_text(element, *names):
    for name in names:
        found = element.find(name)
        if found is not None and found.text:
            return found.text.strip()
    return ""


def read_feed(data):
    """Return a list of (title, link, date) from an RSS or Atom feed."""
    root = ET.fromstring(data)
    stories = []

    for item in root.iter("item"):
        title = child_text(item, "title")
        link = child_text(item, "link")
        date = parse_date(child_text(item, "pubDate"))
        stories.append((title, link, date))

    for entry in root.iter(ATOM + "entry"):
        title = child_text(entry, ATOM + "title")
        link_tag = entry.find(ATOM + "link")
        link = link_tag.get("href", "") if link_tag is not None else ""
        date = parse_date(child_text(entry, ATOM + "published", ATOM + "updated"))
        stories.append((title, link, date))

    return stories


def normalize(title):
    """Lowercase letters/numbers only, used to spot duplicates."""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def main():
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    seen = set()
    results = []

    for source in SOURCES:
        print(f"Reading {source['name']}...")
        data = fetch(source["url"])
        if data is None:
            continue
        try:
            stories = read_feed(data)
        except ET.ParseError:
            print("  feed could not be read, skipping")
            continue

        kept = 0
        for title, link, date in stories:
            title = html.unescape(title)
            if not title or not link.startswith("https://"):
                continue
            if date and date < cutoff:
                continue
            if POLITICAL_RE.search(title):
                continue
            if source["kind"] == "general" and not is_positive(title):
                continue
            key = normalize(title)
            if key in seen:
                continue
            seen.add(key)
            results.append({
                "title": title,
                "link": link,
                "source": source["name"],
                "published": date.isoformat() if date else None,
            })
            kept += 1
            if kept >= MAX_PER_SOURCE:
                break
        print(f"  kept {kept} stories")

    results.sort(key=lambda s: s["published"] or "", reverse=True)
    results = results[:MAX_TOTAL]

    output = {"updated": datetime.now(timezone.utc).isoformat(), "stories": results}
    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)
    print(f"Saved {len(results)} stories to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
