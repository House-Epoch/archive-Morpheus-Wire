"""Selected-moment commits keep one generated-media identity across retries."""
from copy import deepcopy
from uuid import uuid4

import pytest

from pipeline.production.board import ProductionBoard
from pipeline.production.generated_media import FORMAT, new_record


class PodDied(BaseException):
    """Synthetic worker loss used by Storage interruption tests."""


class CommitLedger:
    def __init__(self):
        self.moments = {}
        self.calls = 0

    async def rpc(self, name, payload):
        assert name == 'morpheuswire_commit_selected_moment'
        self.calls += 1
        key = payload['p_moment_id']
        existing = self.moments.get(key)
        if existing is not None:
            if existing != payload:
                raise ValueError('selected moment already has a different generated-media fact')
            return {'status': 'generated', 'replayed': True,
                'generated_media_id': payload['p_generated_media_id']}
        self.moments[key] = deepcopy(payload)
        if self.calls == 1:
            raise PodDied('selected-moment commit persisted before its response was lost')
        return {'status': 'generated', 'replayed': False,
            'generated_media_id': payload['p_generated_media_id']}


def commit_args(moment_id, media_id):
    return {'project_id': 'project-1', 'user_id': str(uuid4()), 'run_id': str(uuid4()),
        'moment_id': moment_id, 'generated_media_id': media_id,
        'expected_revision_stamp': {'board_revision': 'before'}, 'board_revision': 'after',
        'record': new_record(target_id='decision-1', intent_sha256='a' * 64,
            operation='generate', input_reference={'artifact_id': str(uuid4())},
            direction_reference={'artifact_id': str(uuid4())},
            artifact_reference={'artifact_id': str(uuid4()), 'sha256': 'b' * 64},
            provider_receipt={'media_attempt_id': str(uuid4())}),
        'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 7}


@pytest.mark.asyncio
async def test_lost_selected_moment_commit_response_replays_same_generated_media_fact():
    persistence = CommitLedger()
    board = ProductionBoard.__new__(ProductionBoard)
    board.client = persistence
    args = commit_args(str(uuid4()), str(uuid4()))

    with pytest.raises(PodDied, match='response was lost'):
        await board.commit_selected_moment(**args)
    retry = await board.commit_selected_moment(**args)

    assert retry == {'status': 'generated', 'replayed': True,
        'generated_media_id': args['generated_media_id']}
    assert persistence.calls == 2
    assert len(persistence.moments) == 1
    saved = next(iter(persistence.moments.values()))
    assert saved['p_generated_media_id'] == args['generated_media_id']
    assert saved['p_record']['format'] == FORMAT
    assert saved['p_record'] == args['record']
    assert not ({'p_acceptance_id', 'p_review_mode', 'p_verdict'} & saved.keys())
