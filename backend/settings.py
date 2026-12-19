from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]
Effort = Literal["none", "low", "high", "max"]
PLACEHOLDER = "sk-pega-aqui-tu-deepseek-api-key"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore", hide_input_in_errors=True)
    llm_base_url: HttpUrl = HttpUrl("https://api.deepseek.com")
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = Field(default="deepseek-flash", min_length=1)
    llm_reasoning_effort_scoring: Effort = "low"
    llm_reasoning_effort_tailor: Effort = "high"
    llm_input_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_output_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_cached_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_max_input_tokens: int | None = Field(default=None, gt=0, le=10000000)
    llm_daily_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_monthly_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    score_cache_days: int = Field(default=7, ge=0, le=90)
    visible_score: int = Field(default=55, ge=0, le=100)
    review_score: int = Field(default=60, ge=0, le=100)
    priority_score: int = Field(default=75, ge=0, le=100)
    llm_max_tokens: int = Field(default=4096, gt=0)
    llm_timeout_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)
    cv_excluded_domains: str = ""
    chamba_soffice: str = ""
    chamba_dpapi_tokens: bool = False
    database_path: Path = Path("data/jobs.db")
    blocklist_path: Path = Path("config/blocklist.yaml")
    companies_config_path: Path = Path("config/companies.yaml")
    master_profile_path: Path = Path("config/master_profile.yaml")
    resumes_output_dir: Path = Path("artifacts/resumes")
    poll_freshness_hours: float = Field(default=504, gt=0, allow_inf_nan=False)
    min_match_score: int = Field(default=75, ge=0, le=100)
    ats_concurrency: int = Field(default=4, gt=0)
    ats_interval: float = Field(default=1, ge=0.25)
    chrome_profile_dir: Path = Path("data/chrome_profile")
    playwright_slow_mo_ms: int = Field(default=45, ge=0)
    chamba_github_token: SecretStr = SecretStr("")
    github_app_client_id: str = ""
    automation_github_hours: int = Field(default=0, ge=0, le=168)
    automation_enabled: bool = False
    automation_search_hours: int = Field(default=6, ge=0, le=168)
    automation_gmail_minutes: int = Field(default=0, ge=0, le=1440)
    automation_calendar_minutes: int = Field(default=0, ge=0, le=1440)
    automation_daily_hour: int = Field(default=8, ge=0, le=23)
    automation_backup: bool = True
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    next_public_api_url: HttpUrl = HttpUrl("http://127.0.0.1:8000")

    @field_validator(
        "blocklist_path", "database_path", "companies_config_path", "master_profile_path", "resumes_output_dir", "chrome_profile_dir"
    )
    @classmethod
    def absolute(cls, value):
        return ROOT / value


settings = Settings()


def apply_preferences(cfg):
    import logging

    from backend.preferences import read

    try:
        return cfg.model_copy(update=read(cfg).model_dump())
    except (ValueError, OSError):
        logging.warning("Preferencias locales inválidas. Se desactiva la automatización.")
        return cfg.model_copy(update={"automation_enabled": False, "llm_daily_usd": 0})


settings = apply_preferences(settings)


def request_settings():
    """Keep live credentials and model options, with startup billing overrides."""
    from backend.preferences import Preferences

    fresh = Settings()
    return fresh.model_copy(update={k: getattr(settings, k) for k in Preferences.model_fields})
