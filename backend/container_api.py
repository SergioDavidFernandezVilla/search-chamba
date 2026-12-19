"""Seed mutable Docker settings once, outside the read-only configuration mount."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.pipeline.ghost_filter import blocklist_source
from backend.settings import settings


def seed_file(source, target):
    if target.exists():
        return
    data = source.read_bytes()
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(target)


if __name__ == "__main__":
    import uvicorn

    seed_file(Path(os.environ["CHAMBA_SEED_COMPANIES"]), settings.companies_config_path)
    seed_file(blocklist_source(Path(os.environ["CHAMBA_SEED_BLOCKLIST"])), settings.blocklist_path)
    uvicorn.run("backend.api:app", host="0.0.0.0", port=8000)
