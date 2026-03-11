#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "state"
OUTPUT_DIR = Path("/root/.ductor/workspace/output_to_user")


@dataclass
class Candle:
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class Article:
    source: str
    title: str
    url: str
    published_at: str


@dataclass
class FailPayload:
    status: str
    reason_code: str
    message: str
    details: Dict[str, Any]


class AnalysisError(Exception):
    def __init__(self, payload: FailPayload):
        super().__init__(payload.message)
        self.payload = payload


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_dirs() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True), encoding="utf-8")


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def fail(reason_code: str, message: str, details: Dict[str, Any]) -> AnalysisError:
    return AnalysisError(
        FailPayload(
            status="FAIL",
            reason_code=reason_code,
            message=message,
            details=details,
        )
    )


def round2(v: Optional[float]) -> Optional[float]:
    if v is None:
        return None
    return round(float(v), 2)


def candle_to_dict(c: Candle) -> Dict[str, Any]:
    return asdict(c)


def candles_to_json(candles: List[Candle]) -> List[Dict[str, Any]]:
    return [candle_to_dict(c) for c in candles]


def get_report_variant() -> str:
    raw = os.getenv("SKILL_SAHAM_REPORT_VARIANT", "V2").strip().upper()
    return raw if raw in {"V1", "V2", "V3"} else "V2"


def action_emoji(action: str) -> str:
    a = (action or "").strip().lower()
    if a == "beli":
        return "\U0001F7E2"
    if a == "jual":
        return "\U0001F534"
    return "\U0001F7E0"


def bounded_confidence_pct(raw_conf: float) -> int:
    c = max(0.5, min(0.95, float(raw_conf)))
    return int(round(c * 100))
