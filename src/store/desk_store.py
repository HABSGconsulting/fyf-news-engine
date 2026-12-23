"""Distributor notes go to Cloudflare KV, never into the site's public repository.

The news site reads them through a Pages Function that checks the distributor sign-in.
Uses the same namespace as the de-duplication hashes, under the "desk:" prefix.
"""
import json
import urllib.request

from src.feeds import dedup

TTL_SECONDS = 120 * 24 * 3600


def available() -> bool:
    return dedup._kv_available()


def save(notes: dict) -> bool:
    if not notes:
        return True
    payload = [{"key": f"desk:{story}", "value": json.dumps(note, ensure_ascii=False),
                "expiration_ttl": TTL_SECONDS} for story, note in notes.items()]
    request = urllib.request.Request(dedup._kv_url("/bulk"), data=json.dumps(payload).encode(),
                                     headers=dedup._headers(), method="PUT")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response.read()
        print(f"[DESK] {len(notes)} distributor notes saved")
        return True
    except Exception as e:
        print(f"::warning::Distributor notes not saved: {type(e).__name__}: {e}")
        return False
