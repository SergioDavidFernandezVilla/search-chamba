"""Non-secret local overrides scoped to one database."""

from functools import lru_cache
from hashlib import sha256
from threading import Lock
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

_lock = Lock()


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    visible_score: int = Field(ge=0, le=100)
    review_score: int = Field(ge=0, le=100)
    priority_score: int = Field(ge=0, le=100)
    min_match_score: int = Field(ge=0, le=100)
    automation_enabled: bool
    automation_search_hours: int = Field(ge=0, le=168)
    automation_gmail_minutes: int = Field(ge=0, le=1440)
    automation_calendar_minutes: int = Field(ge=0, le=1440)
    automation_daily_hour: int = Field(ge=0, le=23)
    automation_backup: bool
    llm_daily_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_monthly_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_input_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_output_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_cached_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_max_tokens: int = Field(default=4096, gt=0)
    llm_max_input_tokens: int | None = Field(default=None, gt=0, le=10000000)


def path(cfg):
    return cfg.database_path.with_suffix(".preferences.json")


def current(cfg):
    return Preferences.model_validate(cfg, from_attributes=True)


def read(cfg):
    target = path(cfg)
    base = current(cfg)
    if not target.exists():
        return base
    saved = Preferences.model_validate_json(target.read_bytes())
    return base.model_copy(update=saved.model_dump(exclude_unset=True))


def revision(data):
    return sha256(data.model_dump_json().encode()).hexdigest()


def save(cfg, values, expected):
    with _lock:
        if expected != revision(read(cfg)):
            return False
        values = read(cfg).model_copy(update=values.model_dump(exclude_unset=True))
        target = path(cfg)
        temp = target.with_suffix("." + uuid4().hex + ".tmp")
        temp.write_text(values.model_dump_json(indent=2), encoding="utf8")
        temp.replace(target)
        return True


def score_bands(cfg):
    """Use the same configured floors as the queue and daily recommendations."""
    recommended = getattr(cfg, "priority_score", 75)
    review = min(recommended, getattr(cfg, "review_score", 60))
    visible = min(review, getattr(cfg, "visible_score", 55))
    return ((max(85, recommended), "priority"), (recommended, "recommended"), (review, "review_manual"), (visible, "stretch"), (0, "low"))


def candidate(profile):
    pref = profile.preferences
    return {"country": country(profile), "timezone": pref.timezone.strip(), "roles": pref.roles, "stack": pref.stack}


@lru_cache(maxsize=4)
def _read_country(path, modified):
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8-sig"))["preferences"]["country"]


def country_code(value):
    code = value.strip().upper()
    if code in ("MÉXICO", "MEXICO"):
        return "MX"
    if not (len(code) == 2 and code.isascii() and code.isalpha()):
        raise ValueError("Indica el código de país de dos letras en las preferencias.")
    return code


def country(profile=None):
    from backend.settings import settings

    if profile is None:
        try:
            path = settings.master_profile_path
            value = _read_country(path, path.stat().st_mtime_ns)
        except (AttributeError, FileNotFoundError):
            return "MX"
    else:
        value = profile.preferences.country
    return country_code(value)


def mexico(profile):
    return country(profile) == "MX"
