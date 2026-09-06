"""Cloud-only adapters shared by authenticated Studio output routes."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path

from pipeline.production.output import ProductionOutput


async def project_production_output(persistence, *, project_id: str, user_id: str,
                                    authoring_revision: str | None = None) -> dict | None:
    return await ProductionOutput(persistence).current(project_id=project_id, user_id=user_id,
        authoring_revision=authoring_revision)


async def export_production_output(persistence, *, project_id: str, user_id: str, kind: str,
                                   scope: str | None = None, authoring_revision: str | None = None) -> dict | None:
    service = ProductionOutput(persistence)
    projection = await service.current(project_id=project_id, user_id=user_id,
        authoring_revision=authoring_revision, previews=False)
    if projection is None:
        return None
    directory = Path(await asyncio.to_thread(tempfile.mkdtemp, prefix='ms_output_'))
    try:
        result = await service.export(project_id=project_id, user_id=user_id, projection=projection,
            kind=kind, destination=directory, scope=scope)
        return {**result, 'directory': directory}
    except BaseException:
        await asyncio.to_thread(shutil.rmtree, directory)
        raise
