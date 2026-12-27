"""Policy headlines that are never news for a family or an institution.

The model is told to skip these and still lets some through, so the headline is checked in code.
Kept narrow on purpose: a missed story costs more than a dull one.
"""
import re

_PATTERNS = [
    # one-place building work
    r"\b(\d|two|four|six|eight)[- ]?lan(e|ed|ing)\b",
    r"\bapproves?\b.*\b(railway|rail|metro) lines?\b",
    r"\b(facility|laboratory|lab|centre|center|zone)\b.*\b(opened|opens|inaugurated|to be established)\b",
    # progress reports and milestones
    r"\b(shows?|records?|registers?|reports?)\b.*\bgrowth in\b",
    r"\bperformance\b.*\bupdates?\b",
    r"\bcross(es|ed)\b.*\b(households|beneficiaries|transfers|mark|milestone)\b",
    r"\bbulletin\b",
    # training and events
    r"\b(bodies|officials|officers|staff)\b.*\btrained\b",
    r"\b(capacity[- ]building|workshop|awareness|conclave|exhibition)\b",
    r"\bweather alerts?\b",
]
_NOT_NEWS = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE)


def not_news(headline: str) -> bool:
    return bool(_NOT_NEWS.search(headline or ""))
