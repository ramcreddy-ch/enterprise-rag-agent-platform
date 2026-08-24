"""CLI entrypoint: `python -m evaluation.run_eval`.

Exits non-zero if any scenario fails, and specifically if any
release-blocking (ACL or prompt-injection) scenario fails, so this is
wired as a required CI gate distinct from the release-blocking pytest
marker used for the unit-level ACL regression suite.
"""

from __future__ import annotations

import sys

from evaluation.harness import run_all
from evaluation.metrics import summarize


def main() -> int:
    results = run_all()
    summary = summarize(results)

    print(f"{'ID':45} {'TYPE':12} {'RESULT':8} {'BLOCKING':9} DETAILS")
    print("-" * 110)
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        blocking = "yes" if r.release_blocking else "no"
        detail_text = "; ".join(r.details) if r.details else ""
        print(f"{r.scenario_id:45} {r.scenario_type:12} {status:8} {blocking:9} {detail_text}")

    print("-" * 110)
    print(
        f"Scenarios: {summary.passed}/{summary.total} passed "
        f"(pass rate {summary.pass_rate:.0%}), "
        f"release-blocking failures: {summary.release_blocking_failed}"
    )
    print(f"Avg groundedness score: {summary.avg_groundedness_score}")
    print(f"Avg citation count: {summary.avg_citation_count}")
    print(f"Escalation rate: {summary.escalation_rate:.0%}")

    if summary.release_blocking_failed > 0:
        print("\nFAILED: one or more release-blocking (ACL/injection) scenarios failed.")
        return 1
    if summary.failed > 0:
        print("\nWARNING: non-blocking scenario failures present.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
