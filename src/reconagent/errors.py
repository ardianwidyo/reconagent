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


class BudgetExceededError(ReconError):
    """Raised when a run exceeds its configured LLM call, token, or duration budget."""


class AgentOutputError(ReconError):
    """Raised when an LLM agent fails schema validation after exhausting retries."""


class LLMError(ReconError):
    """Raised when the LLM provider fails after retries and fallback exhaustion."""


class RunStateError(ReconError):
    """Raised on invalid run lookup or attempt to resume a terminal run."""


class ExecutionError(ReconError):
    """A correction could not be applied (validation or service failure)."""


class StaleApprovalError(ExecutionError):
    """The staged data changed after the correction was verified."""


class ReporterError(ReconError):
    """The issue tracker could not be reached or refused the request."""


class DemoBusyError(ReconError):
    """Another state-changing demo operation holds the lock."""


class QuotaExceededError(ReconError):
    """The hourly limit of demo runs is used up."""

    def __init__(self, message: str, quota: object | None = None) -> None:
        super().__init__(message)
        self.quota = quota
