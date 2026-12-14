"""Settings from environment / .env, validated per command."""

import json
from urllib.parse import unquote, urlsplit

from pydantic import Field, SecretStr, ValidationError, model_validator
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
DEFAULT_DEMO_RUNS_PER_HOUR = 6
DEFAULT_DEMO_RUNS_PER_DAY = 30
DEFAULT_DEMO_LOADS_PER_HOUR = 12
DEFAULT_DEMO_LOCK_SECONDS = 300
MIN_DEMO_LOCK_SECONDS = 60
GITHUB_REPO_PATTERN = r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"
_ROLE_CREDENTIALS = ("bq_reader_credentials", "bq_writer_credentials")


def _passwords(dsn: str) -> tuple[str, ...]:
    """Password as written and percent-decoded; error messages may quote either."""
    try:
        password = urlsplit(dsn).password
    except ValueError:
        return ()
    return (password, unquote(password)) if password else ()


def _private_key(raw: str) -> tuple[str, ...]:
    """The key inside a service-account document, which may be quoted on its own."""
    try:
        key = json.loads(raw).get("private_key")
    except (ValueError, AttributeError):
        return ()
    return (key,) if key else ()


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

    # Phase 3: demo UI, executor and reporter
    github_token: SecretStr | None = None
    github_repo: str | None = Field(None, pattern=GITHUB_REPO_PATTERN)
    demo_runs_per_hour: int = Field(DEFAULT_DEMO_RUNS_PER_HOUR, ge=1)
    demo_runs_per_day: int = Field(DEFAULT_DEMO_RUNS_PER_DAY, ge=1)
    demo_loads_per_hour: int = Field(DEFAULT_DEMO_LOADS_PER_HOUR, ge=1)
    demo_lock_seconds: int = Field(DEFAULT_DEMO_LOCK_SECONDS, ge=MIN_DEMO_LOCK_SECONDS)
    langfuse_project_id: str | None = None
    bq_reader_credentials_json: SecretStr | None = None
    bq_writer_credentials_json: SecretStr | None = None

    @model_validator(mode="before")
    @classmethod
    def _blank_is_unset(cls, data: dict) -> dict:
        """`.env.example` ships empty values; treat them as not set."""
        return {key: value for key, value in data.items() if value != ""}

    @model_validator(mode="after")
    def _one_credential_source_per_role(self) -> "Settings":
        for role in _ROLE_CREDENTIALS:
            if getattr(self, role) and getattr(self, f"{role}_json"):
                raise ValueError(f"set RECON_{role.upper()} or its _JSON variant, not both")
        return self

    def _is_set(self, name: str) -> bool:
        if name in _ROLE_CREDENTIALS:
            return bool(getattr(self, name) or getattr(self, f"{name}_json"))
        return bool(getattr(self, name))

    def _require(self, *fields: str) -> "Settings":
        missing = [f"RECON_{name.upper()}" for name in fields if not self._is_set(name)]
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

    def require_executor(self) -> "Settings":
        return self._require(
            "pg_reader_dsn", "pg_writer_dsn", "bq_project",
            "bq_reader_credentials", "bq_writer_credentials",
        )

    def require_reporter(self) -> "Settings":
        return self._require("pg_writer_dsn", "github_token", "github_repo")

    def require_health(self) -> "Settings":
        """Health only reads, so the keepalive job needs no write credential or model key."""
        return self._require("pg_reader_dsn", "bq_project", "bq_reader_credentials")

    def require_demo(self) -> "Settings":
        return self._require(
            "pg_reader_dsn", "pg_writer_dsn", "bq_project",
            "bq_reader_credentials", "bq_writer_credentials", "gemini_api_key",
        )

    def secrets(self) -> tuple[str, ...]:
        dsns = (self.pg_admin_dsn, self.pg_writer_dsn, self.pg_reader_dsn)
        dsn_values = [dsn.get_secret_value() for dsn in dsns if dsn]
        tokens = (self.gemini_api_key, self.langfuse_secret_key, self.github_token)
        token_values = [tok.get_secret_value() for tok in tokens if tok]
        documents = (self.bq_reader_credentials_json, self.bq_writer_credentials_json)
        document_values = [doc.get_secret_value() for doc in documents if doc]
        return (
            *dsn_values,
            *token_values,
            *document_values,
            *(p for value in dsn_values for p in _passwords(value)),
            *(k for value in document_values for k in _private_key(value)),
        )


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        fields = ", ".join(f"RECON_{str(e['loc'][0]).upper()}" for e in error.errors())
        raise ConfigError(f"Invalid configuration: {fields}") from error
