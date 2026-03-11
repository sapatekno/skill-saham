#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

sys.path.append(str(Path(__file__).resolve().parent.parent))

from core.common import OUTPUT_DIR, STATE_DIR, action_emoji, bounded_confidence_pct, ensure_dirs, get_report_variant, read_json

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def _fmt_params(params: Dict) -> str:
    if not params:
        return "-"
    ordered = []
    for key in ("sma_fast", "sma_slow", "rsi_buy", "rsi_sell", "sentiment_weight"):
        if key in params:
            ordered.append(f"{key}={params[key]}")
    for key, value in params.items():
        if key not in {"sma_fast", "sma_slow", "rsi_buy", "rsi_sell", "sentiment_weight"}:
            ordered.append(f"{key}={value}")
    return ", ".join(ordered) if ordered else "-"


def _render_template(template: str, values: Dict[str, str]) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def _load_template() -> str:
    variant = get_report_variant().lower()
    path = TEMPLATE_DIR / f"training_report_{variant}.md"
    if not path.exists():
        path = TEMPLATE_DIR / "training_report_v1.md"
    return path.read_text(encoding="utf-8")


def _symbol_section(rows: List[Dict]) -> List[str]:
    lines: List[str] = []
    for row in rows:
        symbol = row.get("symbol", "N/A")
        status = row.get("status", "N/A")
        acc = row.get("accuracy")
        tests = row.get("tests")
        news_ok = row.get("news_sources_ok", [])
        price_ok = row.get("price_sources_ok", [])
        sentiment = row.get("sentiment_score")
        sent_conf = row.get("sentiment_confidence")
        sent_rel = row.get("sentiment_relevance")
        sent_surprise = row.get("surprise_score")
        sent_event = row.get("event_type")
        sent_gated = row.get("sentiment_gated")
        reason = row.get("reason")
        samples = row.get("backtest_samples", []) or []
        dstart = row.get("data_range_start")
        dend = row.get("data_range_end")

        lines.append(f"### {symbol}")
        lines.append(f"- Status Backtest: {status}")
        lines.append(f"- Akurasi/Test: {acc} / {tests}")
        lines.append(f"- Data Range Backtest: {dstart} s/d {dend}")
        lines.append(f"- Sumber Harga Valid: {len(price_ok)} -> {price_ok}")
        lines.append(f"- Sumber Berita Valid: {len(news_ok)} -> {news_ok}")
        lines.append(f"- Sentimen Agregat: {sentiment}")
        lines.append(
            f"- Sentimen Lanjutan: confidence={sent_conf}, relevance={sent_rel}, "
            f"surprise={sent_surprise}, event={sent_event}, gated={sent_gated}"
        )

        if reason:
            lines.append(f"- Alasan Kalah/Fail: {reason}")

        if samples:
            s = samples[0]
            pred_dir = s.get("predicted_direction", "N/A")
            act_dir = s.get("actual_direction", "N/A")
            realized = "BERHASIL" if s.get("is_correct") else "KALAH"
            action = "beli" if pred_dir == "up" else "jual" if pred_dir == "down" else "tunggu"
            action_display = f"{action_emoji(action)} {action.upper()}"
            acc = float(row.get("accuracy") or 0.0)
            tests = float(row.get("tests") or 0.0)
            conf_raw = 0.50 + min(0.30, acc * 0.35) + min(0.15, tests / 100.0)
            conf_pct = bounded_confidence_pct(conf_raw)
            lines.append(f"- Saran Aksi Model: {action_display}")
            lines.append(f"- Keyakinan: {conf_pct}%")
            lines.append("- Roleplay Backtesting (sample):")
            lines.append(
                "  - "
                + (
                    f"Harga awal {s.get('price_now')} -> prediksi 3 minggu {s.get('predicted_price_3w')} "
                    f"({pred_dir}), realisasi {s.get('actual_price_3w')} ({act_dir}) => {realized}"
                )
            )
        else:
            lines.append(f"- Saran Aksi Model: {action_emoji('tunggu')} TUNGGU")
            lines.append("- Keyakinan: 50%")
            lines.append("- Roleplay Backtesting (sample): tidak tersedia")

        follow_up = "Tuning parameter dilanjutkan untuk menaikkan akurasi."
        if status == "PASS":
            follow_up = "Pertahankan parameter ini sambil lanjutkan tuning minor."
        lines.append(f"- Tindak Lanjut: {follow_up}")
        lines.append("")
    return lines


def render_report(scope: str, payload: Dict) -> str:
    template = _load_template()
    prod = payload.get("production_decision", {}) or {}
    values = {
        "scope": scope,
        "objective_mode": str(payload.get("objective_mode", "N/A")),
        "run_at_wib": str(payload.get("run_at_wib", "N/A")),
        "run_at": str(payload.get("run_at", "N/A")),
        "sample_symbols": ", ".join(payload.get("sample_symbols", [])),
        "pass_count": str(payload.get("pass_count", "N/A")),
        "fail_count": str(payload.get("fail_count", "N/A")),
        "win_rate_pct": str(round(float(payload.get("symbol_pass_rate", 0)) * 100, 2)),
        "fail_rate_pct": str(round(float(payload.get("symbol_fail_rate", 0)) * 100, 2)),
        "directional_hit_rate_pct": str(round(float(payload.get("directional_hit_rate", 0)) * 100, 2)),
        "avg_r_multiple_proxy": str(payload.get("avg_r_multiple_proxy", "N/A")),
        "risk_cap_compliance_pct": str(round(float(payload.get("risk_cap_compliance_rate", 0)) * 100, 2)),
        "risk_cap_consistent": str(payload.get("risk_cap_consistent", False)),
        "score_before": str(payload.get("score_before", 0)),
        "score_after": str(payload.get("score_after", 0)),
        "score_delta": f"{int(payload.get('scope_points_delta', 0)):+d}",
        "production_config_changed": str(payload.get("production_config_changed", False)),
        "production_status": str(prod.get("status", "N/A")),
        "production_reason": str(prod.get("reason", "-")),
        "production_profile_path": str(payload.get("production_profile_path", "N/A")),
        "params_before": _fmt_params(payload.get("params_before_scope", {})),
        "params_after": _fmt_params(payload.get("params_after", {})),
        "symbol_sections": "\n".join(_symbol_section(payload.get("results", []))).rstrip(),
    }
    return _render_template(template, values) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate daily training report for one scope")
    parser.add_argument("--scope", required=True, choices=["indo", "us", "kripto"])
    args = parser.parse_args()

    ensure_dirs()
    latest = read_json(STATE_DIR / f"latest_training_{args.scope}.json", {})
    if not latest:
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "reason_code": "NO_TRAINING_DATA",
                    "message": f"No latest training record for scope={args.scope}",
                },
                ensure_ascii=True,
                indent=2,
            )
        )
        raise SystemExit(2)

    content = render_report(args.scope, latest)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out = OUTPUT_DIR / f"training_report_{args.scope}_{stamp}.md"
    out.write_text(content, encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "OK",
                "scope": args.scope,
                "report_markdown": str(out),
            },
            ensure_ascii=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
