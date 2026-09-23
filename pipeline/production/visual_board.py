"""Deterministic cloud boards built only from current generated frame facts.

Board pixels are derived media. They do not author new events, select a new
take, or certify visual quality. The generated-media snapshot and exact authored
coverage are retained with every board, including after the branch advances.
"""
from __future__ import annotations

import asyncio
import json
import math
from collections.abc import Sequence
from io import BytesIO

from PIL import Image, ImageDraw, ImageOps

from pipeline.directing.media import _dimensions
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import ProductionBoard, canonical
from pipeline.production.frame_metadata import generated_frame_metadata
from pipeline.production.generated_media import artifact as media_artifact, fact as media_fact, fact_id as media_id
from pipeline.storyatom.contracts import contract_call


def _render(sources: list[bytes], labels: list[str], *, columns: int,
            cell_width: int, cell_height: int, annotate: bool) -> tuple[bytes, list[list[float]]]:
    rows = math.ceil(len(sources) / columns)
    label_height = 24 if annotate else 0
    width, height = columns * cell_width, rows * (cell_height + label_height)
    canvas = Image.new('RGB', (width, height), '#202020')
    draw = ImageDraw.Draw(canvas)
    boxes = []
    for index, raw in enumerate(sources):
        x = (index % columns) * cell_width
        y = (index // columns) * (cell_height + label_height)
        with Image.open(BytesIO(raw)) as original:
            # Letterbox; never silently crop away story information.
            cell = ImageOps.contain(original.convert('RGB'), (cell_width, cell_height),
                                    method=Image.Resampling.LANCZOS)
            px, py = x + (cell_width-cell.width)//2, y + (cell_height-cell.height)//2
            canvas.paste(cell, (px, py))
            boxes.append([px/width, py/height, cell.width/width, cell.height/height])
        if annotate:
            # IDs only; the complete searchable roll call stays in the manifest.
            draw.text((x+6, y+cell_height+5), labels[index], fill='white')
    output = BytesIO()
    canvas.save(output, format='PNG', optimize=False)
    return output.getvalue(), boxes


async def build_visual_board(*, board: ProductionBoard, project_id: str, user_id: str,
                             run_id: str, expected_revision: dict, frame_ids: Sequence[str], catalog_reference: dict,
                             purpose: str, annotation_mode: str = 'none', columns: int | None = None,
                             cell_width: int = 640, cell_height: int = 360) -> dict:
    """Derive one ordered board and store both pixels and complete provenance.

    Caller selection is explicit. There is no automatic first-N reference
    selection and no payment is needed to obtain a board.
    """
    selected = tuple(frame_ids)
    revision = json.loads(canonical(expected_revision))
    # Cells are letterboxed pixels inside ONE derived PNG, not provider image
    # inputs. `max_images` bounds what a director may attach, and the board is
    # exactly one such attachment however many cells it carries; bounding cells
    # by it capped the whole project's frame count at the provider ceiling,
    # because the clip Chronicle passes every generated frame as `panel_order`.
    # Pixels and bytes are the real bounds, and every one of them is enforced
    # below: `max_pixels` on the derived canvas before any read, `max_pixels`
    # per source, `max_total_bytes` across the sources and `max_image_bytes`
    # on the render.
    if (not selected or len(set(selected)) != len(selected)
            or any(not isinstance(value, str) or not value for value in selected)):
        raise DirectorInputError('Board needs explicit unique generated frame IDs')
    if purpose not in {'analysis', 'provider_guidance'} or annotation_mode not in {'none', 'minimal_labels'}:
        raise DirectorInputError('Explicit supported board purpose and annotation mode required')
    if columns is None:
        columns = min(2, len(selected))
    if any(type(value) is not int or value < 1 for value in (columns, cell_width, cell_height)):
        raise DirectorInputError('Positive integer board geometry required')
    if columns > len(selected) or cell_width < 32 or cell_height < 32:
        raise DirectorInputError('Board geometry is not usable')
    height = math.ceil(len(selected)/columns) * (cell_height + (24 if annotation_mode != 'none' else 0))
    if height * columns * cell_width > board.limits.max_pixels:
        raise DirectorInputError('Derived board exceeds the configured pixel bound')
    snapshot = await board.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
    if snapshot['revision_stamp'] != revision:
        raise DirectorInputError('Board revision changed; rebuild context from the current generated images')
    coverage = await board._json(project_id, user_id, snapshot['lane']['coverage_reference'], 'intent')
    catalog = await board._json(project_id, user_id, catalog_reference, 'catalog')
    await contract_call({'operation': 'validate', 'type': 'EntityCatalog', 'value': catalog})
    if (catalog['project_id'] != project_id or catalog['catalog_revision'] != revision['catalog_revision']
            or catalog['story_revision'] != revision['story_revision'] or catalog['look_revision'] != revision['look_revision']):
        raise DirectorInputError('Board catalog differs from the pinned project/revisions')
    variants = {}
    for entry in catalog['entries']:
        for variant in entry['variants']:
            if variant['variant_id'] in variants:
                raise DirectorInputError('Board catalog has ambiguous variant identities')
            variants[variant['variant_id']] = entry
    intents = {intent['frame_id']: intent for intent in coverage['frame_intents']}
    slots = {slot['frame_id']: slot for slot in snapshot['slots']}
    sources, cells = [], []
    total = 0
    for index, frame_id in enumerate(selected):
        slot = slots.get(frame_id)
        generated = media_fact(slot) if slot else None
        if (not generated or media_id(slot) != generated.get('id')
                or frame_id not in intents):
            raise DirectorInputError('Board source is not a current generated authored frame: '+frame_id)
        reference = media_artifact(slot)
        remaining = min(board.limits.max_image_bytes, board.limits.max_total_bytes-total)
        if remaining < 1:
            raise DirectorInputError('Board sources exceed configured total byte bound')
        artifact, raw = await board.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference['artifact_id'], maximum_bytes=remaining)
        if artifact.reference() != reference or artifact.role != 'frame':
            raise DirectorInputError('Board source differs from its generated clean cloud frame')
        await asyncio.to_thread(_dimensions, raw, artifact.media_type, board.limits.max_pixels)
        intent = intents[frame_id]
        if not set(intent['required_variant_ids']).issubset(variants):
            raise DirectorInputError('Board required variant is absent from the canonical catalog')
        sources.append(raw)
        total += len(raw)
        metadata = await generated_frame_metadata(board=board, project_id=project_id, user_id=user_id,
            slot=slot, intent=intent, catalog=catalog)
        cells.append({'cell_id': 'cell_'+str(index+1), 'source_artifact_id': artifact.artifact_id,
            'source_sha256': artifact.sha256, 'frame_id': frame_id, **metadata,
            'generated_media_id': media_id(slot)})
    raw, boxes = await asyncio.to_thread(_render, sources, [cell['cell_id'] for cell in cells],
        columns=columns, cell_width=cell_width, cell_height=cell_height, annotate=annotation_mode != 'none')
    if len(raw) > board.limits.max_image_bytes:
        raise DirectorInputError('Derived board exceeds the configured image byte limit')
    role = 'analysis_board' if purpose == 'analysis' else 'provider_storyboard'
    image = await board.cloud.put(project_id=project_id, user_id=user_id,
        content=raw, media_type='image/png', role=role)
    for cell, box in zip(cells, boxes, strict=True):
        cell['bbox'] = box
    manifest = {**image.reference(), 'branch_id': revision['branch_id'],
        'board_revision': revision['board_revision'], 'purpose': purpose,
        'annotation_mode': annotation_mode, 'reading_order': [cell['cell_id'] for cell in cells], 'cells': cells}
    provenance = {'format': 'morpheus.visual_board/v1', 'run_id': run_id,
        'revision_stamp': revision, 'coverage_reference': snapshot['lane']['coverage_reference'], 'catalog_reference': catalog_reference,
        'roll_call': catalog['entries'],
        'board': manifest, 'renderer': 'pillow-contain-png/v1',
        'geometry': {'columns': columns, 'cell_width': cell_width, 'cell_height': cell_height}}
    record = await board.cloud.put(project_id=project_id, user_id=user_id,
        content=canonical(provenance), media_type='application/json', role='manifest')
    # Do not publish a stale derived board as current after asynchronous reads.
    current = await board.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
    if current['revision_stamp'] != revision:
        raise DirectorInputError('Board changed during derivation; historical derived artifacts are retained')
    return {'board': manifest, 'provenance': record.reference()}
