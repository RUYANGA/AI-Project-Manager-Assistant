"""Application settings, loaded from environment variables and the .env file."""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "AI Project Manager Assistant"
    app_version: str = "1.0.0"
    environment: str = Field(default="development", description="development | staging | production")
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["*"]
    log_level: str = "INFO"

    # Database (PostgreSQL). Example: postgresql+psycopg://user:password@localhost:5432/ai_project_manager
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/ai_project_manager"
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)

    # --- First administrator, created at startup if missing (for new deployments) ---
    initial_admin_email: str | None = Field(
        default=None, description="Creates this admin at startup if no account uses the email yet."
    )
    initial_admin_password: SecretStr | None = Field(
        default=None, description="Password for the initial admin. Never logged; ignored once it exists."
    )
    initial_admin_name: str = Field(default="Administrator", min_length=1, max_length=120)

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, url: str) -> str:
        """PostgreSQL only. Accepts postgres://, postgresql:// and postgresql+psycopg:// URLs."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        if not url.startswith("postgresql+psycopg://"):
            raise ValueError(
                "DATABASE_URL must be a PostgreSQL URL, e.g. "
                "postgresql+psycopg://user:password@localhost:5432/ai_project_manager"
            )
        return url

    # LLM (Groq exposes an OpenAI-compatible API)
    groq_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-120b"
    llm_temperature: float = 0.2
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = Field(default=4, ge=0, le=10)
    agent_max_iterations: int = Field(default=6, ge=1, le=20)
    conversation_ttl_minutes: int = Field(
        default=60, ge=1, description="A chat conversation is forgotten after this long without messages."
    )
    conversation_max_messages: int = Field(
        default=20, ge=2, le=100, description="How many recent messages of a conversation the AI sees."
    )
    conversation_max_count: int = Field(
        default=10_000, ge=1, description="Conversations kept in memory; the least recent are dropped first."
    )

    # Authentication
    jwt_secret_key: SecretStr | None = Field(
        default=None, description="Required outside development. Generate with: openssl rand -hex 32"
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1)
    refresh_token_expire_days: int = Field(default=7, ge=1)
    reset_token_expire_minutes: int = Field(default=10, ge=1)
    login_max_attempts: int = Field(default=5, ge=1, description="Failed logins before a temporary lock.")
    login_lockout_minutes: int = Field(default=15, ge=1)
    otp_length: int = Field(default=6, ge=4, le=10)
    otp_expire_minutes: int = Field(default=10, ge=1)
    otp_max_attempts: int = Field(default=5, ge=1)
    otp_resend_cooldown_seconds: int = Field(default=60, ge=0)

    # Email (if SMTP_HOST is empty, emails are written to the log instead of sent)
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = True
    email_from: str = "AI Project Manager <no-reply@example.com>"

    @property
    def is_development(self) -> bool:
        return self.environment.lower() in {"development", "dev", "local", "test"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
