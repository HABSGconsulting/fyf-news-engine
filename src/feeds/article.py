"""Get the body of an article or press release, so the model is not guessing from a headline.

Only items about to be written up are fetched. If the page cannot be read, the
feed summary is used instead.
"""
import html
import io
import json
import re
from html.parser import HTMLParser

import requests

MAX_CHARS = 6000
_SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript", "select"}  # not "form": PIB wraps all text in one


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.inside = 0
        self.parts, self.current = [], []

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        elif tag in ("p", "li", "td"):
            self._flush()
            self.inside += 1

    def handle_endtag(self, tag):
        if tag in _SKIP and self.skip:
            self.skip -= 1
        elif tag in ("p", "li", "td") and self.inside:
            self._flush()
            self.inside -= 1

    def handle_data(self, data):
        if self.inside and not self.skip:
            self.current.append(data)

    def _flush(self):
        text = " ".join(" ".join(self.current).split())
        if len(text) >= 60 and text not in self.parts:
            self.parts.append(text)
        self.current = []


def extract(page: str) -> str:
    parser = _Paragraphs()
    parser.feed(page)
    parser.close()
    parser._flush()
    return " ".join(parser.parts)[:MAX_CHARS]


def embedded_body(page: str) -> str:
    """Many publishers carry the whole article as structured data in the page."""
    match = re.search(r'"articleBody"\s*:\s*("(?:[^"\\]|\\.)*")', page)
    if not match:
        return ""
    try:
        return " ".join(html.unescape(json.loads(match.group(1), strict=False)).split())[:MAX_CHARS]
    except ValueError:
        return ""


def pdf_text(data: bytes) -> str:
    """SEBI publishes its releases as PDF files."""
    from pypdf import PdfReader

    pages = PdfReader(io.BytesIO(data)).pages[:6]
    return " ".join(" ".join((p.extract_text() or "").split()) for p in pages)[:MAX_CHARS]


def _fetch(url: str):
    response = requests.get(url, headers={"User-Agent": "FYF-NewsEngine/1.0"}, timeout=20)
    response.raise_for_status()
    return response


def _page_text(url: str) -> str:
    if url.lower().endswith(".pdf"):
        return pdf_text(_fetch(url).content)
    page = _fetch(url).text
    if "sebi.gov.in" in url:
        link = re.search(r"file=(https?://[^'\"&]+\.pdf)", page)
        if link:
            return pdf_text(_fetch(link.group(1)).content)
    return embedded_body(page) or extract(page)


def source_text(item: dict) -> str:
    """The fullest text we can get: the page, the feed's own body, the summary, the title."""
    best = max(item.get("body", ""), item.get("summary", ""), key=len)
    url = (item.get("url") or "").replace("PressReleaseIframePage.aspx", "PressReleasePage.aspx")
    if url.startswith("http"):
        try:
            page = _page_text(url)
            if len(page) > len(best):
                return page
        except Exception as e:
            print(f"  [ARTICLE] not readable ({type(e).__name__}): {url[:90]}")
    return best or item.get("title", "")
