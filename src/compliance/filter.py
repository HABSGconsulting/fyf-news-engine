"""Deterministic distributor compliance check, run just before anything reaches the site.

The publisher is an AMFI-registered Mutual Fund Distributor, so the site carries investor
education only. A story is held back if what a reader would see names a fund house or
scheme, mentions a new fund offer, ranks funds, gives a view on a stock or IPO, is about one
company's shares or a public issue, tells the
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
    r"|म्यूचुअल फंड निवेश बाज़?ा?र के जोखिमों के अधीन हैं[^।.\n]*[।.]?",
    re.I)

# Fund houses. Longer names first so that the reason names the whole brand.
_BRANDS = [
    "Aditya Birla Sun Life", "Baroda BNP Paribas", "Franklin Templeton", "Mahindra Manulife",
    "Canara Robeco", "ICICI Prudential", "The Wealth Company", "Motilal Oswal", "Parag Parikh",
    "Franklin India", "Nippon India", "Jio BlackRock", "JioBlackRock", "Mirae Asset", "JM Financial",
    "Bank of India", "WhiteOak Capital", "Old Bridge", "Angel One", "360 ONE", "Capitalmind",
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
    ("names a fund house", r"(?:एसबीआई|एचडीएफसी|आईसीआईसीआई प्रूडेंशियल|एक्सिस|कोटक|निप्पॉन|टाटा|मोतीलाल ओसवाल)"
                           r"\s+(?:म्यूचुअल फंड|एएमसी)"),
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
    r"double[\s-]digit|\d+(?:\.\d+)?\s?%)\s+)*(?:returns?|yields?)\b")
# A bank deposit or a small savings scheme does pay a contracted rate: stating it is a fact
_DEPOSIT = re.compile(r"(?i)\b(?:FDs?|fixed deposits?|term deposits?|recurring deposits?|small savings|post office|"
                      r"Kisan Vikas Patra|National Savings Certificate|PPF|EPF|provident fund|Sukanya)\b")
_FUNDS = re.compile(r"(?i)\b(?:(?:mutual|debt|equity|index|liquid|cap|hybrid|gold|this|the|new) funds?|"
                    r"ETFs?|InvITs?|REITs?|IPOs?|market[- ]linked)\b")
# A warning against such promises is the education we want
_WARNS = re.compile(r"(?i)\b(?:warn\w*|beware|fraud\w*|scams?|fake|illegal|unregistered|banned?|bans|no|not|never|"
                    r"cannot|can't|don't|without|caution\w*|alert)\b")

_COMPILED = [(label, re.compile(rx)) for label, rx in _AMC_RULES + _RULES]


def check_text(*parts) -> list:
    """Reasons to hold a story back, each 'rule: matched words'. Empty list means it may go out."""
    text = "\n".join(str(p) for p in parts if p)
    text = _WARNINGS.sub(" ", text.replace("’", "'"))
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
# Headlines about company results, one company's shares or a public issue (24 December 2026): the
# desk is for mutual fund education, so these stay off the site. Only the
# headline is judged, and a regulator changing its rules still goes out.
# ---------------------------------------------------------------------------

_PUBLIC_ISSUE = (
    r"(?i)\b(?:IPOs?|QIP|OFS|offer[- ]for[- ]sale|public (?:issues?|offers?|offerings?|share sale)|price band|"
    r"anchor (?:book|investors?)|rights issues?|bonus (?:issues?|shares?)|(?:share )?buy[- ]?backs?|stock splits?|"
    r"ex[- ](?:date|dividend|bonus)|SME (?:IPO|issue)|listing (?:gains?|premium|day)|stock market debuts?|"
    r"debuts? on (?:the )?(?:stock )?(?:markets?|exchanges?)|start trading on (?:the )?(?:stock )?exchanges|"
    r"record date|shareholders? (?:need to know|should (?:know|watch))|shares? list(?:s|ed)?\b|upcoming share offering)"
    r"|आईपीओ|बायबैक|प्राइस बैंड|सार्वजनिक निर्गम|बोनस (?:शेयर|इश्यू)|राइट्स इश्यू|स्टॉक स्प्लिट"
)
_DIVIDEND = (
    r"(?i)(?:\b(?:declares?|announces?|last (?:day|chance)|record date)\b[^\n]{0,60}?\bdividends?\b"
    r"|\bdividends?\b[^\n]{0,40}?(?:per share|record date|(?:Rs|Re|₹) ?\d)|(?:Rs|₹) ?\d+/share\b)"
)
_MOVES = (r"(?:drop|fall|surg|jump|plung|rall|slid|slump|gain|ris|hit|tank|crash|soar|climb|sink|dip|rebound|zoom|"
          r"declin|tumbl|correct|shar(?:es|e) react|react)\w*")
# Words that make "shares" mean a market or a sector, not one company
_NOT_A_COMPANY = (r"(?:Indian|Asian|US|U\.S\.|Global|World|European|Chinese|Japanese|Bank|Banking|IT|Metal|Auto|"
                  r"Pharma|PSU|Small|Mid|Large|Smallcap|Midcap|Largecap|Market|Tech|FMCG|Energy|Realty|Defence|Broker|"
                  r"City|Gas|Foreign|Listed|Unlisted|Physical|Unpaid|Promoter|Your|These|Some|Telecom|Sugar|Steel)")
_COMPANY_SHARES = (
    rf"\b(?!{_NOT_A_COMPANY}\b)[A-Z][A-Za-z0-9&.'-]*(?:\s+[A-Z][A-Za-z0-9&.'-]*){{0,3}}\s+"
    rf"(?:[Ss]hares?|[Ss]tock)\s+(?:price\s+)?(?:{_MOVES}|in focus|face|under pressure|hit|down|up\s+\d)"
    r"|[;:,]\s*(?:the\s+)?(?:stock|shares|stocks(?=\s+react))\s+(?i:" + _MOVES + r")"
    r"|\b(?i:shares of)\s+(?!" + _NOT_A_COMPANY + r"\b)[A-Z]"
    r"|(?i:\b(?:block|bulk) deals?\b)"
    r"|(?i:\b(?:trims?|offloads?|sells?|strengthens?)\b[^\n]{0,30}?\bstakes?\b)"
    r"|\b(?!" + _NOT_A_COMPANY + r"\b)[A-Z][\w&.'-]*\s+(?i:shares|stock)\s+[^\n]{0,10}?\d+(?:\.\d+)?\s?%"
    r"|(?i:\b(?:last chance|buy)\b[^\n]{0,60}?\b(?:shares|stocks?)\b[^\n]{0,30}?\b(?:dividends?|bonus|split)\b)"
    r"|(?<!Nifty )(?i:\b\d+\+? (?:[\w-]+ )?stocks\b)"
    r"|\b(?:Tata|Vedanta|Adani|Reliance|Bajaj)(?: group)? stocks\b"
    r"|\b(?!(?:Sensex|Nifty|Rupee|Gold|Silver|Oil|Crude|Bitcoin|Market|Markets|India|Index)\b)"
    r"[A-Z][a-z]+(?:\s+[A-Z][\w&.'-]*){0,3}\s+(?:rallies|surges)\s+\d+(?:\.\d+)?\s?%"
)
# A regulator changing its own rules is policy news, even when the rules are about share issues
_RULE_CHANGE = re.compile(
    r"^(?:New\s+)?(?:SEBI|Sebi|RBI|IRDAI|CBDT|सेबी)\b(?!.*(?i:\b(?:bans?|bars?|approv\w*|nod|gets?|penalt\w+ on)\b))")
# A government or central bank buying back its own bonds is not a company story
_BOND_BUYBACK = re.compile(r"(?i)\b(?:bond|g-sec|gilt|treasury)\b[^\n]*buy[- ]?back|buy[- ]?back[^\n]*\b(?:bond|g-sec|gilt)s?\b")
# Company results (25 December 2026): quarterly figures, earnings and profit news stay off the site
_MOVED = (r"(?:jump|surg|soar|zoom|ris|grow|gain|climb|up|dip|drop|fall|slump|slid|plung|declin|tumbl|"
          r"narrow|widen|doubl|tripl)(?:s|es|ed|ing|e)?")
_RESULTS = (
    r"(?i)(?:\bQ[1-4]\b[^\n]{0,60}?\b(?:results?|earnings|profits?|loss(?:es)?|revenue|growth)\b"
    r"|\b(?:results?|earnings|profits?|loss(?:es)?|revenue|growth)\b[^\n]{0,30}?\bQ[1-4]\b"
    r"|\bquarterly (?:(?:net )?(?:profit|loss(?:es)?)|results?|earnings)\b"
    r"|\bearnings\b(?! (?:on|from) your)(?<!post-tax earnings)(?<!your earnings)(?<!interest earnings)(?<!new earnings)(?<!into earnings)"
    r"|\b(?:net profit|profits?|revenue|margins)\s+(?:" + _MOVED + r"|growth|warning|guidance)\b"
    r"|\b\d+(?:\.\d+)?\s?% (?:(?:net )?profit|revenue) (?:jump|surge|growth|rise|drop|decline|fall)\b"
    r"|\b(?:reports?|posts?)\b[^\n]{0,40}?\b(?:profits?|revenue)\b"
    r"|\bturns? profitable\b)"
    r"|तिमाही (?:के )?(?:नतीज|परिणाम)|(?:तिमाही|Q[1-4])[^\n]{0,30}?(?:मुनाफ|घाट)"
)
_HEADLINE_RULES = [
    ("company results", re.compile(_RESULTS)),
    ("public issue of one company", re.compile(_PUBLIC_ISSUE)),
    ("one company's shares", re.compile(_DIVIDEND)),
    ("one company's shares", re.compile(_COMPANY_SHARES)),
]


def check_headline(title: str) -> list:
    """Reasons to hold back a story whose headline is about one company's shares or a public issue."""
    title = " ".join(str(title or "").replace("’", "'").split())
    if not title or _RULE_CHANGE.search(title) or _BOND_BUYBACK.search(title):
        return []
    for label, rx in _HEADLINE_RULES:
        match = rx.search(title)
        if match:
            return [f"{label}: {match.group(0).strip()[:80]}"]
    return []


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
    reasons = check_text(*parts, body)
    # The Hindi headline of a rule change says the same thing, so it is not judged on its own
    if not _RULE_CHANGE.search(" ".join(str(meta.get("title") or "").split())):
        for name in ("title", "title_hi", "headline"):
            found = check_headline(meta.get(name))
            if found:
                return reasons + [r for r in found if r not in reasons]
    return reasons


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
