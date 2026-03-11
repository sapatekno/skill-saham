#!/usr/bin/env python3
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Dict, List, Tuple

from core.common import Article

SOURCE_TIERS = {
    "wsj_markets": 1.0,
    "nyt_business": 1.0,
    "yahoo_rss": 0.9,
    "google_news": 0.85,
    "bing_news": 0.85,
    "coindesk": 0.85,
    "investing_news": 0.8,
    "gdelt": 0.75,
}

CRYPTO_SOURCE_TIER_OVERRIDE = {
    "coindesk": 1.0,
    "google_news": 0.9,
    "bing_news": 0.88,
    "yahoo_rss": 0.78,
    "investing_news": 0.82,
    "gdelt": 0.65,
    "wsj_markets": 0.72,
    "nyt_business": 0.72,
}

POS_WORDS = {
    "beat",
    "beats",
    "strong",
    "growth",
    "record",
    "surge",
    "up",
    "rally",
    "bullish",
    "upgrade",
    "expands",
    "profit",
    "approval",
}
NEG_WORDS = {
    "miss",
    "misses",
    "weak",
    "drop",
    "down",
    "bearish",
    "downgrade",
    "lawsuit",
    "ban",
    "risk",
    "fraud",
    "loss",
    "warning",
    "probe",
}

EVENT_KEYWORDS: Dict[str, Tuple[set, float]] = {
    "earnings": ({"earnings", "revenue", "guidance", "eps", "quarter", "profit"}, 1.0),
    "regulatory": ({"sec", "ojk", "fda", "regulator", "regulatory", "ban", "approval"}, 1.0),
    "macro": ({"inflation", "interest rate", "fed", "cpi", "jobs report", "gdp"}, 0.8),
    "mna": ({"acquire", "acquisition", "merger", "takeover"}, 0.8),
    "product": ({"launch", "product", "chip", "model", "partnership"}, 0.6),
    "legal": ({"lawsuit", "court", "settlement", "investigation", "probe"}, 0.9),
}

CRYPTO_EVENT_IMPACT = {
    "earnings": 0.65,
    "regulatory": 0.9,
    "macro": 0.65,
    "mna": 0.7,
    "product": 0.85,
    "legal": 0.8,
    "generic": 0.5,
}

SURPRISE_POS = {"beat", "above expectation", "raises guidance", "stronger than expected"}
SURPRISE_NEG = {"miss", "below expectation", "cuts guidance", "weaker than expected"}


@dataclass
class SentimentFeatures:
    sentiment_score: float
    relevance_score: float
    confidence_score: float
    surprise_score: float
    high_impact_event: bool
    event_type: str
    source_tier_score: float
    source_tiers: Dict[str, float]
    positive_articles: int
    negative_articles: int
    neutral_articles: int
    gated: bool

    def to_context(self) -> Dict[str, float]:
        return {
            "score": self.sentiment_score,
            "confidence": self.confidence_score,
            "surprise": self.surprise_score,
            "relevance": self.relevance_score,
            "high_impact": 1.0 if self.high_impact_event else 0.0,
            "gated": 1.0 if self.gated else 0.0,
        }


def _parse_age_hours(published_at: str, now: datetime) -> float:
    if not published_at:
        return 48.0
    try:
        dt = parsedate_to_datetime(published_at)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (now - dt.astimezone(timezone.utc)).total_seconds() / 3600.0)
    except Exception:
        return 48.0


def _title_polarity(title: str) -> int:
    t = title.lower()
    pos = sum(1 for w in POS_WORDS if w in t)
    neg = sum(1 for w in NEG_WORDS if w in t)
    if pos > neg:
        return 1
    if neg > pos:
        return -1
    return 0


def _relevance_score(symbol: str, title: str) -> float:
    t = title.lower()
    s = symbol.lower().replace("-", "")
    if s in t:
        return 1.0
    if s.replace("usdt", "").replace("usd", "") in t:
        return 0.85
    return 0.45


def _event_type(title: str) -> Tuple[str, float]:
    t = title.lower()
    best = ("generic", 0.4)
    for etype, (keys, impact) in EVENT_KEYWORDS.items():
        for k in keys:
            if k in t and impact > best[1]:
                best = (etype, impact)
                break
    return best


def _source_tier(scope: str, source: str) -> float:
    if scope == "kripto":
        return CRYPTO_SOURCE_TIER_OVERRIDE.get(source, SOURCE_TIERS.get(source, 0.68))
    return SOURCE_TIERS.get(source, 0.7)


def _event_impact(scope: str, event_type: str, base_impact: float) -> float:
    if scope == "kripto":
        return CRYPTO_EVENT_IMPACT.get(event_type, base_impact)
    return base_impact


def _surprise(title: str) -> float:
    t = title.lower()
    pos = sum(1 for w in SURPRISE_POS if w in t)
    neg = sum(1 for w in SURPRISE_NEG if w in t)
    if pos == 0 and neg == 0:
        return 0.0
    return max(-1.0, min(1.0, (pos - neg) / max(1, pos + neg)))


def compute_advanced_sentiment(scope: str, symbol: str, articles: List[Article], sources_ok: List[str]) -> SentimentFeatures:
    now = datetime.now(timezone.utc)
    if not articles:
        return SentimentFeatures(
            sentiment_score=0.0,
            relevance_score=0.0,
            confidence_score=0.0,
            surprise_score=0.0,
            high_impact_event=False,
            event_type="none",
            source_tier_score=0.0,
            source_tiers={},
            positive_articles=0,
            negative_articles=0,
            neutral_articles=0,
            gated=True,
        )

    weighted_sent = 0.0
    weighted_rel = 0.0
    weighted_surprise = 0.0
    total_w = 0.0
    pos = 0
    neg = 0
    neu = 0
    source_tiers = {s: _source_tier(scope, s) for s in sources_ok}
    source_tier_score = sum(source_tiers.values()) / max(1, len(source_tiers))

    event_hits: Dict[str, int] = {}
    max_impact = 0.0

    for a in articles[:50]:
        tier = _source_tier(scope, a.source)
        rel = _relevance_score(symbol, a.title)
        polarity = _title_polarity(a.title)
        if polarity > 0:
            pos += 1
        elif polarity < 0:
            neg += 1
        else:
            neu += 1
        age_hours = _parse_age_hours(a.published_at, now)
        decay = 0.5 ** (age_hours / 36.0)
        etype, impact_raw = _event_type(a.title)
        impact = _event_impact(scope, etype, impact_raw)
        event_hits[etype] = event_hits.get(etype, 0) + 1
        max_impact = max(max_impact, impact)
        surprise = _surprise(a.title)

        w = tier * rel * decay * (0.8 + impact * 0.2)
        total_w += w
        weighted_sent += polarity * w
        weighted_rel += rel * w
        weighted_surprise += surprise * w

    if total_w <= 0:
        score = 0.0
        rel_score = 0.0
        surprise_score = 0.0
    else:
        score = weighted_sent / total_w
        rel_score = weighted_rel / total_w
        surprise_score = weighted_surprise / total_w

    event_type = max(event_hits.items(), key=lambda kv: kv[1])[0] if event_hits else "none"
    diversity = min(1.0, len(set(sources_ok)) / 4.0)
    volume = min(1.0, len(articles) / 20.0)
    confidence = max(
        0.0,
        min(1.0, (0.33 * diversity) + (0.32 * rel_score) + (0.20 * source_tier_score) + (0.15 * volume)),
    )
    gate_threshold = 0.38 if scope == "kripto" else 0.45
    gated = confidence < gate_threshold
    if gated:
        damp = 0.55 if scope == "kripto" else 0.35
        score *= damp
        surprise_score *= 0.65 if scope == "kripto" else 0.5

    high_impact = max_impact >= (0.95 if scope == "kripto" else 0.9) and abs(score) >= 0.18
    if abs(surprise_score) > 0.2:
        score += 0.2 * surprise_score
    score = max(-1.0, min(1.0, score))

    return SentimentFeatures(
        sentiment_score=round(score, 4),
        relevance_score=round(rel_score, 4),
        confidence_score=round(confidence, 4),
        surprise_score=round(surprise_score, 4),
        high_impact_event=high_impact,
        event_type=event_type,
        source_tier_score=round(source_tier_score, 4),
        source_tiers=source_tiers,
        positive_articles=pos,
        negative_articles=neg,
        neutral_articles=neu,
        gated=gated,
    )
