"""Aggregate the scenarios and render the table that README shows."""

from collections.abc import Sequence
from statistics import mean, median

from reconagent.domain.bench import BenchResults, BenchScenarioResult, BenchSummary

_ERROR_STATUSES = (None, "failed", "budget_exceeded")


def _errored(item: BenchScenarioResult) -> bool:
    return item.run_status in _ERROR_STATUSES or item.execution_status == "execution_failed"


def _missed(item: BenchScenarioResult) -> bool:
    if _errored(item):
        return True
    return item.false_alarm if item.expected_cause == "clean" else not item.resolved


def summarize(scenarios: Sequence[BenchScenarioResult]) -> BenchSummary:
    anomalies = [s for s in scenarios if s.expected_cause != "clean"]
    clean = [s for s in scenarios if s.expected_cause == "clean"]
    return BenchSummary(
        anomaly_total=len(anomalies),
        detected=sum(s.detected for s in anomalies),
        diagnosis_correct=sum(s.diagnosis_correct for s in anomalies),
        resolved=sum(s.resolved for s in anomalies),
        clean_total=len(clean),
        false_alarms=sum(s.false_alarm for s in clean),
        avg_llm_calls=round(mean(s.llm_calls for s in scenarios), 2) if scenarios else 0,
        avg_tokens=round(mean(s.total_tokens for s in scenarios), 1) if scenarios else 0,
        median_duration_seconds=(
            round(median(s.duration_seconds for s in scenarios), 1) if scenarios else 0
        ),
        error_runs=sum(_errored(s) for s in scenarios),
        recovered_runs=sum(s.recovered_from_error for s in scenarios),
        failed_or_errored=tuple(s.scenario_key for s in scenarios if _missed(s)),
    )


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _failure_line(item: BenchScenarioResult) -> str:
    detail = f"run {item.run_status or 'not created'}, execution {item.execution_status}"
    if item.diagnosed_cause:
        detail += f", diagnosed {item.diagnosed_cause}"
    if item.error_message:
        detail += f": {_cell(item.error_message)}"
    return f"- `{item.scenario_key}`: {detail}"


def render_markdown(results: BenchResults) -> str:
    summary, targets = results.summary, results.targets
    total = summary.anomaly_total
    seeds = ", ".join(str(seed) for seed in results.seeds)
    rows = (
        ("Anomalies detected", f"{summary.detected}/{total}", targets.detected),
        ("Cause diagnosed correctly", f"{summary.diagnosis_correct}/{total}",
         targets.diagnosis_correct),
        ("Fixed and re-reconciled to zero", f"{summary.resolved}/{total}", targets.resolved),
        ("False alarms on clean data", f"{summary.false_alarms}/{summary.clean_total}",
         targets.false_alarms),
        ("Model calls per run (average)", f"{summary.avg_llm_calls}", None),
        ("Tokens per run (average)", f"{summary.avg_tokens}", None),
        ("Time per run (median)", f"{summary.median_duration_seconds} s", None),
        ("Runs that ended in an error", f"{summary.error_runs}", None),
        ("Runs that recovered from an error", f"{summary.recovered_runs}", None),
    )
    lines = [
        f"Measured {results.generated_at:%Y-%m-%d} at commit `{results.git_commit}` with "
        f"`{results.models.primary}` (fallback `{results.models.fallback}`), seeds {seeds}.",
        "",
        "| Metric | Result | Target |",
        "| --- | --- | --- |",
        *(f"| {name} | {value} | {f'{goal} (target)' if goal else '-'} |"
          for name, value, goal in rows),
        "",
    ]
    failed = [s for s in results.scenarios if s.scenario_key in summary.failed_or_errored]
    if failed:
        lines += ["**Failed scenarios**", "", *(_failure_line(s) for s in failed)]
    else:
        lines.append("No failed scenarios.")
    return "\n".join(lines) + "\n"
