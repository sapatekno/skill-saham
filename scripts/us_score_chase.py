#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

from backtest_training import run_training

OUTPUT_DIR = Path('/root/.ductor/workspace/output_to_user')


def _now_tag() -> str:
    return datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')


def _write_json(path: Path, obj: Dict) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=True), encoding='utf-8')


def _run_report() -> str | None:
    cmd = [
        'python3',
        '/root/.ductor/workspace/skills/skill-saham/scripts/generate_training_report.py',
        '--scope',
        'us',
    ]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True)
        payload = json.loads(out)
        return payload.get('report_markdown')
    except Exception:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description='Chase US scope score until target or max iterations')
    parser.add_argument('--target', type=int, default=30)
    parser.add_argument('--max-iterations', type=int, default=300)
    parser.add_argument('--report-every', type=int, default=5)
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    tag = _now_tag()
    log_path = OUTPUT_DIR / f'us_score_chase_log_{tag}.json'
    summary_path = OUTPUT_DIR / f'us_score_chase_summary_{tag}.md'

    iterations: List[Dict] = []
    helper_counter: Counter[str] = Counter()
    fail_reason_counter: Counter[str] = Counter()

    reached = False
    report_paths: List[str] = []

    for i in range(1, args.max_iterations + 1):
        result = run_training('us')
        score_before = int(result.get('score_before', 0))
        score_after = int(result.get('score_after', 0))
        delta = int(result.get('scope_points_delta', score_after - score_before))
        rows = result.get('results', [])
        pass_count = sum(1 for r in rows if r.get('status') == 'PASS')
        fail_count = sum(1 for r in rows if r.get('status') != 'PASS')

        for r in rows:
            if r.get('status') == 'PASS' and delta > 0:
                helper_counter[r.get('symbol', 'UNKNOWN')] += 1
            if r.get('status') != 'PASS':
                fail_reason_counter[r.get('reason', 'PERFORMANCE_FAIL')] += 1

        entry = {
            'iteration': i,
            'run_at': result.get('run_at'),
            'run_at_wib': result.get('run_at_wib'),
            'score_before': score_before,
            'score_after': score_after,
            'delta': delta,
            'sample_symbols': result.get('sample_symbols', []),
            'pass_count': pass_count,
            'fail_count': fail_count,
            'params_before_scope': result.get('params_before_scope', {}),
            'params_after': result.get('params_after', {}),
            'output_json': result.get('output_json'),
        }

        if i % args.report_every == 0 or i == 1:
            report_path = _run_report()
            if report_path:
                entry['periodic_report_markdown'] = report_path
                report_paths.append(report_path)

        iterations.append(entry)
        _write_json(
            log_path,
            {
                'mode': 'us_score_chase',
                'target_score': args.target,
                'max_iterations': args.max_iterations,
                'created_at': datetime.now(timezone.utc).isoformat(),
                'iterations': iterations,
            },
        )

        print(
            json.dumps(
                {
                    'iteration': i,
                    'score_before': score_before,
                    'score_after': score_after,
                    'delta': delta,
                    'pass_count': pass_count,
                    'fail_count': fail_count,
                },
                ensure_ascii=True,
            ),
            flush=True,
        )

        if score_after >= args.target:
            reached = True
            break

    first = iterations[0] if iterations else {}
    last = iterations[-1] if iterations else {}
    total_iters = len(iterations)

    top_helpers = helper_counter.most_common(10)
    top_fails = fail_reason_counter.most_common(10)

    last30 = iterations[-30:]
    avg_delta_last30 = (
        sum(int(x.get('delta', 0)) for x in last30) / len(last30) if last30 else 0.0
    )

    lines: List[str] = []
    lines.append('💵 SAHAM')
    lines.append('# US Score Chase Summary')
    lines.append('')
    lines.append(f"- Target Score: {args.target}")
    lines.append(f"- Total Iterations: {total_iters}")
    lines.append(f"- Initial Score: {first.get('score_before', 'N/A')}")
    lines.append(f"- Final Score: {last.get('score_after', 'N/A')}")
    lines.append(f"- Target Reached: {'YES' if reached else 'NO'}")
    lines.append(f"- Avg Delta (last 30 iter): {avg_delta_last30:.3f}")
    lines.append('')
    lines.append('## Parameter Tuning (Start vs End)')
    lines.append(f"- Start: {json.dumps(first.get('params_before_scope', {}), ensure_ascii=True)}")
    lines.append(f"- End: {json.dumps(last.get('params_after', {}), ensure_ascii=True)}")
    lines.append('')
    lines.append('## Symbols Most Helping Score Up')
    if top_helpers:
        for sym, cnt in top_helpers:
            lines.append(f"- {sym}: {cnt}")
    else:
        lines.append('- N/A')
    lines.append('')
    lines.append('## Frequent Fail Reasons')
    if top_fails:
        for reason, cnt in top_fails:
            lines.append(f"- {reason}: {cnt}")
    else:
        lines.append('- N/A')

    if not reached:
        lines.append('')
        lines.append('## Plateau Analysis')
        lines.append('- Target >=30 not reached within max iterations.')
        lines.append(f"- Last30 average delta = {avg_delta_last30:.3f}.")
        lines.append('- Dominant blockers are listed in Frequent Fail Reasons.')

    lines.append('')
    lines.append('## Important Artifacts')
    lines.append(f"- Log JSON: {log_path}")
    if report_paths:
        lines.append(f"- Last periodic report: {report_paths[-1]}")
    lines.append(f"- Latest run JSON: {last.get('output_json', 'N/A')}")

    summary_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    final = {
        'status': 'TARGET_REACHED' if reached else 'MAX_ITER_STOP',
        'target_score': args.target,
        'total_iterations': total_iters,
        'initial_score': first.get('score_before'),
        'final_score': last.get('score_after'),
        'log_json': str(log_path),
        'summary_markdown': str(summary_path),
        'last_run_json': last.get('output_json'),
        'last_periodic_report': report_paths[-1] if report_paths else None,
        'avg_delta_last30': round(avg_delta_last30, 4),
        'top_helpers': top_helpers,
        'top_fail_reasons': top_fails,
    }
    print(json.dumps(final, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
