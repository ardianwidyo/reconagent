"""Fix Proposer Agent node: staging-only remediation proposal + SQL guard + dry-run."""

from dataclasses import dataclass

from pydantic import Field

from reconagent.adapters.ports import SourceReader, Tracer, WarehouseReader
from reconagent.adapters.sql_guard import extract_fix_select, validate_select
from reconagent.agents.llm import LLMCallOutcome, ResilientLLMRunner
from reconagent.agents.prompts import FIX_PROPOSER_SYSTEM, build_fix_proposer_prompt
from reconagent.domain.agents import FixAction, FixProposal, RootCauseFinding
from reconagent.domain.base import Frozen
from reconagent.domain.findings import DiffResult


class _FixProposalDraft(Frozen):
    summary: str
    actions: tuple[FixAction, ...] = Field(min_length=1)


@dataclass(frozen=True)
class FixProposerResult:
    proposal: FixProposal
    model_used: str
    fallback_used: bool
    llm_calls: int
    total_tokens: int


def run_fix_proposer(
    *,
    diff: DiffResult,
    finding: RootCauseFinding,
    source: SourceReader,
    warehouse: WarehouseReader,
    llm_runner: ResilientLLMRunner,
    tracer: Tracer,
    verifier_feedback: tuple[str, ...] = (),
    evidence_samples: dict[str, list[dict[str, str]]] | None = None,
) -> FixProposerResult:
    system = FIX_PROPOSER_SYSTEM.format(dataset=warehouse.dataset)
    prompt = build_fix_proposer_prompt(
        diff,
        finding,
        source_dialect=source.dialect,
        warehouse_dialect=warehouse.dialect,
        dataset=warehouse.dataset,
        verifier_feedback=verifier_feedback,
        evidence_samples=evidence_samples,
    )
    outcome: LLMCallOutcome[_FixProposalDraft] = llm_runner.invoke_structured(
        step_name="fix_proposer",
        system_prompt=system,
        user_prompt=prompt,
        schema=_FixProposalDraft,
    )
    validated_actions = tuple(
        _validate_and_dry_run(action, source=source, warehouse=warehouse, tracer=tracer)
        for action in outcome.parsed.actions
    )
    proposal = FixProposal(
        summary=outcome.parsed.summary,
        actions=validated_actions,
        total_estimated_rows=sum(a.estimated_affected_rows for a in validated_actions),
        total_dry_run_bytes=sum(a.dry_run_scanned_bytes for a in validated_actions),
        dry_run_passed=True,
    )
    return FixProposerResult(
        proposal=proposal,
        model_used=outcome.model_used,
        fallback_used=outcome.fallback_used,
        llm_calls=outcome.llm_calls,
        total_tokens=outcome.total_tokens,
    )


def _validate_and_dry_run(
    action: FixAction,
    *,
    source: SourceReader,
    warehouse: WarehouseReader,
    tracer: Tracer,
) -> FixAction:
    if action.kind == "staging_ctas":
        inner_select = extract_fix_select(action.sql, warehouse.dialect, warehouse.dataset)
        scanned = warehouse.dry_run(inner_select)
        tracer.log_span(
            "fix_proposer.dry_run",
            {"kind": action.kind, "target": action.target_table, "scanned_bytes": scanned},
        )
        return action.model_copy(update={"dry_run_scanned_bytes": scanned})
    validate_select(action.sql, source.dialect, schemas=("pos",))
    tracer.log_span(
        "fix_proposer.validate_backfill",
        {"kind": action.kind, "target": action.target_table},
    )
    return action.model_copy(update={"dry_run_scanned_bytes": 0})
