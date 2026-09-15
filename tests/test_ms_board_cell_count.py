"""Board cells are derived pixels, not provider image inputs.

`build_visual_board` rejected `len(frame_ids) > limits.max_images`, but a board
is ONE letterboxed PNG: however many cells it carries, the director attaches it
as a single image. The clip Chronicle passes every accepted frame as
`panel_order`, so that check capped the whole project's frame count at the
provider's image-input ceiling -- a 13th accepted frame parked the clip lane on
`authored_input_invalid` with nothing over-attached anywhere.

The real bounds are pixels and bytes, and the board enforces all of them. This
is the #816 family: what ships to a provider is bounded by the provider; what
is merely derived is bounded by its own geometry.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace

import pytest

from pipeline.directing.media import ImageSelection
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_media import prepare_video_director
from pipeline.production.board import digest
from pipeline.production.visual_board import build_visual_board
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_video_media import LIMITS, setup

# Deliberately past the image ceiling: 12 is what this suite's limits allow to
# be attached, and a derived board must not care.
CELLS = LIMITS.images.max_images + 3
CELL = (64, 48)


@dataclass
class Wide:
    db: object
    cloud: object
    board: object
    snapshot: dict
    catalog: dict
    frame_ids: list[str]
    frames: list[object]
    options: dict


async def _wide_board(monkeypatch, *, cells: int = CELLS) -> Wide:
    """The same single-frame fixture, widened to `cells` distinct accepted frames."""
    db, cloud, board, snapshot, _, catalog_ref, options, put = await setup(monkeypatch)
    template_slot = deepcopy(snapshot['slots'][0])
    frame_ids = [f'frame_{index:04d}' for index in range(1, cells + 1)]

    intents, slots, frames = [], [], []
    for index, frame_id in enumerate(frame_ids):
        intent = {**deepcopy(fixture('frame-intent')), 'frame_id': frame_id}
        direction = deepcopy(fixture('frame-direction'))
        direction['frame_id'] = frame_id
        direction['intent_sha256'] = digest(intent)
        direction_ref = await put(
            {'agent_role': 'image_director', 'status': 'ready', 'result': direction}, 'observation')
        # Distinct pixels per cell: a board that silently reused one source
        # would otherwise pass every provenance check in here.
        frame = await put(pixels((20 + index * 7, 40, 60), CELL), 'frame', 'image/png')
        frames.append(frame)
        intents.append(intent)
        slot = deepcopy(template_slot)
        slot['frame_id'] = frame_id
        slot['acceptance']['record']['artifact'] = frame.reference()
        slot['acceptance']['record']['direction'] = direction_ref.reference()
        slots.append(slot)

    coverage = deepcopy(fixture('coverage-plan'))
    coverage['frame_intents'] = intents
    coverage_ref = await put(coverage, 'intent')
    snapshot['lane']['coverage_reference'] = coverage_ref.reference()
    snapshot['slots'] = slots
    return Wide(db, cloud, board, snapshot, catalog_ref, frame_ids, frames, options)


def _board_options(wide: Wide, **overrides) -> dict:
    return dict(  # noqa: C408 - readable named test configuration
        board=wide.board, project_id='test-project', user_id=wide.db.user,
        run_id=wide.snapshot['run_id'], expected_revision=wide.snapshot['revision_stamp'],
        frame_ids=wide.frame_ids, catalog_reference=wide.catalog.reference(),
        purpose='analysis', annotation_mode='minimal_labels', columns=2,
        cell_width=160, cell_height=90,
    ) | overrides


async def test_a_project_past_the_image_ceiling_still_builds_its_board(monkeypatch):
    wide = await _wide_board(monkeypatch)
    assert len(wide.frame_ids) > wide.board.limits.max_images

    derived = await build_visual_board(**_board_options(wide))

    cells = derived['board']['cells']
    assert [cell['frame_id'] for cell in cells] == wide.frame_ids
    assert derived['board']['reading_order'] == [f'cell_{n}' for n in range(1, len(cells) + 1)]
    # Each cell is its own exact accepted original, in order.
    assert [cell['source_sha256'] for cell in cells] == [frame.sha256 for frame in wide.frames]
    # And the whole thing is still ONE attachable image.
    assert derived['board']['media_type'] == 'image/png'


async def test_the_board_is_bounded_by_its_own_pixels_instead(monkeypatch):
    """Removing the cell cap must not remove the bound -- max_pixels is one."""
    wide = await _wide_board(monkeypatch)
    wide.board.limits = replace(wide.board.limits, max_pixels=10_000)

    with pytest.raises(DirectorInputError, match='exceeds the configured pixel bound'):
        await build_visual_board(**_board_options(wide))


async def test_the_board_is_bounded_by_its_own_bytes_too(monkeypatch):
    """...and the derived PNG's own byte ceiling is the other.

    Measured from a real build rather than guessed, so the bound is the render's
    actual size and not a magic number that drifts with the renderer.
    """
    wide = await _wide_board(monkeypatch)
    derived = await build_visual_board(**_board_options(wide))
    _, raw = await wide.board.cloud.read(project_id='test-project', user_id=wide.db.user,
                                         artifact_id=derived['board']['artifact_id'])
    # Still far above one source frame, so the sources themselves all read.
    wide.board.limits = replace(wide.board.limits, max_image_bytes=len(raw) - 1)

    with pytest.raises(DirectorInputError, match='exceeds the configured image byte limit'):
        await build_visual_board(**_board_options(wide))


async def test_duplicate_and_empty_cell_ids_are_still_refused(monkeypatch):
    wide = await _wide_board(monkeypatch)
    first = wide.frame_ids[0]

    for bad in ([], [first, first], [first, ''], [first, None]):
        with pytest.raises(DirectorInputError, match='explicit unique accepted frame IDs'):
            await build_visual_board(**_board_options(wide, frame_ids=bad, columns=1))


async def test_max_images_still_bounds_what_a_director_attaches(monkeypatch):
    """The ceiling is not gone; it moved to the thing it actually describes.

    Distinct artifacts, so the duplicate guard cannot be what raises.
    """
    wide = await _wide_board(monkeypatch)
    options = dict(wide.options)
    options['selections'] = [
        ImageSelection(frame.reference(), (frame_id,), ('opening_anchor',))
        for frame_id, frame in zip(wide.frame_ids, wide.frames, strict=True)
    ]
    options['required_visual_artifact_ids'] = [wide.frames[0].artifact_id]

    with pytest.raises(DirectorInputError, match='exceed the configured count/byte limit'):
        await prepare_video_director(**options)
