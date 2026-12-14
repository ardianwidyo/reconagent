"""Persistent run state store (`PostgresRunStore` and in-memory `MemoryRunStore`)."""

import json
from copy import deepcopy
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from reconagent.domain.runs import RunRecord, StepRecord
from reconagent.errors import SourceError


class MemoryRunStore:
    """In-memory RunStore for deterministic offline tests."""

    def __init__(self) -> None:
        self._runs: dict[str, tuple[RunRecord, dict[str, Any]]] = {}
        self._steps: dict[str, list[StepRecord]] = {}

    def save_run(self, record: RunRecord, snapshot: dict[str, Any]) -> None:
        self._runs[record.run_id] = (record, deepcopy(snapshot))
        self._steps.setdefault(record.run_id, [])

    def save_step(self, step: StepRecord) -> None:
        steps = self._steps.setdefault(step.run_id, [])
        steps[:] = [
            s for s in steps if not (s.step_name == step.step_name and s.attempt == step.attempt)
        ]
        steps.append(step)

    def get_run(self, run_id: str) -> tuple[RunRecord, dict[str, Any]] | None:
        entry = self._runs.get(run_id)
        if entry is None:
            return None
        record, snapshot = entry
        steps = tuple(self._steps.get(run_id, ()))
        merged = record.model_copy(update={"steps": steps})
        return merged, deepcopy(snapshot)

    def list_runs(self, limit: int = 20) -> list[RunRecord]:
        items = [entry[0] for entry in self._runs.values()]
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items[:limit]


class PostgresRunStore:
    """Parameterized Postgres persistence for `recon.runs`, `recon.steps`, `recon.findings`."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def save_run(self, record: RunRecord, snapshot: dict[str, Any]) -> None:
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                self._upsert_run(cur, record, snapshot)
                if record.finding is not None:
                    self._upsert_finding(cur, record)
        except Exception as error:
            raise SourceError(f"run store save_run failed: {error}") from error

    def save_step(self, step: StepRecord) -> None:
        sql = (
            "INSERT INTO recon.steps (run_id, step_name, attempt, status, model_used, "
            "fallback_used, llm_calls, total_tokens, duration_ms, error_message, output_json, "
            "started_at, finished_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (run_id, step_name, attempt) DO UPDATE SET status = EXCLUDED.status, "
            "model_used = EXCLUDED.model_used, fallback_used = EXCLUDED.fallback_used, "
            "llm_calls = EXCLUDED.llm_calls, total_tokens = EXCLUDED.total_tokens, "
            "duration_ms = EXCLUDED.duration_ms, error_message = EXCLUDED.error_message, "
            "output_json = EXCLUDED.output_json, finished_at = EXCLUDED.finished_at"
        )
        params = (
            step.run_id, step.step_name, step.attempt, step.status, step.model_used,
            step.fallback_used, step.llm_calls, step.total_tokens, step.duration_ms,
            step.error_message, Jsonb(step.output_json) if step.output_json is not None else None,
            step.started_at, step.finished_at,
        )
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                cur.execute(sql, params)
        except Exception as error:
            raise SourceError(f"run store save_step failed: {error}") from error

    def get_run(self, run_id: str) -> tuple[RunRecord, dict[str, Any]] | None:
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                cur.execute("SELECT state_snapshot FROM recon.runs WHERE run_id = %s", (run_id,))
                row = cur.fetchone()
                if row is None:
                    return None
                snapshot = row[0] if isinstance(row[0], dict) else json.loads(row[0])
                record = RunRecord.model_validate(snapshot["record"])
                return record, snapshot
        except Exception as error:
            raise SourceError(f"run store get_run failed: {error}") from error

    def list_runs(self, limit: int = 20) -> list[RunRecord]:
        sql = "SELECT state_snapshot FROM recon.runs ORDER BY created_at DESC LIMIT %s"
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                cur.execute(sql, (limit,))
                rows = cur.fetchall()
            result = []
            for (raw,) in rows:
                snap = raw if isinstance(raw, dict) else json.loads(raw)
                result.append(RunRecord.model_validate(snap["record"]))
            return result
        except Exception as error:
            raise SourceError(f"run store list_runs failed: {error}") from error

    def _upsert_run(self, cur: Any, record: RunRecord, snapshot: dict[str, Any]) -> None:
        full_snapshot = {**snapshot, "record": record.model_dump(mode="json")}
        sql = (
            "INSERT INTO recon.runs (run_id, start_date, end_date, scenario_id, status, "
            "verifier_retries, budget_config, budget_usage, trace_id, trace_url, state_snapshot, "
            "error_message, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (run_id) DO UPDATE SET status = EXCLUDED.status, "
            "scenario_id = EXCLUDED.scenario_id, verifier_retries = EXCLUDED.verifier_retries, "
            "budget_usage = EXCLUDED.budget_usage, trace_id = EXCLUDED.trace_id, "
            "trace_url = EXCLUDED.trace_url, state_snapshot = EXCLUDED.state_snapshot, "
            "error_message = EXCLUDED.error_message, updated_at = EXCLUDED.updated_at"
        )
        cur.execute(sql, (
            record.run_id, record.range.start, record.range.end, record.scenario_id, record.status,
            record.verifier_retries, Jsonb(record.budget_config.model_dump(mode="json")),
            Jsonb(record.budget_usage.model_dump(mode="json")), record.trace_id, record.trace_url,
            Jsonb(full_snapshot), record.error_message, record.created_at, record.updated_at,
        ))

    def _upsert_finding(self, cur: Any, record: RunRecord) -> None:
        assert record.finding is not None
        confidence = max(h.confidence for h in record.finding.hypotheses)
        sql = (
            "INSERT INTO recon.findings (run_id, primary_cause, confidence, finding_json, "
            "fix_proposal_json, verdict_json) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (run_id) DO UPDATE SET primary_cause = EXCLUDED.primary_cause, "
            "confidence = EXCLUDED.confidence, finding_json = EXCLUDED.finding_json, "
            "fix_proposal_json = EXCLUDED.fix_proposal_json, verdict_json = EXCLUDED.verdict_json"
        )
        cur.execute(sql, (
            record.run_id,
            record.finding.primary_cause,
            confidence,
            Jsonb(record.finding.model_dump(mode="json")),
            Jsonb(record.fix_proposal.model_dump(mode="json")) if record.fix_proposal else None,
            Jsonb(record.verdict.model_dump(mode="json")) if record.verdict else None,
        ))
