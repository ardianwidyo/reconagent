"""Recorded finished runs. Loading them calls neither a model nor a database."""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import model_validator

from reconagent.domain.base import Frozen
from reconagent.domain.runs import RunRecord
from reconagent.errors import ReconError
from reconagent.log import MIN_SECRET_LENGTH, redact

_LOG = logging.getLogger("reconagent.demo")
FINISHED = ("resolved", "unresolved")


class ReplayRun(Frozen):
    schema_version: Literal["1.0"] = "1.0"
    exported_at: datetime
    run: RunRecord

    @model_validator(mode="after")
    def _finished_and_approved(self) -> "ReplayRun":
        run = self.run
        if run.status not in FINISHED or run.schema_version != "1.1":
            raise ValueError("only a resolved or unresolved 1.1 run can be replayed")
        if run.execution is None or run.approval is None or run.approval.decision != "approve":
            raise ValueError("a replay needs the approval and the execution")
        if not run.steps or not run.execution.applied_actions:
            raise ValueError("a replay needs steps and applied actions")
        return self


def build_replay(record: RunRecord, secrets: tuple[str, ...]) -> ReplayRun:
    if record.status not in FINISHED:
        raise ReconError(f"only a resolved or unresolved run can be exported ({record.status})")
    replay = ReplayRun(exported_at=datetime.now(UTC), run=record)
    _refuse_secrets(replay, secrets)
    return replay


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for item in value.items() for part in item for s in _strings(part)]
    if isinstance(value, (list, tuple)):
        return [s for item in value for s in _strings(item)]
    return []


def _refuse_secrets(replay: ReplayRun, secrets: tuple[str, ...]) -> None:
    """Replay files are committed to a public repository."""
    usable = [s for s in secrets if len(s) >= MIN_SECRET_LENGTH]
    for text in _strings(replay.model_dump(mode="json")):
        if any(secret in text for secret in usable) or redact(text, ()) != text:
            raise ReconError("refusing to export: the run contains a secret")


def parse_replay(path: Path) -> ReplayRun:
    try:
        return ReplayRun.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        raise ReconError(f"invalid replay file {path.name}: {type(error).__name__}") from error


def load_replays(directory: Path) -> tuple[ReplayRun, ...]:
    replays = []
    for path in sorted(directory.glob("*.json")):
        try:
            replays.append(parse_replay(path))
        except ReconError as error:
            _LOG.error("%s", error)
    return tuple(replays)
