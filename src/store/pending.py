"""Retry queue: whatever could not be processed waits here for the next run.

Without this, a 503 loses the story, because by the next run the feed item is
older than the freshness window. The file is committed with the run log.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

PATH = os.path.join("data", "pending.json")
TTL_HOURS = {"news": 36, "policy": 96, "desk": 48}
MAX_ATTEMPTS = 8
MAX_QUEUE = 150
RECENT_HOURS = 72
_STOP = set("the a an to of in on for and your you new is as by with may now are how rs from at".split())


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _age_hours(stamp: str) -> float:
    return (_now() - datetime.fromisoformat(stamp)).total_seconds() / 3600


def load(path: str = PATH) -> dict:
    state = {"news": [], "policy": [], "desk": [], "recent_titles": [], "edition": {}}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                state.update(json.load(f))
        except Exception as e:
            print(f"::warning::Could not read {path}: {e}")
    for kind, ttl in TTL_HOURS.items():
        state[kind] = [i for i in state[kind] if _age_hours(i["queued_at"]) < ttl]
    state["recent_titles"] = [r for r in state["recent_titles"] if _age_hours(r["at"]) < RECENT_HOURS]
    return state


def _key(item: dict) -> str:
    return (item.get("url", "") + item.get("title", "")).lower().strip()


def merge(queued: list, fresh: list) -> list:
    """Queued items first (they have waited longest), then fresh ones, no repeats."""
    seen, out = set(), []
    for item in queued + fresh:
        if _key(item) not in seen:
            seen.add(_key(item))
            out.append(item)
    return out


def to_queue(items: list, attempted: bool) -> list:
    out = []
    for item in items:
        entry = {k: v for k, v in item.items() if not k.startswith("_") and k != "published"}
        entry.setdefault("queued_at", _now().isoformat())
        entry["attempts"] = entry.get("attempts", 0) + (1 if attempted else 0)
        if entry["attempts"] < MAX_ATTEMPTS:
            out.append(entry)
        else:
            print(f"::warning::Dropping after {MAX_ATTEMPTS} attempts: {entry.get('title', '')[:100]}")
    return out[:MAX_QUEUE]


def _words(title: str) -> set:
    return set(re.findall(r"[a-z0-9]+", title.lower())) - _STOP


def same_story(a: str, b: str) -> bool:
    x, y = _words(a), _words(b)
    if len(x) < 4 or len(y) < 4:
        return a.strip().lower() == b.strip().lower()
    numbers_x = {w for w in x if w.isdigit()}
    numbers_y = {w for w in y if w.isdigit()}
    if numbers_x and numbers_y and not numbers_x & numbers_y:
        return False
    return len(x & y) / len(x | y) >= 0.6


# Words too common in money headlines to show that two stories are one event
_GENERIC = set("""the and for your you new how what with from are now may can will this that has have into over
under check know get its their more about after when who why to of on in at by up as is be it an or need today
online rule update government share market stock investor crore lakh guide detail key launch announce interest
rate fd day sebi rbi""".split())


def _event_words(headline: str) -> set:
    found = re.findall(r"[a-z]{2,}|\d+", headline.lower())
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in found} - _GENERIC


def same_event(a: str, b: str) -> bool:
    """Two written headlines about one happening. Different figures mean a different story."""
    x, y = _event_words(a), _event_words(b)
    numbers_x, numbers_y = {w for w in x if w.isdigit()}, {w for w in y if w.isdigit()}
    if numbers_x and numbers_y and not numbers_x & numbers_y:
        return False
    shared = len(x & y)
    return shared >= 3 and shared >= 0.4 * min(len(x), len(y))


def one_per_event(posts: list, state: dict) -> list:
    """Keep the first write-up of each event, counting the last day's headlines."""
    since = (_now() - timedelta(hours=24)).isoformat()
    known = [r["title"] for r in state["recent_titles"] if r.get("headline") and r.get("at", "") >= since]
    kept = []
    for post in posts:
        headline = post.content_en.headline
        if any(same_event(headline, k) for k in known):
            print(f"      [REPEAT] {headline[:90]}")
            continue
        kept.append(post)
        known.append(headline)
        state["recent_titles"].append({"title": headline, "at": _now().isoformat(), "headline": True})
    return kept


def drop_duplicates(items: list, recent: list) -> tuple:
    """Split into (unique, repeats) across feeds and the last three days."""
    seen = [r["title"] for r in recent]
    unique, repeats = [], []
    for item in items:
        if any(same_story(item["title"], title) for title in seen):
            repeats.append(item)
        else:
            unique.append(item)
            seen.append(item["title"])
    return unique, repeats


def remember(state: dict, items: list) -> None:
    state["recent_titles"].extend({"title": i["title"], "at": _now().isoformat()} for i in items)


def save(state: dict, path: str = PATH) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
