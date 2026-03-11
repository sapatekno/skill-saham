#!/usr/bin/env python3
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from core.common import Candle
from core.http_utils import HttpError, get_json, get_text, parse_csv


@dataclass
class PriceFetchResult:
    candles: List[Candle]
    today_price: Optional[float]
    sources_ok: List[str]
    sources_failed: Dict[str, str]
    source_rows: Dict[str, int]


def _to_ts(value: int) -> int:
    return int(value)


def _normalize_symbol(scope: str, symbol: str) -> str:
    sym = symbol.strip().upper()
    if scope == "indo" and not sym.endswith(".JK"):
        return f"{sym}.JK"
    if scope == "kripto":
        return sym
    return sym


def _fetch_yahoo_chart(symbol: str, host: str = "query1") -> Tuple[List[Candle], Optional[float], int]:
    url = (
        f"https://{host}.finance.yahoo.com/v8/finance/chart/"
        f"{symbol}?range=1y&interval=1d&includePrePost=false"
    )
    data = get_json(url)
    result = data.get("chart", {}).get("result")
    if not result:
        raise HttpError("no result")
    obj = result[0]
    ts = obj.get("timestamp") or []
    quote = (obj.get("indicators", {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    vols = quote.get("volume") or []

    candles: List[Candle] = []
    for i, t in enumerate(ts):
        o = opens[i] if i < len(opens) else None
        h = highs[i] if i < len(highs) else None
        l = lows[i] if i < len(lows) else None
        c = closes[i] if i < len(closes) else None
        v = vols[i] if i < len(vols) else 0
        if None in (o, h, l, c):
            continue
        candles.append(
            Candle(
                ts=_to_ts(t),
                open=float(o),
                high=float(h),
                low=float(l),
                close=float(c),
                volume=float(v or 0),
            )
        )
    if not candles:
        raise HttpError("empty candles")
    today = candles[-1].close
    return candles, today, len(candles)


def _fetch_yahoo_quote(symbol: str) -> Tuple[Optional[float], int]:
    url = f"https://query1.finance.yahoo.com/v7/finance/quote?symbols={symbol}"
    data = get_json(url)
    rows = data.get("quoteResponse", {}).get("result") or []
    if not rows:
        raise HttpError("no quote")
    price = rows[0].get("regularMarketPrice")
    if price is None:
        raise HttpError("no regularMarketPrice")
    return float(price), 1


def _fetch_yahoo_spark(symbol: str) -> Tuple[int]:
    url = f"https://query1.finance.yahoo.com/v7/finance/spark?symbols={symbol}&range=1y&interval=1d"
    data = get_json(url)
    result = data.get("spark", {}).get("result") or []
    if not result:
        raise HttpError("no spark result")
    timestamps = result[0].get("response", [{}])[0].get("timestamp") or []
    if not timestamps:
        raise HttpError("no spark timestamps")
    return (len(timestamps),)


def _fetch_stooq(symbol: str, scope: str) -> Tuple[List[Candle], int]:
    stooq_symbol = symbol.lower().replace("-", "")
    if scope == "us":
        stooq_symbol = stooq_symbol.replace(".jk", "") + ".us"
    url = f"https://stooq.com/q/d/l/?s={stooq_symbol}&i=d"
    text = get_text(url)
    rows = parse_csv(text)
    candles: List[Candle] = []
    for row in rows[-366:]:
        try:
            d = datetime.strptime(row["Date"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            candles.append(
                Candle(
                    ts=int(d.timestamp()),
                    open=float(row["Open"]),
                    high=float(row["High"]),
                    low=float(row["Low"]),
                    close=float(row["Close"]),
                    volume=float(row.get("Volume") or 0),
                )
            )
        except Exception:
            continue
    if not candles:
        raise HttpError("empty stooq")
    return candles, len(candles)


def _fetch_binance(symbol: str) -> Tuple[List[Candle], int]:
    pair = symbol.replace("-", "").upper()
    if pair.endswith("USD") and not pair.endswith("USDT"):
        pair = pair[:-3] + "USDT"
    if "USDT" not in pair:
        pair = pair + "USDT"
    url = f"https://api.binance.com/api/v3/klines?symbol={pair}&interval=1d&limit=365"
    rows = get_json(url)
    if not isinstance(rows, list) or not rows:
        raise HttpError("empty binance")
    candles = [
        Candle(
            ts=int(r[0] / 1000),
            open=float(r[1]),
            high=float(r[2]),
            low=float(r[3]),
            close=float(r[4]),
            volume=float(r[5]),
        )
        for r in rows
    ]
    return candles, len(candles)


def _fetch_cryptocompare(symbol: str) -> Tuple[List[Candle], int]:
    base = symbol.upper().replace("-", "")
    if base.endswith("USDT"):
        base = base[:-4]
    if base.endswith("USD"):
        base = base[:-3]
    url = (
        "https://min-api.cryptocompare.com/data/v2/histoday"
        f"?fsym={base}&tsym=USD&limit=365"
    )
    data = get_json(url)
    payload = data.get("Data", {}).get("Data") or []
    if not payload:
        raise HttpError("empty cryptocompare")
    candles = [
        Candle(
            ts=int(r["time"]),
            open=float(r["open"]),
            high=float(r["high"]),
            low=float(r["low"]),
            close=float(r["close"]),
            volume=float(r.get("volumefrom") or 0),
        )
        for r in payload
        if r.get("open") is not None
    ]
    if not candles:
        raise HttpError("empty cryptocompare candles")
    return candles, len(candles)


def _fetch_coinbase(symbol: str) -> Tuple[List[Candle], int]:
    pair = symbol.upper().replace("USDT", "USD")
    if "-" not in pair:
        if pair.endswith("USD"):
            pair = f"{pair[:-3]}-USD"
        else:
            pair = f"{pair}-USD"
    url = f"https://api.exchange.coinbase.com/products/{pair}/candles?granularity=86400"
    rows = get_json(url)
    if not isinstance(rows, list) or not rows:
        raise HttpError("empty coinbase")
    rows = sorted(rows, key=lambda x: x[0])[-365:]
    candles = [
        Candle(
            ts=int(r[0]),
            low=float(r[1]),
            high=float(r[2]),
            open=float(r[3]),
            close=float(r[4]),
            volume=float(r[5]),
        )
        for r in rows
    ]
    return candles, len(candles)


def _fetch_kraken(symbol: str) -> Tuple[List[Candle], int]:
    base = symbol.upper().replace("-", "").replace("USDT", "USD")
    if base.endswith("USD"):
        pair = f"{base[:-3]}USD"
    else:
        pair = f"{base}USD"
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440"
    data = get_json(url)
    if data.get("error"):
        raise HttpError("kraken error")
    result = data.get("result") or {}
    key = next((k for k in result.keys() if k != "last"), None)
    if not key:
        raise HttpError("no kraken key")
    rows = result.get(key) or []
    if not rows:
        raise HttpError("empty kraken")
    candles = [
        Candle(
            ts=int(r[0]),
            open=float(r[1]),
            high=float(r[2]),
            low=float(r[3]),
            close=float(r[4]),
            volume=float(r[6]),
        )
        for r in rows[-365:]
    ]
    return candles, len(candles)


def fetch_prices(scope: str, symbol: str, min_sources: int = 3) -> PriceFetchResult:
    norm_symbol = _normalize_symbol(scope, symbol)
    sources_ok: List[str] = []
    sources_failed: Dict[str, str] = {}
    source_rows: Dict[str, int] = {}
    candles_primary: List[Candle] = []
    today_price: Optional[float] = None

    def _mark_ok(name: str, rows: int) -> None:
        sources_ok.append(name)
        source_rows[name] = rows

    def _mark_fail(name: str, err: Exception) -> None:
        sources_failed[name] = str(err)

    if scope in ("indo", "us"):
        try:
            c, t, rows = _fetch_yahoo_chart(norm_symbol)
            candles_primary = c
            today_price = t
            _mark_ok("yahoo_chart", rows)
        except Exception as exc:
            _mark_fail("yahoo_chart", exc)
        if len(sources_ok) >= min_sources and candles_primary:
            return PriceFetchResult(
                candles=sorted(candles_primary, key=lambda c: c.ts),
                today_price=today_price,
                sources_ok=sources_ok,
                sources_failed=sources_failed,
                source_rows=source_rows,
            )
        try:
            c_alt, t_alt, rows_alt = _fetch_yahoo_chart(norm_symbol, host="query2")
            if not candles_primary:
                candles_primary = c_alt
                today_price = t_alt
            _mark_ok("yahoo_chart_alt", rows_alt)
        except Exception as exc:
            _mark_fail("yahoo_chart_alt", exc)
        if len(sources_ok) >= min_sources and candles_primary:
            return PriceFetchResult(
                candles=sorted(candles_primary, key=lambda c: c.ts),
                today_price=today_price,
                sources_ok=sources_ok,
                sources_failed=sources_failed,
                source_rows=source_rows,
            )

        try:
            quote, rows = _fetch_yahoo_quote(norm_symbol)
            today_price = quote if quote is not None else today_price
            _mark_ok("yahoo_quote", rows)
        except Exception as exc:
            _mark_fail("yahoo_quote", exc)
        if len(sources_ok) >= min_sources and candles_primary:
            return PriceFetchResult(
                candles=sorted(candles_primary, key=lambda c: c.ts),
                today_price=today_price,
                sources_ok=sources_ok,
                sources_failed=sources_failed,
                source_rows=source_rows,
            )

        try:
            (rows,) = _fetch_yahoo_spark(norm_symbol)
            _mark_ok("yahoo_spark", rows)
        except Exception as exc:
            _mark_fail("yahoo_spark", exc)
        if len(sources_ok) >= min_sources and candles_primary:
            return PriceFetchResult(
                candles=sorted(candles_primary, key=lambda c: c.ts),
                today_price=today_price,
                sources_ok=sources_ok,
                sources_failed=sources_failed,
                source_rows=source_rows,
            )

        try:
            c2, rows2 = _fetch_stooq(norm_symbol, scope)
            if not candles_primary:
                candles_primary = c2
                today_price = c2[-1].close
            _mark_ok("stooq", rows2)
        except Exception as exc:
            _mark_fail("stooq", exc)

    elif scope == "kripto":
        try:
            c, rows = _fetch_binance(norm_symbol)
            candles_primary = c
            today_price = c[-1].close
            _mark_ok("binance", rows)
        except Exception as exc:
            _mark_fail("binance", exc)
        if len(sources_ok) >= min_sources and candles_primary:
            return PriceFetchResult(
                candles=sorted(candles_primary, key=lambda c: c.ts),
                today_price=today_price,
                sources_ok=sources_ok,
                sources_failed=sources_failed,
                source_rows=source_rows,
            )

        try:
            c2, rows2 = _fetch_coinbase(norm_symbol)
            if not candles_primary:
                candles_primary = c2
                today_price = c2[-1].close
            _mark_ok("coinbase", rows2)
        except Exception as exc:
            _mark_fail("coinbase", exc)
        if len(sources_ok) >= min_sources and candles_primary:
            return PriceFetchResult(
                candles=sorted(candles_primary, key=lambda c: c.ts),
                today_price=today_price,
                sources_ok=sources_ok,
                sources_failed=sources_failed,
                source_rows=source_rows,
            )

        try:
            c3, rows3 = _fetch_kraken(norm_symbol)
            if not candles_primary:
                candles_primary = c3
                today_price = c3[-1].close
            _mark_ok("kraken", rows3)
        except Exception as exc:
            _mark_fail("kraken", exc)
        if len(sources_ok) >= min_sources and candles_primary:
            return PriceFetchResult(
                candles=sorted(candles_primary, key=lambda c: c.ts),
                today_price=today_price,
                sources_ok=sources_ok,
                sources_failed=sources_failed,
                source_rows=source_rows,
            )
        try:
            c5, rows5 = _fetch_cryptocompare(norm_symbol)
            if not candles_primary:
                candles_primary = c5
                today_price = c5[-1].close
            _mark_ok("cryptocompare", rows5)
        except Exception as exc:
            _mark_fail("cryptocompare", exc)

        try:
            yahoo_symbol = norm_symbol.upper().replace("-", "")
            if yahoo_symbol.endswith("USDT"):
                yahoo_symbol = yahoo_symbol[:-4] + "-USD"
            elif yahoo_symbol.endswith("USD"):
                yahoo_symbol = yahoo_symbol[:-3] + "-USD"
            else:
                yahoo_symbol = yahoo_symbol + "-USD"
            c4, t4, rows4 = _fetch_yahoo_chart(yahoo_symbol)
            if not candles_primary:
                candles_primary = c4
                today_price = t4
            _mark_ok("yahoo_chart", rows4)
        except Exception as exc:
            _mark_fail("yahoo_chart", exc)

    if candles_primary:
        candles_primary = sorted(candles_primary, key=lambda c: c.ts)
    return PriceFetchResult(
        candles=candles_primary,
        today_price=today_price,
        sources_ok=sources_ok,
        sources_failed=sources_failed,
        source_rows=source_rows,
    )
