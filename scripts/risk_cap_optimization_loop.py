#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parent.parent))

from core.common import OUTPUT_DIR, STATE_DIR, ensure_dirs, read_json, write_json
from backtest_training import RISK_CAP_MAX_PCT, run_training

SCOPES = ["indo", "us", "kripto"]


def _baseline_from_latest(scope: str) -> Dict[str, float]:
    latest = read_json(STATE_DIR / f"latest_training_{scope}.json", {})
    return {
        "run_at_wib": latest.get("run_at_wib"),
        "win_rate": float(latest.get("symbol_pass_rate", 0.0)),
        "fail_rate": float(latest.get("symbol_fail_rate", 0.0)),
        "directional_hit_rate": float(latest.get("directional_hit_rate", 0.0)),
        "avg_r_multiple_proxy": float(latest.get("avg_r_multiple_proxy", 0.0)),
        "risk_cap_compliance_rate": float(latest.get("risk_cap_compliance_rate", 0.0)),
        "risk_cap_consistent": bool(latest.get("risk_cap_consistent", False)),
        "score_after": int(latest.get("score_after", 0)),
    }


def _avg(values: List[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _scope_cycle_summary(runs: List[Dict]) -> Dict:
    final = runs[-1] if runs else {}
    return {
        "iterations": len(runs),
        "avg_win_rate": round(_avg([float(r.get("symbol_pass_rate", 0.0)) for r in runs]), 4),
        "avg_fail_rate": round(_avg([float(r.get("symbol_fail_rate", 0.0)) for r in runs]), 4),
        "avg_directional_hit_rate": round(_avg([float(r.get("directional_hit_rate", 0.0)) for r in runs]), 4),
        "avg_r_multiple_proxy": round(_avg([float(r.get("avg_r_multiple_proxy", 0.0)) for r in runs]), 4),
        "avg_risk_cap_compliance_rate": round(
            _avg([float(r.get("risk_cap_compliance_rate", 0.0)) for r in runs]), 4
        ),
        "risk_cap_consistent_all_runs": all(bool(r.get("risk_cap_consistent", False)) for r in runs) if runs else False,
        "final_run": {
            "run_at_wib": final.get("run_at_wib"),
            "sample_symbols": final.get("sample_symbols", []),
            "win_rate": float(final.get("symbol_pass_rate", 0.0)),
            "fail_rate": float(final.get("symbol_fail_rate", 0.0)),
            "directional_hit_rate": float(final.get("directional_hit_rate", 0.0)),
            "avg_r_multiple_proxy": float(final.get("avg_r_multiple_proxy", 0.0)),
            "risk_cap_compliance_rate": float(final.get("risk_cap_compliance_rate", 0.0)),
            "risk_cap_consistent": bool(final.get("risk_cap_consistent", False)),
            "score_before": final.get("score_before"),
            "score_after": final.get("score_after"),
            "scope_points_delta": final.get("scope_points_delta"),
            "params_after": final.get("params_after", {}),
            "output_json": final.get("output_json"),
        },
        "run_files": [r.get("output_json") for r in runs],
    }


def run_loop(
    iterations_per_scope: int,
    max_cycles: int,
    plateau_patience: int,
    seed: int | None,
    baseline_win_override: Dict[str, float] | None = None,
) -> Dict:
    ensure_dirs()
    started = datetime.now(timezone.utc)
    baselines = {scope: _baseline_from_latest(scope) for scope in SCOPES}
    if baseline_win_override:
        for scope, pct in baseline_win_override.items():
            baselines[scope]["win_rate"] = float(pct)
    cycle_payloads = []
    best_score = -1.0
    no_improve_count = 0
    stopped_reason = "max_cycles_reached"

    for cycle in range(1, max_cycles + 1):
        cycle_data: Dict = {
            "cycle": cycle,
            "iterations_per_scope": iterations_per_scope,
            "risk_cap_pct": RISK_CAP_MAX_PCT,
            "scopes": {},
        }
        cycle_score = 0.0
        all_scope_targets_met = True
        win_improvements_ge_5pp = 0
        no_scope_drop_gt_2pp = True
        all_risk_compliant = True

        for idx, scope in enumerate(SCOPES):
            runs: List[Dict] = []
            for it in range(iterations_per_scope):
                run_seed = None
                if seed is not None:
                    run_seed = seed + (cycle * 1000) + (idx * 100) + it
                runs.append(run_training(scope, run_seed))
            summary = _scope_cycle_summary(runs)
            cycle_data["scopes"][scope] = summary

            baseline = baselines[scope]
            final_win = float(summary["final_run"]["win_rate"])
            win_delta_pp = (final_win - float(baseline["win_rate"])) * 100.0
            risk_ok = bool(summary["risk_cap_consistent_all_runs"]) and (
                float(summary["avg_risk_cap_compliance_rate"]) >= 0.999
            )
            scope_target = risk_ok
            if win_delta_pp >= 5.0:
                win_improvements_ge_5pp += 1
            if win_delta_pp < -2.0:
                no_scope_drop_gt_2pp = False
            all_risk_compliant = all_risk_compliant and risk_ok
            cycle_data["scopes"][scope]["vs_baseline"] = {
                "baseline_win_rate": baseline["win_rate"],
                "baseline_directional_hit_rate": baseline["directional_hit_rate"],
                "final_win_rate": final_win,
                "final_directional_hit_rate": float(summary["final_run"]["directional_hit_rate"]),
                "win_rate_delta_pp": round(win_delta_pp, 2),
                "directional_hit_rate_delta_pp": round(
                    (float(summary["final_run"]["directional_hit_rate"]) - baseline["directional_hit_rate"]) * 100.0,
                    2,
                ),
                "target_met": scope_target,
            }
            all_scope_targets_met = all_scope_targets_met and scope_target
            cycle_score += float(summary["final_run"]["win_rate"])

        us_r_nonneg = float(cycle_data["scopes"]["us"]["final_run"].get("avg_r_multiple_proxy", 0.0)) >= 0.0
        kripto_r_nonneg = float(cycle_data["scopes"]["kripto"]["final_run"].get("avg_r_multiple_proxy", 0.0)) >= 0.0
        criteria = {
            "risk_cap_100_all_scopes": all_risk_compliant,
            "win_rate_plus_5pp_in_at_least_2_scopes": win_improvements_ge_5pp >= 2,
            "no_scope_drop_gt_2pp": no_scope_drop_gt_2pp,
            "avg_r_multiple_non_negative_us": us_r_nonneg,
            "avg_r_multiple_non_negative_kripto": kripto_r_nonneg,
        }
        criteria["all_met"] = all(criteria.values())
        cycle_data["success_criteria"] = criteria

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        cycle_out = OUTPUT_DIR / f"riskcap_opt_cycle_{stamp}_c{cycle:02d}.json"
        write_json(cycle_out, cycle_data)
        cycle_data["artifact_json"] = str(cycle_out)
        cycle_payloads.append(cycle_data)

        if cycle_score > best_score:
            best_score = cycle_score
            no_improve_count = 0
        else:
            no_improve_count += 1

        if criteria["all_met"]:
            stopped_reason = "target_met"
            break
        if no_improve_count >= plateau_patience:
            stopped_reason = "plateau"
            break

    ended = datetime.now(timezone.utc)
    best_cycle = max(
        cycle_payloads,
        key=lambda c: sum(float(c["scopes"][s]["final_run"]["win_rate"]) for s in SCOPES),
    )
    final = {
        "started_at": started.isoformat(),
        "ended_at": ended.isoformat(),
        "started_at_wib": started.astimezone(ZoneInfo("Asia/Jakarta")).strftime("%Y-%m-%d %H:%M:%S WIB"),
        "stopped_reason": stopped_reason,
        "risk_cap_pct": RISK_CAP_MAX_PCT,
        "iterations_per_scope": iterations_per_scope,
        "max_cycles": max_cycles,
        "plateau_patience": plateau_patience,
        "baselines": baselines,
        "cycles": cycle_payloads,
        "best_cycle": best_cycle,
        "final_success_criteria": best_cycle.get("success_criteria", {}),
    }
    return final


def _render_summary_md(payload: Dict, out_json: Path) -> str:
    lines: List[str] = []
    lines.append("💵 SAHAM")
    lines.append("# Risk-Cap Optimization Summary (WIN_RATE_FIRST + MAX RISK 2%)")
    lines.append("")
    lines.append(f"- Stopped Reason: {payload.get('stopped_reason')}")
    lines.append(f"- Risk Cap Hard Limit: {payload.get('risk_cap_pct')*100:.2f}% per trade")
    lines.append(f"- Iterations per scope per cycle: {payload.get('iterations_per_scope')}")
    lines.append(f"- Output JSON: `{out_json}`")
    crit = payload.get("final_success_criteria", {})
    if crit:
        lines.append(
            "- Success Criteria: "
            f"risk100={crit.get('risk_cap_100_all_scopes')}, "
            f"2scope+5pp={crit.get('win_rate_plus_5pp_in_at_least_2_scopes')}, "
            f"no_drop_gt2pp={crit.get('no_scope_drop_gt_2pp')}, "
            f"us_r_nonneg={crit.get('avg_r_multiple_non_negative_us')}, "
            f"kripto_r_nonneg={crit.get('avg_r_multiple_non_negative_kripto')}"
        )
    lines.append("")
    lines.append("| Scope | Baseline Win | Best Final Win | Delta | Best Final Fail | Best Final Directional | Avg R Proxy | Risk Compliance |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")

    best = payload["best_cycle"]["scopes"]
    for scope in SCOPES:
        base = payload["baselines"][scope]
        fin = best[scope]["final_run"]
        d_win = (float(fin["win_rate"]) - float(base["win_rate"])) * 100.0
        lines.append(
            f"| {scope} | {base['win_rate']*100:.2f}% | {float(fin['win_rate'])*100:.2f}% | {d_win:+.2f} pp | "
            f"{float(fin['fail_rate'])*100:.2f}% | {float(fin['directional_hit_rate'])*100:.2f}% | "
            f"{float(fin['avg_r_multiple_proxy']):.4f} | {float(fin['risk_cap_compliance_rate'])*100:.2f}% |"
        )
    lines.append("")
    lines.append("## Best Cycle Artifacts")
    for scope in SCOPES:
        run_files = best[scope].get("run_files", [])
        if run_files:
            lines.append(f"- {scope}: `{run_files[-1]}`")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous optimization loop for risk-capped saham training.")
    parser.add_argument("--iterations-per-scope", type=int, default=5)
    parser.add_argument("--max-cycles", type=int, default=6)
    parser.add_argument("--plateau-patience", type=int, default=2)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--baseline-indo-win", type=float, default=60.0)
    parser.add_argument("--baseline-us-win", type=float, default=80.0)
    parser.add_argument("--baseline-kripto-win", type=float, default=80.0)
    args = parser.parse_args()

    payload = run_loop(
        iterations_per_scope=max(5, int(args.iterations_per_scope)),
        max_cycles=max(1, int(args.max_cycles)),
        plateau_patience=max(1, int(args.plateau_patience)),
        seed=args.seed,
        baseline_win_override={
            "indo": max(0.0, min(1.0, args.baseline_indo_win / 100.0)),
            "us": max(0.0, min(1.0, args.baseline_us_win / 100.0)),
            "kripto": max(0.0, min(1.0, args.baseline_kripto_win / 100.0)),
        },
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_json = OUTPUT_DIR / f"riskcap_optimization_summary_{stamp}.json"
    write_json(out_json, payload)
    out_md = OUTPUT_DIR / f"riskcap_optimization_summary_{stamp}.md"
    out_md.write_text(_render_summary_md(payload, out_json), encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "OK",
                "summary_json": str(out_json),
                "summary_md": str(out_md),
                "stopped_reason": payload.get("stopped_reason"),
                "best_cycle": payload.get("best_cycle", {}).get("cycle"),
                "success_criteria": payload.get("final_success_criteria", {}),
            },
            ensure_ascii=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
