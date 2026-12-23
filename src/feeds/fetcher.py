"""Fetch and normalize RSS feed items.

Freshness rules:
  news   -> since the last run plus 30 minutes, and never less than 6 hours
            (some publishers post items late; seen items are filtered out by KV)
  policy -> last 72 hours (several government feeds give a date without a time)

Items with no readable date count as new; KV remembers them for 30 days.
"""
import html
import os
import re
from datetime import datetime, timezone, timedelta

import feedparser
import requests
import yaml
from dateutil import parser as date_parser

IST = timezone(timedelta(hours=5, minutes=30))
_LAST_RUN_PATH      = "data/last_run.txt"
_POLICY_WINDOW_HRS  = 72
_MIN_NEWS_WINDOW_HRS = 6
_BUFFER_MINUTES     = 30
_USER_AGENT         = "FYF-NewsEngine/1.0"


def load_sources(sources_path: str = "src/feeds/sources.yaml") -> list[dict]:
    with open(sources_path, encoding="utf-8") as f:
        return yaml.safe_load(f)["sources"]


def policy_freshness_cutoff() -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=_POLICY_WINDOW_HRS)


def news_freshness_cutoff() -> datetime:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=_MIN_NEWS_WINDOW_HRS)
    if os.path.exists(_LAST_RUN_PATH):
        try:
            with open(_LAST_RUN_PATH) as f:
                last = datetime.fromisoformat(f.readline().strip())
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            cutoff = min(cutoff, last - timedelta(minutes=_BUFFER_MINUTES))
        except Exception as e:
            print(f"[FEED] Could not parse last_run.txt ({e})")
    return cutoff


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()


def fetch_feed(source: dict) -> list[dict]:
    """Fetch one RSS feed and return normalized items."""
    url = source["url"]
    feed_type = source.get("feed_type", "news")
    try:
        response = requests.get(url, headers={"User-Agent": _USER_AGENT}, timeout=30)
        response.raise_for_status()
        feed = feedparser.parse(response.content)
        if not feed.entries:
            print(f"::warning::Feed returned no entries: {source['name']}")
            return []
        cutoff = policy_freshness_cutoff() if feed_type == "policy" else news_freshness_cutoff()
        exclude = [re.compile(p, re.I) for p in source.get("exclude_titles", [])]

        items = []
        for entry in feed.entries:
            title = clean_text(entry.get("title", ""))
            if not title or any(p.search(title) for p in exclude):
                continue
            published = _parse_date(entry)
            if published < cutoff:
                continue
            items.append({
                "title":     title,
                "url":       entry.get("link", ""),
                "summary":   clean_text(entry.get("summary", entry.get("description", "")))[:500],
                "body":      clean_text(entry.get("summary", entry.get("description", "")))[:3500],
                "source":    source["name"],
                "published": published,
                "feed_type": feed_type,
            })
        return items

    except Exception as e:
        print(f"::warning::Failed to fetch {source['name']}: {e}")
        return []


def fetch_all_feeds(sources_path: str = "src/feeds/sources.yaml") -> tuple[list[dict], list[dict]]:
    """Fetch all sources and return (news_items, policy_items) separately."""
    news_items: list[dict] = []
    policy_items: list[dict] = []
    for source in load_sources(sources_path):
        items = fetch_feed(source)
        feed_type = source.get("feed_type", "news")
        print(f"[FEED] {source['name']} ({feed_type}): {len(items)} items")
        (policy_items if feed_type == "policy" else news_items).extend(items)
    print(f"[FEED] Total: {len(news_items)} news, {len(policy_items)} policy items")
    return news_items, policy_items


def _parse_date(entry) -> datetime:
    if getattr(entry, "published_parsed", None):
        return datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
    raw = entry.get("published", "")
    if raw:
        try:
            # SEBI writes "22 Dec, 2026 +0530"; RBI omits the zone (it means IST)
            parsed = date_parser.parse(raw.replace(",", " "), fuzzy=True)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=IST)
            if parsed.hour == 0 and parsed.minute == 0:
                parsed = parsed.replace(hour=23, minute=59)  # date only
            return parsed.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return datetime.now(timezone.utc)
