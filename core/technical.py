#!/usr/bin/env python3
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from core.common import Candle

RISK_CAP_MAX_PCT = 0.02
DEFAULT_CAPITAL = 100000.0


@dataclass
class TechnicalResult:
    action: str
    support: float
    resistance: float
    forecast_price_3w: float
    buy_entry: Optional[float]
    take_profit: Optional[float]
    ideal_sell: Optional[float]
    summary: str
    indicators: Dict[str, float]


def _sma(vals: List[float], period: int) -> Optional[float]:
    if len(vals) < period:
        return None
    return sum(vals[-period:]) / period


def _ema_series(vals: List[float], period: int) -> List[float]:
    if not vals:
        return []
    k = 2 / (period + 1)
    out = [vals[0]]
    for v in vals[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def _rsi(vals: List[float], period: int = 14) -> Optional[float]:
    if len(vals) <= period:
        return None
    gains: List[float] = []
    losses: List[float] = []
    for i in range(1, period + 1):
        delta = vals[i] - vals[i - 1]
        gains.append(max(0.0, delta))
        losses.append(max(0.0, -delta))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(vals)):
        delta = vals[i] - vals[i - 1]
        gain = max(0.0, delta)
        loss = max(0.0, -delta)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def _atr(candles: List[Candle], period: int = 14) -> Optional[float]:
    if len(candles) < period + 1:
        return None
    trs: List[float] = []
    for i in range(1, len(candles)):
        c = candles[i]
        p = candles[i - 1]
        tr = max(c.high - c.low, abs(c.high - p.close), abs(c.low - p.close))
        trs.append(tr)
    if len(trs) < period:
        return None
    return sum(trs[-period:]) / period


def _adx(candles: List[Candle], period: int = 14) -> Optional[float]:
    if len(candles) < period + 2:
        return None
    plus_dm: List[float] = []
    minus_dm: List[float] = []
    tr_list: List[float] = []
    for i in range(1, len(candles)):
        cur = candles[i]
        prev = candles[i - 1]
        up_move = cur.high - prev.high
        down_move = prev.low - cur.low
        pdm = up_move if (up_move > down_move and up_move > 0) else 0.0
        mdm = down_move if (down_move > up_move and down_move > 0) else 0.0
        tr = max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
        plus_dm.append(pdm)
        minus_dm.append(mdm)
        tr_list.append(tr)
    if len(tr_list) < period:
        return None
    tr14 = sum(tr_list[-period:])
    if tr14 == 0:
        return 0.0
    pdi = 100 * (sum(plus_dm[-period:]) / tr14)
    mdi = 100 * (sum(minus_dm[-period:]) / tr14)
    if (pdi + mdi) == 0:
        return 0.0
    dx = abs(pdi - mdi) / (pdi + mdi) * 100
    return dx


def _macd_hist(closes: List[float]) -> float:
    ema12 = _ema_series(closes, 12)
    ema26 = _ema_series(closes, 26)
    if not ema12 or not ema26:
        return 0.0
    macd_line_series = [a - b for a, b in zip(ema12, ema26)]
    signal = _ema_series(macd_line_series, 9)
    if not signal:
        return 0.0
    return macd_line_series[-1] - signal[-1]


def _detect_vcp_breakout(candles: List[Candle]) -> bool:
    if len(candles) < 50:
        return False
    tail = candles[-50:]
    p1 = tail[-50:-30]
    p2 = tail[-30:-15]
    p3 = tail[-15:-1]
    if not p1 or not p2 or not p3:
        return False

    r1 = (max(c.high for c in p1) - min(c.low for c in p1)) / max(1e-9, p1[0].close)
    r2 = (max(c.high for c in p2) - min(c.low for c in p2)) / max(1e-9, p2[0].close)
    r3 = (max(c.high for c in p3) - min(c.low for c in p3)) / max(1e-9, p3[0].close)
    contraction = r3 < r2 < r1

    breakout_level = max(c.high for c in tail[-20:-1])
    breakout = tail[-1].close > breakout_level
    return contraction and breakout


def _nearest_sr(candles: List[Candle], last_price: float) -> (float, float):
    window = candles[-90:] if len(candles) >= 90 else candles
    lows = sorted({c.low for c in window})
    highs = sorted({c.high for c in window})

    support = min(lows, key=lambda v: abs(v - last_price)) if lows else last_price * 0.97
    resistance = min(highs, key=lambda v: abs(v - last_price)) if highs else last_price * 1.03

    lower = [x for x in lows if x <= last_price]
    upper = [x for x in highs if x >= last_price]
    if lower:
        support = max(lower)
    if upper:
        resistance = min(upper)

    if support >= last_price:
        support = min(window, key=lambda c: c.low).low
    if resistance <= last_price:
        resistance = max(window, key=lambda c: c.high).high
    return support, resistance


def _strategy_components(
    candles: List[Candle], params: Dict[str, float], sentiment_score: float, sentiment_ctx: Optional[Dict[str, float]] = None
) -> Dict[str, float]:
    closes = [c.close for c in candles]
    last = closes[-1]

    sma_fast_n = int(params.get("sma_fast", 20))
    sma_slow_n = int(params.get("sma_slow", 50))
    rsi_buy = float(params.get("rsi_buy", 35.0))
    rsi_sell = float(params.get("rsi_sell", 68.0))
    adx_min = float(params.get("adx_min", 18.0))
    sentiment_weight = float(params.get("sentiment_weight", 0.8))
    vcp_mode = str(params.get("vcp_mode", "FILTER")).upper()
    atr_mult = float(params.get("atr_mult", 2.0))
    risk_pct = min(float(params.get("risk_pct", 0.01)), RISK_CAP_MAX_PCT)
    capital = max(1000.0, float(params.get("capital", DEFAULT_CAPITAL)))
    sctx = sentiment_ctx or {}
    sentiment_conf = float(sctx.get("confidence", 0.5))
    sentiment_surprise = float(sctx.get("surprise", 0.0))
    sentiment_relevance = float(sctx.get("relevance", 0.5))
    sentiment_gated = float(sctx.get("gated", 0.0)) > 0.5
    high_impact = float(sctx.get("high_impact", 0.0)) > 0.5
    scope_kripto = float(sctx.get("scope_kripto", 0.0)) > 0.5

    fast = _sma(closes, sma_fast_n) or last
    slow = _sma(closes, sma_slow_n) or last
    rsi = _rsi(closes, 14) or 50.0
    macd_hist = _macd_hist(closes)
    adx = _adx(candles, 14) or 0.0
    atr = _atr(candles, 14) or max(0.0001, last * 0.01)
    vcp_ok = _detect_vcp_breakout(candles)

    trend = 0.0
    if fast > slow and last > slow:
        trend = 1.0
    elif fast < slow and last < slow:
        trend = -1.0

    momentum = 0.0
    if rsi <= rsi_buy:
        momentum += 0.7
    elif rsi >= rsi_sell:
        momentum -= 0.7
    momentum += 0.5 if macd_hist > 0 else -0.5

    if sentiment_gated:
        sentiment_conf *= 0.6
    regime_mult = 1.0 if adx >= 20 and abs(trend) > 0 else 0.75
    sentiment_component = sentiment_score * sentiment_weight * sentiment_conf * sentiment_relevance * regime_mult
    sentiment_component += sentiment_surprise * 0.15
    score = (trend * 1.3) + momentum + sentiment_component

    if adx < adx_min:
        score *= 0.7

    if vcp_ok:
        score += 0.4 if trend >= 0 else -0.2
    elif vcp_mode == "VCP_STRICT" and trend > 0:
        score = 0.0

    if high_impact:
        risk_pct *= 0.85 if scope_kripto else 0.7
        if abs(sentiment_score) > 0.3:
            score += (0.14 if scope_kripto else 0.2) * sentiment_score
        else:
            score *= 0.95 if scope_kripto else 0.9

    atr_ratio = atr / max(1e-9, last)
    stop_distance = max(1e-6, atr * atr_mult)
    risk_budget = capital * risk_pct
    pos_units_by_risk = risk_budget / stop_distance
    pos_units_by_cash = capital / max(1e-9, last)
    position_units = min(pos_units_by_risk, pos_units_by_cash)
    actual_risk_nominal = position_units * stop_distance
    risk_pct_capital = actual_risk_nominal / capital
    notional_pct_capital = (position_units * last) / capital
    size_factor = max(0.2, min(1.2, notional_pct_capital))
    score *= size_factor

    return {
        "score": score,
        "trend": trend,
        "momentum": momentum,
        "sma_fast": fast,
        "sma_slow": slow,
        "rsi14": rsi,
        "macd_hist": macd_hist,
        "adx": adx,
        "atr14": atr,
        "atr_ratio": atr_ratio,
        "position_size": size_factor,
        "position_units": position_units,
        "stop_distance": stop_distance,
        "risk_pct_capital": risk_pct_capital,
        "risk_cap_pct": risk_pct,
        "capital": capital,
        "notional_pct_capital": notional_pct_capital,
        "sentiment_confidence": sentiment_conf,
        "sentiment_surprise": sentiment_surprise,
        "sentiment_relevance": sentiment_relevance,
        "sentiment_component": sentiment_component,
        "high_impact_event": 1.0 if high_impact else 0.0,
        "vcp_ok": 1.0 if vcp_ok else 0.0,
    }


def analyze_technical(candles: List[Candle], sentiment_score: float, sentiment_ctx: Optional[Dict[str, float]] = None) -> TechnicalResult:
    closes = [c.close for c in candles]
    last = closes[-1]
    params = {
        "sma_fast": 20,
        "sma_slow": 50,
        "rsi_buy": 35.0,
        "rsi_sell": 68.0,
        "adx_min": 18.0,
        "sentiment_weight": 0.8,
        "vcp_mode": "FILTER",
        "atr_mult": 2.0,
        "risk_pct": 0.01,
    }
    comps = _strategy_components(candles, params, sentiment_score, sentiment_ctx=sentiment_ctx)
    score = comps["score"]

    support, resistance = _nearest_sr(candles, last)
    atr = comps["atr14"]
    atr_mult = params["atr_mult"]

    forecast = max(0.01, last * (1 + score * 0.025))

    action = "tunggu"
    buy_entry = None
    take_profit = None
    ideal_sell = None

    if score >= 1.0:
        action = "beli"
        buy_entry = min(last, support * 1.01)
        stop_loss = max(0.01, (buy_entry or last) - atr * atr_mult)
        take_profit = max(resistance, (buy_entry or last) + (2.2 * atr))
        if take_profit <= stop_loss:
            take_profit = (buy_entry or last) + (2.5 * atr)
    elif score <= -1.0:
        action = "jual"
        ideal_sell = max(last, resistance * 0.995)

    summary = (
        f"Close {last:.2f}; MAfast {comps['sma_fast']:.2f}; MAslow {comps['sma_slow']:.2f}; "
        f"RSI14 {comps['rsi14']:.2f}; MACD-hist {comps['macd_hist']:.4f}; ADX {comps['adx']:.2f}; "
        f"ATR14 {atr:.4f}; VCP {'ON' if comps['vcp_ok'] > 0 else 'OFF'}; score {score:.2f}."
    )

    return TechnicalResult(
        action=action,
        support=support,
        resistance=resistance,
        forecast_price_3w=forecast,
        buy_entry=buy_entry,
        take_profit=take_profit,
        ideal_sell=ideal_sell,
        summary=summary,
        indicators={
            "sma20": comps["sma_fast"],
            "sma50": comps["sma_slow"],
            "rsi14": comps["rsi14"],
            "macd_hist": comps["macd_hist"],
            "adx": comps["adx"],
            "atr14": comps["atr14"],
            "vcp_ok": comps["vcp_ok"],
            "position_size": comps["position_size"],
            "score": score,
        },
    )


def compute_signal_with_params(
    candles: List[Candle], params: Dict[str, float], sentiment_score: float = 0.0, sentiment_ctx: Optional[Dict[str, float]] = None
) -> int:
    if len(candles) < 60:
        return 0
    comps = _strategy_components(candles, params, sentiment_score, sentiment_ctx=sentiment_ctx)
    score = comps["score"]
    if score >= 0.55:
        return 1
    if score <= -0.55:
        return -1
    if abs(comps["trend"]) > 0 and comps["adx"] >= 10:
        return 1 if comps["trend"] > 0 else -1
    return 0


def compute_signal_and_components(
    candles: List[Candle], params: Dict[str, float], sentiment_score: float = 0.0, sentiment_ctx: Optional[Dict[str, float]] = None
) -> Dict[str, float]:
    if len(candles) < 60:
        return {"signal": 0}
    comps = _strategy_components(candles, params, sentiment_score, sentiment_ctx=sentiment_ctx)
    score = comps["score"]
    signal = 0
    if score >= 0.55:
        signal = 1
    elif score <= -0.55:
        signal = -1
    elif abs(comps["trend"]) > 0 and comps["adx"] >= 10:
        signal = 1 if comps["trend"] > 0 else -1
    out: Dict[str, float] = dict(comps)
    out["signal"] = signal
    return out
