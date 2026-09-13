from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board_history import restore_boards


def revision(board):
    return {'story_revision': 'story-1', 'board_revision': board}


def history():
    def accepted(kind, identity, before, after, predecessor=None):
        return {'run_id': 'run-1', kind+'_id': identity, 'id': after,
                'previous_revision_stamp': revision(before), 'board_revision': after,
                'predecessor_take_id': predecessor, 'record': {'artifact': {'artifact_id': after}}}
    rows = [('frame', accepted('frame', 'f1', 'initial', 'a1')),
            ('frame', accepted('frame', 'f2', 'a1', 'a2', 'a1')),
            ('clip', accepted('clip', 'c1', 'a2', 'c1')),
            ('clip', accepted('clip', 'c2', 'c1', 'c2', 'c1')),
            ('frame', accepted('frame', 'f2', 'c2', 'retake', 'a1'))]
    async def read(table, *, filters):
        assert filters['run_id'] == 'eq.run-1'
        return [deepcopy(row) for kind, row in rows if table == f'morpheuswire_production_{kind}_acceptances'
                and filters['board_revision'] == 'eq.'+row['board_revision']]
    frames = {'run_id': 'run-1', 'project_id': 'project-1', 'revision_stamp': revision('latest'),
              'lane': {'initial_revision_stamp': revision('initial')}, 'slots': [
                  {'frame_id': 'f1'}, {'frame_id': 'f2'}]}
    clips = {**deepcopy(frames), 'slots': [
        {'clip_id': 'c1', 'required_frame_ids': ['f1']},
        {'clip_id': 'c2', 'required_frame_ids': ['f2']}]}
    return SimpleNamespace(select_rows=AsyncMock(side_effect=read)), frames, clips, rows


@pytest.mark.asyncio
async def test_reconstructs_exact_old_frames_and_clips_without_changing_current_state():
    client, frames, clips, _ = history()
    original = deepcopy((frames, clips))
    old_frames, old_clips = await restore_boards(client, frames=frames, clips=clips, revision=revision('c2'))
    assert [slot['accepted_take_id'] for slot in old_frames['slots']] == ['a1', 'a2']
    assert [slot['accepted_take_id'] for slot in old_clips['slots']] == ['c1', 'c2']
    assert (frames, clips) == original
    new_frames, new_clips = await restore_boards(client, frames=frames, clips=clips, revision=revision('retake'))
    assert [slot['accepted_take_id'] for slot in new_frames['slots']] == ['a1', 'retake']
    assert [slot['accepted_take_id'] for slot in new_clips['slots']] == ['c1', None]


@pytest.mark.asyncio
@pytest.mark.parametrize('damage', ['missing', 'cycle', 'revision', 'predecessor', 'foreign'])
async def test_history_cannot_guess_missing_or_inconsistent_authority(damage):
    client, frames, clips, rows = history()
    if damage == 'missing':
        rows.pop(1)
    elif damage == 'cycle':
        rows[1][1]['previous_revision_stamp'] = revision('a2')
    elif damage == 'revision':
        rows[1][1]['previous_revision_stamp']['story_revision'] = 'other'
    elif damage == 'predecessor':
        rows[1][1]['predecessor_take_id'] = 'wrong'
    else:
        clips['run_id'] = 'other'
    with pytest.raises(DirectorInputError):
        await restore_boards(client, frames=frames, clips=clips, revision=revision('c2'))
