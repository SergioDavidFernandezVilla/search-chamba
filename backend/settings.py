from pathlib import Path
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]
Effort = Literal["none", "low", "high", "max"]
PLACEHOLDER = "sk-pega-aqui-tu-deepseek-api-key"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8-sig",
                                      extra="ignore", hide_input_in_errors=True)
    llm_base_url: HttpUrl = "https://api.deepseek.com"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = Field(default="deepseek-flash", min_length=1)
    llm_reasoning_effort_scoring: Effort = "low"
    llm_reasoning_effort_tailor: Effort = "high"
    llm_max_tokens: int = Field(default=4096, gt=0)
    llm_timeout_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)
    database_path: Path = Path("data/jobs.db")
    companies_config_path: Path = Path("config/companies.yaml")
    master_profile_path: Path = Path("config/master_profile.yaml")
    resumes_output_dir: Path = Path("artifacts/resumes")
    poll_freshness_hours: float = Field(default=504, gt=0, allow_inf_nan=False)
    min_match_score: int = Field(default=75, ge=0, le=100)
    ats_concurrency: int = Field(default=4, gt=0)
    ats_interval: float = Field(default=1, ge=.25)
    chrome_profile_dir: Path = Path("data/chrome_profile")
    playwright_slow_mo_ms: int = Field(default=45, ge=0)
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    next_public_api_url: HttpUrl = "http://127.0.0.1:8000"

    @field_validator("database_path", "companies_config_path", "master_profile_path",
                     "resumes_output_dir", "chrome_profile_dir")
    @classmethod
    def absolute(cls, value):
        return ROOT / value


settings = Settings()
