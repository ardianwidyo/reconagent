"""Architecture test: Phase 2 agents must never import truth or writer adapters (T029)."""

import ast
from pathlib import Path

AGENTS_DIR = Path(__file__).parents[2] / "src" / "reconagent" / "agents"
FORBIDDEN_MODULES = {
    "reconagent.truth",
    "reconagent.adapters.postgres",
    "reconagent.adapters.bigquery",
}
FORBIDDEN_NAMES = {
    "SourceWriter",
    "WarehouseWriter",
    "PostgresWriter",
    "BigQueryWriter",
    "TruthStore",
    "SqlTruthStore",
}


def test_agents_never_import_truth_or_writers():
    py_files = sorted(AGENTS_DIR.glob("*.py"))
    assert py_files, "Expected agent modules under src/reconagent/agents/"
    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name not in FORBIDDEN_MODULES, f"{path.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for bad in FORBIDDEN_MODULES:
                    assert not mod.startswith(bad), f"{path.name} imports from {mod}"
                for alias in node.names:
                    assert alias.name not in FORBIDDEN_NAMES, f"{path.name} imports {alias.name}"
