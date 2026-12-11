"""Exception hierarchy. `exit_code` drives the CLI exit status (contracts/cli.md)."""


class ReconError(Exception):
    exit_code = 1


class ConfigError(ReconError):
    exit_code = 2


class SqlGuardError(ReconError):
    pass


class SourceError(ReconError):
    """Failure on the source (Postgres) side."""


class WarehouseError(ReconError):
    """Failure on the warehouse (BigQuery) side."""


class GateFailed(ReconError):
    exit_code = 3
