"""Settings from environment / .env, validated per command."""

from urllib.parse import unquote, urlsplit

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from reconagent.errors import ConfigError

DEFAULT_DATASET = "recon_wh"
DEFAULT_MAX_SCAN_BYTES = 100_000_000
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
DEFAULT_GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite"
DEFAULT_LANGFUSE_HOST = "https://cloud.langfuse.com"
DEFAULT_MAX_LLM_CALLS = 15
DEFAULT_MAX_TOKENS_PER_RUN = 50_000
DEFAULT_MAX_RUN_SECONDS = 180.0


def _passwords(dsn: str) -> tuple[str, ...]:
    """Password as written and percent-decoded; error messages may quote either."""
    try:
        password = urlsplit(dsn).password
    except ValueError:
        return ()
    return (password, unquote(password)) if password else ()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="RECON_", env_file=".env", extra="ignore", frozen=True
    )

    pg_admin_dsn: SecretStr | None = None
    pg_writer_dsn: SecretStr | None = None
    pg_reader_dsn: SecretStr | None = None
    bq_project: str | None = None
    bq_dataset: str = Field(DEFAULT_DATASET, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    bq_writer_credentials: str | None = None
    bq_reader_credentials: str | None = None
    bq_max_scan_bytes: int = DEFAULT_MAX_SCAN_BYTES

    # Phase 2: Agents, Guardrails & Observability
    gemini_api_key: SecretStr | None = None
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_fallback_model: str = DEFAULT_GEMINI_FALLBACK_MODEL
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = DEFAULT_LANGFUSE_HOST
    max_llm_calls: int = Field(DEFAULT_MAX_LLM_CALLS, ge=1)
    max_tokens_per_run: int = Field(DEFAULT_MAX_TOKENS_PER_RUN, ge=100)
    max_run_seconds: float = Field(DEFAULT_MAX_RUN_SECONDS, gt=0)

    def _require(self, *fields: str) -> "Settings":
        missing = [f"RECON_{name.upper()}" for name in fields if not getattr(self, name)]
        if missing:
            raise ConfigError(f"Missing configuration: {', '.join(missing)} (see .env.example)")
        return self

    def require_db_init(self) -> "Settings":
        return self._require(
            "pg_admin_dsn", "pg_writer_dsn", "pg_reader_dsn",
            "bq_project", "bq_writer_credentials",
        )

    def require_source_writer(self) -> "Settings":
        return self._require("pg_writer_dsn")

    def require_source_reader(self) -> "Settings":
        return self._require("pg_reader_dsn")

    def require_warehouse_writer(self) -> "Settings":
        return self._require("bq_project", "bq_writer_credentials")

    def require_warehouse_reader(self) -> "Settings":
        return self._require("bq_project", "bq_reader_credentials")

    def require_agents(self) -> "Settings":
        return self._require(
            "pg_reader_dsn", "pg_writer_dsn",
            "bq_project", "bq_reader_credentials",
            "gemini_api_key",
        )

    def secrets(self) -> tuple[str, ...]:
        dsns = (self.pg_admin_dsn, self.pg_writer_dsn, self.pg_reader_dsn)
        dsn_values = [dsn.get_secret_value() for dsn in dsns if dsn]
        tokens = (self.gemini_api_key, self.langfuse_secret_key)
        token_values = [tok.get_secret_value() for tok in tokens if tok]
        return (*dsn_values, *token_values, *(p for value in dsn_values for p in _passwords(value)))


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        fields = ", ".join(f"RECON_{str(e['loc'][0]).upper()}" for e in error.errors())
        raise ConfigError(f"Invalid configuration: {fields}") from error
