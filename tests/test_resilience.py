"""Runs the whole pipeline with a fake Gemini. No network, no keys.  python -m pytest tests"""
import itertools
import json
import os
import shutil

import pytest
import yaml

from src import main as pipeline
from src.ai import gemini_client
from src.ai.router import Router
from src.feeds import article
from src.store import pending

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = {"chains": {"score": ["a", "b"], "content": ["a", "b"], "policy": ["a", "b"], "desk": ["a", "b"]},
          "rounds": 2, "round_waits_sec": [1], "run_budget_sec": 999}


_serial = itertools.count()      # every written headline is its own event

def score_row(i):
    row = {"index": i, "content_type": "news", "editorial_impact_score": 7, "gate_action": "Impact post + Premium"}
    for name, value in [("reach", 2), ("immediacy", 2), ("materiality", 2), ("surprise", 0), ("actionability", 1)]:
        row |= {f"{name}_score": value, f"{name}_reasoning": "x"}
    return row


def content_row(i, **extra):
    text = {"headline": f"Story number {next(_serial)} headline", "who_affected": "You.", "what_changes": "Rate is 7.5% now.",
            "action_to_consider": "Read it.", "what_happened": "Something happened.", "key_points": ["From 1 May."],
            "key_figures": [{"value": "7.5%", "label": "rate"}, {"value": "99%", "label": "invented"}]}
    return {"item_number": i, "content_en": text, "content_hi": dict(text), "sentiment": "positive",
            "category": "product", "primary_persona": "new_investor", "impact_horizon": "short_term",
            "event_series": "SOMETHING_NEW", **extra}


def policy_row(i):
    return {"item_number": i, "ministry": "SEBI", "decision_type": "Circular", "headline": f"Decision {i}",
            "relevance_score": 2, "horizon": "Immediate"}


def desk_row(i):
    return {"item_number": i, "angle": "The part a headline reader misses.", "actions": [{"do": "Call them."}],
            "message_en": "Rates are now 7.5%.", "message_hi": "अब 42% मिलेगा।"}


def fake(down=()):
    def call(key, model, system, user, timeout):
        if model in down:
            raise RuntimeError("503 UNAVAILABLE")
        count = user.count("[ITEM ")
        if "Mutual Fund Distributor" in system:
            return json.dumps({"notes": [desk_row(i) for i in range(count)]})
        if "Release text" in user:
            return json.dumps({"evaluated_items": [policy_row(i) for i in range(count)]})
        if "pre-scored" in user:
            return json.dumps({"evaluated_items": [content_row(i) for i in range(count)]})
        return json.dumps({"scores": [score_row(i) for i in range(count)]})
    return call


def item(n, kind="news"):
    return {"title": f"Unique headline {n} about topic{n} and subject{n} matter{n}", "url": f"https://x.test/{n}",
            "summary": "The rate is 7.5% from 1 May.", "source": "Test", "feed_type": kind}


@pytest.fixture
def run(tmp_path, monkeypatch):
    shutil.copytree(os.path.join(ROOT, "src", "ai", "prompts"), tmp_path / "src" / "ai" / "prompts")
    monkeypatch.chdir(tmp_path)
    published, seen, saved = {}, set(), {}
    monkeypatch.setattr(article.requests, "get", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(pipeline, "filter_seen", lambda items: [i for i in items if i["url"] not in seen])
    monkeypatch.setattr(pipeline, "mark_seen", lambda items: [i["url"] for i in items])
    monkeypatch.setattr(pipeline, "write_seen_hashes", lambda hashes: seen.update(hashes))
    monkeypatch.setattr(pipeline, "publish_files", lambda files, label: published.update(files))
    monkeypatch.setattr(pipeline, "get_learn_links", lambda *a: [])
    monkeypatch.setattr(Router, "check_models", lambda self: [])
    monkeypatch.setattr(pipeline.desk_store, "available", lambda: True)
    monkeypatch.setattr(pipeline.desk_store, "save", lambda notes: saved.update(notes) or True)

    def go(news, policy=(), down=()):
        published.clear()
        router = Router(config=CONFIG, keys=["k1"], call=fake(down), sleep=lambda s: None)
        monkeypatch.setattr(gemini_client, "_router", router)
        monkeypatch.setattr(pipeline, "fetch_all_feeds", lambda: ([dict(i) for i in news], [dict(i) for i in policy]))
        pipeline.main()
        with open("data/run_log.json") as f:
            return json.load(f)["runs"][-1], dict(published), router

    go.saved = saved
    return go


def posts(files):
    return [v for k, v in files.items() if k.startswith("content/news") and "_index" not in k]


def front(text):
    return yaml.safe_load(text.split("---")[1])


def test_busy_first_model_falls_over_without_waiting(run):
    log, files, router = run([item(1), item(2)], down={"a"})
    assert log["posts_published"] == 2 and log["status"] == "ok"
    assert router.stats["503 a"] == 1          # tried once, then used last


def test_total_outage_queues_and_next_run_publishes(run):
    log, files, _ = run([item(1), item(2)], [item(9, "policy")], down={"a", "b"})
    assert log["status"] == "gemini_failed" and not files
    assert log["queued_news"] == 2 and log["queued_policy"] == 1
    log, files, _ = run([], [])                # the feed no longer has them
    assert log["posts_published"] == 2 and log["queued_news"] == 0 and log["policy_evaluated"] == 1


def test_unknown_labels_and_invented_figures(run):
    log, files, _ = run([item(1)])
    meta = front(posts(files)[0])
    assert meta["primary_persona"] == "new_investor"          # what the site filters on
    assert [f["value"] for f in meta["key_figures_en"]] == ["7.5%"]
    assert meta["key_points_en"] == ["From 1 May."] and meta["what_happened_en"]


def test_overflow_is_queued_not_dropped(run):
    log, _, _ = run([item(n) for n in range(70)])
    assert log["items_seen"] == 60 and log["queued_news"] == 10


def test_same_story_from_two_feeds_is_published_once(run):
    twin = item(1) | {"url": "https://y.test/1"}
    log, files, _ = run([item(1), twin])
    assert len(posts(files)) == 1 and log["repeats_dropped"] == 1
    assert not pending.same_story("RBI raises repo rate by 25 basis points", "RBI raises repo rate by 50 basis points")


def test_distributor_notes_are_private_and_keyed_by_story(run):
    log, files, _ = run([item(1)])
    public = "".join(files.values())
    assert "advisor" not in public and "headline reader misses" not in public
    (story, note), = run.saved.items()
    assert any(path.endswith(f"/{story}.md") for path in files)
    assert note["message_en"] and note["message_hi"] == ""     # invented figure removed
    assert log["desk_notes"] == 1


def test_headlines_read_today_are_counted_and_published(run):
    import datetime
    run([item(1), item(2)])
    log, files, _ = run([item(3)])
    (path,) = [p for p in files if p.startswith("data/edition/")]
    assert json.loads(files[path])["read"] == 3


def test_every_good_story_is_published(run):
    log, _, _ = run([item(n) for n in range(40)])
    assert log["posts_published"] == 40 and log["queued_news"] == 0


def test_a_marked_repeat_and_a_score_of_five_are_left_out(run, monkeypatch):
    real = score_row
    def marked(i):
        row = real(i)
        if i == 1:
            row["duplicate_of"] = 0
        if i == 2:
            row |= {"surprise_score": 0, "actionability_score": 0, "immediacy_score": 1}
        return row
    monkeypatch.setitem(globals(), "score_row", marked)
    log, files, _ = run([item(1), item(2), item(3)])
    assert log["posts_published"] == 1 and log["items_skipped"] == 2


def test_the_topic_reaches_the_page(run, monkeypatch):
    real = content_row
    monkeypatch.setitem(globals(), "content_row", lambda i, **e: real(i, topic="tax"))
    _, files, _ = run([item(1)])
    assert front(posts(files)[0])["topic"] == "tax"


def test_a_family_policy_card_needs_no_analyst_fields():
    from src.ai.schema import PolicyCard
    text = {k + h: "x" for k in ("context_and_trigger", "mechanism_of_impact", "forward_outlook") for h in ("", "_hi")}
    card = PolicyCard.model_validate(dict(text, ministry="Reserve Bank of India", decision_type="Circular",
                                          headline="x", headline_hi="x", horizon="Immediate", relevance_score=9,
                                          family_effect="pays"))
    assert card.gate_action == "Policy Desk"


def test_one_write_up_per_event():
    from src.store.pending import same_event
    assert same_event("Svatantra Microfin and Sillverton Industries make mixed stock market debuts",
                      "Svatantra Microfin and Sillverton Industries start trading on stock exchanges")
    assert not same_event("PNB launches 444-day FD with up to 7.45% interest",
                          "Bank of India launches 700-day FD at 7.80% interest")


def test_a_score_alone_is_enough_for_a_skipped_policy_item():
    from src.ai.schema import PolicyCard
    card = PolicyCard.model_validate({"item_number": 0, "relevance_score": 2})
    assert card.gate_action == "Skip entirely"


def test_a_high_score_with_no_family_effect_is_not_published():
    from src.ai.schema import PolicyCard
    card = PolicyCard.model_validate({"item_number": 0, "relevance_score": 7, "family_effect": "None"})
    assert card.gate_action == "Skip entirely"


def test_an_institution_story_is_published_and_marked_for_institutions():
    from datetime import datetime, timezone
    from src.ai.schema import PolicyCard
    from src.compilers.policy_card import build_policy_card
    text = {k + h: "x" for k in ("context_and_trigger", "mechanism_of_impact", "forward_outlook") for h in ("", "_hi")}
    card = PolicyCard.model_validate(dict(text, ministry="Reserve Bank of India", decision_type="Circular",
                                          headline="x", headline_hi="x", horizon="Immediate", relevance_score=7,
                                          family_effect="institution"))
    files = build_policy_card(card, datetime(2026, 12, 23, tzinfo=timezone.utc))
    assert len(files) == 2 and all('audience: "institution"' in body for body in files.values())


def test_project_and_progress_headlines_are_not_news():
    from src.compliance.not_news import not_news
    assert not_news("Cabinet approves 6-laning of Hyderabad-Vijayawada section on NH-65")
    assert not_news("Urban local bodies trained to leverage carbon credits")
    assert not_news("New quality testing facility for taps opened in Chennai")
    assert not not_news("New rules for failed digital payments and customer compensation")
    assert not not_news("Cashless treatment available for road accident victims at designated hospitals")
    assert not not_news("Provident Fund Trusts amnesty scheme extended by six months")
