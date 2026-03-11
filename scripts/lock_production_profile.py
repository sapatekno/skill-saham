#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from backtest_training import PRODUCTION_PROFILE_PATH, _state_path
from core.common import STATE_DIR, ensure_dirs, read_json, write_json

SCOPES = ["indo", "us", "kripto"]


def main() -> None:
    ensure_dirs()
    profile = {
        "version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "scopes": {},
    }

    for scope in SCOPES:
        state = read_json(_state_path(scope), {})
        latest = read_json(STATE_DIR / f"latest_training_{scope}.json", {})
        params = state.get("params", {})
        metrics = {
            "win_rate": float(latest.get("symbol_pass_rate", 0.0)),
            "fail_rate": float(latest.get("symbol_fail_rate", 0.0)),
            "directional_hit_rate": float(latest.get("directional_hit_rate", 0.0)),
            "risk_cap_compliance_rate": float(latest.get("risk_cap_compliance_rate", 0.0)),
            "risk_cap_consistent": bool(latest.get("risk_cap_consistent", False)),
            "avg_r_multiple_proxy": float(latest.get("avg_r_multiple_proxy", 0.0)),
        }
        profile["scopes"][scope] = {
            "params": params,
            "baseline_metrics": metrics,
            "locked_at": datetime.now(timezone.utc).isoformat(),
            "source": "manual_production_lock",
        }

    write_json(PRODUCTION_PROFILE_PATH, profile)
    print(
        json.dumps(
            {
                "status": "OK",
                "production_profile": str(PRODUCTION_PROFILE_PATH),
                "scopes": list(profile["scopes"].keys()),
            },
            ensure_ascii=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
