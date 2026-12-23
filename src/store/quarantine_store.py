"""Drafts held by the compliance filter, kept in this private repository for review.

The file is committed with the run log. Nothing in it is ever written to the site.
"""
import json
import os

PATH = os.path.join("data", "quarantine.json")
KEEP = 100


def save(held: list, run_label: str, path: str = PATH) -> None:
    entries = []
    try:
        with open(path, encoding="utf-8") as f:
            entries = json.load(f)
    except (OSError, ValueError):
        pass
    entries += [{"held_at": run_label, **h} for h in held]
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(entries[-KEEP:], f, ensure_ascii=False, indent=1)
    except OSError as e:
        print(f"::warning::Held drafts not saved: {e}")
