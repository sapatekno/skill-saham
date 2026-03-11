#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, List, Tuple

from core.common import Article
from core.http_utils import HttpError, get_json, get_text, q
from core.sentiment_advanced import compute_advanced_sentiment

POSITIVE_WORDS = {
    "surge",
    "rise",
    "gain",
    "growth",
    "bullish",
    "beat",
    "record",
    "up",
    "upgrade",
    "strong",
}
NEGATIVE_WORDS = {
    "drop",
    "fall",
    "loss",
    "bearish",
    "miss",
    "downgrade",
    "weak",
    "down",
    "risk",
    "lawsuit",
}


@dataclass
class NewsFetchResult:
    scope: str
    articles: List[Article]
    sources_ok: List[str]
    sources_failed: Dict[str, str]
    sentiment_score: float
    relevance_score: float
    confidence_score: float
    surprise_score: float
    high_impact_event: bool
    event_type: str
    source_tier_score: float
    source_tiers: Dict[str, float]
    sentiment_gated: bool

    def sentiment_context(self) -> Dict[str, float]:
        return {
            "score": self.sentiment_score,
            "confidence": self.confidence_score,
            "surprise": self.surprise_score,
            "relevance": self.relevance_score,
            "high_impact": 1.0 if self.high_impact_event else 0.0,
            "source_tier": self.source_tier_score,
            "gated": 1.0 if self.sentiment_gated else 0.0,
            "scope_kripto": 1.0 if self.scope == "kripto" else 0.0,
        }


def _parse_rss(xml_text: str, source_name: str, max_items: int = 12) -> List[Article]:
    root = ET.fromstring(xml_text)
    out: List[Article] = []
    items = root.findall(".//item")
    for item in items[:max_items]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        if not title or not link:
            continue
        out.append(Article(source=source_name, title=title, url=link, published_at=pub))
    return out


def _score_title(title: str) -> int:
    words = re.findall(r"[a-zA-Z]+", title.lower())
    pos = sum(1 for w in words if w in POSITIVE_WORDS)
    neg = sum(1 for w in words if w in NEGATIVE_WORDS)
    return pos - neg


def _fetch_google_news(query: str) -> List[Article]:
    url = f"https://news.google.com/rss/search?q={q(query)}"
    return _parse_rss(get_text(url), "google_news")


def _fetch_bing_news(query: str) -> List[Article]:
    url = f"https://www.bing.com/news/search?q={q(query)}&format=rss"
    return _parse_rss(get_text(url), "bing_news")


def _fetch_yahoo_rss(symbol: str) -> List[Article]:
    url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={q(symbol)}&region=US&lang=en-US"
    return _parse_rss(get_text(url), "yahoo_rss")


def _fetch_gdelt(query: str) -> List[Article]:
    url = (
        "https://api.gdeltproject.org/api/v2/doc/doc"
        f"?query={q(query)}&mode=ArtList&maxrecords=20&format=json&sort=HybridRel"
    )
    data = get_json(url)
    rows = data.get("articles") or []
    out: List[Article] = []
    for row in rows[:12]:
        title = (row.get("title") or "").strip()
        link = (row.get("url") or "").strip()
        pub = (row.get("seendate") or "").strip()
        if not title or not link:
            continue
        out.append(Article(source="gdelt", title=title, url=link, published_at=pub))
    return out


def _fetch_coindesk() -> List[Article]:
    url = "https://www.coindesk.com/arc/outboundfeeds/rss/"
    return _parse_rss(get_text(url), "coindesk")


def _fetch_wsj_markets() -> List[Article]:
    url = "https://feeds.a.dj.com/rss/RSSMarketsMain.xml"
    return _parse_rss(get_text(url), "wsj_markets")


def _fetch_nyt_business() -> List[Article]:
    url = "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"
    return _parse_rss(get_text(url), "nyt_business")


def _fetch_investing_news() -> List[Article]:
    url = "https://www.investing.com/rss/news.rss"
    return _parse_rss(get_text(url), "investing_news")


def _query_for(scope: str, symbol: str) -> str:
    sym = symbol.upper()
    if scope == "kripto":
        return f"{sym} crypto price"
    if scope == "indo":
        return f"{sym} saham Indonesia"
    return f"{sym} stock"


def fetch_news(scope: str, symbol: str, min_sources: int = 3) -> NewsFetchResult:
    query = _query_for(scope, symbol)
    sources_ok: List[str] = []
    sources_failed: Dict[str, str] = {}
    articles: List[Article] = []

    def run(name: str, fn) -> None:
        nonlocal articles
        try:
            got = fn()
            if got:
                sources_ok.append(name)
                articles.extend(got)
            else:
                sources_failed[name] = "empty"
        except Exception as exc:
            sources_failed[name] = str(exc)

    source_plan = [
        ("google_news", lambda: _fetch_google_news(query)),
        ("bing_news", lambda: _fetch_bing_news(query)),
        ("yahoo_rss", lambda: _fetch_yahoo_rss(symbol)),
        ("gdelt", lambda: _fetch_gdelt(query)),
        ("wsj_markets", _fetch_wsj_markets),
        ("nyt_business", _fetch_nyt_business),
        ("investing_news", _fetch_investing_news),
    ]
    if scope == "kripto":
        source_plan.insert(3, ("coindesk", _fetch_coindesk))

    for name, fn in source_plan:
        run(name, fn)
        if len(sources_ok) >= min_sources:
            break

    unique = {}
    for a in articles:
        unique[a.url] = a
    merged = list(unique.values())

    advanced = compute_advanced_sentiment(scope, symbol, merged, sources_ok)

    return NewsFetchResult(
        scope=scope,
        articles=merged,
        sources_ok=sources_ok,
        sources_failed=sources_failed,
        sentiment_score=advanced.sentiment_score,
        relevance_score=advanced.relevance_score,
        confidence_score=advanced.confidence_score,
        surprise_score=advanced.surprise_score,
        high_impact_event=advanced.high_impact_event,
        event_type=advanced.event_type,
        source_tier_score=advanced.source_tier_score,
        source_tiers=advanced.source_tiers,
        sentiment_gated=advanced.gated,
    )
