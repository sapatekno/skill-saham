#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from backtest_training import PRODUCTION_PROFILE_PATH, run_training
from core.common import OUTPUT_DIR, read_json


def main() -> None:
    profile = read_json(PRODUCTION_PROFILE_PATH, {})
    champ = profile.get("scopes", {}).get("us", {})
    champ_params = champ.get("params", {})
    if not champ_params:
        print(json.dumps({"status": "FAIL", "reason": "NO_PRODUCTION_PROFILE_US"}, indent=2))
        raise SystemExit(2)

    bad_challenger = {
        "sma_fast": 8,
        "sma_slow": 200,
        "rsi_buy": 20.0,
        "rsi_sell": 84.0,
        "sentiment_weight": 0.2,
        "adx_min": 35.0,
        "atr_mult": 3.5,
        "risk_pct": 0.01,
        "vcp_mode": "VCP_STRICT",
        "capital": 100000.0,
    }

    result = run_training("us", seed=931, challenger_params_override=bad_challenger)
    decision = result.get("production_decision", {})
    active = result.get("production_params_active", {})
    rejected = decision.get("status") == "rejected"
    rollback_ok = active == champ_params

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out = OUTPUT_DIR / f"profile_lock_validation_{stamp}.json"
    out.write_text(
        json.dumps(
            {
                "status": "OK" if (rejected and rollback_ok) else "FAIL",
                "scope": "us",
                "production_profile": str(PRODUCTION_PROFILE_PATH),
                "decision": decision,
                "rollback_ok": rollback_ok,
                "champion_params": champ_params,
                "challenger_params": bad_challenger,
                "training_run_output": result.get("output_json"),
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"status": "OK", "validation_output": str(out)}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
