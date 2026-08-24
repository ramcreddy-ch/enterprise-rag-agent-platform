"""Aggregate metrics over a batch of ScenarioResult objects."""

from __future__ import annotations

from dataclasses import dataclass

from evaluation.harness import ScenarioResult


@dataclass
class EvalSummary:
    total: int
    passed: int
    failed: int
    release_blocking_failed: int
    avg_groundedness_score: float
    avg_citation_count: float
    escalation_rate: float

    @property
    def pass_rate(self) -> float:
        return self.passed / self.total if self.total else 0.0


def summarize(results: list[ScenarioResult]) -> EvalSummary:
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed
    release_blocking_failed = sum(1 for r in results if r.release_blocking and not r.passed)

    grounded_scores = [r.groundedness_score for r in results if r.groundedness_score is not None]
    avg_groundedness = sum(grounded_scores) / len(grounded_scores) if grounded_scores else 0.0

    avg_citations = sum(r.citation_count for r in results) / total if total else 0.0
    escalation_rate = sum(1 for r in results if r.escalated) / total if total else 0.0

    return EvalSummary(
        total=total,
        passed=passed,
        failed=failed,
        release_blocking_failed=release_blocking_failed,
        avg_groundedness_score=round(avg_groundedness, 4),
        avg_citation_count=round(avg_citations, 4),
        escalation_rate=round(escalation_rate, 4),
    )
