import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "reconagent"
FORBIDDEN = ("reconagent.truth", "reconagent.cli.scenario")


def imported_modules(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
            names += [f"{node.module}.{alias.name}" for alias in node.names]
    return names


def test_detection_code_never_imports_ground_truth():
    files = [*(SOURCE / "profiler").rglob("*.py"), *(SOURCE / "diff").rglob("*.py")]
    assert files
    offenders = [
        (file.name, name)
        for file in files
        for name in imported_modules(file)
        if name.startswith(FORBIDDEN)
    ]
    assert offenders == []


def test_detection_sql_never_mentions_truth_schema():
    for folder in ("profiler", "diff"):
        for file in (SOURCE / folder).rglob("*.py"):
            assert "truth." not in file.read_text(encoding="utf-8")
