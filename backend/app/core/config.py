from functools import lru_cache
from pathlib import Path

from decimal import Decimal
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root .env (shared with docker-compose); a backend/.env overrides it if present.
ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=(ROOT_ENV_FILE, ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "SmartStock AI"
    environment: str = "development"
    database_url: str
    redis_url: str = "redis://localhost:6379/0"
    # Scheduled inventory monitoring (Celery beat). User decision: every 15 minutes.
    monitor_interval_minutes: int = Field(default=15, ge=1, le=1440)
    # Hourly stockout-risk watch from sales data (Celery beat). User decision: hourly.
    stockout_check_interval_minutes: int = Field(default=60, ge=1, le=1440)
    # Automatic AI recommendations (user decision, option A): only CRITICAL / HIGH alerts
    # without a recommendation, at most this many LLM calls per UTC day (Groq free tier).
    ai_auto_enabled: bool = True
    ai_auto_daily_limit: int = Field(default=20, ge=0, le=1000)

    # LLM (any OpenAI-compatible chat completions API; defaults target Groq's free tier).
    # "openai_compatible" calls llm_base_url; "fake" is an offline stand-in (no network).
    llm_provider: Literal["openai_compatible", "fake"] = "openai_compatible"
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-20b"
    llm_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    llm_max_retries: int = Field(default=2, ge=0, le=5)  # transport retries (429/5xx/timeouts)
    # Extra attempts when the model's answer is unusable (bad JSON / breaks business rules).
    llm_invalid_response_retries: int = Field(default=1, ge=0, le=3)
    # USD per 1M tokens, for cost logging only. 0 = free tier (Groq free plan costs nothing).
    llm_input_cost_per_million: Decimal = Field(default=Decimal("0"), ge=0)
    llm_output_cost_per_million: Decimal = Field(default=Decimal("0"), ge=0)

    # Purchase order approvers (comma-separated names). Only these names may approve or reject
    # purchase orders; empty = nobody can. A name check, not authentication (user decision).
    po_approvers: str = ""

    @property
    def po_approver_names(self) -> list[str]:
        return [name.strip() for name in self.po_approvers.split(",") if name.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
