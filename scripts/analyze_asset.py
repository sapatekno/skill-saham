#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

sys.path.append(str(Path(__file__).resolve().parent.parent))

from core.chart_png import render_chart
from core.common import OUTPUT_DIR, AnalysisError, action_emoji, bounded_confidence_pct, ensure_dirs, fail, get_report_variant, round2
from core.fetch_news import fetch_news
from core.fetch_prices import fetch_prices
from core.technical import analyze_technical

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def _load_template() -> str:
    variant = get_report_variant().lower()
    path = TEMPLATE_DIR / f"analysis_output_{variant}.md"
    if not path.exists():
        path = TEMPLATE_DIR / "analysis_output_v1.md"
    return path.read_text(encoding="utf-8")


def _render_template(template: str, values: Dict[str, str]) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def _hard_fail(scope: str, symbol: str, reason_code: str, message: str, details: Dict) -> None:
    payload = {
        "status": "FAIL",
        "reason_code": reason_code,
        "message": message,
        "details": {"scope": scope, "symbol": symbol, **details},
    }
    print(json.dumps(payload, ensure_ascii=True, indent=2))


def run(scope: str, symbol: str) -> int:
    ensure_dirs()
    try:
        prices = fetch_prices(scope, symbol)

        if len(prices.sources_ok) < 3:
            raise fail(
                "PRICE_SOURCES_INSUFFICIENT",
                f"Valid price sources {len(prices.sources_ok)}/3",
                {
                    "price_sources_ok": prices.sources_ok,
                    "price_sources_failed": prices.sources_failed,
                },
            )
        if len(prices.candles) < 120:
            raise fail(
                "TECHNICAL_DATA_INSUFFICIENT",
                f"Candles available {len(prices.candles)} < 120",
                {
                    "price_sources_ok": prices.sources_ok,
                    "price_sources_failed": prices.sources_failed,
                },
            )

        news = fetch_news(scope, symbol)
        if len(news.sources_ok) < 3:
            raise fail(
                "NEWS_SOURCES_INSUFFICIENT",
                f"Valid news sources {len(news.sources_ok)}/3",
                {
                    "news_sources_ok": news.sources_ok,
                    "news_sources_failed": news.sources_failed,
                    "price_sources_ok": prices.sources_ok,
                    "price_sources_failed": prices.sources_failed,
                },
            )

        tech = analyze_technical(prices.candles, news.sentiment_score, sentiment_ctx=news.sentiment_context())
        score_abs = abs(float(tech.indicators.get("score", 0.0)))
        internal_conf = 0.50 + min(0.30, score_abs * 0.12) + min(0.15, float(news.confidence_score) * 0.15)
        confidence_pct = bounded_confidence_pct(internal_conf)
        action_display = f"{action_emoji(tech.action)} {tech.action.upper()}"
        ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        chart_path = OUTPUT_DIR / f"chart_{scope}_{symbol}_{ts_tag}.png"

        try:
            render_chart(
                prices.candles,
                tech.support,
                tech.resistance,
                tech.action,
                chart_path,
                forecast_price_3w=tech.forecast_price_3w,
                confidence_pct=confidence_pct,
            )
        except Exception as exc:
            raise fail(
                "CHART_RENDER_FAILED",
                "Unable to render chart",
                {
                    "error": str(exc),
                    "price_sources_ok": prices.sources_ok,
                    "news_sources_ok": news.sources_ok,
                },
            )

        technical_summary = tech.summary
        sample_news = news.articles[:6]
        news_summary = (
            f"Sentimen {news.sentiment_score:+.3f} (conf {news.confidence_score:.2f}, rel {news.relevance_score:.2f}, "
            f"surprise {news.surprise_score:+.2f}, event {news.event_type}, gated={news.sentiment_gated}) "
            f"dari {len(sample_news)} headline sample ({len(news.sources_ok)} sumber valid, tier {news.source_tier_score:.2f})."
        )
        sentiment_detail = "\n".join(
            f"- [{a.source}] {a.title} ({a.url})" for a in sample_news
        )

        template = _load_template()
        content = _render_template(
            template,
            {
                "scope": scope,
                "symbol": symbol,
                "status": "OK",
                "today_price": str(round2(prices.today_price) or "N/A"),
                "forecast_price": str(round2(tech.forecast_price_3w)),
                "action_display": action_display,
                "confidence_pct": str(confidence_pct),
                "buy_entry": str(round2(tech.buy_entry) or "N/A"),
                "take_profit": str(round2(tech.take_profit) or "N/A"),
                "ideal_sell": str(round2(tech.ideal_sell) or "N/A"),
                "support": str(round2(tech.support)),
                "resistance": str(round2(tech.resistance)),
                "price_sources_ok": ", ".join(prices.sources_ok),
                "news_sources_ok": ", ".join(news.sources_ok),
                "chart_path": str(chart_path),
                "technical_summary": technical_summary,
                "news_summary": news_summary,
                "sentiment_detail": sentiment_detail or "- N/A",
            },
        )

        out_md = OUTPUT_DIR / f"analysis_{scope}_{symbol}_{ts_tag}.md"
        out_json = OUTPUT_DIR / f"analysis_{scope}_{symbol}_{ts_tag}.json"
        out_md.write_text(content, encoding="utf-8")
        out_json.write_text(
            json.dumps(
                {
                    "status": "OK",
                    "scope": scope,
                    "symbol": symbol,
                    "today_price": round2(prices.today_price),
                    "forecast_price_3w": round2(tech.forecast_price_3w),
                    "action": tech.action,
                    "action_display": action_display,
                    "confidence_pct": confidence_pct,
                    "buy_entry": round2(tech.buy_entry),
                    "take_profit": round2(tech.take_profit),
                    "ideal_sell": round2(tech.ideal_sell),
                    "support": round2(tech.support),
                    "resistance": round2(tech.resistance),
                    "technical_summary": technical_summary,
                    "news_summary": news_summary,
                    "price_sources_ok": prices.sources_ok,
                    "news_sources_ok": news.sources_ok,
                    "chart_path": str(chart_path),
                    "report_markdown": str(out_md),
                },
                indent=2,
                ensure_ascii=True,
            ),
            encoding="utf-8",
        )
        print(
            json.dumps(
                {
                    "status": "OK",
                    "report_markdown": str(out_md),
                    "report_json": str(out_json),
                    "chart_path": str(chart_path),
                },
                ensure_ascii=True,
                indent=2,
            )
        )
        return 0
    except AnalysisError as err:
        _hard_fail(scope, symbol, err.payload.reason_code, err.payload.message, err.payload.details)
        return 2
    except Exception as exc:
        _hard_fail(scope, symbol, "UNHANDLED_ERROR", str(exc), {})
        return 3


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze stock/crypto for 3-week horizon")
    parser.add_argument("--scope", required=True, choices=["indo", "us", "kripto"])
    parser.add_argument("--symbol", required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.scope, args.symbol))


if __name__ == "__main__":
    main()
