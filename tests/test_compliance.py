"""The distributor compliance filter. No network, no keys.  python -m pytest tests"""
import json

import pytest
import yaml

from src.compliance.filter import check_post, check_text, quarantine
from tests import test_resilience as pipeline_tests

run = pipeline_tests.run          # the same fake pipeline

WARNING = "Mutual Fund investments are subject to market risks, read all scheme related documents carefully."


@pytest.mark.parametrize("text", [
    "ICICI Prudential launches new sector rotation long-short fund: Should you invest?",
    "Review your gold allocation and decide if you want to book profits",
    "Motilal Oswal launches Nifty Energy Index Fund",
    "TRUST Mutual Fund launches new Balanced Advantage Fund",
    "HDFC Flexi Cap Fund changes its exit load",
    "quant Small Cap Fund sees a change of manager",
    "Axis Mutual Fund revises its expense ratio",
    "SBI Bluechip Fund turns twenty",
    "Parag Parikh stops fresh purchases",
    "एक्सिस म्यूचुअल फंड ने नियम बदले",
    "The NFO is open until 31 December",
    "Top 5 large cap funds this year",
    "Best SIPs for your child",
    "Mid cap mutual funds beat the benchmark",
    "Brokerage sets a target price of Rs 500",
    "IPO grey market premium climbs",
    "Should investors subscribe to the issue?",
    "Continue holding the bonds till maturity",
    "Avoid these stocks for now",
    "Rebalance your portfolio before March",
    "Decide if you wish to tender shares before the record date",
    "क्या आपको निवेश करना चाहिए?",
    "The new plan offers assured returns of 12%",
    "Lock in 167% gains with early redemption",
    "This fund offers guaranteed returns, better than an FD",
    "Two fund houses launch three new index funds",
    "Investors should review their equity allocation",
    "Small-cap funds led the pack with 14.25% returns",
    "SIPs are consistently beating benchmark indices",
    "Gold prices correct sharply: Is it time to buy?",
    "The brokerage downgraded the stock to 'Accumulate'",
    "Invest for ten years expecting 10% returns",
    "This could deliver 15% returns in a year",
])
def test_blocked(text):
    assert check_text(text), text


@pytest.mark.parametrize("text", [
    "RBI holds repo rate steady",
    "AMFI data: monthly SIP inflows cross a new mark",
    "SEBI asks AMCs to disclose mutual fund expense ratios daily",
    "Mutual Fund industry assets rise, AMFI data shows",
    "FIIs sold shares worth Rs 2,000 crore; DIIs bought",
    "Index funds and ETFs: how they differ",
    "What a new fund manager rule means for mutual funds",
    "Axis Bank raises its lending rate",
    "Axis of the economy shifts to services",
    "SBI raises its marginal cost of funds based lending rate",
    "HDFC Bank customers can now check provident fund balances",
    "Tata Motors to raise funds through bonds",
    "Quantum computing gets a national mission",
    "Union Budget sets up a fund of Rs 10,000 crore for start-ups",
    "LIC pension plan: submit your life certificate",
    "Trust in digital payments grows",
    "Avoid a penalty: file your return by 31 December",
    "Unclaimed money and accumulated interest can be claimed",
    "SEBI warns against schemes promising assured returns",
    "No one can promise guaranteed returns, the regulator said",
    "Review your credit report for loans you did not take",
    "Top up your emergency savings",
    "Vedanta announces a share buyback; record date is 29 December",
    "Bank of Baroda raises its FD rate. For savers who want guaranteed returns.",
    "Kisan Vikas Patra offers guaranteed returns from the post office",
    "SEBI now allows mutual funds to launch sectoral debt funds",
    "Passive funds adjust their holdings before the index rejig",
    "Golden Goal FD rate rises. Savers seeking guaranteed returns. Liquid funds work differently.",
    "Why a Balanced Advantage Fund carries risk",
    "Bank of Maharashtra raises FD rates as cost of funds rises; savers get guaranteed returns",
    "Time to buy health insurance before premiums rise",
    "The IPO opens on Monday with a price band of Rs 100 to Rs 108",
])
def test_passes(text):
    assert check_text(text) == [], text


def test_the_standard_warning_alone_passes():
    assert check_text(WARNING) == []
    assert check_text("म्यूचुअल फंड निवेश बाज़ार के जोखिमों के अधीन हैं, योजना से जुड़े सभी दस्तावेज़ों को ध्यान से पढ़ें।") == []
    assert check_post(f'---\ntitle: "Know the rule"\nwhy_it_matters_en: "{WARNING}"\n---\n{WARNING}\n') == []


def post(**fields):
    return "---\n" + yaml.safe_dump(fields, allow_unicode=True) + "---\n"


def test_tags_and_body_are_checked_but_hidden_fields_are_not():
    assert check_post(post(title="Energy shares", concepts=["NFO"]))
    assert check_post(post(title="Gold") + "Review your gold allocation.\n")
    assert check_post(post(title="Gold", action_command_en="Book profits now."))
    assert not check_post(post(title="Rates", scoring={"reach_reasoning": "NFO"},
                               source_links=[{"url": "https://x.test/nfo-alert", "label": "Source"}]))


def test_both_language_files_are_held_together():
    files = {"content/policy/2026/12/a.md": post(title="Plain"),
             "content/policy/2026/12/a.hi.md": post(title="क्या आपको निवेश करना चाहिए"),
             "content/news/2026/12/_index.md": post(title="December 2026"),
             "data/edition/2026-12-23.json": "{}"}
    allowed, held = quarantine(files)
    assert sorted(allowed) == ["content/news/2026/12/_index.md", "data/edition/2026-12-23.json"]
    assert len(held) == 1 and len(held[0]["drafts"]) == 2


def test_the_pipeline_holds_a_story_logs_it_and_carries_on(run, monkeypatch, tmp_path):
    real = pipeline_tests.content_row

    def with_one_advice(i, **extra):
        row = real(i, **extra)
        if i == 0:
            row["content_en"] = row["content_en"] | {"action_to_consider": "Book profits now."}
        return row

    monkeypatch.setattr(pipeline_tests, "content_row", with_one_advice)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    log, files, _ = run([pipeline_tests.item(1), pipeline_tests.item(2)])
    assert log["status"] == "ok" and log["posts_published"] == 1
    assert len(pipeline_tests.posts(files)) == 1
    (entry,) = log["quarantined"]
    assert entry["reasons"][0].startswith("portfolio direction")
    assert "Book profits now." not in "".join(files.values())
    assert entry["title"] in (tmp_path / "summary.md").read_text(encoding="utf-8")
    (kept,) = json.loads((tmp_path / "data" / "quarantine.json").read_text(encoding="utf-8"))
    assert kept["drafts"]
    assert len(run.saved) == 1          # no distributor note for a held story


@pytest.mark.parametrize("name", ["pass1_score_prompt.txt", "pass2_content_prompt.txt", "policy_system_prompt.txt"])
def test_every_story_prompt_carries_the_hard_rules(name):
    with open(f"src/ai/prompts/{name}", encoding="utf-8") as f:
        prompt = f.read()
    assert "HARD RULES" in prompt and "book profits" in prompt and "assured yields or returns" in prompt


# --- the master list in fyf-main (data/compliance.yaml), and Hindi

@pytest.mark.parametrize("text", [
    "Bajaj Finserv Flexi Cap Fund falls", "Kotak Mahindra Mutual Fund said on Monday", "Carnelian Mutual Fund said on Monday",
    "मिराए एसेट म्यूचुअल फंड", "यूटीआई म्यूचुअल फंड", "You should buy gold", "Switch to debt funds", "Invest in gold ETFs now",
    "सर्वश्रेष्ठ फंड", "लक्ष्य मूल्य 500 रुपये", "इक्विटी फंड में निश्चित रिटर्न", "अपेक्षित प्रतिफल 12%"])
def test_master_list_and_asset_directions_are_held(text):
    assert check_text(text)


@pytest.mark.parametrize("text", [
    "एफडी FD पर निश्चित रिटर्न", "You should never buy ETFs from an unknown caller", "Gold rises 2% as the dollar weakens",
    "Kotak Mahindra Bank names a new chief executive", "Households moved to gold in 2025"])
def test_plain_facts_still_pass(text):
    assert check_text(text) == []


def test_house_style_strips_nukta_and_reworded_titles():
    from src.compliance.filter import house_style
    assert house_style("Consult your CA.") == "Consult a qualified tax professional."
    assert house_style("Form 146 requires CA certification") == "Form 146 requires CA certification"
    assert house_style("\u092b\u093c\u0902\u0921 \u092c\u095d\u093e") == "\u092b\u0902\u0921 \u092c\u095d\u093e"
