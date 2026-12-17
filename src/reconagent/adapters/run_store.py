"""Persistent run state store (`PostgresRunStore` and in-memory `MemoryRunStore`)."""

import json
import threading
from copy import deepcopy
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from reconagent.domain.runs import ALLOWED_TRANSITIONS, RunHead, RunRecord, StepRecord
from reconagent.errors import RunStateError, SourceError


def _check_transition(expected: str, new: str) -> None:
    if new != expected and (expected, new) not in ALLOWED_TRANSITIONS:
        raise RunStateError(f"status change {expected} -> {new} is not allowed")


def _lost_claim(run_id: str, expected: str) -> RunStateError:
    return RunStateError(f"run {run_id} is not in status '{expected}' or was changed meanwhile")


class MemoryRunStore:
    """In-memory RunStore for deterministic offline tests."""

    def __init__(self) -> None:
        self._runs: dict[str, tuple[RunRecord, dict[str, Any]]] = {}
        self._steps: dict[str, list[StepRecord]] = {}
        self._lock = threading.Lock()

    def transition(
        self,
        run_id: str,
        expected_status: str,
        new_record: RunRecord,
        snapshot: dict[str, Any],
        *,
        expected_report_attempts: int | None = None,
    ) -> RunRecord:
        _check_transition(expected_status, new_record.status)
        with self._lock:
            entry = self._runs.get(run_id)
            if entry is None or entry[0].status != expected_status:
                raise _lost_claim(run_id, expected_status)
            attempts = entry[0].report.attempts if entry[0].report else 0
            if expected_report_attempts not in (None, attempts):
                raise _lost_claim(run_id, expected_status)
            self._runs[run_id] = (new_record, deepcopy(snapshot))
        return new_record

    def count_demo_runs(self, since: datetime) -> tuple[int, datetime | None]:
        created = [
            record.created_at
            for record, _ in self._runs.values()
            if record.origin == "demo" and record.created_at > since
        ]
        return len(created), min(created, default=None)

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

    def list_demo_heads(self, limit: int) -> list[RunHead]:
        demo = [run for run, _ in self._runs.values() if run.origin == "demo"]
        demo.sort(key=lambda run: run.created_at, reverse=True)
        return [
            RunHead(run_id=run.run_id, status=run.status, updated_at=run.updated_at)
            for run in demo[:limit]
        ]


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

    def list_demo_heads(self, limit: int) -> list[RunHead]:
        sql = (
            "SELECT run_id, status, updated_at FROM recon.runs "
            "WHERE origin = 'demo' ORDER BY created_at DESC LIMIT %s"
        )
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                cur.execute(sql, (limit,))
                rows = cur.fetchall()
        except Exception as error:
            raise SourceError(f"run store list_demo_heads failed: {error}") from error
        return [
            RunHead(run_id=run_id, status=status, updated_at=updated_at)
            for run_id, status, updated_at in rows
        ]

    def transition(
        self,
        run_id: str,
        expected_status: str,
        new_record: RunRecord,
        snapshot: dict[str, Any],
        *,
        expected_report_attempts: int | None = None,
    ) -> RunRecord:
        _check_transition(expected_status, new_record.status)
        sql = (
            "UPDATE recon.runs SET status = %s, state_snapshot = %s, error_message = %s, "
            "updated_at = %s WHERE run_id = %s AND status = %s"
        )
        params: list[Any] = [
            new_record.status,
            Jsonb({**snapshot, "record": new_record.model_dump(mode="json")}),
            new_record.error_message, new_record.updated_at, run_id, expected_status,
        ]
        if expected_report_attempts is not None:
            sql += (
                " AND coalesce((state_snapshot->'record'->'report'->>'attempts')::int, 0) = %s"
            )
            params.append(expected_report_attempts)
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                cur.execute(sql + " RETURNING run_id", params)
                claimed = cur.fetchone()
        except Exception as error:
            raise SourceError(f"run store transition failed: {error}") from error
        if claimed is None:
            raise _lost_claim(run_id, expected_status)
        return new_record

    def count_demo_runs(self, since: datetime) -> tuple[int, datetime | None]:
        sql = (
            "SELECT count(*), min(created_at) FROM recon.runs "
            "WHERE origin = 'demo' AND created_at > %s"
        )
        try:
            with psycopg.connect(self._dsn) as conn, conn.cursor() as cur:
                cur.execute(sql, (since,))
                count, oldest = cur.fetchone()
        except Exception as error:
            raise SourceError(f"run store count_demo_runs failed: {error}") from error
        return int(count), oldest

    def _upsert_run(self, cur: Any, record: RunRecord, snapshot: dict[str, Any]) -> None:
        full_snapshot = {**snapshot, "record": record.model_dump(mode="json")}
        sql = (
            "INSERT INTO recon.runs (run_id, start_date, end_date, scenario_id, status, "
            "verifier_retries, budget_config, budget_usage, trace_id, trace_url, state_snapshot, "
            "error_message, created_at, updated_at, origin) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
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
            record.origin,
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
