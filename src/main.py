"""main.py - FYF News Pipeline orchestrator.

Fetch, drop repeats, score, write, evaluate policy, publish.
An item is marked as seen only once it has been dealt with. Anything Gemini could
not process goes to data/pending.json and is tried first on the next run.
A crash is logged and fails the workflow; a busy model does not.
"""
import json
import os
import sys
from datetime import datetime, timezone, timedelta

from src.feeds.fetcher import fetch_all_feeds
from src.store import pending
from src.feeds.dedup import filter_seen, mark_seen, write_seen_hashes
from src.ai.desk import run_desk_pass, story_facts
from src.store import desk_store
from src.ai.gemini_client import run_score_pass, run_content_pass, run_policy_batch, get_router, _gate
from src.compilers.news_card import build_news_card, build_section_indexes
from src.compilers.policy_card import build_policy_card, build_policy_section_index
from src.compliance.filter import house_style, quarantine
from src.store import quarantine_store
from src.git.publisher import publish_files
from src.logs.run_log import write_run_log
from src.ai.schema import ImpactPost
from src.learn.matcher import get_learn_links
from config.settings import NEWS_MAX_ITEMS_PER_CALL, NEWS_MAX_ITEMS_PER_RUN, POLICY_MAX_ITEMS_PER_RUN

IST = timezone(timedelta(hours=5, minutes=30))
_recent: list = []          # headlines already dealt with, shown to the scorer


def _normalise_source_url(url: str) -> str:
    return url.replace("PressReleaseIframePage.aspx", "PressReleasePage.aspx")


def _item_audit(post: ImpactPost) -> dict:
    content = post.content_en or post.content_hi
    return {
        "title":        content.headline if content else "(no headline)",
        "score":        post.editorial_impact_score,
        "gate":         post.gate_action,
        "content_type": post.content_type.value,
        "persona":      post.primary_persona.value if post.primary_persona else None,
        "category":     post.category.value if post.category else None,
        "actionability": post.actionability_score,
        "behavioral_risk": post.behavioral_risk.value if post.behavioral_risk else None,
    }


def _policy_audit(card) -> dict:
    return {
        "title":    card.headline,
        "score":    card.relevance_score,
        "effect":   card.family_effect,
        "gate":     card.gate_action,
        "ministry": card.ministry,
        "horizon":  card.horizon,
        "material": card.materiality_flag,
    }


def _enrich_learn_links(qualifying: list) -> int:
    matched = 0
    for post in qualifying:
        content = post.content_en or post.content_hi
        if not content:
            continue
        links = get_learn_links(
            content.headline or "",
            list(post.concepts or []),
            content.who_affected or "",
        )
        post.learn_links = links
        if links:
            matched += 1
    return matched


def _score(news: list) -> dict:
    """Every headline of the run, scored in calls of NEWS_MAX_ITEMS_PER_CALL."""
    scores = {}
    seen = list(_recent)
    for start in range(0, len(news), NEWS_MAX_ITEMS_PER_CALL):
        chunk = news[start:start + NEWS_MAX_ITEMS_PER_CALL]
        reply = run_score_pass(chunk, seen)
        for s in (reply.scores if reply else []):
            scores[start + s.index] = s
            if s.duplicate_of is None and s.editorial_impact_score > 5 and s.index < len(chunk):
                seen.append({"title": chunk[s.index]["title"]})   # the next call knows of it
    return scores


def _story_id(files: dict) -> str:
    """The last part of the story's web address, which the site uses to ask for its notes."""
    path = next(p for p in files if not p.endswith(".hi.md"))
    return os.path.basename(path)[:-3].lower()


def _record_held(held: list, log: dict) -> None:
    """Name every held story in the run log and the Actions run summary. Never fails the run."""
    log["quarantined"] = [{k: h[k] for k in ("title", "reasons", "source", "story")} for h in held]
    lines = [f"Held back by the compliance filter: {len(held)}"]
    for h in held:
        kind = "policy_published" if any("/policy/" in p for p in h["drafts"]) else "posts_published"
        log[kind] -= 1
        lines.append(f"- {h['title']} ({'; '.join(h['reasons'])})")
        print(f"::warning::Held by compliance filter: {h['title'][:100]} ({'; '.join(h['reasons'])})")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def _desk_entry(files: dict, title: str, lines: list, figures: list) -> dict:
    return {"url": _story_id(files), "title": title, "facts": story_facts(title, lines, figures)}


def main(dry_run: bool = False) -> None:
    run_dt    = datetime.now(IST)
    run_label = run_dt.strftime("%Y-%m-%dT%H:%M:%S+05:30")
    print(f"\n=== FYF Pipeline run: {run_label}{' (dry run)' if dry_run else ''} ===")

    print("[1/5] Fetching feeds...")
    raw_news, raw_policy = fetch_all_feeds()
    state = pending.load()
    waiting = (len(state["news"]), len(state["policy"]))

    print("[2/5] Removing seen items and repeats...")
    fresh_news = filter_seen(raw_news)
    queued_keys = {pending._key(i) for i in state["news"]}
    fresh_news = [i for i in fresh_news if pending._key(i) not in queued_keys]
    fresh_news, repeats = pending.drop_duplicates(fresh_news, state["recent_titles"])
    news = filter_seen(pending.merge(state["news"], fresh_news))   # the queue too
    # How many headlines were read today, shown to readers next to how many were kept
    today = run_dt.strftime("%Y-%m-%d")
    read_before = state["edition"].get("read", 0) if state["edition"].get("day") == today else 0
    state["edition"] = {"day": today, "read": read_before + len(fresh_news) + len(repeats)}
    policy = filter_seen(pending.merge(state["policy"], raw_policy))
    print(f"      {len(news)} news ({waiting[0]} queued, {len(repeats)} repeats dropped), "
          f"{len(policy)} policy ({waiting[1]} queued)")

    news, news_later = news[:NEWS_MAX_ITEMS_PER_RUN], news[NEWS_MAX_ITEMS_PER_RUN:]
    policy, policy_later = policy[:POLICY_MAX_ITEMS_PER_RUN], policy[POLICY_MAX_ITEMS_PER_RUN:]

    log = {
        "status": "ok", "posts_published": 0, "policy_published": 0,
        "items_seen": len(news), "items_evaluated": 0, "items_skipped": 0, "views_filtered": 0,
        "learn_links_matched": 0, "policy_seen": len(policy),
        "policy_evaluated": 0, "policy_skipped": 0, "repeats_dropped": len(repeats),
        "items_detail": [], "policy_detail": [],
    }
    files: dict[str, str] = {}
    desk: list = []
    done_hashes = list(mark_seen(repeats))
    news_queue = pending.to_queue(news_later, attempted=False)
    policy_queue = pending.to_queue(policy_later, attempted=False)

    router = get_router()
    if news or policy:
        router.check_models()

    # ------------------------------------------------------------- news
    if news:
        for i, item in enumerate(news):
            item["_pass1_index"] = i
        print("[3/5] Scoring news...")
        _recent[:] = state["recent_titles"]
        score_map = _score(news)

        qualifying, finished, unscored = [], [], []
        for i, item in enumerate(news):
            score = score_map.get(i)
            if not score:
                unscored.append(item)
            elif score.content_type.value == "view":
                log["views_filtered"] += 1
                finished.append(item)
            elif (score.duplicate_of is not None or score.content_type.value == "soft_news"
                  or _gate(score.editorial_impact_score) == "Skip entirely"):
                log["items_skipped"] += 1
                finished.append(item)
            else:
                qualifying.append(item)

        posts, written, unwritten = run_content_pass(qualifying, score_map) if qualifying else ([], [], [])
        written_count = len(posts)
        posts = pending.one_per_event(posts, state)
        log["repeats_dropped"] += written_count - len(posts)
        done_hashes += mark_seen(finished + written)
        pending.remember(state, finished + written)
        news_queue += pending.to_queue(unscored + unwritten, attempted=True)

        log["items_evaluated"] = log["posts_published"] = len(posts)
        log["items_detail"] = [_item_audit(p) for p in posts]
        if posts:
            log["learn_links_matched"] = _enrich_learn_links(posts)
            files.update(build_section_indexes(run_dt))
            for post in posts:
                card_files = build_news_card(post, run_dt)
                files.update(card_files)
                c = post.content_en
                desk.append(_desk_entry(card_files, c.headline, [
                    c.what_happened, c.what_changes, c.who_affected, *c.key_points, c.why_it_matters,
                ], c.key_figures))
        if unscored or unwritten:
            log["status"] = "gemini_partial" if (finished or written) else "gemini_failed"

    # ------------------------------------------------------------- policy
    if policy:
        print("[4/5] Evaluating policy releases...")
        output, done, left = run_policy_batch(policy)
        publishing = [c for c in output.evaluated_items if c.gate_action == "Policy Desk"]
        log["policy_evaluated"] = len(output.evaluated_items)
        log["policy_skipped"] = len(output.evaluated_items) - len(publishing)
        log["policy_detail"] = [_policy_audit(c) for c in output.evaluated_items]
        if publishing:
            files.update(build_policy_section_index(run_dt))
            for card in publishing:
                card.source_url = _normalise_source_url(card.source_url)
                card_files = build_policy_card(card, run_dt)
                files.update(card_files)
                desk.append(_desk_entry(card_files, card.headline, [
                    f"{card.ministry}: {card.decision_type}", card.context_and_trigger,
                    card.mechanism_of_impact, card.forward_outlook, *card.key_points,
                ], card.key_figures))
            log["policy_published"] = len(publishing)
        done_hashes += mark_seen(done)
        policy_queue += pending.to_queue(left, attempted=True)
        if left and log["status"] == "ok":
            log["status"] = "gemini_policy_failed" if not done else "gemini_partial"

    if not news and not policy:
        log["status"] = "skipped"

    state["news"], state["policy"] = news_queue, policy_queue
    log["queued_news"], log["queued_policy"] = len(news_queue), len(policy_queue)
    log["ai"] = dict(router.stats)

    # ------------------------------------------------------------- compliance
    # The last step before anything is written to the site
    files = {path: house_style(text) for path, text in files.items()}
    files, held = quarantine(files)
    if held:
        _record_held(held, log)
        stopped = {h["story"].lower() for h in held}
        desk = [d for d in desk if d["url"] not in stopped]
        if not dry_run:
            quarantine_store.save(held, run_label)

    if dry_run:
        for path, content in files.items():
            target = os.path.join("output", path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)
        print(f"[5/5] Dry run: {len(files)} files written to output/. Nothing published or recorded.")
    else:
        if files:
            files[f"data/edition/{today}.json"] = json.dumps({"read": state["edition"]["read"]})
            print(f"[5/5] Publishing {len(files)} files...")
            publish_files(files, run_label)
        if done_hashes:
            write_seen_hashes(done_hashes)

    # After publishing, so that a slow or busy model never holds up a story
    desk = pending.merge(state["desk"], desk)
    state["desk"] = []
    if desk and (dry_run or desk_store.available()):
        print(f"[DESK] Writing distributor notes for {len(desk)} stories...")
        notes, unwritten_notes = run_desk_pass(desk)
        if dry_run:
            os.makedirs(os.path.join("output", "desk"), exist_ok=True)
            for story, note in notes.items():
                with open(os.path.join("output", "desk", f"{story}.json"), "w", encoding="utf-8") as f:
                    json.dump(note, f, ensure_ascii=False, indent=1)
        elif not desk_store.save(notes):
            unwritten_notes = desk
        state["desk"] = pending.to_queue(unwritten_notes, attempted=True)
        log["desk_notes"] = len(notes)
        log["ai"] = dict(router.stats)

    if not dry_run:
        pending.save(state)
        write_run_log(log)

    print(f"\n=== Done. {log['posts_published']} news posts, {log['policy_published']} policy cards, "
          f"{len(news_queue) + len(policy_queue)} queued. "
          f"Status: {log['status']} ===")


if __name__ == "__main__":
    try:
        main(dry_run="--dry-run" in sys.argv)
    except Exception as e:
        # A crash must be visible: log it, then fail the workflow run
        if "--dry-run" not in sys.argv:
            write_run_log({"status": "error", "error": f"{type(e).__name__}: {e}"[:300]})
        raise
