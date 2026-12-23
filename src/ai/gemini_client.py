"""Gemini calls: score news, write news, evaluate policy.

Each reply is checked item by item, so one bad item never throws away the others.
Anything not returned in usable form is reported as "left over" and queued for the
next run. Model choice, retries and key rotation live in router.py.
"""
import json
import os
import re

from src.ai.router import BadReply, Router
from src.ai.schema import ImpactPost, PolicyCard, PolicyRunOutput, ScoreItem, ScoreOutput
from src.feeds.article import source_text
from config.settings import NEWS_CONTENT_BATCH_SIZE, POLICY_BATCH_SIZE

_router = None


def get_router() -> Router:
    global _router
    if _router is None:
        _router = Router()
    return _router


def _load_prompt(filename: str) -> str:
    with open(os.path.join("src", "ai", "prompts", filename), encoding="utf-8") as f:
        return f.read()


def _rows(reply: str, field: str) -> list:
    try:
        rows = json.loads(reply)[field]
    except (ValueError, KeyError, TypeError) as e:
        raise BadReply(f"no '{field}' list in reply: {e}")
    if not isinstance(rows, list):
        raise BadReply(f"'{field}' is not a list")
    return [r for r in rows if isinstance(r, dict)]


def _number(row: dict, position: int, total: int):
    """Which input item a reply row belongs to. Falls back to position only if complete."""
    value = row.get("item_number", row.get("index"))
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return position if position < total else None


# ---------------------------------------------------------------------------
# Pass 1 - score
# ---------------------------------------------------------------------------

def run_score_pass(news_items: list, recent: list = ()):
    """Returns ScoreOutput (possibly covering only some items) or None."""
    lines = []
    for i, item in enumerate(news_items):
        lines += [f"[ITEM {i}]", f"Title: {item['title']}", f"Summary: {item['summary']}",
                  f"Source: {item['source']}", ""]
    if recent:
        lines += ["ALREADY PUBLISHED (do not score these):", *(f"- {r['title']}" for r in list(recent)[-80:]), ""]

    def parse(reply):
        scores = {}
        for position, row in enumerate(_rows(reply, "scores")):
            index = _number(row, position, len(news_items))
            if index is None or not 0 <= index < len(news_items):
                continue
            try:
                scores[index] = ScoreItem.model_validate(row | {"index": index})
            except ValueError as e:
                print(f"  [SCORE] item {index} unusable: {str(e)[:120]}")
        if not scores:
            raise BadReply("no usable scores")
        return ScoreOutput(scores=list(scores.values()))

    print(f"[SCORE] Scoring {len(news_items)} items...")
    return get_router().generate("score", _load_prompt("pass1_score_prompt.txt"), "\n".join(lines), parse)


# ---------------------------------------------------------------------------
# Pass 2 - write
# ---------------------------------------------------------------------------

_SCORE_FIELDS = ["reach_score", "reach_reasoning", "immediacy_score", "immediacy_reasoning",
                 "materiality_score", "materiality_reasoning", "surprise_score", "surprise_reasoning",
                 "actionability_score", "actionability_reasoning", "editorial_impact_score", "gate_action"]


def _gate(score: int) -> str:
    """The gate is arithmetic, so compute it here and never trust a model for it."""
    if score <= 5:
        return "Skip entirely"
    if score == 6:
        return "Impact post"
    if score <= 8:
        return "Impact post + Premium"
    return "Impact post + Premium + Blog"


def run_content_pass(qualifying_items: list, score_map: dict) -> tuple:
    """Returns (posts, done_items, left_over_items)."""
    posts, done, left = [], [], []
    system_prompt = _load_prompt("pass2_content_prompt.txt")
    for start in range(0, len(qualifying_items), NEWS_CONTENT_BATCH_SIZE):
        batch = qualifying_items[start:start + NEWS_CONTENT_BATCH_SIZE]
        texts = [source_text(item) for item in batch]
        lines = [f"Write full content for these {len(batch)} pre-scored news items.", ""]
        for i, (item, text) in enumerate(zip(batch, texts)):
            s = score_map[item["_pass1_index"]]
            lines += [f"[ITEM {i}]", f"Title: {item['title']}", f"Source: {item['source']}",
                      f"URL: {item['url']}", f"Source text: {text}",
                      f"Pass 1: total={s.editorial_impact_score}, content_type={s.content_type.value}", ""]

        def parse(reply, batch=batch):
            out = {}
            for position, row in enumerate(_rows(reply, "evaluated_items")):
                index = _number(row, position, len(batch))
                if index is None or not 0 <= index < len(batch):
                    continue
                item = batch[index]
                scores = score_map[item["_pass1_index"]]
                # Scores come from Pass 1, not from whatever this reply says
                row = row | {f: getattr(scores, f) for f in _SCORE_FIELDS}
                row["gate_action"] = _gate(scores.editorial_impact_score)
                row["content_type"] = scores.content_type.value
                row["source_links"] = [{"url": item["url"], "label": item["source"]}]
                try:
                    post = ImpactPost.model_validate(row)
                except ValueError as e:
                    print(f"  [WRITE] item {index} unusable: {str(e)[:160]}")
                    continue
                if post.content_en and post.content_hi:
                    out[index] = post
            if not out:
                raise BadReply("no usable posts")
            return out

        result = get_router().generate("content", system_prompt, "\n".join(lines), parse) or {}
        for i, item in enumerate(batch):
            if i in result:
                _check_figures(result[i], item["title"] + " " + texts[i])
                posts.append(result[i])
                done.append(item)
            else:
                left.append(item)
    return posts, done, left


def _figures_in(text: str) -> set:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def _check_figures(post: ImpactPost, source: str) -> None:
    """Flag any figure in the summary that the source text does not contain."""
    digits = _figures_in
    c = post.content_en
    claimed = " ".join([c.what_changes, c.what_happened, *c.key_points, *(f.value for f in c.key_figures)])
    # A figure tile the source cannot support is not shown at all
    for content in (post.content_en, post.content_hi):
        content.key_figures = [f for f in content.key_figures if digits(f.value) <= digits(source)]
    extra = sorted(digits(claimed) - digits(source))
    if extra:
        print(f"::warning::Figure not found in source ({', '.join(extra)}): {post.content_en.headline}")
        post.validation_warnings.append(
            {"field": "content", "flag": "figure_not_in_source", "note": " ".join(extra)})


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------

def _clean_pib_url(url: str) -> str:
    if "pib.gov.in" not in url:
        return url
    match = re.search(r"PRID=(\d+)", url)
    if match:
        return f"https://pib.gov.in/PressReleasePage.aspx?PRID={match.group(1)}"
    return url.replace("PressReleaseIframePage.aspx", "PressReleasePage.aspx")


def run_policy_batch(policy_items: list) -> tuple:
    """Returns (PolicyRunOutput, done_items, left_over_items)."""
    cards, done, left = [], [], []
    system_prompt = _load_prompt("policy_system_prompt.txt")
    for start in range(0, len(policy_items), POLICY_BATCH_SIZE):
        batch = policy_items[start:start + POLICY_BATCH_SIZE]
        texts = [source_text(item) for item in batch]
        lines = ["Below are government and regulator releases. Analyze each and return a JSON object:", "",
                 '{"evaluated_items": [ <PolicyCard with "item_number">, ... ]}', "",
                 "Return one PolicyCard per item and copy its number into item_number.",
                 "If an item is fluff, set relevance_score to 1 or 2.", ""]
        for i, item in enumerate(batch):
            lines += [f"[ITEM {i}]", f"Title: {item['title']}", f"Source: {item['source']}",
                      f"URL: {item['url']}", f"Release text: {texts[i]}", ""]

        def parse(reply, batch=batch, texts=texts):
            out = {}
            for position, row in enumerate(_rows(reply, "evaluated_items")):
                index = _number(row, position, len(batch))
                if index is None or not 0 <= index < len(batch):
                    continue
                try:
                    card = PolicyCard.model_validate(row)
                except ValueError as e:
                    print(f"  [POLICY] item {index} unusable: {str(e)[:160]}")
                    continue
                url = batch[index].get("url", "") or ""
                if url.startswith("http"):
                    card.source_url = _clean_pib_url(url)
                release = batch[index]["title"] + " " + texts[index]
                card.key_figures = [f for f in card.key_figures if _figures_in(f.value) <= _figures_in(release)]
                card.key_figures_hi = [f for f in card.key_figures_hi if _figures_in(f.value) <= _figures_in(release)]
                out[index] = card
            if not out:
                raise BadReply("no usable cards")
            return out

        print(f"[POLICY] Batch of {len(batch)}...")
        result = get_router().generate("policy", system_prompt, "\n".join(lines), parse) or {}
        for i, item in enumerate(batch):
            if i in result:
                cards.append(result[i])
                done.append(item)
            else:
                left.append(item)
    return PolicyRunOutput(evaluated_items=cards), done, left
