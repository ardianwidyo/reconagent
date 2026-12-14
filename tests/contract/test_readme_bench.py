"""Published numbers must be exactly what the results file renders to (T059)."""

from pathlib import Path

import pytest

from reconagent.bench.report import render_markdown
from reconagent.domain.bench import BenchResults

ROOT = Path(__file__).parents[2]
RESULTS = ROOT / "bench" / "results.json"
START, END = "<!-- bench:start -->", "<!-- bench:end -->"


def _readme_block() -> str:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert START in text and END in text, "README has no benchmark block"
    return text.split(START, 1)[1].split(END, 1)[0].strip()


def test_readme_matches_the_results_file():
    if not RESULTS.exists():
        pytest.skip("bench/results.json not produced yet (operator runs `make bench`)")
    results = BenchResults.model_validate_json(RESULTS.read_text(encoding="utf-8"))
    assert _readme_block() == render_markdown(results).strip()
