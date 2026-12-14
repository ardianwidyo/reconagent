"""Exported replay files match the contract, and so does every committed one (T042)."""

import json
from pathlib import Path

import pytest
from executor_support import approved_run, executor_deps
from jsonschema import Draft202012Validator

from reconagent.demo.replay import build_replay, parse_replay
from reconagent.executor.service import execute_run

ROOT = Path(__file__).parents[2]
SCHEMA = json.loads(
    (ROOT / "specs/003-ui-executor-deploy/contracts/replay-run.schema.json")
    .read_text(encoding="utf-8")
)
COMMITTED = sorted((ROOT / "app" / "replay").glob("*.json"))


@pytest.mark.parametrize("cause", ["duplicate", "failed_batch"])
def test_exports_match_the_schema(cause):
    scenario, record = approved_run(cause)
    done = execute_run(executor_deps(scenario), record.run_id)
    Draft202012Validator(SCHEMA).validate(build_replay(done, ()).model_dump(mode="json"))


def test_committed_replay_files_are_valid():
    for path in COMMITTED:
        parse_replay(path)
        Draft202012Validator(SCHEMA).validate(json.loads(path.read_text(encoding="utf-8")))
