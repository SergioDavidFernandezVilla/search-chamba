"""Unified ATS taxonomy loader. Cached in memory, zero network or profile data."""

import re
from functools import lru_cache
from pathlib import Path

import yaml

DATA_PATH = Path(__file__).with_name("taxonomy.yaml")


@lru_cache(maxsize=1)
def load():
    return yaml.safe_load(DATA_PATH.read_text(encoding="utf8"))


def tech_pattern():
    return "(?:" + "|".join(load()["tech"]) + ")"


def phrase_pattern():
    return "(?:" + "|".join(load()["phrases"]) + ")"


def aliases():
    return dict(load()["aliases"])


def display_names():
    return dict(load()["display_names"])


def compound_slashes():
    return frozenset(load()["compound_slashes"])


def conjunctive_slashes():
    return frozenset(load()["conjunctive_slashes"])


def novel_noise():
    return frozenset(load()["novel_noise"])


def novel_phrases():
    return tuple(load()["novel_phrases"])


PROTECTED_PLURALS = frozenset(
    {
        "kubernetes",
        "devops",
        "devsecops",
        "mlops",
        "jenkins",
        "github actions",
        "postgres",
        "windows",
        "emacs",
        "keras",
        "pandas",
        "redis",
        "cypress",
        "prometheus",
        "serverless",
        "express",
        "wordpress",
        "websockets",
        "microservices",
        "analytics",
        "graphics",
        "physics",
        "mathematics",
        "statistics",
    }
)


def canonical_term(term):
    key = " ".join((term or "").strip().casefold().replace("–", "-").replace("—", "-").replace("‑", "-").split())
    mapping = load()["aliases"]
    key = mapping.get(key, key)
    key = re.sub(r"^(software engineer)s$", r"\1", key)
    if key in mapping or key in PROTECTED_PLURALS or key.endswith("ops"):
        return mapping.get(key, key)
    if len(key) > 4 and key.endswith("s") and not key.endswith(("ss", "us", "is", "js", "ts", "as", "os", "cs")):
        singular = key[:-1]
        if singular in mapping:
            return mapping[singular]
        return singular
    return key
