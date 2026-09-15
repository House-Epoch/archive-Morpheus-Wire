"""Mechanical six-up PDF catalogs of the current active plates or accepted frames.

Directors consume one PDF plus panel JSON instead of N full image attachments.
Rebuild from the live active set; never keep a stale plate or accepted take.
"""
from __future__ import annotations

import asyncio

from pipeline.directing.prompts import DirectorInputError


def storyboard_catalog_layout() -> dict:
    from pipeline.export_archives import STORYBOARD_GRID_COLUMNS, STORYBOARD_PANELS_PER_PAGE

    return {'panels_per_page': STORYBOARD_PANELS_PER_PAGE, 'columns': STORYBOARD_GRID_COLUMNS}


async def persist_storyboard_catalog_pdf(*, cloud, project_id: str, user_id: str,
                                         panels, title: str):
    """Render the shared 2x3 storyboard and store it as an immutable PDF artifact."""
    from pipeline.export_archives import render_frame_storyboard_pdf

    pdf = await asyncio.to_thread(render_frame_storyboard_pdf, panels, title=title)
    if not pdf.startswith(b'%PDF-'):
        raise DirectorInputError('Catalog PDF renderer did not produce a durable PDF')
    return await cloud.put(project_id=project_id, user_id=user_id, content=pdf,
                           media_type='application/pdf', role='pdf')


def catalog_document(*, format: str, document, panels: list, guidance: str, **extra) -> dict:
    delivery = {'format': format, 'document': document.reference(),
                'layout': storyboard_catalog_layout(),
                'panel_order': [row['panel_id'] for row in panels], 'panels': panels,
                'guidance': guidance, **extra}
    return delivery
