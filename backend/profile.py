from pathlib import Path
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from jinja2 import Environment, StrictUndefined

from backend.settings import ROOT, settings


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_min_length=1)


class Preferences(Model):
    country: str
    timezone: str
    roles: list[str]
    stack: list[str]


class Group(Model):
    category: str
    items: list[str]


class Tagged(Model):
    id: str
    priority: int = Field(ge=1, le=5)
    tags: list[str] = Field(min_length=1)


class Bullet(Tagged):
    verified: bool
    text: str


class Experience(Tagged):
    company: str
    role: str
    dates: str
    location: str
    bullets: list[Bullet]


class Project(Tagged):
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
    return Profile.model_validate(yaml.safe_load(
        settings.master_profile_path.read_text(encoding="utf8")))


def render(profile):
    env = Environment(undefined=StrictUndefined, finalize=lambda x: escape(x) if isinstance(x, str) else x)
    template = env.from_string(Path(__file__).with_suffix(".tex.j2").read_text(encoding="utf8"))
    return template.render(p=profile)


if __name__ == "__main__":
    profile = load_profile()
    output = settings.resumes_output_dir / "profile.tex"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(profile), encoding="utf8")
    print("Validated", sum(len(b.bullets) for b in profile.experiences + profile.projects))
