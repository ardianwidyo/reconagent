"""Root Cause Agent node: read-only investigation and structured diagnosis."""

from dataclasses import dataclass, field
from typing import Any

from reconagent.adapters.ports import SourceReader, Tracer, WarehouseReader
from reconagent.adapters.sql_guard import validate_select
from reconagent.agents.llm import LLMCallOutcome, ResilientLLMRunner
from reconagent.agents.prompts import ROOT_CAUSE_SYSTEM, build_root_cause_prompt
from reconagent.domain.agents import RootCauseFinding
from reconagent.domain.findings import DiffResult, EvidenceQuery

MAX_EVIDENCE_SAMPLE_ROWS = 10


@dataclass(frozen=True)
class RootCauseResult:
    finding: RootCauseFinding
    model_used: str
    fallback_used: bool
    llm_calls: int
    total_tokens: int
    evidence_samples: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def run_root_cause(
    *,
    diff: DiffResult,
    source: SourceReader,
    warehouse: WarehouseReader,
    llm_runner: ResilientLLMRunner,
    tracer: Tracer,
    verifier_feedback: tuple[str, ...] = (),
) -> RootCauseResult:
    prompt = build_root_cause_prompt(
        diff,
        source_dialect=source.dialect,
        warehouse_dialect=warehouse.dialect,
        dataset=warehouse.dataset,
        verifier_feedback=verifier_feedback,
    )
    outcome: LLMCallOutcome[RootCauseFinding] = llm_runner.invoke_structured(
        step_name="root_cause",
        system_prompt=ROOT_CAUSE_SYSTEM,
        user_prompt=prompt,
        schema=RootCauseFinding,
    )
    evidence_rows, samples = _run_evidence_queries(
        outcome.parsed, source=source, warehouse=warehouse, tracer=tracer
    )
    finding = outcome.parsed.model_copy(update={"evidence_rows": evidence_rows})
    return RootCauseResult(
        finding=finding,
        model_used=outcome.model_used,
        fallback_used=outcome.fallback_used,
        llm_calls=outcome.llm_calls,
        total_tokens=outcome.total_tokens,
        evidence_samples=samples,
    )


def _run_evidence_queries(
    finding: RootCauseFinding,
    *,
    source: SourceReader,
    warehouse: WarehouseReader,
    tracer: Tracer,
) -> tuple[dict[str, int], dict[str, list[dict[str, Any]]]]:
    counts: dict[str, int] = {}
    samples: dict[str, list[dict[str, Any]]] = {}
    queries: list[EvidenceQuery] = list(finding.investigative_queries)
    for hyp in finding.hypotheses:
        queries.extend(hyp.evidence_queries)
    seen: set[tuple[str, str]] = set()
    for query in queries:
        key = (query.dialect, query.sql)
        if key in seen:
            continue
        seen.add(key)
        rows = _execute_readonly(query, source=source, warehouse=warehouse)
        counts[query.sql] = len(rows)
        samples[query.sql] = [
            {k: str(v) for k, v in row.items()} for row in rows[:MAX_EVIDENCE_SAMPLE_ROWS]
        ]
        tracer.log_span(
            "root_cause.query",
            {"dialect": query.dialect, "row_count": len(rows), "sql": query.sql},
        )
    return counts, samples


def _execute_readonly(
    query: EvidenceQuery, *, source: SourceReader, warehouse: WarehouseReader
) -> list[dict]:
    if query.dialect == "postgres":
        validate_select(query.sql, source.dialect, schemas=("pos",))
        return source.query(query.sql)
    validate_select(query.sql, warehouse.dialect, schemas=(warehouse.dataset,))
    return warehouse.query(query.sql)
