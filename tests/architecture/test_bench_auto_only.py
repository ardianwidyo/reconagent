"""Automatic approval can only be written by the benchmark (T058, FR-027)."""

from pathlib import Path

ROOT = Path(__file__).parents[2]
ALLOWED = ("src/reconagent/bench/", "src/reconagent/domain/")


def test_the_automatic_source_appears_only_in_bench_and_domain():
    files = [*(ROOT / "src").rglob("*.py"), *(ROOT / "app").rglob("*.py")]
    users = {
        path.relative_to(ROOT).as_posix()
        for path in files
        if "bench_auto" in path.read_text(encoding="utf-8")
    }
    assert any(u.startswith("src/reconagent/bench/") for u in users)
    assert all(u.startswith(ALLOWED) for u in users), users
