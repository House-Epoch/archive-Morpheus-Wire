"""Explicit automatic policy authority; immutable cloud proposals, no provider calls."""
from __future__ import annotations

from persistence.pipeline_jobs import service_build_revision
from pipeline.production.runs import ProductionRunError

def cloud_dispatch_revision() -> str:
    revision = service_build_revision()
    if revision == 'dev':
        raise ProductionRunError('Automatic production requires an identified deployed cloud worker')
    return revision
