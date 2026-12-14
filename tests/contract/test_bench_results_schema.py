"""`bench/results.json` follows its contract, errors included (T055)."""

import json
from pathlib import Path

from bench_support import BenchLab
from jsonschema import Draft202012Validator

SCHEMA = json.loads(
    (Path(__file__).parents[2]
     / "specs/003-ui-executor-deploy/contracts/bench-results.schema.json")
    .read_text(encoding="utf-8")
)


def test_benchmark_output_matches_the_schema(tmp_path):
    out = tmp_path / "results.json"
    BenchLab(failing=("rounding",)).run(out)
    Draft202012Validator(SCHEMA).validate(json.loads(out.read_text(encoding="utf-8")))
