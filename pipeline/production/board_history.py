"""Rehydrate a retained input's board from immutable acceptance transitions.

This read-only projection establishes historical input identity. It does not
change current slots, a budget, or a fence and never authorizes another call.
"""
from copy import deepcopy

from pipeline.directing.prompts import DirectorInputError


def stable_revision(value):
    return {key: item for key, item in value.items() if key != 'board_revision'}


async def restore_boards(client, *, frames: dict, revision: dict, clips: dict | None = None):
    run_id = frames['run_id']
    if clips is not None and (clips['run_id'] != run_id or clips['project_id'] != frames['project_id']):
        raise DirectorInputError('Retained frame and clip boards belong to different runs')
    if frames['revision_stamp'] == revision and (clips is None or clips['revision_stamp'] == revision):
        return deepcopy(frames), deepcopy(clips)
    initial = frames['lane']['initial_revision_stamp']
    if stable_revision(initial) != stable_revision(revision):
        raise DirectorInputError('Retained board differs from its registered lane revision')
    chain, seen, cursor = [], set(), revision['board_revision']
    while cursor != initial['board_revision']:
        if cursor in seen:
            raise DirectorInputError('Retained acceptance revision chain contains a cycle')
        seen.add(cursor)
        found = []
        for kind in ('frame', 'clip'):
            rows = await client.select_rows(f'morpheuswire_production_{kind}_acceptances', filters={
                'run_id': 'eq.' + run_id, 'board_revision': 'eq.' + cursor, 'limit': '2'})
            found.extend((kind, row) for row in rows)
        if len(found) != 1:
            raise DirectorInputError('Retained acceptance revision is missing or ambiguous')
        kind, row = found[0]
        if (row['run_id'] != run_id or row['board_revision'] != cursor
                or stable_revision(row['previous_revision_stamp']) != stable_revision(revision)):
            raise DirectorInputError('Retained acceptance belongs to another run or revision')
        chain.append((kind, row))
        cursor = row['previous_revision_stamp']['board_revision']
    frames, clips = deepcopy(frames), deepcopy(clips)
    for board in (frames, clips):
        if board is not None:
            board['revision_stamp'] = deepcopy(revision)
            for slot in board['slots']:
                slot.update(accepted_take_id=None, acceptance=None)
    for kind, row in reversed(chain):
        board = frames if kind == 'frame' else clips
        if board is None:
            continue
        key = kind + '_id'
        positions = [i for i, slot in enumerate(board['slots']) if slot[key] == row[key]]
        if len(positions) != 1:
            raise DirectorInputError('Retained acceptance is absent from the immutable lane')
        index = positions[0]
        predecessor = board['slots'][index-1]['accepted_take_id'] if index else None
        if row['predecessor_take_id'] != predecessor:
            raise DirectorInputError('Retained acceptance predecessor chain is inconsistent')
        changed = [slot[key] for slot in board['slots'][index:]
                   if slot.get('accepted_take_id') or slot[key] == row[key]]
        for slot in board['slots'][index:]:
            slot.update(accepted_take_id=None, acceptance=None)
        board['slots'][index].update(accepted_take_id=row['id'], acceptance=deepcopy(row))
        if kind == 'frame' and clips is not None:
            # Mirror the persisted frame-change invalidation relationship,
            # including optional frame takes selected by a prior clip.
            dependent = [i for i, slot in enumerate(clips['slots']) if set(changed).intersection(
                [*slot['required_frame_ids'], *[take['frame_id'] for take in
                 ((slot.get('acceptance') or {}).get('record') or {}).get('frame_takes', [])]])]
            if dependent:
                for slot in clips['slots'][min(dependent):]:
                    slot.update(accepted_take_id=None, acceptance=None)
    return frames, clips
