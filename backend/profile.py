from pathlib import Path
import re
import unicodedata
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from jinja2 import Environment, StrictUndefined
from markupsafe import Markup

from backend.settings import ROOT, settings


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_min_length=1)


class Preferences(Model):
    country: str
    timezone: str
    roles: list[str]
    stack: list[str]

    @field_validator("country")
    @classmethod
    def validate_country(cls, value):
        from backend.preferences import country_code
        return country_code(value)


class Group(Model):
    category: str
    items: list[str]


class Tagged(Model):
    id: str
    priority: int = Field(ge=1, le=5)
    tags: list[str] = Field(min_length=1)


class Bullet(Tagged):
    source_sha: str | None = Field(default=None,pattern=r"^[a-f0-9]{40,64}$")
    verified: bool
    text: str
    es: str | None = None
    variants: dict[str, str] = Field(default_factory=dict)


class Experience(Tagged):
    company: str
    role: str
    dates: str
    location: str
    bullets: list[Bullet]


class Project(Tagged):
    confidential: bool = False
    name: str
    url: str
    stack: str
    bullets: list[Bullet]


class Tracks(Model):
    ai_systems: list[str]
    backend_fullstack: list[str]
    graphics_gpu: list[str]


class Profile(Model):
    tracks: Tracks
    languages: dict[str, str]
    do_not_claim: list[str]
    personal: dict[str, str]
    links: dict[str, str]
    preferences: Preferences
    summary: str
    skills: list[Group]
    experiences: list[Experience]
    projects: list[Project]
    education: str
    answers: dict[str, str]
    common_answers: dict[str, str]

    @model_validator(mode="after")
    def validate_ids(self):
        ids = set()
        for block in self.experiences + self.projects:
            for item in [block, *block.bullets]:
                if item.id in ids:
                    raise ValueError(item.id)
                ids.add(item.id)
        return self


def escape(value):
    special = {c: "\\" + c for c in "%&_#{}$"}
    special.update({"\\": r"\textbackslash{}", "~": r"\textasciitilde{}",
                    "^": r"\textasciicircum{}"})
    return value.translate(str.maketrans(special))


def load_profile():
    from backend.dynamic import inventory, usable
    profile = Profile.model_validate(yaml.safe_load(
        settings.master_profile_path.read_text(encoding="utf8")))
    return usable(profile,inventory(settings))


def resume_filename(profile, role="", ext="pdf", fallback="CV"):
    def slug(value, limit=36):
        plain = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
        parts = [p for p in re.split(r"[^A-Za-z0-9]+", plain) if p]
        out = []
        for part in parts:
            if sum(len(x) for x in out) + len(out) + len(part) > limit and out:
                break
            out.append(part)
        return "_".join(out)

    personal = getattr(profile, "personal", {}) or {}
    first = slug(personal.get("first_name", ""), 24)
    last = slug(personal.get("last_name", "").split()[0] if personal.get("last_name") else "", 24)
    base = "_".join(p for p in (first, last) if p)
    if not base:
        return f"{fallback}.{ext}"
    role_slug = slug(re.sub(r"\([^)]*\)", " ", role or "").split("|")[0], 28)
    suffix = f"{role_slug}_Resume" if role_slug else "Resume"
    return f"{base}_{suffix}.{ext}"


def render(profile):
    def tex_href(url, label=None):
        text = label if label is not None else url.removeprefix("https://").removeprefix("www.")
        if not isinstance(url, str) or not re.fullmatch(r"https://[^\s\\{}]+", url):
            return Markup(escape(str(text)))
        safe_url = url.replace("%", r"\%").replace("#", r"\#")
        return Markup(r"\href{" + safe_url + "}{" + escape(str(text)) + "}")

    env = Environment(
        undefined=StrictUndefined,
        finalize=lambda x: x if isinstance(x, Markup) else (escape(x) if isinstance(x, str) else x),
    )
    env.filters["href"] = tex_href
    template = env.from_string(Path(__file__).with_suffix(".tex.j2").read_text(encoding="utf8"))
    from backend.pipeline.cv_quality import excluded_link
    links = [profile.links[key] for key in ("github", "linkedin", "portfolio") if not excluded_link(profile.links[key])]
    return template.render(p=profile, links=links)


if __name__ == "__main__":
    profile = load_profile()
    output = settings.resumes_output_dir / "profile.tex"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(profile), encoding="utf8")
    print("Validated", sum(len(b.bullets) for b in profile.experiences + profile.projects))
