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
