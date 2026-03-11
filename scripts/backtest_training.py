#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parent.parent))

from core.common import OUTPUT_DIR, STATE_DIR, ensure_dirs, read_json, write_json
from core.chart_png import render_chart
from core.fetch_news import fetch_news
from core.fetch_prices import fetch_prices
from core.technical import RISK_CAP_MAX_PCT, compute_signal_and_components

UNIVERSE = {
    "indo": ["BBCA", "BBRI", "TLKM", "ASII", "BMRI", "INDF"],
    "us": ["AAPL", "MSFT", "NVDA", "TSLA", "META", "AMD", "JPM"],
    "kripto": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "AVAXUSDT"],
}

DEFAULT_STATE = {
    "score": 0,
    "params": {
        "sma_fast": 20,
        "sma_slow": 50,
        "rsi_buy": 35.0,
        "rsi_sell": 68.0,
        "sentiment_weight": 0.8,
        "adx_min": 18.0,
        "atr_mult": 2.0,
        "risk_pct": 0.01,
        "vcp_mode": "FILTER",
    },
    "last_updated": None,
}
PASS_ACC_THRESHOLD_BY_SCOPE = {
    "indo": 0.34,
    "us": 0.39,
    "kripto": 0.42,
}
PASS_MIN_TESTS = 3
_PRICE_CACHE: Dict[Tuple[str, str], object] = {}
_NEWS_CACHE: Dict[Tuple[str, str], object] = {}
PRODUCTION_PROFILE_PATH = STATE_DIR / "production_profile.json"


def _state_path(scope: str) -> Path:
    return STATE_DIR / f"training_state_{scope}.json"


def _log_path(scope: str, stamp: str) -> Path:
    return STATE_DIR / f"training_log_{scope}_{stamp}.json"


def _load_production_profile() -> Dict:
    return read_json(
        PRODUCTION_PROFILE_PATH,
        {
            "version": 1,
            "updated_at": None,
            "scopes": {},
        },
    )


def _save_production_profile(profile: Dict) -> None:
    profile["updated_at"] = datetime.now(timezone.utc).isoformat()
    write_json(PRODUCTION_PROFILE_PATH, profile)


def _extract_scope_metrics(report: Dict) -> Dict[str, float]:
    return {
        "win_rate": float(report.get("symbol_pass_rate", 0.0)),
        "fail_rate": float(report.get("symbol_fail_rate", 0.0)),
        "directional_hit_rate": float(report.get("directional_hit_rate", 0.0)),
        "risk_cap_compliance_rate": float(report.get("risk_cap_compliance_rate", 0.0)),
        "risk_cap_consistent": bool(report.get("risk_cap_consistent", False)),
        "avg_r_multiple_proxy": float(report.get("avg_r_multiple_proxy", 0.0)),
    }


def _champion_decision(scope: str, champion: Dict, challenger_report: Dict) -> Dict:
    champion_metrics = champion.get("baseline_metrics", {})
    challenger_metrics = _extract_scope_metrics(challenger_report)
    champion_win = float(champion_metrics.get("win_rate", 0.0))
    challenger_win = float(challenger_metrics.get("win_rate", 0.0))
    win_drop_pp = (champion_win - challenger_win) * 100.0

    risk_ok = challenger_metrics["risk_cap_compliance_rate"] >= 1.0 and challenger_metrics["risk_cap_consistent"]
    if not risk_ok:
        return {
            "status": "rejected",
            "reason": "RISK_COMPLIANCE_BREACH",
            "win_drop_pp": round(win_drop_pp, 2),
            "champion_win_rate": champion_win,
            "challenger_win_rate": challenger_win,
        }
    if win_drop_pp > 2.0:
        return {
            "status": "rejected",
            "reason": "WIN_RATE_DROP_GT_2PP",
            "win_drop_pp": round(win_drop_pp, 2),
            "champion_win_rate": champion_win,
            "challenger_win_rate": challenger_win,
        }
    if challenger_win > champion_win + 0.0001:
        return {
            "status": "promoted",
            "reason": "BETTER_WIN_RATE_WITH_SAFE_RISK",
            "win_drop_pp": round(win_drop_pp, 2),
            "champion_win_rate": champion_win,
            "challenger_win_rate": challenger_win,
        }
    return {
        "status": "locked",
        "reason": "NO_MATERIAL_IMPROVEMENT",
        "win_drop_pp": round(win_drop_pp, 2),
        "champion_win_rate": champion_win,
        "challenger_win_rate": challenger_win,
    }


def _evaluate_symbol(
    candles: List, params: Dict[str, float], sentiment_score: float, sentiment_ctx: Dict[str, float], horizon: int = 15
) -> Tuple[float, int, List[Dict], Dict[str, float]]:
    closes = [c.close for c in candles]
    if len(closes) < 220:
        return 0.0, 0, [], {
            "risk_cap_pct": RISK_CAP_MAX_PCT,
            "risk_cap_compliance_rate": 0.0,
            "risk_violations": 0,
            "avg_risk_pct_capital": 0.0,
            "avg_r_multiple_proxy": 0.0,
            "avg_notional_pct_capital": 0.0,
        }
    start = 120
    end = len(closes) - horizon
    if end <= start:
        return 0.0, 0, [], {
            "risk_cap_pct": RISK_CAP_MAX_PCT,
            "risk_cap_compliance_rate": 0.0,
            "risk_violations": 0,
            "avg_risk_pct_capital": 0.0,
            "avg_r_multiple_proxy": 0.0,
            "avg_notional_pct_capital": 0.0,
        }

    correct = 0
    total = 0
    samples: List[Dict] = []
    risk_violations = 0
    risk_values: List[float] = []
    r_values: List[float] = []
    exposure_values: List[float] = []
    i = start
    while i < end:
        segment_candles = candles[: i + 1]
        sig_detail = compute_signal_and_components(
            segment_candles,
            params,
            sentiment_score=sentiment_score,
            sentiment_ctx=sentiment_ctx,
        )
        sig = int(sig_detail.get("signal", 0))
        if sig == 0:
            i += 3
            continue
        now_p = closes[i]
        fut_p = closes[i + horizon]
        stop_distance = max(1e-6, float(sig_detail.get("stop_distance", now_p * 0.02)))
        risk_pct_capital = float(sig_detail.get("risk_pct_capital", 0.0))
        notional_pct_capital = float(sig_detail.get("notional_pct_capital", 0.0))
        risk_values.append(risk_pct_capital)
        exposure_values.append(notional_pct_capital)
        if risk_pct_capital > (RISK_CAP_MAX_PCT + 1e-9):
            risk_violations += 1
        actual = 1 if fut_p > now_p else -1 if fut_p < now_p else 0
        if actual != 0:
            total += 1
            predicted_price = now_p * (1.03 if sig > 0 else 0.97)
            realized_move = abs(fut_p - now_p)
            r_multiple_proxy = realized_move / stop_distance
            if sig != actual:
                r_multiple_proxy *= -1.0
            r_values.append(r_multiple_proxy)
            sample = {
                "index": i,
                "price_now": round(now_p, 4),
                "predicted_price_3w": round(predicted_price, 4),
                "actual_price_3w": round(fut_p, 4),
                "predicted_direction": "up" if sig > 0 else "down",
                "actual_direction": "up" if actual > 0 else "down",
                "risk_pct_capital": round(risk_pct_capital, 6),
                "r_multiple_proxy": round(r_multiple_proxy, 4),
            }
            if sig == actual:
                correct += 1
                sample["is_correct"] = True
            else:
                sample["is_correct"] = False
            if len(samples) < 10:
                samples.append(sample)
        i += 3

    if total == 0:
        return 0.0, 0, [], {
            "risk_cap_pct": RISK_CAP_MAX_PCT,
            "risk_cap_compliance_rate": 1.0 if not risk_values else round(
                (len(risk_values) - risk_violations) / len(risk_values), 4
            ),
            "risk_violations": risk_violations,
            "avg_risk_pct_capital": round(sum(risk_values) / len(risk_values), 6) if risk_values else 0.0,
            "avg_r_multiple_proxy": round(sum(r_values) / len(r_values), 4) if r_values else 0.0,
            "avg_notional_pct_capital": round(sum(exposure_values) / len(exposure_values), 4)
            if exposure_values
            else 0.0,
        }
    risk_compliance = (len(risk_values) - risk_violations) / len(risk_values) if risk_values else 1.0
    return correct / total, total, samples, {
        "risk_cap_pct": RISK_CAP_MAX_PCT,
        "risk_cap_compliance_rate": round(risk_compliance, 4),
        "risk_violations": risk_violations,
        "avg_risk_pct_capital": round(sum(risk_values) / len(risk_values), 6) if risk_values else 0.0,
        "avg_r_multiple_proxy": round(sum(r_values) / len(r_values), 4) if r_values else 0.0,
        "avg_notional_pct_capital": round(sum(exposure_values) / len(exposure_values), 4) if exposure_values else 0.0,
    }


def _candidate_params(base: Dict[str, float]) -> List[Dict[str, float]]:
    cands: List[Dict[str, float]] = []
    for fast_delta in (-2, 0, 2):
        for slow_delta in (-4, 0, 4):
            for buy_delta in (-2.0, 0.0, 2.0):
                for sell_delta in (-2.0, 0.0, 2.0):
                    fast = max(8, int(base["sma_fast"] + fast_delta))
                    slow = max(fast + 5, int(base["sma_slow"] + slow_delta))
                    buy = max(20.0, min(45.0, base["rsi_buy"] + buy_delta))
                    sell = max(55.0, min(85.0, base["rsi_sell"] + sell_delta))
                    cands.append(
                        {
                            "sma_fast": fast,
                            "sma_slow": slow,
                            "rsi_buy": buy,
                            "rsi_sell": sell,
                            "sentiment_weight": max(
                                0.2, min(1.8, base.get("sentiment_weight", 0.8) + buy_delta / 10.0)
                            ),
                            "adx_min": max(10.0, min(35.0, float(base.get("adx_min", 18.0)) + slow_delta)),
                            "atr_mult": max(1.5, min(3.5, float(base.get("atr_mult", 2.0)) + buy_delta / 4.0)),
                            "risk_pct": max(0.005, min(RISK_CAP_MAX_PCT, float(base.get("risk_pct", 0.01)))),
                            "vcp_mode": str(base.get("vcp_mode", "FILTER")),
                            "capital": max(1000.0, float(base.get("capital", 100000.0))),
                        }
                    )
    return cands


def _is_symbol_pass(scope: str, accuracy: float, tests: int, risk_compliance_rate: float) -> bool:
    threshold = float(PASS_ACC_THRESHOLD_BY_SCOPE.get(scope, 0.42))
    return accuracy >= threshold and tests >= PASS_MIN_TESTS and risk_compliance_rate >= 1.0


def _win_objective(scope: str, accuracy: float, tests: int) -> float:
    threshold = float(PASS_ACC_THRESHOLD_BY_SCOPE.get(scope, 0.42))
    reliability = min(1.0, tests / 20.0)
    pass_bonus = 0.15 if (accuracy >= threshold and tests >= PASS_MIN_TESTS) else 0.0
    return (accuracy * 0.75) + (reliability * 0.25) + pass_bonus


def _risk_aware_objective(scope: str, accuracy: float, tests: int, risk_summary: Dict[str, float]) -> float:
    win_obj = _win_objective(scope, accuracy, tests)
    risk_comp = float(risk_summary.get("risk_cap_compliance_rate", 0.0))
    risk_penalty = 1.0 - risk_comp
    avg_r = float(risk_summary.get("avg_r_multiple_proxy", 0.0))
    avg_r_component = max(-1.0, min(1.0, avg_r / 2.0))
    exposure = float(risk_summary.get("avg_notional_pct_capital", 0.0))
    exposure_penalty = max(0.0, exposure - 1.0)
    return (win_obj * 0.88) + (risk_comp * 0.12) + (avg_r_component * 0.08) - (risk_penalty * 0.70) - (
        exposure_penalty * 0.20
    )


def run_training(scope: str, seed: int | None = None, challenger_params_override: Dict | None = None) -> Dict:
    ensure_dirs()
    if seed is not None:
        random.seed(seed)

    universe = UNIVERSE[scope]
    symbols = random.sample(universe, k=5)

    state = read_json(_state_path(scope), DEFAULT_STATE)
    profile = _load_production_profile()
    champion = profile.get("scopes", {}).get(scope)
    if challenger_params_override:
        params = dict(challenger_params_override)
    elif champion and isinstance(champion.get("params"), dict):
        params = dict(champion.get("params"))
    else:
        params = state.get("params", DEFAULT_STATE["params"])
    params["risk_pct"] = min(float(params.get("risk_pct", 0.01)), RISK_CAP_MAX_PCT)
    params["capital"] = max(1000.0, float(params.get("capital", 100000.0)))
    score = int(state.get("score", 0))
    score_before = score
    params_before_scope = dict(params)

    results = []
    scope_points = 0

    for symbol in symbols:
        cache_key = (scope, symbol)
        pf = _PRICE_CACHE.get(cache_key)
        if pf is None:
            pf = fetch_prices(scope, symbol)
            _PRICE_CACHE[cache_key] = pf
        range_start = (
            datetime.fromtimestamp(pf.candles[0].ts, timezone.utc).date().isoformat()
            if pf.candles
            else None
        )
        range_end = (
            datetime.fromtimestamp(pf.candles[-1].ts, timezone.utc).date().isoformat()
            if pf.candles
            else None
        )
        news = _NEWS_CACHE.get(cache_key)
        if news is None:
            news = fetch_news(scope, symbol)
            _NEWS_CACHE[cache_key] = news
        if len(news.sources_ok) < 3:
            results.append(
                {
                    "symbol": symbol,
                    "status": "FAIL",
                    "reason": "INSUFFICIENT_NEWS_SOURCES",
                    "news_sources_ok": news.sources_ok,
                    "news_sources_failed": news.sources_failed,
                    "sentiment_score": news.sentiment_score,
                    "sentiment_confidence": news.confidence_score,
                    "sentiment_relevance": news.relevance_score,
                    "surprise_score": news.surprise_score,
                    "event_type": news.event_type,
                    "high_impact_event": news.high_impact_event,
                    "source_tier_score": news.source_tier_score,
                    "sentiment_gated": news.sentiment_gated,
                    "data_range_start": range_start,
                    "data_range_end": range_end,
                    "price_sources_ok": pf.sources_ok,
                    "price_sources_failed": pf.sources_failed,
                }
            )
            scope_points -= 1
            continue

        if len(pf.sources_ok) < 3 or len(pf.candles) < 220:
            results.append(
                {
                    "symbol": symbol,
                    "status": "FAIL",
                    "reason": "INSUFFICIENT_PRICE_DATA_OR_SOURCES",
                    "price_sources_ok": pf.sources_ok,
                    "price_sources_failed": pf.sources_failed,
                    "news_sources_ok": news.sources_ok,
                    "news_sources_failed": news.sources_failed,
                    "sentiment_score": news.sentiment_score,
                    "sentiment_confidence": news.confidence_score,
                    "sentiment_relevance": news.relevance_score,
                    "surprise_score": news.surprise_score,
                    "event_type": news.event_type,
                    "high_impact_event": news.high_impact_event,
                    "source_tier_score": news.source_tier_score,
                    "sentiment_gated": news.sentiment_gated,
                    "data_range_start": range_start,
                    "data_range_end": range_end,
                }
            )
            scope_points -= 1
            continue

        news_ctx = news.sentiment_context()
        base_acc, base_n, _, base_risk = _evaluate_symbol(
            pf.candles, params, news.sentiment_score, news_ctx
        )

        best_params = dict(params)
        best_acc = base_acc
        best_n = base_n
        best_risk = dict(base_risk)
        best_obj = _risk_aware_objective(scope, base_acc, base_n, best_risk)
        best_samples: List[Dict] = []

        for cand in _candidate_params(params):
            acc, ntest, samples, risk_summary = _evaluate_symbol(
                pf.candles, cand, news.sentiment_score, news_ctx
            )
            if ntest == 0:
                continue
            cand_obj = _risk_aware_objective(scope, acc, ntest, risk_summary)
            if cand_obj > best_obj:
                best_acc = acc
                best_n = ntest
                best_obj = cand_obj
                best_params = cand
                best_samples = samples
                best_risk = risk_summary

        passed = _is_symbol_pass(scope, best_acc, best_n, float(best_risk.get("risk_cap_compliance_rate", 0.0)))
        scope_points += 1 if passed else -1

        chart_path = None
        try:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            chart_file = OUTPUT_DIR / f"backtest_chart_{scope}_{symbol}_{stamp}.png"
            support = min(c.low for c in pf.candles[-90:])
            resistance = max(c.high for c in pf.candles[-90:])
            proj = best_samples[0].get("predicted_price_3w") if best_samples else None
            conf_pct = int(max(50, min(95, round(best_acc * 100))))
            render_chart(
                pf.candles,
                support,
                resistance,
                "tunggu",
                chart_file,
                forecast_price_3w=proj,
                confidence_pct=conf_pct,
            )
            chart_path = str(chart_file)
        except Exception:
            chart_path = None

        results.append(
            {
                "symbol": symbol,
                "status": "PASS" if passed else "FAIL",
                "accuracy": round(best_acc, 4),
                "tests": best_n,
                "win_objective": round(best_obj, 4),
                "risk_cap_pct": best_risk.get("risk_cap_pct", RISK_CAP_MAX_PCT),
                "risk_cap_compliance_rate": best_risk.get("risk_cap_compliance_rate", 0.0),
                "risk_violations": best_risk.get("risk_violations", 0),
                "avg_risk_pct_capital": best_risk.get("avg_risk_pct_capital", 0.0),
                "avg_notional_pct_capital": best_risk.get("avg_notional_pct_capital", 0.0),
                "avg_r_multiple_proxy": best_risk.get("avg_r_multiple_proxy", 0.0),
                "params_before": params,
                "params_after": best_params,
                "price_sources_ok": pf.sources_ok,
                "news_sources_ok": news.sources_ok,
                "news_sources_failed": news.sources_failed,
                "sentiment_score": news.sentiment_score,
                "sentiment_confidence": news.confidence_score,
                "sentiment_relevance": news.relevance_score,
                "surprise_score": news.surprise_score,
                "event_type": news.event_type,
                "high_impact_event": news.high_impact_event,
                "source_tier_score": news.source_tier_score,
                "sentiment_gated": news.sentiment_gated,
                "data_range_start": range_start,
                "data_range_end": range_end,
                "backtest_samples": best_samples,
                "backtest_chart": chart_path,
            }
        )

        params = best_params

    score += scope_points
    now_utc = datetime.now(timezone.utc)
    now = now_utc.isoformat()
    now_wib = now_utc.astimezone(ZoneInfo("Asia/Jakarta")).strftime("%Y-%m-%d %H:%M:%S WIB")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    total_symbols = len(results)
    pass_count = sum(1 for r in results if r.get("status") == "PASS")
    fail_count = total_symbols - pass_count
    acc_list = [float(r["accuracy"]) for r in results if isinstance(r.get("accuracy"), (float, int))]
    symbol_pass_rate = (pass_count / total_symbols) if total_symbols else 0.0
    symbol_fail_rate = (fail_count / total_symbols) if total_symbols else 0.0
    directional_hit_rate = (sum(acc_list) / len(acc_list)) if acc_list else 0.0
    risk_caps = [
        float(r.get("risk_cap_compliance_rate", 0.0))
        for r in results
        if isinstance(r.get("risk_cap_compliance_rate"), (float, int))
    ]
    avg_r_multiple = [
        float(r.get("avg_r_multiple_proxy", 0.0))
        for r in results
        if isinstance(r.get("avg_r_multiple_proxy"), (float, int))
    ]
    risk_cap_consistent = all(float(r.get("risk_violations", 0)) == 0 for r in results if "risk_violations" in r)

    report = {
        "scope": scope,
        "run_at": now,
        "sample_symbols": symbols,
        "scope_points_delta": scope_points,
        "score_before": score_before,
        "score_after": score,
        "run_at_wib": now_wib,
        "params_before_scope": params_before_scope,
        "params_after_tuning": params,
        "objective_mode": "WIN_RATE_FIRST_RISK_CAPPED",
        "pass_count": pass_count,
        "fail_count": fail_count,
        "symbol_pass_rate": round(symbol_pass_rate, 4),
        "symbol_fail_rate": round(symbol_fail_rate, 4),
        "directional_hit_rate": round(directional_hit_rate, 4),
        "risk_cap_pct": RISK_CAP_MAX_PCT,
        "risk_cap_compliance_rate": round((sum(risk_caps) / len(risk_caps)), 4) if risk_caps else 0.0,
        "risk_cap_consistent": risk_cap_consistent,
        "avg_r_multiple_proxy": round((sum(avg_r_multiple) / len(avg_r_multiple)), 4) if avg_r_multiple else 0.0,
        "results": results,
    }

    profile = _load_production_profile()
    scopes_profile = profile.setdefault("scopes", {})
    champion = scopes_profile.get(scope)
    decision: Dict
    active_prod_params: Dict
    production_config_changed = False

    if not champion:
        scopes_profile[scope] = {
            "params": dict(params),
            "baseline_metrics": _extract_scope_metrics(report),
            "locked_at": now,
            "source": "initial_lock",
        }
        _save_production_profile(profile)
        decision = {"status": "initialized", "reason": "NO_PREVIOUS_PRODUCTION_PROFILE"}
        active_prod_params = dict(params)
        production_config_changed = True
    else:
        decision = _champion_decision(scope, champion, report)
        if decision["status"] == "promoted":
            scopes_profile[scope] = {
                "params": dict(params),
                "baseline_metrics": _extract_scope_metrics(report),
                "locked_at": now,
                "source": "champion_promote",
            }
            _save_production_profile(profile)
            active_prod_params = dict(params)
            production_config_changed = True
        else:
            active_prod_params = dict(champion.get("params", params))

    report["production_decision"] = decision
    report["production_params_active"] = active_prod_params
    report["production_config_changed"] = production_config_changed
    report["production_profile_path"] = str(PRODUCTION_PROFILE_PATH)
    report["params_after"] = active_prod_params

    new_state = {
        "score": score,
        "params": active_prod_params,
        "last_updated": now,
    }
    write_json(_state_path(scope), new_state)

    write_json(_log_path(scope, stamp), report)
    write_json(STATE_DIR / f"latest_training_{scope}.json", report)

    out = OUTPUT_DIR / f"training_run_{scope}_{stamp}.json"
    write_json(out, report)
    report["output_json"] = str(out)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run daily training/backtest for skill-saham")
    parser.add_argument("--scope", required=True, choices=["indo", "us", "kripto"])
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--iterations", type=int, default=1)
    parser.add_argument("--vcp-mode", choices=["FILTER", "VCP_STRICT"], default=None)
    args = parser.parse_args()

    if args.vcp_mode:
        st = read_json(_state_path(args.scope), DEFAULT_STATE)
        params = st.get("params", DEFAULT_STATE["params"])
        params["vcp_mode"] = args.vcp_mode
        st["params"] = params
        write_json(_state_path(args.scope), st)

    if args.iterations <= 1:
        result = run_training(args.scope, args.seed)
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return

    runs = []
    for i in range(args.iterations):
        seed_i = (args.seed + i) if args.seed is not None else None
        res = run_training(args.scope, seed_i)
        runs.append(
            {
                "iteration": i + 1,
                "run_at": res.get("run_at"),
                "run_at_wib": res.get("run_at_wib"),
                "score_before": res.get("score_before"),
                "score_after": res.get("score_after"),
                "scope_points_delta": res.get("scope_points_delta"),
                "symbol_pass_rate": res.get("symbol_pass_rate"),
                "symbol_fail_rate": res.get("symbol_fail_rate"),
                "directional_hit_rate": res.get("directional_hit_rate"),
                "avg_r_multiple_proxy": res.get("avg_r_multiple_proxy"),
                "risk_cap_compliance_rate": res.get("risk_cap_compliance_rate"),
                "risk_cap_consistent": res.get("risk_cap_consistent"),
                "production_decision": res.get("production_decision"),
                "production_config_changed": res.get("production_config_changed"),
            }
        )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out = OUTPUT_DIR / f"training_run_{args.scope}_iter{args.iterations}_{stamp}.json"
    payload = {
        "scope": args.scope,
        "iterations": args.iterations,
        "objective_mode": "WIN_RATE_FIRST_RISK_CAPPED",
        "runs": runs,
        "final_score_after": runs[-1]["score_after"] if runs else None,
        "avg_symbol_pass_rate": round(
            sum(float(r.get("symbol_pass_rate", 0)) for r in runs) / len(runs), 4
        )
        if runs
        else 0.0,
        "avg_directional_hit_rate": round(
            sum(float(r.get("directional_hit_rate", 0)) for r in runs) / len(runs), 4
        )
        if runs
        else 0.0,
        "avg_r_multiple_proxy": round(sum(float(r.get("avg_r_multiple_proxy", 0)) for r in runs) / len(runs), 4)
        if runs
        else 0.0,
        "avg_risk_cap_compliance_rate": round(
            sum(float(r.get("risk_cap_compliance_rate", 0)) for r in runs) / len(runs), 4
        )
        if runs
        else 0.0,
        "risk_cap_consistent_all_runs": all(bool(r.get("risk_cap_consistent", False)) for r in runs) if runs else False,
    }
    write_json(out, payload)
    payload["output_json"] = str(out)
    print(json.dumps(payload, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
