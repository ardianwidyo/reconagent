import json
from datetime import timedelta
from pathlib import Path

from diff_support import DAY, DuplicateGroup, cell, hourly
from jsonschema import Draft202012Validator

from reconagent.diff.diff import run_diff

SCHEMA = json.loads(
    (Path(__file__).parents[2] / "specs/001-data-foundation/contracts/diff-result.schema.json")
    .read_text(encoding="utf-8")
)
NEXT = DAY + timedelta(1)


def validate(result):
    Draft202012Validator(SCHEMA).validate(result.model_dump(mode="json"))


def test_empty_result_matches_schema(make_profile):
    validate(run_diff(make_profile([cell("NF-001")], [cell("NF-001")]), "recon_wh"))


def test_result_with_hints_matches_schema(make_profile):
    source = [cell("NF-001"), cell("NF-001", NEXT), cell("NF-002")]
    warehouse = [cell("NF-001", NEXT, amount="2000000", liters="200", count=20)]
    result = run_diff(
        make_profile(
            source, warehouse,
            source_hourly=[hourly("NF-001", 2, "100")], warehouse_hourly=[],
            duplicates=[DuplicateGroup(business_date=DAY, outlet_code="NF-001",
                                       transaction_id="t1", copies=2)],
        ),
        "recon_wh",
    )
    validate(result)
    assert {h.hint_type for h in result.hints} >= {
        "duplicate_ids", "hour_concentration", "date_shift_pair", "missing_batch"
    }
