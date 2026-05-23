import os
import logging
import secrets
from dataclasses import dataclass, field
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(override=True)

BASE_PROJECT_PATH = str(Path(__file__).resolve().parent.parent.parent)


# ---------------------------------------------------------------------------
# LLM Config
# ---------------------------------------------------------------------------

@dataclass
class LLMConfig:
    """
    Centralized LLM settings. All env vars are read once here — adapters
    and agents import from this module rather than duplicating os.environ calls.
    """
    # OpenAI
    openai_api_key: str = field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    openai_base_url: str = field(default_factory=lambda: os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    openai_model: str = field(default_factory=lambda: os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))
    openai_max_tokens: int = field(default_factory=lambda: int(os.environ.get("OPENAI_MAX_TOKENS", "4096")))
    openai_temperature: float = field(default_factory=lambda: float(os.environ.get("OPENAI_TEMPERATURE", "0.1")))

    # OpenRouter
    openrouter_api_key: str = field(default_factory=lambda: os.environ.get("OPENROUTER_API_KEY", ""))
    openrouter_base_url: str = field(default_factory=lambda: os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"))
    openrouter_model: str = field(default_factory=lambda: os.environ.get("OPENROUTER_MODEL", "openrouter:openai/gpt-5.4-mini"))
    openrouter_max_tokens: int = field(default_factory=lambda: int(os.environ.get("OPENROUTER_MAX_TOKENS", "16000")))
    openrouter_temperature: float = field(default_factory=lambda: float(os.environ.get("OPENROUTER_TEMPERATURE", "0.7")))

    # Anthropic / Google Gemini
    anthropic_api_key: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", ""))
    google_api_key: str = field(default_factory=lambda: os.environ.get("GOOGLE_API_KEY", os.environ.get("GOOGLE_GENAI_API_KEY", "")))

    # SQL Agent
    sql_model: str = field(default_factory=lambda: os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))
    sql_temperature: float = field(default_factory=lambda: float(os.environ.get("SQL_AGENT_TEMPERATURE", "0.1")))
    sql_row_limit: int = field(default_factory=lambda: int(os.environ.get("SQL_ROW_LIMIT", "100")))


llm_config = LLMConfig()


# ---------------------------------------------------------------------------
# App Config
# ---------------------------------------------------------------------------

@dataclass
class Config:
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    DEBUG: bool = os.getenv("DEBUG", "true").lower() == "true"

    # LangSmith Observability
    LANGSMITH_TRACING: bool = os.getenv("LANGSMITH_TRACING", "false").lower() == "true"
    LANGSMITH_API_KEY: str = os.getenv("LANGSMITH_API_KEY", "")
    LANGSMITH_PROJECT: str = os.getenv("LANGSMITH_PROJECT", "sql-agents")
    LANGSMITH_BENCHMARK_PROJECT: str = os.getenv("LANGSMITH_BENCHMARK_PROJECT", "")
    LANGSMITH_ENDPOINT: str = os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")
    LANGSMITH_WORKSPACE_ID: str = os.getenv("LANGSMITH_WORKSPACE_ID", "")

    # Logging Configuration
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FILE: str = os.getenv("LOG_FILE", f"{BASE_PROJECT_PATH}/logs/app.log")
    ERROR_LOG_FILE: str = os.getenv(
        "ERROR_LOG_FILE", f"{BASE_PROJECT_PATH}/logs/error.log"
    )
    MAX_LOG_SIZE: int = int(os.getenv("MAX_LOG_SIZE", 10485760))
    # Discord alert
    DISCORD_WEBHOOK_URL: str = os.getenv("DISCORD_WEBHOOK_URL", "")

    # Postgres Configuration
    POSTGRES_HOST: str = os.getenv("POSTGRES_HOST", "localhost")
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "postgres")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "postgres")
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "sql_agents")
    POSTGRES_PORT: int = int(os.getenv("POSTGRES_PORT", 5433))
    POSTGRES_CONNECT_TIMEOUT: int = int(os.getenv("POSTGRES_CONNECT_TIMEOUT", 5))
    POSTGRES_POOL_TIMEOUT: int = int(os.getenv("POSTGRES_POOL_TIMEOUT", 5))

    # App security & metadata DB
    APP_SECRET_KEY: str = os.getenv("APP_SECRET_KEY", "")
    APP_BASE_URL: str = os.getenv("APP_BASE_URL", "http://localhost:8000")
    FRONTEND_BASE_URL: str = os.getenv("FRONTEND_BASE_URL", "http://localhost:5173")
    METADATA_DB_URL: str = os.getenv(
        "METADATA_DB_URL",
        f"postgresql+asyncpg://{os.getenv('POSTGRES_USER', 'postgres')}:"
        f"{os.getenv('POSTGRES_PASSWORD', 'postgres')}@"
        f"{os.getenv('POSTGRES_HOST', 'localhost')}:"
        f"{os.getenv('POSTGRES_PORT', '5433')}/sql_agents_meta",
    )
    # Database name where app-runtime tables (memory, guardrail audit) live.
    # Should be the same database as METADATA_DB_URL to keep app data in one
    # place separate from the user's analytical database.
    META_DB_NAME: str = os.getenv("META_DB_NAME", "sql_agents_meta")
    APP_DB_SCHEMA: str = os.getenv("APP_DB_SCHEMA", "app")

    # Storage v2 / retention
    EMBEDDING_DIMENSIONS: int = int(os.getenv("EMBEDDING_DIMENSIONS", "1536"))
    RETENTION_AUDIT_DAYS: int = int(os.getenv("RETENTION_AUDIT_DAYS", "180"))
    RETENTION_SESSION_DAYS: int = int(os.getenv("RETENTION_SESSION_DAYS", "30"))
    RETENTION_DELETED_PURGE_DAYS: int = int(os.getenv("RETENTION_DELETED_PURGE_DAYS", "30"))

    # Session
    SESSION_COOKIE_NAME: str = os.getenv("SESSION_COOKIE_NAME", "sa_session")
    SESSION_TTL_DAYS: int = int(os.getenv("SESSION_TTL_DAYS", "30"))
    SESSION_COOKIE_SECURE: bool = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"

    # Password policy
    PASSWORD_MIN_LENGTH: int = int(os.getenv("PASSWORD_MIN_LENGTH", "8"))
    PASSWORD_MAX_LENGTH: int = int(os.getenv("PASSWORD_MAX_LENGTH", "128"))
    BCRYPT_ROUNDS: int = int(os.getenv("BCRYPT_ROUNDS", "12"))

    # Auth rate limits; in-memory and intended for dev/single-process deployments.
    AUTH_LOGIN_RATE_PER_MINUTE: int = int(os.getenv("AUTH_LOGIN_RATE_PER_MINUTE", "10"))
    AUTH_REGISTER_RATE_PER_HOUR: int = int(os.getenv("AUTH_REGISTER_RATE_PER_HOUR", "20"))

    # Admin bootstrap and pagination
    INITIAL_ADMIN_EMAILS: str = os.getenv("INITIAL_ADMIN_EMAILS", "")
    ADMIN_USERS_PAGE_SIZE_DEFAULT: int = int(os.getenv("ADMIN_USERS_PAGE_SIZE_DEFAULT", "20"))
    ADMIN_USERS_PAGE_SIZE_MAX: int = int(os.getenv("ADMIN_USERS_PAGE_SIZE_MAX", "100"))

    # OAuth providers
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    GITHUB_CLIENT_ID: str = os.getenv("GITHUB_CLIENT_ID", "")
    GITHUB_CLIENT_SECRET: str = os.getenv("GITHUB_CLIENT_SECRET", "")

    # Embedding services
    EMBEDDING_BASE_URL: str = os.getenv("EMBEDDING_BASE_URL", "http://localhost:8001")

    # Guardrails
    GUARDRAIL_SCOPE_ENABLED: bool = os.getenv("GUARDRAIL_SCOPE_ENABLED", "true").lower() == "true"
    GUARDRAIL_SCOPE_LLM: bool = os.getenv("GUARDRAIL_SCOPE_LLM", "false").lower() == "true"
    GUARDRAIL_SCOPE_MODEL: str = os.getenv("GUARDRAIL_SCOPE_MODEL", llm_config.sql_model)
    GUARDRAIL_SCOPE_THRESHOLD: float = float(os.getenv("GUARDRAIL_SCOPE_THRESHOLD", "0.7"))

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT.lower() == "development"

    @property
    def initial_admin_emails(self) -> set[str]:
        raw = self.INITIAL_ADMIN_EMAILS or ""
        return {email.strip().lower() for email in raw.split(",") if email.strip()}

    def __post_init__(self) -> None:
        if self.BCRYPT_ROUNDS < 10:
            raise RuntimeError("BCRYPT_ROUNDS must be at least 10")
        if self.APP_SECRET_KEY:
            return
        if self.is_production:
            raise RuntimeError("APP_SECRET_KEY is required when ENVIRONMENT=production")
        self.APP_SECRET_KEY = secrets.token_urlsafe(32)
        logging.getLogger(__name__).warning(
            "APP_SECRET_KEY is not set; generated an ephemeral development key. "
            "Existing encrypted credentials and signed sessions will not survive restart."
        )


config = Config()
