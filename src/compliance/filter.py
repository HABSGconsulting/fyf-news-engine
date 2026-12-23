"""Deterministic distributor compliance check, run just before anything reaches the site.

The publisher is an AMFI-registered Mutual Fund Distributor, so the site carries investor
education only. A story is held back if what a reader would see names a fund house or
scheme, mentions a new fund offer, ranks funds, gives a view on a stock or IPO, tells the
reader what to do with their money, or promises a return.

"Mutual Fund" and "AMC" on their own are never a reason: the mandatory risk warning and
ordinary AMFI / SEBI industry news use them. A brand such as SBI, Axis, Tata or Quant counts
only when fund wording follows it, so bank, company and everyday uses pass.
"""
import re

import yaml

# Removed before checking, so the warning can never trip a rule
_WARNINGS = re.compile(
    r"mutual funds? investments? are subject to market risks?,? (?:please )?read all (?:the )?"
    r"scheme[- ]related documents carefully\.?"
    r"|म्यूचुअल फंड निवेश बाज़?ा?र (?:के )?जोखिमों के अधीन हैं?[^।.\n]*[।.]?",
    re.I)

# Fund houses. Longer names first so that the reason names the whole brand.
_BRANDS = [
    "Aditya Birla Sun Life", "Baroda BNP Paribas", "Franklin Templeton", "Mahindra Manulife",
    "Canara Robeco", "ICICI Prudential", "The Wealth Company", "Motilal Oswal", "Parag Parikh",
    "Franklin India", "Nippon India", "Jio BlackRock", "JioBlackRock", "Mirae Asset", "JM Financial",
    "Bank of India", "WhiteOak Capital", "Bajaj Finserv", "Kotak Mahindra", "PGIM India", "Zerodha CASE", "AlphaGrep",
    "Carnelian", "Lakshya", "Monarch", "Old Bridge", "Angel One", "360 ONE", "Capitalmind",
    "Edelweiss", "Sundaram", "Shriram", "Quantum", "Bandhan", "Invesco", "Zerodha", "Abakkus",
    "Taurus", "Helios", "PPFAS", "Kotak", "Groww", "Samco", "Unifi", "Choice", "Union", "Trust",
    "TRUST", "Axis", "HDFC", "HSBC", "Tata", "Navi", "PGIM", "quant", "Quant", "DSP", "ITI",
    "LIC", "SBI", "UTI", "NJ",
]
_BRAND = "(?:" + "|".join(re.escape(b) for b in _BRANDS) + ")"

# Words that may stand between a fund house and "Fund" in a scheme name or launch headline
_SCHEME_WORD = (
    r"(?i:launch(?:es|ed|ing)?|unveils?|introduces?|opens?|new|a|an|its|the|india|indian|nifty|sensex|bse|"
    r"next|large|mid|small|micro|flexi|multi|cap|largecap|midcap|smallcap|index|etf|elss|tax|saver|value|"
    r"focused|focus|contra|bluechip|blue|chip|dividend|yield|balanced|advantage|hybrid|equity|debt|gilt|"
    r"liquid|overnight|arbitrage|bond|duration|short|long|long-short|money|market|asset|allocation|sector|"
    r"sectoral|rotation|thematic|momentum|quality|alpha|low|volatility|opportunit(?:y|ies)|growth|income|"
    r"gold|silver|banking|financial|services|psu|energy|power|pharma|healthcare|technology|digital|"
    r"manufacturing|consumption|infrastructure|auto|defence|innovation|business|cycle|retirement|"
    r"children'?s?|fof|fund\s+of|plus|total|active|passive|top|100|200|250|500|50|&|and)"
)

_AMC_RULES = [
    ("names a fund house", rf"\b{_BRAND}\s+(?:(?i:mutual\s+funds?|asset\s+management)|MF|AMC)\b"),
    ("names a scheme", rf"\b{_BRAND}(?:[\s-]+{_SCHEME_WORD}(?![\w])){{0,9}}[\s-]+(?:[Ff]unds?|FUND|ETF|FoF)\b"),
    # These names mean nothing but a fund house
    ("names a fund house", r"\b(?:PPFAS|Parag Parikh|Mirae Asset|Nippon India|WhiteOak|Canara Robeco|"
                           r"Mahindra Manulife|Franklin Templeton|JioBlackRock|Jio BlackRock)\b"),
    ("names a fund house", r"(?:एसबीआई|एचडीएफसी|आईसीआईसीआई(?: प्रूडेंशियल)?|एक्सिस|कोटक(?: महिंद्रा)?|निप्पॉन(?: इंडिया)?|टाटा|"
                           r"मोतीलाल ओसवाल|मिराए एसेट|यूटीआई|आदित्य बिड़ला(?: सन लाइफ)?|डीएसपी|एलआईसी|एचएसबीसी|बंधन|"
                           r"एडलवाइस|इन्वेस्को|क्वांट|क्वांटम|सुंदरम|यूनियन|बजाज फिनसर्व|पराग पारिख|फ्रैंकलिन(?: टेम्पलटन)?|"
                           r"केनरा रोबेको|महिंद्रा मैन्युलाइफ|बड़ौदा बीएनपी परिबास|जियो ब्लैकरॉक|ग्रो|जेरोधा|नवी)"
                           r"\s+(?:म्यूचुअल फंड|एएमसी|एसेट मैनेजमेंट)"),
]

_FUND_KIND = (r"(?:(?:performing|mutual|equity|debt|large|mid|small|flexi|multi|cap|index|hybrid|sectoral|"
              r"thematic|elss|tax|saving|savings|liquid|sip|largecap|midcap|smallcap)[\s-]+){0,4}")

_RULES = [
    # --- new fund offers and scheme launches
    ("new fund offer", r"(?i:\bNFOs?\b|new[\s-]+fund[\s-]+off?er(?:ing)?s?)|एनएफओ|न्यू फंड ऑफर"),
    ("scheme launch",
     r"(?i)\b(?:launch(?:es|ed|ing)?|unveil(?:s|ed)?|introduc(?:es|ed))\b[^.\n]{0,70}?\b"
     r"(?:index|flexi[\s-]?cap|multi[\s-]?cap|large[\s-]?cap|mid[\s-]?cap|small[\s-]?cap|balanced advantage|"
     r"sector(?:al)?(?:\s+rotation)?|thematic|hybrid|long[\s-]short|multi[\s-]asset|elss|exchange[\s-]traded)"
     # one scheme, or a counted few; "SEBI lets mutual funds launch sectoral debt funds" is a rule
     r"\b[^.\n]{0,30}?\b(?:fund|etfs?)\b"),
    ("scheme launch",
     r"(?i)\b(?:launch(?:es|ed|ing)?|unveil(?:s|ed)?|introduc(?:es|ed))\s+(?:two|three|four|five|\d+)\s+"
     r"new\b[^.\n]{0,50}?\bfunds\b"),
    # --- rankings, ratings and comparisons
    ("fund ranking or rating",
     rf"(?i)\b(?:top(?![\s-]?up)|best)(?:[\s-]+\d+)?[\s-]+{_FUND_KIND}(?:funds?|sips?)\b(?!\s+(?:house|transfer))"),
    ("fund ranking or rating",
     rf"(?i)\b{_FUND_KIND}(?:mutual|equity|debt|cap|index|hybrid)\s+funds?\b[^.\n]{{0,40}}?"
     r"\b(?:outperform\w*|beat(?:s|en)? (?:the )?benchmark|ranked|rankings?|star rating)"),
    ("fund ranking or rating", r"(?i)\b(?:star[\s-]rated|[45][\s-]star)\s+(?:mutual\s+)?funds?\b"),
    ("fund performance comparison",
     r"(?i)\b(?:(?:cap|asset|equity|debt|hybrid|sectoral|thematic|index|liquid) funds?|SIPs?)\b[^\n]{0,60}?"
     r"\b(?:(?:beat(?:s|ing|en)?|outperform\w*) (?:the )?(?:benchmark|index)|"
     r"(?:led|topped|delivered|returned|generated|posted|gave)\b[^\n]{0,30}?\d+(?:\.\d+)?\s?% returns)"),
    ("fund performance comparison",
     r"(?i)\b(?:NPS|pension funds?|mutual funds?)\b[^\n]{0,160}?\b(?:top performer|leads? (?:the )?(?:\d|one|three|five)[\w-]*[\s-]year)"),
    # --- views on a stock or an IPO
    ("stock or IPO view",
     r"(?i)['\"‘](?:buy|sell|hold|accumulate|reduce|outperform|underperform)['\"’]\s+(?:rating|call)|"
     r"\b(?:up|down)grad\w+\b[^.\n]{0,50}?\bto\s+['\"‘](?:buy|sell|hold|accumulate|reduce|neutral)['\"’]"),
    ("timing call",
     r"(?i)\b(?:is (?:it|this|now) |(?:good|right|best) )(?:(?:the|a) )?(?:(?:good|right|best) )?time to "
     r"(?:buy|sell|invest|exit|switch)\b|क्या (?:यह |अब )?(?:खरीदारी|निवेश|खरीदने|बेचने) का (?:सही )?समय"),
    ("stock or IPO view",
     r"(?i)\b(?:target price|price target|multibaggers?|grey[\s-]market premium|GMP|"
     r"(?:stocks?|shares) to (?:buy|sell)|stock picks?|subscribe or (?:avoid|skip)|"
     r"(?:buy|sell|hold|accumulate|subscribe) (?:rating|call|recommendation)s?)\b"),
    ("stock or IPO view",
     r"(?i)\bbrokerages?\b[^.\n]{0,60}?\b(?:recommends?|says?|suggests?|rates?)\b[^.\n]{0,30}?"
     r"\b(?:buy|sell|hold|accumulate|subscribe|avoid)\b"),
    # --- telling the reader what to do with their money
    ("portfolio direction",
     r"(?i)\bshould (?:you|investors?) (?:\w+ )?(?:invest|buy|sell|hold|subscribe|apply|exit|redeem|switch|"
     r"stay invested|book|accumulate|avoid)\b"),
    ("portfolio direction", r"(?i)\bbook(?:ing)?\s+(?:your\s+|some\s+|these\s+|partial\s+)?profits?\b"),
    ("portfolio direction",
     r"(?i)\b(?:(?:review|rebalanc\w+|reassess|revisit|adjust|increase|reduce|trim|raise)\s+your|"
     r"(?:investors|holders|clients|savers)\s+(?:should|can|may|must|need\s+to)\s+"
     r"(?:review|rebalance|reassess|revisit|adjust|increase|reduce|trim)\s+their)\s+"
     r"(?:[\w-]+\s+){0,3}(?:allocations?|portfolios?|holdings|exposure)\b"),
    ("portfolio direction", r"(?i)\b(?:continue|keep)\s+(?:on\s+)?(?:holding|your\s+SIPs?|investing)\b"),
    ("portfolio direction",
     r"(?i)\b(?:you|investors?)\s+(?:can|could|should|may|must)\s+(?:consider\s+)?(?:accumulat\w+|"
     r"(?:buy|sell)(?:ing)?\s+(?:the\s+|this\s+|these\s+)?(?:stocks?|shares|units)|exit(?:ing)?\s+the)\b"),
    ("portfolio direction",
     r"(?i)\b(?:avoid|accumulate)\s+(?:(?:this|these|the|such)\s+)?(?:[\w-]+\s+){0,2}?"
     r"(?:stocks?|shares|funds?|IPOs?|sectors?)\b(?!\s+(?:transfer|fraud|scam))"),
    ("portfolio direction",
     r"(?i)\b(?:decide|consider|evaluate)\s+(?:if|whether)\s+(?:you\s+|to\s+)?(?:(?:wish|want|should)\s+)?"
     r"(?:to\s+)?(?:tender|book|redeem|sell|buy|hold|exit|subscribe|invest|continue holding)\b"),
    ("portfolio direction",
     r"(?i)\b(?:add(?:ing)?|includ(?:e|ing))\b[^.\n]{0,50}?\bto your (?:investment )?portfolio\b"),
    ("portfolio direction",
     r"क्या (?:आपको|निवेशकों को) (?:इसमें )?(?:निवेश करना|खरीदना|बेचना) चाहिए|(?:मुनाफ़?ा|लाभ) बुक|"
     r"पोर्टफोलियो की समीक्षा|(?:एलोकेशन|आवंटन) की समीक्षा"),
    ("portfolio direction",
     r"(?:निवेश|सब्सक्राइब) करना चाहिए|मुनाफा वसूल|होल्ड करते रहें"),
    # an asset or a fund category, not only a stock: "you should buy gold", "switch to debt funds"
    ("asset direction",
     r"(?i)(?:\b(?:you|investors?|savers|retirees)\s+(?:should|must|need to|ought to)\s+(?:(?!not\b|never\b)\w+\s+)?|(?:^|[\n.!?:]\s*))"
     r"(?:buy|sell|invest in|switch (?:in)?to|shift (?:in)?to|move (?:in)?to|exit|accumulate)\s+(?:more\s+|some\s+|into\s+)?"
     r"(?:gold|silver|bonds?|equit(?:y|ies)|crypto\w*|bitcoin|etfs?|(?:gold|silver|debt|equity|hybrid|liquid|index|mutual|cap) (?:funds?|etfs?))\b"),
    ("fund ranking or rating", r"(?:सर्वश्रेष्ठ|शीर्ष|सबसे अच्छे|टॉप)\s+(?:\d+\s+)?(?:म्यूचुअल |इक्विटी |डेट |इंडेक्स )?(?:फंड|एसआईपी)"),
    ("stock or IPO view", r"लक्ष्य (?:भाव|मूल्य)|टारगेट प्राइस|खरीद रेटिंग|बिक्री की सलाह|ग्रे मार्केट प्रीमियम"),
    # --- indicative, projected or promised returns
    ("return promise or projection",
     r"(?i)\block(?:ing)?[\s-]+in\b[^.\n]{0,40}?\b(?:gains?|returns?|profits?)\b"),
    ("return promise or projection",
     r"(?i)\b(?:expect(?:s|ing)?|assum(?:e|es|ing))\s+(?:an?\s+)?(?:annual\s+)?\d+(?:\.\d+)?\s?%\s+(?:annual\s+)?returns?\b"),
    ("return promise or projection",
     r"(?i)\b(?:could|can|may|will|likely to|expected to)\s+(?:earn|deliver|give|fetch|generate|return)\b"
     r"[^.\n]{0,30}?\d+(?:\.\d+)?\s?%\s*(?:annual\s+)?(?:returns?|gains?|profit)"),
]

_PROMISE = re.compile(
    r"(?i)\b(?:assured|guaranteed|indicative|projected|expected)\s+(?:(?:annual|monthly|high|fixed|minimum|"
    r"double[\s-]digit|\d+(?:\.\d+)?\s?%)\s+)*(?:returns?|yields?)\b"
    r"|अपेक्षित प्रतिफल|(?:गारंटीड|सुनिश्चित|निश्चित) (?:रिटर्न|प्रतिफल|मुनाफा)")
# A bank deposit or a small savings scheme does pay a contracted rate: stating it is a fact
_DEPOSIT = re.compile(r"(?i)\b(?:FDs?|fixed deposits?|term deposits?|recurring deposits?|small savings|post office|"
                      r"Kisan Vikas Patra|National Savings Certificate|PPF|EPF|provident fund|Sukanya)\b")
_FUNDS = re.compile(r"(?i)\b(?:(?:mutual|debt|equity|index|liquid|cap|hybrid|gold|this|the|new) funds?|"
                    r"ETFs?|InvITs?|REITs?|IPOs?|market[- ]linked)\b")
# A warning against such promises is the education we want
_WARNS = re.compile(r"(?i)\b(?:warn\w*|beware|fraud\w*|scams?|fake|illegal|unregistered|banned?|bans|no|not|never|"
                    r"cannot|can't|don't|without|caution\w*|alert)\b|सावधान|चेतावनी|झांसे|सतर्क|बचें|धोखाधड़ी|नहीं|अवैध")

_COMPILED = [(label, re.compile(rx)) for label, rx in _AMC_RULES + _RULES]


def strip_nukta(text: str) -> str:
    """House style: no dot under क ख ग ज फ य. ड़ and ढ़ are ordinary letters and stay."""
    for joined, plain in zip("\u0958\u0959\u095a\u095b\u095e\u095f", "\u0915\u0916\u0917\u091c\u092b\u092f"):
        text = text.replace(joined, plain)
    return re.sub("([\u0915\u0916\u0917\u091c\u092b\u092f])\u093c", r"\1", text)


# Titles the publisher may not use or point readers to (master list in fyf-main data/compliance.yaml), with the plain
# words that replace them. Facts stay as they are: "CA certification" is a legal form, and "investment adviser" is SEBI's class.
_HOUSE_WORDS = [(re.compile(rx), plain) for rx, plain in [
    (r"\b(?:[Yy]our|[Aa]|[Tt]he) (?:tax )?(?:CA|[Cc]hartered [Aa]ccountant)\b(?! certif)", "a qualified tax professional"),
    (r"\b(?:tax|Tax) advis[eo]r", "tax professional"),
    (r"\b(?:wealth|Wealth) [Mm]anager\b", "financial professional"),
    (r"\b(your|their) (?:own )?(?:(?:current|long-term|2026) )?financial planning\b", r"\1 finances"),
    (r"\bfinancial planning\b", "money planning"), (r"\bFinancial [Pp]lanning\b", "Money planning"),
    (r"\btax planning\b", "tax preparation"), (r"\bTax [Pp]lanning\b", "Tax preparation"),
    (r"\b[Gg]oal-based ", ""), (r"लक्ष्य-आधारित ", ""),
    (r"(?:किसी|एक|अपने|आपके) (?:CA|सीए|चार्टर्ड अकाउंटेंट)(?=\s)(?! सर्टिफि)", "योग्य कर विशेषज्ञ"),
    (r"(?:टैक्स|कर) सलाहकार", "कर विशेषज्ञ"), (r"वेल्थ मैनेजर", "वित्तीय विशेषज्ञ"),
    (r"वित्तीय योजना(?!ओं)", "धन की योजना"), (r"(?:टैक्स|कर) प्लानिंग", "कर की तैयारी"),
]]


def house_style(text: str) -> str:
    """The last wording pass on every file: no nukta, and plain words for titles the publisher may not use."""
    text = strip_nukta(text)
    for rx, plain in _HOUSE_WORDS:
        text = rx.sub(plain, text)
    return text


def check_text(*parts) -> list:
    """Reasons to hold a story back, each 'rule: matched words'. Empty list means it may go out."""
    text = "\n".join(str(p) for p in parts if p)
    text = _WARNINGS.sub(" ", strip_nukta(text).replace("’", "'"))
    reasons, seen = [], set()

    def add(label, found):
        if label not in seen:
            seen.add(label)
            reasons.append(f"{label}: {' '.join(found.split())[:80]}")

    for label, rx in _COMPILED:
        match = rx.search(text)
        if match:
            add(label, match.group(0))
    deposit_story = bool(_DEPOSIT.search(text))
    for sentence in re.split(r"[.!?।\n]+", text):
        match = _PROMISE.search(sentence)
        if match and not _WARNS.search(sentence) and not (deposit_story and not _FUNDS.search(sentence)):
            add("return promise or projection", match.group(0))
    return reasons


# ---------------------------------------------------------------------------
# A finished post file
# ---------------------------------------------------------------------------

# Front matter a reader can see, as title, tags or body. Scores, links and file
# settings are left out, as are the old distributor fields that no page renders.
_SHOWN = [
    "title", "title_hi", "headline", "description", "summary",
    "category", "topic", "tags", "concepts", "sectors_affected",
    "who_affected_en", "who_affected_hi", "what_changes_en", "what_changes_hi",
    "action_command_en", "action_command_hi", "what_happened_en", "what_happened_hi",
    "why_it_matters_en", "why_it_matters_hi", "key_points_en", "key_points_hi",
    "key_figures_en", "key_figures_hi", "whatsapp_caption", "body_en", "body_hi",
    "context_and_trigger", "mechanism_of_impact", "forward_outlook", "key_points", "key_figures",
    "materiality_reason", "market_lens",
]


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        yield " ".join(str(v) for v in value.values())
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def split_post(content: str) -> tuple:
    """(front matter dict, body) of a Hugo file."""
    match = re.match(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", content, re.S)
    if not match:
        return {}, content
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    try:
        meta = yaml.load(match.group(1), Loader=loader)
    except yaml.YAMLError:
        # Unreadable front matter is checked as plain text rather than waved through
        return {}, content
    return (meta if isinstance(meta, dict) else {}), match.group(2)


def check_post(content: str) -> list:
    meta, body = split_post(content)
    parts = [s for name in _SHOWN for s in _strings(meta.get(name))]
    return check_text(*parts, body)


# ---------------------------------------------------------------------------
# The gate before publishing
# ---------------------------------------------------------------------------

def quarantine(files: dict) -> tuple:
    """Split the files about to be written into (allowed, held).

    A story's English and Hindi files stand or fall together. Each held entry keeps
    the drafts, so that a wrongly held story can be looked at and restored.
    """
    stories = {}
    for path, content in files.items():
        if path.startswith("content/") and not path.endswith("_index.md"):
            stories.setdefault(re.sub(r"(\.hi)?\.md$", "", path), {})[path] = content
    allowed, held = dict(files), []
    for story, drafts in stories.items():
        reasons = list(dict.fromkeys(r for content in drafts.values() for r in check_post(content)))
        if not reasons:
            continue
        meta = split_post(drafts.get(story + ".md") or next(iter(drafts.values())))[0]
        links = meta.get("source_links") or [{}]
        held.append({"story": story.rsplit("/", 1)[-1], "title": str(meta.get("title", "")), "reasons": reasons,
                     "source": meta.get("source_url") or links[0].get("url", ""), "drafts": drafts})
        for path in drafts:
            del allowed[path]
    return allowed, held
