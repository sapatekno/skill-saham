#!/usr/bin/env python3
from __future__ import annotations

import struct
import zlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.common import Candle

FONT_5X7: Dict[str, List[str]] = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "11110", "10001", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "11110", "10000", "10000", "10000", "11111"],
    "F": ["11111", "10000", "11110", "10000", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
    "H": ["10001", "10001", "11111", "10001", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "K": ["10001", "10010", "11100", "10010", "10001", "10001", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10001", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "11110", "10100", "10010", "10001", "10001"],
    "S": ["01111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "10000", "11110", "00001", "00001", "11110"],
    "6": ["01110", "10000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    "%": ["11001", "11010", "00100", "01000", "10110", "00110", "00000"],
    "-": ["00000", "00000", "11111", "00000", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}

STYLE_A = {
    "bg": (246, 248, 250),
    "panel": (252, 253, 254),
    "grid": (220, 226, 232),
    "text": (74, 84, 97),
    "bull": (111, 181, 149),
    "bear": (220, 125, 132),
    "volume": (153, 177, 201),
    "support": (117, 167, 226),
    "resistance": (224, 162, 102),
    "wait": (205, 155, 85),
    "ma_fast": (118, 103, 181),
    "ma_slow": (83, 145, 132),
    "atr": (168, 141, 104),
    "proj": (120, 130, 150),
    "current": (123, 129, 145),
}
STYLE_B = {
    "bg": (247, 250, 248),
    "panel": (252, 254, 252),
    "grid": (218, 228, 222),
    "text": (70, 86, 82),
    "bull": (108, 176, 152),
    "bear": (214, 127, 137),
    "volume": (154, 183, 192),
    "support": (112, 162, 214),
    "resistance": (214, 158, 105),
    "wait": (190, 150, 90),
    "ma_fast": (128, 116, 188),
    "ma_slow": (84, 148, 126),
    "atr": (170, 145, 112),
    "proj": (118, 132, 152),
    "current": (120, 132, 140),
}
STYLE_C = {
    "bg": (248, 248, 252),
    "panel": (253, 253, 255),
    "grid": (224, 224, 233),
    "text": (78, 82, 103),
    "bull": (112, 173, 159),
    "bear": (216, 128, 140),
    "volume": (160, 178, 206),
    "support": (123, 164, 223),
    "resistance": (222, 165, 114),
    "wait": (195, 152, 96),
    "ma_fast": (129, 111, 186),
    "ma_slow": (92, 148, 136),
    "atr": (171, 146, 111),
    "proj": (124, 132, 162),
    "current": (128, 132, 150),
}

STYLE_MAP = {"A": STYLE_A, "B": STYLE_B, "C": STYLE_C}


class Canvas:
    def __init__(self, width: int, height: int, bg: Tuple[int, int, int]):
        self.w = width
        self.h = height
        self.px = bytearray([bg[0], bg[1], bg[2]] * width * height)

    def set(self, x: int, y: int, color: Tuple[int, int, int]) -> None:
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        idx = (y * self.w + x) * 3
        self.px[idx : idx + 3] = bytes(color)

    def line(self, x1: int, y1: int, x2: int, y2: int, color: Tuple[int, int, int], step: int = 1) -> None:
        dx = abs(x2 - x1)
        dy = -abs(y2 - y1)
        sx = 1 if x1 < x2 else -1
        sy = 1 if y1 < y2 else -1
        err = dx + dy
        x, y = x1, y1
        i = 0
        while True:
            if step <= 1 or i % step == 0:
                self.set(x, y, color)
            if x == x2 and y == y2:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy
            i += 1

    def rect(self, x: int, y: int, w: int, h: int, color: Tuple[int, int, int], fill: bool = True) -> None:
        if w <= 0 or h <= 0:
            return
        if fill:
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    self.set(xx, yy, color)
        else:
            self.line(x, y, x + w - 1, y, color)
            self.line(x, y + h - 1, x + w - 1, y + h - 1, color)
            self.line(x, y, x, y + h - 1, color)
            self.line(x + w - 1, y, x + w - 1, y + h - 1, color)

    def text(self, x: int, y: int, msg: str, color: Tuple[int, int, int]) -> None:
        cursor = x
        for ch in msg.upper():
            glyph = FONT_5X7.get(ch, FONT_5X7[" "])
            for gy, row in enumerate(glyph):
                for gx, bit in enumerate(row):
                    if bit == "1":
                        self.set(cursor + gx, y + gy, color)
            cursor += 6

    def save(self, path: Path) -> None:
        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)
            start = y * stride
            raw.extend(self.px[start : start + stride])

        def chunk(tag: bytes, data: bytes) -> bytes:
            return (
                struct.pack("!I", len(data))
                + tag
                + data
                + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            )

        png = bytearray(b"\x89PNG\r\n\x1a\n")
        ihdr = struct.pack("!IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        png.extend(chunk(b"IHDR", ihdr))
        png.extend(chunk(b"IDAT", zlib.compress(bytes(raw), level=9)))
        png.extend(chunk(b"IEND", b""))
        path.write_bytes(bytes(png))


def _sma(vals: List[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(vals)):
        if i + 1 < period:
            out.append(None)
        else:
            out.append(sum(vals[i + 1 - period : i + 1]) / period)
    return out


def _ema(vals: List[float], period: int) -> List[float]:
    if not vals:
        return []
    alpha = 2 / (period + 1)
    out = [vals[0]]
    for v in vals[1:]:
        out.append((alpha * v) + ((1 - alpha) * out[-1]))
    return out


def _rsi(vals: List[float], period: int = 14) -> List[Optional[float]]:
    if len(vals) < period + 1:
        return [None] * len(vals)
    gains: List[float] = []
    losses: List[float] = []
    for i in range(1, len(vals)):
        d = vals[i] - vals[i - 1]
        gains.append(max(0.0, d))
        losses.append(max(0.0, -d))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    out: List[Optional[float]] = [None] * len(vals)
    rs = (avg_gain / avg_loss) if avg_loss else 0.0
    out[period] = 100 - (100 / (1 + rs)) if avg_loss else 100.0
    for i in range(period + 1, len(vals)):
        avg_gain = ((avg_gain * (period - 1)) + gains[i - 1]) / period
        avg_loss = ((avg_loss * (period - 1)) + losses[i - 1]) / period
        out[i] = 100 - (100 / (1 + (avg_gain / avg_loss))) if avg_loss else 100.0
    return out


def _macd(vals: List[float]) -> Tuple[List[float], List[float], List[float]]:
    ema12 = _ema(vals, 12)
    ema26 = _ema(vals, 26)
    macd_line = [a - b for a, b in zip(ema12, ema26)]
    signal = _ema(macd_line, 9)
    hist = [m - s for m, s in zip(macd_line, signal)]
    return macd_line, signal, hist


def _atr(candles: List[Candle], period: int = 14) -> List[Optional[float]]:
    trs: List[float] = []
    out: List[Optional[float]] = [None] * len(candles)
    for i in range(1, len(candles)):
        c = candles[i]
        p = candles[i - 1]
        tr = max(c.high - c.low, abs(c.high - p.close), abs(c.low - p.close))
        trs.append(tr)
        if i >= period:
            out[i] = sum(trs[-period:]) / period
    return out


def _polyline(c: Canvas, xs: List[int], ys: List[int], col: Tuple[int, int, int], dashed: bool = False) -> None:
    for i in range(1, len(xs)):
        step = 3 if dashed else 1
        c.line(xs[i - 1], ys[i - 1], xs[i], ys[i], col, step=step)


def _chart_style() -> Dict[str, Tuple[int, int, int]]:
    variant = os.getenv("SKILL_SAHAM_CHART_VARIANT", "A").strip().upper()
    return STYLE_MAP.get(variant, STYLE_A)


def render_chart(
    candles: List[Candle],
    support: float,
    resistance: float,
    action: str,
    out_path: Path,
    forecast_price_3w: Optional[float] = None,
    confidence_pct: Optional[int] = None,
) -> None:
    if not candles:
        raise ValueError("candles empty")

    col = _chart_style()
    view = candles[-120:] if len(candles) > 120 else candles
    closes = [c.close for c in view]
    highs = [c.high for c in view]
    lows = [c.low for c in view]

    ma_fast = _sma(closes, 20)
    ma_slow = _sma(closes, 50)
    atr = _atr(view, 14)

    width = 1400
    height = 980
    c = Canvas(width, height, col["bg"])

    left = 60
    right = width - 24
    price_top = 34
    price_bottom = 700
    vol_top = 716
    vol_bottom = 930

    # Panels and subtle grid
    for y1, y2 in [(price_top, price_bottom), (vol_top, vol_bottom)]:
        c.rect(left, y1, right - left, y2 - y1, col["panel"], fill=True)
        c.rect(left, y1, right - left, y2 - y1, col["grid"], fill=False)
        for gy in range(y1 + 26, y2, 26):
            c.line(left, gy, right, gy, col["grid"])

    n = len(view)
    step = max(3, (right - left) // max(1, n + 16))
    body_w = max(2, step - 2)

    max_p = max(highs + [support, resistance, forecast_price_3w or max(highs)])
    min_p = min(lows + [support, resistance, forecast_price_3w or min(lows)])
    span_p = max(0.0001, max_p - min_p)

    def y_price(v: float) -> int:
        ratio = (v - min_p) / span_p
        return int(price_bottom - ratio * (price_bottom - price_top - 8))

    vol_max = max([cndl.volume for cndl in view] or [1.0])

    # Candlestick + volume
    for i, k in enumerate(view):
        x = left + i * step + 1
        color = col["bull"] if k.close >= k.open else col["bear"]
        c.line(x + body_w // 2, y_price(k.high), x + body_w // 2, y_price(k.low), color)
        yo = y_price(k.open)
        yc = y_price(k.close)
        c.rect(x, min(yo, yc), body_w, max(1, abs(yc - yo)), color, fill=True)

        vh = int(((k.volume or 0) / vol_max) * (vol_bottom - vol_top - 8))
        c.rect(x, vol_bottom - vh, body_w, max(1, vh), col["volume"], fill=True)

    # MA overlays
    xs: List[int] = []
    ma_fast_ys: List[int] = []
    ma_slow_ys: List[int] = []
    for i in range(n):
        x = left + i * step + body_w // 2
        xs.append(x)
        if ma_fast[i] is not None:
            ma_fast_ys.append(y_price(float(ma_fast[i])))
        else:
            ma_fast_ys.append(y_price(closes[i]))
        if ma_slow[i] is not None:
            ma_slow_ys.append(y_price(float(ma_slow[i])))
        else:
            ma_slow_ys.append(y_price(closes[i]))
    _polyline(c, xs, ma_fast_ys, col["ma_fast"])
    _polyline(c, xs, ma_slow_ys, col["ma_slow"])

    # Support / resistance
    y_sup = y_price(support)
    y_res = y_price(resistance)
    y_cur = y_price(closes[-1])
    c.line(left, y_sup, right, y_sup, col["support"])
    c.line(left, y_res, right, y_res, col["resistance"])
    c.line(left, y_cur, right, y_cur, col["current"])
    c.text(left + 4, y_sup - 10, "S", col["support"])
    c.text(left + 4, y_res - 10, "R", col["resistance"])

    # ATR label
    atr_last = next((v for v in reversed(atr) if v is not None), None)
    atr_txt = f"ATR14 {atr_last:.2f}" if atr_last is not None else "ATR14 N/A"
    c.text(right - 180, price_top + 8, atr_txt, col["atr"])

    # Action annotation
    act = (action or "tunggu").upper()
    act_color = col["bull"] if act == "BELI" else col["bear"] if act == "JUAL" else col["wait"]
    c.rect(left + 10, price_top + 10, 190, 30, (255, 255, 255), fill=True)
    c.rect(left + 10, price_top + 10, 190, 30, act_color, fill=False)
    c.text(left + 18, price_top + 19, f"ACTION {act}", act_color)
    if confidence_pct is not None:
        c.text(left + 18, price_top + 33, f"CONF {confidence_pct}%", col["text"])

    # Projection 3 weeks
    if forecast_price_3w is not None:
        x0 = left + (n - 1) * step + body_w // 2
        y0 = y_price(closes[-1])
        x1 = min(right - 8, x0 + (15 * step))
        y1 = y_price(float(forecast_price_3w))
        _polyline(c, [x0, x1], [y0, y1], col["proj"], dashed=True)
        conf = max(50, min(95, int(confidence_pct or 70)))
        band = max(4, int((100 - conf) * 0.35))
        for d in range(1, band + 1):
            c.line(x0, y0 - d, x1, y1 - d, col["grid"], step=3)
            c.line(x0, y0 + d, x1, y1 + d, col["grid"], step=3)
        c.text(x1 - 72, y1 - 10, "PROJ 3W", col["proj"])
        y_fc = y1
    else:
        y_fc = None

    # Right-side price labels for key horizontal lines
    def price_tag(y: int, value: float, color: Tuple[int, int, int], prefix: str) -> None:
        yb = max(price_top + 8, min(price_bottom - 14, y - 6))
        c.rect(right - 118, yb, 116, 14, (255, 255, 255), fill=True)
        c.rect(right - 118, yb, 116, 14, color, fill=False)
        c.text(right - 112, yb + 3, f"{prefix} {value:.2f}", color)

    price_tag(y_sup, support, col["support"], "S")
    price_tag(y_res, resistance, col["resistance"], "R")
    price_tag(y_cur, closes[-1], col["current"], "C")
    if y_fc is not None and forecast_price_3w is not None:
        price_tag(y_fc, float(forecast_price_3w), col["proj"], "F")

    # Timeline ticks
    c.line(left, vol_bottom + 8, right, vol_bottom + 8, col["grid"])
    tick_n = 7
    for t in range(tick_n + 1):
        idx = int((n - 1) * (t / tick_n))
        x = left + idx * step + body_w // 2
        c.line(x, vol_bottom + 8, x, vol_bottom + 14, col["text"])
        dt = datetime.fromtimestamp(view[idx].ts, timezone.utc)
        lbl = dt.strftime("%m-%d")
        c.text(x - 12, vol_bottom + 16, lbl, col["text"])

    # Labels
    c.text(left, price_top - 18, "PRICE + MA + SR + PROJ", col["text"])
    c.text(left, vol_top - 14, "VOLUME", col["text"])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    c.save(out_path)
