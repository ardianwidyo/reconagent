"""Is the demo usable right now? Used by `recon health` and the keepalive workflow."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from reconagent.cli import context
from reconagent.config import Settings
from reconagent.domain.base import Frozen
from reconagent.errors import ReconError
from reconagent.log import redact

WAREHOUSE_TABLES = ("stg_pos_transactions", "fact_sales_daily")
# A lock this long past its expiry means a worker died and nothing has cleaned up since.
STUCK_AFTER = timedelta(minutes=10)


class HealthCheck(Frozen):
    name: str
    ok: bool
    detail: str


class HealthReport(Frozen):
    healthy: bool
    checks: tuple[HealthCheck, ...]


def run_health_checks(config: Settings) -> HealthReport:
    checks = [
        ("config", lambda: _configuration(config)),
        ("postgres", lambda: _postgres(config)),
        *((table, lambda t=table: _table(config, t)) for table in WAREHOUSE_TABLES),
        ("demo_lock", lambda: _lock(config)),
    ]
    results = tuple(_check(name, probe, config.secrets()) for name, probe in checks)
    return HealthReport(healthy=all(check.ok for check in results), checks=results)


def _check(name: str, probe: Callable[[], str], secrets: tuple[str, ...]) -> HealthCheck:
    try:
        return HealthCheck(name=name, ok=True, detail=probe())
    except ReconError as error:
        return HealthCheck(name=name, ok=False, detail=redact(str(error), secrets))
    except Exception as error:
        # A health check reports problems; it must not crash on one.
        return HealthCheck(name=name, ok=False, detail=f"unexpected {type(error).__name__}")


def _configuration(config: Settings) -> str:
    config.require_health()
    return "required variables are set"


def _postgres(config: Settings) -> str:
    context.source_reader(config).query("SELECT COUNT(*) AS n FROM pos.generation_meta")
    return "read connection works"


def _table(config: Settings, table: str) -> str:
    warehouse = context.warehouse_reader(config)
    rows = warehouse.query(f"SELECT COUNT(*) AS n FROM {warehouse.dataset}.{table}")[0]["n"]
    if not rows:
        raise ReconError(f"{table} is empty")
    return f"{rows} rows"


def _lock(config: Settings) -> str:
    held = context.demo_lock_reader(config).holder_row()
    if held is not None and datetime.now(UTC) - held.expires_at > STUCK_AFTER:
        raise ReconError(f"lock for '{held.operation}' is stuck; run `recon demo unlock`")
    return "not stuck"
