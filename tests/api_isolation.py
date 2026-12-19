"""Load fresh API modules inside the caller's patch.dict(sys.modules, stubs)."""

import sys
from importlib import import_module

import backend


def isolated_app():
    # patch.dict restores sys.modules, but not attributes on the parent package.
    names = ("api", "api_dependencies", "api_runtime", "api_schemas", "job_queries", "routers")
    previous = {name: vars(backend).pop(name) for name in names if name in vars(backend)}
    for name in names:
        sys.modules.pop(f"backend.{name}", None)
    for name in tuple(sys.modules):
        if name.startswith("backend.routers."):
            del sys.modules[name]
    try:
        return import_module("backend.api").app
    finally:
        for name in names:
            vars(backend).pop(name, None)
        vars(backend).update(previous)
