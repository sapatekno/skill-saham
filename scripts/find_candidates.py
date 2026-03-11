#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parent.parent))

from backtest_training import PRODUCTION_PROFILE_PATH, UNIVERSE
from core.common import OUTPUT_DIR, ensure_dirs, read_json
from core.fetch_news import fetch_news
from core.fetch_prices import fetch_prices
from core.technical import compute_signal_and_components

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "candidate_list_output.md"

SECTOR_MAP = {
    "indo": {
        "BBCA": "bank",
        "BBRI": "bank",
        "BMRI": "bank",
        "TLKM": "telecom",
        "ASII": "auto",
        "INDF": "consumer",
        "ADRO": "energy",
    },
    "us": {
        "AAPL": "tech",
        "MSFT": "tech",
        "NVDA": "semiconductor",
        "TSLA": "auto_ev",
        "META": "internet",
        "AMD": "semiconductor",
        "JPM": "bank",
    },
    "kripto": {
        "BTCUSDT": "layer1_store",
        "ETHUSDT": "layer1_smart_contract",
        "SOLUSDT": "layer1_smart_contract",
        "BNBUSDT": "exchange_chain",
        "XRPUSDT": "payments",
        "ADAUSDT": "layer1_smart_contract",
        "AVAXUSDT": "layer1_smart_contract",
    },
}


def _clip01(v: float) -> float:
    return max(0.0, min(1.0, v))


def _render_template(values: Dict[str, str]) -> str:
    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    out = tpl
    for k, v in values.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def _score_symbol(scope: str, symbol: str, prices, news, params: Dict) -> Tuple[float, Dict]:
    candles = prices.candles
    closes = [c.close for c in candles]
    last = closes[-1]
    support = min(c.low for c in candles[-90:])
    resistance = max(c.high for c in candles[-90:])
    news_ctx = news.sentiment_context()
    comps = compute_signal_and_components(candles, params, sentiment_score=news.sentiment_score, sentiment_ctx=news_ctx)
    sig = int(comps.get("signal", 0))
    action = "beli" if sig > 0 else "jual" if sig < 0 else "tunggu"

    # Stage scores (0..100)
    adx = float(comps.get("adx", 0.0))
    trend_raw = float(comps.get("trend", 0.0))
    trend_regime = _clip01(((trend_raw + 1.0) / 2.0) * (0.6 + min(0.4, adx / 50.0))) * 100.0

    rsi = float(comps.get("rsi14", 50.0))
    macd_hist = float(comps.get("macd_hist", 0.0))
    mom_rsi = 1.0 - (abs(rsi - 50.0) / 50.0)
    mom_macd = _clip01(0.5 + (macd_hist * 20.0))
    momentum = _clip01((mom_rsi * 0.45) + (mom_macd * 0.55)) * 100.0

    breakout_dist = _clip01((last - support) / max(1e-9, resistance - support))
    vcp_ok = float(comps.get("vcp_ok", 0.0))
    setup_quality = _clip01((breakout_dist * 0.75) + (vcp_ok * 0.25)) * 100.0

    sentiment_fusion = _clip01(
        0.5 + (float(news.sentiment_score) * 0.4) + (float(news.confidence_score) - 0.5) * 0.35
    ) * 100.0

    risk_pct_capital = float(comps.get("risk_pct_capital", 0.0))
    risk_score = _clip01(1.0 - (risk_pct_capital / 0.02)) * 100.0

    final_score = (
        (trend_regime * 0.28)
        + (momentum * 0.22)
        + (setup_quality * 0.20)
        + (sentiment_fusion * 0.18)
        + (risk_score * 0.12)
    )
    reason = (
        f"Trend/regime {trend_regime:.1f}, momentum {momentum:.1f}, setup {setup_quality:.1f}, "
        f"sentiment {sentiment_fusion:.1f}, risk {risk_score:.1f}"
    )
    return final_score, {
        "symbol": symbol,
        "scope": scope,
        "sector_theme": SECTOR_MAP.get(scope, {}).get(symbol, "unknown"),
        "action": action,
        "score_total": round(final_score, 2),
        "score_trend_regime": round(trend_regime, 2),
        "score_momentum": round(momentum, 2),
        "score_setup_quality": round(setup_quality, 2),
        "score_sentiment_fusion": round(sentiment_fusion, 2),
        "score_risk_engine": round(risk_score, 2),
        "today_price": round(float(prices.today_price or last), 4),
        "support": round(float(support), 4),
        "resistance": round(float(resistance), 4),
        "sentiment_score": float(news.sentiment_score),
        "sentiment_confidence": float(news.confidence_score),
        "event_type": news.event_type,
        "risk_pct_capital": round(risk_pct_capital, 6),
        "price_sources_ok": prices.sources_ok,
        "news_sources_ok": news.sources_ok,
        "ranking_reason": reason,
    }


def _diversified_top(cands: List[Dict], top_k: int) -> List[Dict]:
    picked: List[Dict] = []
    per_theme: Dict[str, int] = {}
    for c in sorted(cands, key=lambda x: x["score_total"], reverse=True):
        theme = c.get("sector_theme", "unknown")
        if per_theme.get(theme, 0) >= 2 and len(picked) < top_k:
            continue
        picked.append(c)
        per_theme[theme] = per_theme.get(theme, 0) + 1
        if len(picked) >= top_k:
            return picked
    if len(picked) < top_k:
        existing = {x["symbol"] for x in picked}
        for c in sorted(cands, key=lambda x: x["score_total"], reverse=True):
            if c["symbol"] in existing:
                continue
            picked.append(c)
            if len(picked) >= top_k:
                break
    return picked


def run(scope: str, top_k: int = 5) -> Dict:
    ensure_dirs()
    universe = UNIVERSE[scope]
    profile = read_json(PRODUCTION_PROFILE_PATH, {})
    params = (
        profile.get("scopes", {}).get(scope, {}).get("params")
        or {
            "sma_fast": 20,
            "sma_slow": 50,
            "rsi_buy": 35.0,
            "rsi_sell": 68.0,
            "sentiment_weight": 0.8,
            "adx_min": 18.0,
            "atr_mult": 2.0,
            "risk_pct": 0.01,
            "vcp_mode": "FILTER",
            "capital": 100000.0,
        }
    )

    passes: List[Dict] = []
    fails: List[Dict] = []

    for symbol in universe:
        prices = fetch_prices(scope, symbol)
        news = fetch_news(scope, symbol)
        fail_reasons = []
        if len(prices.sources_ok) < 3:
            fail_reasons.append("PRICE_SOURCES_LT_3")
        if len(news.sources_ok) < 3:
            fail_reasons.append("NEWS_SOURCES_LT_3")
        if len(prices.candles) < 220:
            fail_reasons.append("CANDLES_LT_220")
        if fail_reasons:
            fails.append(
                {
                    "symbol": symbol,
                    "scope": scope,
                    "reason_codes": fail_reasons,
                    "price_sources_ok": prices.sources_ok,
                    "price_sources_failed": prices.sources_failed,
                    "news_sources_ok": news.sources_ok,
                    "news_sources_failed": news.sources_failed,
                }
            )
            continue

        score, row = _score_symbol(scope, symbol, prices, news, params)
        if row["risk_pct_capital"] > 0.02:
            fails.append(
                {
                    "symbol": symbol,
                    "scope": scope,
                    "reason_codes": ["RISK_CAP_BREACH_GT_2PCT"],
                    "risk_pct_capital": row["risk_pct_capital"],
                    "price_sources_ok": prices.sources_ok,
                    "news_sources_ok": news.sources_ok,
                }
            )
            continue
        passes.append(row)

    top = _diversified_top(passes, top_k)
    for i, row in enumerate(top, start=1):
        row["rank"] = i

    now_utc = datetime.now(timezone.utc)
    now_wib = now_utc.astimezone(ZoneInfo("Asia/Jakarta")).strftime("%Y-%m-%d %H:%M:%S WIB")
    payload = {
        "status": "OK",
        "scope": scope,
        "run_at": now_utc.isoformat(),
        "run_at_wib": now_wib,
        "top_k": top_k,
        "candidate_count_passed": len(passes),
        "candidate_count_failed": len(fails),
        "top_candidates": top,
        "failed_candidates": fails,
    }

    stamp = now_utc.strftime("%Y%m%d_%H%M%S")
    out_json = OUTPUT_DIR / f"candidate_list_{scope}_{stamp}.json"
    out_md = OUTPUT_DIR / f"candidate_list_{scope}_{stamp}.md"
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=True), encoding="utf-8")

    cand_lines = []
    for c in top:
        cand_lines.append(
            f"{c['rank']}. {c['symbol']} ({c['sector_theme']}) - score {c['score_total']} - aksi {c['action']} - {c['ranking_reason']}"
        )
    fail_lines = []
    for f in fails:
        fail_lines.append(f"- {f['symbol']}: {', '.join(f['reason_codes'])}")
    md = _render_template(
        {
            "scope": scope,
            "run_at_wib": now_wib,
            "top_k": str(top_k),
            "candidate_count_passed": str(len(passes)),
            "candidate_count_failed": str(len(fails)),
            "candidate_lines": "\n".join(cand_lines) or "- N/A",
            "fail_lines": "\n".join(fail_lines) or "- N/A",
            "json_path": str(out_json),
        }
    )
    out_md.write_text(md, encoding="utf-8")

    payload["report_markdown"] = str(out_md)
    payload["report_json"] = str(out_json)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Find top candidate symbols before per-symbol analysis.")
    parser.add_argument("--scope", required=True, choices=["indo", "us", "kripto"])
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    result = run(args.scope, max(1, args.top_k))
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
