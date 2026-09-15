"""Mechanical six-up PDF catalogs of the current active plates or accepted frames.

Durable storage keeps the PDF survey. Model transport attaches the same pages as
JPEG images so xAI never receives an input_file that baits pdf_browse-shaped JSON.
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


async def persist_storyboard_catalog_page_images(*, cloud, project_id: str, user_id: str,
                                                 panels, title: str) -> list:
    """Dual-render catalog pages as JPEG cloud artifacts for image transport."""
    from pipeline.export_archives import render_frame_storyboard_page_images

    pages = await asyncio.to_thread(render_frame_storyboard_page_images, panels, title=title)
    stored = []
    for index, page in enumerate(pages, 1):
        if not page.startswith(bytes([0xFF, 0xD8])):
            raise DirectorInputError('Catalog page-image renderer did not produce JPEG bytes')
        artifact = await cloud.put(project_id=project_id, user_id=user_id, content=page,
                                   media_type='image/jpeg', role='catalog_page')
        stored.append({'page': index, 'reference': artifact.reference()})
    return stored


def catalog_document(*, format: str, document, panels: list, guidance: str,
                     page_images: list | None = None, **extra) -> dict:
    delivery = {'format': format, 'document': document.reference(),
                'layout': storyboard_catalog_layout(),
                'panel_order': [row['panel_id'] for row in panels], 'panels': panels,
                'guidance': guidance, **extra}
    if page_images is not None:
        delivery['page_images'] = list(page_images)
    return delivery
