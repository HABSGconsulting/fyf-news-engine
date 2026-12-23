"""Run the compliance filter over every post in a checkout of fyf-news-site.

    python -m scripts.check_site ../fyf-news-site            list flagged posts
    python -m scripts.check_site ../fyf-news-site --draft    also set draft: true on them

A story has one or two files (English, and .hi.md for Hindi); both are unpublished together.
"""
import json
import re
import sys
from pathlib import Path

from src.compliance.filter import check_post, split_post


def published_posts(site: Path):
    for path in sorted((site / "content").rglob("*.md")):
        if not path.name.startswith("_index"):
            text = path.read_text(encoding="utf-8")
            if split_post(text)[0].get("draft") is not True:
                yield path, text


def flagged(site: Path) -> dict:
    """{story path without language suffix: {"files", "title", "reasons"}}"""
    stories = {}
    for path, text in published_posts(site):
        key = re.sub(r"(\.hi)?\.md$", "", path.relative_to(site).as_posix())
        story = stories.setdefault(key, {"files": [], "title": "", "reasons": []})
        story["files"].append(path)
        meta = split_post(text)[0]
        if not story["title"] or not path.name.endswith(".hi.md"):
            story["title"] = str(meta.get("title", ""))
        story["reasons"] += [r for r in check_post(text) if r not in story["reasons"]]
    return {k: v for k, v in stories.items() if v["reasons"]}


def unpublish(path: Path) -> None:
    """Set draft: true in the front matter, leaving every other byte as it was."""
    text = path.read_bytes().decode("utf-8")
    new, found = re.subn(r"(?m)^draft:([ \t]*)false\b", r"draft:\1true", text, count=1)
    if not found:
        new, found = re.subn(r"\A(\ufeff?---[ \t]*)(\r?\n)", r"\1\2draft: true\2", text)
    if not found or split_post(new)[0].get("draft") is not True:
        raise SystemExit(f"Could not unpublish {path}")
    path.write_bytes(new.encode("utf-8"))


def main(argv: list) -> None:
    site = Path(argv[0])
    hits = flagged(site)
    total = len({re.sub(r"(\.hi)?\.md$", "", str(p)) for p, _ in published_posts(site)})
    print(json.dumps({k: {"title": v["title"], "reasons": v["reasons"]} for k, v in hits.items()},
                     ensure_ascii=False, indent=1))
    print(f"\n{len(hits)} of {total} published stories flagged", file=sys.stderr)
    if "--draft" in argv:
        for story in hits.values():
            for path in story["files"]:
                unpublish(path)
        print(f"{sum(len(s['files']) for s in hits.values())} files set to draft: true", file=sys.stderr)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
