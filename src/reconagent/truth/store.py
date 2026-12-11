"""Ground-truth persistence. Used by data tooling and the gate, never by Profiler or Diff."""

import json
from collections.abc import Callable, Sequence
from typing import Any

from reconagent.domain.scenario import MAX_ANOMALIES, AnomalyLabel, ScenarioRecord

Execute = Callable[[str, Sequence[Any]], list[tuple]]


class SqlTruthStore:
    def __init__(self, execute: Execute, placeholder: str) -> None:
        self._execute = execute
        self._ph = placeholder

    def _marks(self, count: int) -> str:
        return ", ".join([self._ph] * count)

    def save(self, record: ScenarioRecord) -> None:
        if len(record.labels) > MAX_ANOMALIES:
            raise ValueError("a scenario holds at most two anomalies")
        self._execute(
            "INSERT INTO truth.scenario "
            "(scenario_id, label, seed, anomaly_seed, source_checksum) "
            f"VALUES ({self._marks(5)})",
            (record.scenario_id, record.label, record.seed, record.anomaly_seed,
             record.source_checksum),
        )
        for label in record.labels:
            self._save_label(record.scenario_id, label)

    def _save_label(self, scenario_id: str, label: AnomalyLabel) -> None:
        self._execute(
            "INSERT INTO truth.scenario_anomaly "
            "(scenario_id, anomaly_type, affected_outlets, affected_dates, "
            "expected_liters_delta, expected_amount_delta, details) "
            f"VALUES ({self._marks(7)})",
            (scenario_id, label.anomaly_type.value, list(label.affected_outlets),
             list(label.affected_dates), label.expected_liters_delta,
             label.expected_amount_delta, json.dumps(label.details)),
        )

    def get(self, scenario_id: str) -> ScenarioRecord | None:
        header = self._execute(
            "SELECT scenario_id, label, seed, anomaly_seed, source_checksum "
            f"FROM truth.scenario WHERE scenario_id = {self._ph}",
            (scenario_id,),
        )
        if not header:
            return None
        rows = self._execute(
            "SELECT anomaly_type, affected_outlets, affected_dates, expected_liters_delta, "
            "expected_amount_delta, details FROM truth.scenario_anomaly "
            f"WHERE scenario_id = {self._ph} ORDER BY anomaly_type",
            (scenario_id,),
        )
        sid, label, seed, anomaly_seed, checksum = header[0]
        return ScenarioRecord(
            scenario_id=sid, label=label, seed=seed, anomaly_seed=anomaly_seed,
            source_checksum=checksum, labels=tuple(self._to_label(row) for row in rows),
        )

    @staticmethod
    def _to_label(row: tuple) -> AnomalyLabel:
        kind, outlets, dates, liters, amount, details = row
        return AnomalyLabel(
            anomaly_type=kind, affected_outlets=tuple(outlets), affected_dates=tuple(dates),
            expected_liters_delta=liters, expected_amount_delta=amount,
            details=json.loads(details) if isinstance(details, str) else details,
        )
