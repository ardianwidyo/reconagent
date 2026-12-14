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


SRC = AGENTS_DIR.parent
NO_WRITER_PACKAGES = ("agents", "reporter")
# `cli/db.py` creates the schema; corrections and loading get their writer from context.py.
WRITER_CONSTRUCTORS = {"cli/context.py", "cli/db.py"}


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def test_llm_and_reporting_code_cannot_reach_the_executor_or_a_writer():
    for package in NO_WRITER_PACKAGES:
        for path in sorted((SRC / package).rglob("*.py")):
            names = _imports(path)
            assert not any(n.startswith("reconagent.executor") for n in names), path.name
            assert not any(n.endswith(("Writer", "append_rows")) for n in names), path.name
            assert "append_rows" not in path.read_text(encoding="utf-8"), path.name


def test_warehouse_writers_are_built_in_one_place():
    builders = set()
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "BigQueryWriter":
                builders.add(path.relative_to(SRC).as_posix())
    assert builders <= WRITER_CONSTRUCTORS, builders
