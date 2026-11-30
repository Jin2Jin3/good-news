"""
fetch_local.py - collects positive STATE news and saves local.json.

Run it with:  python fetch_local.py
It reuses the positive filter from fetch_news.py (keep both files together).
Only headline + link + source are saved.
"""

import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from fetch_news import (
    POLITICAL_RE, fetch, is_positive, is_rescue, normalize, parse_date, read_feed,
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
MAX_AGE_DAYS = 14            # longer than fetch_news.py so small states have stories
PAUSE_SECONDS = 1.5          # wait between requests to be polite
MAX_TRIES = 3                # tries per state before giving up
RETRY_SECONDS = 5            # wait before trying again
OUTPUT_FILE = "local.json"

# Words added to the search so the results lean positive.
# The filters still check every headline afterwards. Don't add "-word"
# exclusions here: Google then ignores the date limit and returns old stories.
LEAN_POSITIVE = (
    "(celebrates OR volunteers OR donates OR donation OR rescued OR reunited "
    "OR honored OR milestone OR charity OR kindness OR graduates OR reopens "
    "OR fundraiser OR hero)"
)

# These show up in sports, election and lottery headlines, or describe bad
# weather, so they don't count as good news for state stories.
WEAK_RE = re.compile(
    r"\b(win|wins|won|winning|victory|victories|record-breaking|affordable"
    r"|innovat\w*|awarded)\b", re.IGNORECASE)

# "charity" only counts as good news when someone is giving something.
CHARITY_WORD_RE = re.compile(r"\bcharit\w*", re.IGNORECASE)
GIVING_RE = re.compile(
    r"\b(raises?|raised|raising|donat\w*|gives?|gave|giving|drive|race|ride|concert"
    r"|show|bikes?|tradition|campaign|fundrais\w*|hosts event|tournament|recognized|trees|toys|food)\b",
    re.IGNORECASE)

SPORTS_RE = re.compile(
    r"\b(football|basketball|volleyball|softball|baseball|soccer|hockey|lacrosse"
    r"|wrestling|wrestlers?|swimmers?|ncaa|nfl|nba|wnba|mlb|nhl|nwsl|mls|fbs|fcs"
    r"|cfp|acc|sec|wbb|mbb|ap poll|top 25|big ten|big 12|mountain west|heisman"
    r"|quarterbacks?|qb|linebackers?|touchdowns?|playoffs?|coach|coaches|bowl"
    r"|athletes?|athletics|tournament|championships?|halftime|rivalry|rivals?"
    r"|recruits?|recruiting|roster|overtime|buzzer-beater|senior day"
    r"|all-american|predictions?|odds|vs|vols|tennessee volunteers"
    r"|injury update|xc|national title!?|sun belt|cusa|celebrates a point|hero ball|unsung hero|receiver|running back|kicker|td|dt|ot|triple-ot|routs"
    r"|senior night|locker room|athletic director|edges|charity stripe|sweeping"
    r"|out for (the )?season|superfan|win over|game win|blue devils|utes"
    r"|[a-z]+-[a-z]+ game|milestone\W? game|semifinals?|penalty[- ]kick|world series|speedway|red bull|hall of fame"
    r"|buckeyes|huskers|hawkeyes|badgers|gamecocks?|longhorns|razorbacks"
    r"|wolverines|sooners|crimson tide|bulldogs|bobcats|grizzlies"
    r"|no\. ?\d+ (?=[A-Z]))\b"
    r"|(?<![\d-])\d{1,3}-\d{1,3}(?![\d-])",       # scores like 26-10
    re.IGNORECASE)
SPORTS_SOURCE_RE = re.compile(
    r"sport|espn|athletic|247|\bon3\b|barstool|rivals|bleacher|ncaa|conference\b",
    re.IGNORECASE)

ELECTION_RE = re.compile(
    r"\b(elections?|elected|reelected|re-elected|electoral|recounts?|runoffs?"
    r"|ballots?|midterms?|primary|voters?|votes?|voting|candidates?|senate"
    r"|senators?|house (seat|district|majority|race)|congress|congressional"
    r"|congressman|congresswoman|democrats?|democratic|dems?|dfl|trifecta"
    r"|straw poll)\b", re.IGNORECASE)

# Politicians of any party.
POLITICIAN_RE = re.compile(
    r"\b(governors?|gov|lt|sen|rep|reps|attorney general|ag|lawmakers?|legislators?"
    r"|legislature|treasurer|governor-elect|trump|president|presidential|speaker"
    r"|mayor|newsom|evers|hoyer|morrisey|pillen|dewine|desantis|whitmer"
    r"|pritzker|hochul|noem|stein celebrates|against campaign|wins .* seat)\b",
    re.IGNORECASE)
POLITICIAN_SOURCE_RE = re.compile(
    r"senate\.gov|senator|representative|governor|house\.gov|gregabbott"
    r"|americans for prosperity", re.IGNORECASE)

# Too grim, or a dispute or opinion piece, even with a positive word in it.
GRIM_RE = re.compile(
    r"\b(sentenced|deplorable|horrific|squalid|filthy|abuse|abused|cruelty"
    r"|buried alive|guilty|trials?|lawsuits?|suit|sued|prosecut\w*|neglect\w*"
    r"|dog-?fighting|crash\w*|shortages?|rejects?|audits?|auditors?"
    r"|mismanaged|banned|casualties|protesters?|livestock kept|opinion"
    r"|commentary|letters?|decline|losses|storms?|power (outages?|restored)"
    r"|prisoners?|pileup|overturns?|plows|bullet|demonize|underperformance|protests?|ice (tip|custody|detention|agents?|raids?|arrests?)|fell by|epstein|strikes down|rent|rents|debate"
    r"|disputes?|appeals court|inhumane|explosives|backlog"
    r"|deficit|defunct|abandoned in|are abandoned|populism|approval process"
    r"|permitting|rewards perk|atmospheric river|mysterious donation|how to vet)\b", re.IGNORECASE)

# Fine in a rescue story, as long as nobody died.
SOFT_GRIM_RE = re.compile(r"\b(flood\w*|drown\w*)\b", re.IGNORECASE)

# Sports words that are fine in a charity story.
SOFT_SPORTS = {"bowl", "hockey", "hall of fame", "tournament", "speedway"}
CHARITY_RE = re.compile(
    r"\b(charity|benefit|blood donation|food bank|food drive|toys for tots"
    r"|donation night|frozen turkeys?)\b", re.IGNORECASE)

# Phrases that contain a state's name but aren't about that state.
NOT_THE_STATE = {
    "Delaware": r"Delaware (County|River|Valley|crossings?)",
    "Georgia": r"(Georgia('s|\u2019s)? Tbilisi|Tbilisi,? Georgia|Republic of Georgia)",
    "Idaho": r"Idaho Springs",
    "Indiana": r"Indiana (County|Borough|, Pa)",
    "Iowa": r"Iowa Park",
    "Kansas": r"(Kansas City|Arkansas)",
    "Michigan": r"(Lake Michigan|Michigan (Avenue|Ave|City))",
    "Mississippi": r"(Mississippi (River|Mills)|on the Mississippi)",
    "Missouri": r"Missouri (River|City)",
    "Nevada": r"(Sierra Nevada|Nevada County|Nevada City)",
    "New Mexico": r"New Mexico, Mexico",
    "New York": r"New York (Times|Post)",
    "Ohio": r"Ohio (River|Valley)",
    "Oregon": r"Oregon (City, |Trail|, Ohio)",
    "Virginia": r"West Virginia",
    "Wyoming": r"Wyoming (County|Valley)",
}
# "Washington" alone usually means the capital or a person.
WASHINGTON_RE = re.compile(
    r"\b(Washington state|Washingtonians?|(western|eastern|central|southwest"
    r"|northwest|southeast) Washington)\b", re.IGNORECASE)


def feed_url(state):
    name = f'intitle:"{state}"'
    if state == "Washington":
        name = ('(intitle:"Washington state" OR intitle:"western Washington" '
                'OR intitle:"eastern Washington" OR intitle:"central Washington")')
    words = LEAN_POSITIVE
    if state == "Tennessee":     # "Volunteers" is its university's team
        words = words.replace("volunteers OR ", "")
    query = f"{name} {words} when:{MAX_AGE_DAYS}d"
    return ("https://news.google.com/rss/search?q=" + urllib.parse.quote_plus(query)
            + "&hl=en-US&gl=US&ceid=US:en")


def split_source(title):
    """Google News titles look like 'Headline - Source Name'."""
    if " - " in title:
        headline, source = title.rsplit(" - ", 1)
        return headline.strip(), source.strip()
    return title, "Google News"


def is_about(state, title):
    """True if the headline names this state, not just a similar place."""
    if state == "Washington":
        return bool(WASHINGTON_RE.search(title)) and "Camp Washington" not in title
    # Skip street names such as "Vermont Ave".
    title = re.sub(re.escape(state) + r" (Ave|Avenue|Street|St|Blvd|Village)\b", " ",
                   title, flags=re.IGNORECASE)
    if state in NOT_THE_STATE:
        title = re.sub(NOT_THE_STATE[state], " ", title, flags=re.IGNORECASE)
    return bool(re.search(r"\b" + re.escape(state) + r"(ns?|ans?)?\b", title, re.IGNORECASE))


def mostly_english(title):
    """False for headlines written mainly in another alphabet."""
    letters = [c for c in title if c.isalpha()]
    return sum(c.isascii() for c in letters) >= 0.7 * len(letters)


def is_state_story(state, title, source):
    """True if a headline is good news about this state."""
    if POLITICAL_RE.search(title) or ELECTION_RE.search(title):
        return False
    sports = {m.group(0).lower() for m in SPORTS_RE.finditer(title)}
    if CHARITY_RE.search(title):
        sports -= SOFT_SPORTS
    if sports or SPORTS_SOURCE_RE.search(source):
        return False
    if POLITICIAN_RE.search(title) or POLITICIAN_SOURCE_RE.search(source):
        return False
    if GRIM_RE.search(title):
        return False
    if SOFT_GRIM_RE.search(title) and not is_rescue(title):
        return False
    if not mostly_english(title):
        return False
    strong = WEAK_RE.sub(" ", title)
    if not GIVING_RE.search(title):
        strong = CHARITY_WORD_RE.sub(" ", strong)
    return is_about(state, title) and is_positive(strong)


# Words too common in these headlines to help spot repeats.
COMMON_WORDS = set(
    "the and for from with that this into over after before near their his her "
    "its has have was are will been new how who what when where they you your "
    "abc news video watch photos celebrate celebrates honored north south east "
    "west northern southern eastern western northwest northeast southwest "
    "southeast central between saturday small business injured injury".split())
SAME_WORDS = {"soybe": "silo", "grain": "silo", "bin": "silo"}
REOPEN_WORDS = set("reope years year week frida monda nov dec ameri".split())
RARE_LIMIT = 6               # a word used in this many states or fewer is rare


def key_words(title, state):
    """The distinctive words of a headline, shortened so rescue = rescued."""
    skip = COMMON_WORDS | set(state.lower().split())
    words = re.findall(r"[a-z0-9]+", title.lower().replace("\u2019", "'").replace("'s", ""))
    return {SAME_WORDS.get(w[:5], w[:5]) for w in words if len(w) > 2 and w not in skip}


def is_repeat(words, earlier, rare):
    """True if a headline tells the same story as an earlier one.

    That means sharing most of its words, or three words of which two are rare.
    """
    for other in earlier:
        shared = words & other
        if "reope" in shared and shared - REOPEN_WORDS:      # the same place reopening
            return True
        if len(shared) >= 3 and (
                len(shared) >= 0.6 * min(len(words), len(other)) or len(shared & rare) >= 2):
            return True
    return False


def rare_words(stories_by_state):
    """Words that appear in the headlines of only a few states."""
    states_using = {}
    for state, stories in stories_by_state.items():
        for story in stories:
            for word in key_words(story["title"], state):
                states_using.setdefault(word, set()).add(state)
    return {word for word, states in states_using.items() if len(states) <= RARE_LIMIT}


def remove_repeats(state, stories, rare):
    """Keep the first headline of each story."""
    kept, groups = [], []
    for story in stories:
        words = key_words(story["title"], state)
        group = next((g for g in groups if is_repeat(words, g, rare)), None)
        if group is None:
            groups.append([words])
            kept.append(story)
        else:
            group.append(words)
    return kept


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


def still_good(state, story, cutoff):
    """True if a story from the last run is recent and passes the filters."""
    date = parse_date(story["published"])
    if date is None or date < cutoff:
        return False
    return is_state_story(state, story["title"], story["source"])


def main():
    previous = load_previous()
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    found = {}
    for state in STATES:
        print(f"Reading {state}...")
        items = read_state(state)
        if items is None:
            stories = [s for s in previous.get(state, []) if still_good(state, s, cutoff)]
            print("  feed failed, keeping stories from the last run")
        else:
            stories = []
            seen = set()
            for raw_title, link, date in items:
                title, source = split_source(raw_title)
                if not title or not link.startswith("https://"):
                    continue
                if date and date < cutoff:
                    continue
                if not is_state_story(state, title, source):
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
        found[state] = stories
        print(f"  found {len(stories)} stories")
        time.sleep(PAUSE_SECONDS)

    rare = rare_words(found)
    result = {}
    for state, stories in found.items():
        stories = remove_repeats(state, stories, rare)[:MAX_PER_STATE]
        stories.sort(key=lambda s: s["published"] or "", reverse=True)
        result[state] = stories
        print(f"{state}: kept {len(stories)} stories")

    output = {"updated": datetime.now(timezone.utc).isoformat(), "states": result}
    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)
    print(f"Saved {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
