"""Summary arithmetic and the README table (T056)."""

from datetime import UTC, datetime

from reconagent.bench.report import render_markdown, summarize
from reconagent.domain.bench import BenchModels, BenchResults, BenchScenarioResult, BenchTargets


def _scenario(cause: str, **changes) -> BenchScenarioResult:
    anomaly = cause != "clean"
    fields = dict(
        scenario_key=f"42:{cause}", scenario_id="scn_00000000", seed=42, expected_cause=cause,
        run_id="run_0123456789ab", run_status="resolved" if anomaly else "clean",
        diagnosed_cause=cause if anomaly else None, detected=anomaly, diagnosis_correct=True,
        verification_passed=True, execution_status="resolved" if anomaly else "not_executed",
        remaining_discrepancies=0 if anomaly else None,
        remaining_amount_delta="0" if anomaly else None, resolved=anomaly, false_alarm=False,
        llm_calls=2 if anomaly else 0, total_tokens=600 if anomaly else 0,
        duration_seconds=10.0, retries=0, fallback_used=False, recovered_from_error=False,
        trace_url=None, error_message=None,
    )
    return BenchScenarioResult(**{**fields, **changes})


SCENARIOS = (
    _scenario("clean", duration_seconds=2.0),
    _scenario("duplicate", retries=1, recovered_from_error=True),
    _scenario(
        "rounding", run_status="failed", diagnosed_cause=None, diagnosis_correct=False,
        execution_status="not_executed", resolved=False, remaining_discrepancies=None,
        remaining_amount_delta=None, duration_seconds=30.0,
        error_message="LLM quota | exhausted\nretry later",
    ),
)


def test_counts_averages_and_median():
    summary = summarize(SCENARIOS)
    assert (summary.anomaly_total, summary.detected, summary.diagnosis_correct) == (2, 2, 1)
    assert (summary.resolved, summary.clean_total, summary.false_alarms) == (1, 1, 0)
    assert summary.avg_llm_calls == round(4 / 3, 2)
    assert summary.avg_tokens == 400
    assert summary.median_duration_seconds == 10.0
    assert (summary.error_runs, summary.recovered_runs) == (1, 1)
    assert summary.failed_or_errored == ("42:rounding",)


def test_markdown_labels_targets_and_lists_failures():
    results = BenchResults(
        generated_at=datetime(2026, 12, 20, tzinfo=UTC), git_commit="abc1234",
        models=BenchModels(primary="m1", fallback="m2"), seeds=(42,),
        targets=BenchTargets(), summary=summarize(SCENARIOS), scenarios=SCENARIOS,
    )
    text = render_markdown(results)
    assert "| Fixed and re-reconciled to zero | 1/2 | at least 80% (target) |" in text
    assert "| False alarms on clean data | 0/1 | 0 (target) |" in text
    assert "`42:rounding`" in text and "LLM quota \\| exhausted retry later" in text
    assert "abc1234" in text


def test_markdown_says_so_when_nothing_failed():
    clean = SCENARIOS[:2]
    results = BenchResults(
        generated_at=datetime(2026, 12, 20, tzinfo=UTC), git_commit="unknown",
        models=BenchModels(primary="m1", fallback="m2"), seeds=(42,),
        targets=BenchTargets(), summary=summarize(clean), scenarios=clean,
    )
    assert "No failed scenarios." in render_markdown(results)
    assert summarize(()).avg_llm_calls == 0
