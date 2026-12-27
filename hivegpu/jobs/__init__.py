"""Job kinds. Every module in this package registers itself with @register_job."""
from __future__ import annotations

from .base import REGISTRY, JobContext, JobError, JobKind, register_job


def load_jobs():
    import importlib
    import pkgutil

    for module in pkgutil.iter_modules(__path__):
        if module.name != "base":
            importlib.import_module(f"{__name__}.{module.name}")
    return REGISTRY


def get_kind(name: str):
    load_jobs()
    return REGISTRY.get(name)


def list_kinds():
    load_jobs()
    return list(REGISTRY.values())


__all__ = ["REGISTRY", "JobContext", "JobError", "JobKind", "register_job", "load_jobs", "get_kind", "list_kinds"]
