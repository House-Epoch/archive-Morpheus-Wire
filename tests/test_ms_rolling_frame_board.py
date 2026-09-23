"""Video storyboard continuity comes from durable generated moments."""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from pipeline.production.video_decisions import (
    VideoDecisionError,
    available_moments,
    build_moment_storyboard,
    validate_selected_moments,
)
from tests.test_ms_video_media import setup


@pytest.mark.asyncio
async def test_finished_storyboard_records_exact_generated_media_lineage(monkeypatch):
    db, cloud, board, snapshot, frame, _catalog, _options, _put = await setup(monkeypatch)
    slot = deepcopy(snapshot['slots'][0])
    slot.pop('accepted_take_id', None)
    slot.pop('acceptance', None)
    moment_snapshot = {'finished': True, 'revision_stamp': snapshot['revision_stamp'], 'moments': [{
        'id': 'moment-1', 'position': 1, 'decision_reference': {'decision_id': 'decision-1'},
        'generated_media_id': slot['generated_media_id'], 'generated_media': slot['generated_media'],
        'chronology_context': {'scene_id': 'scene-01', 'chr_id': 'chr_1'},
    }]}
    available = available_moments(moment_snapshot)
    runtime = SimpleNamespace(board=board,
        identity={'project_id': 'test-project', 'user_id': db.user},
        context={'run_id': snapshot['run_id'], 'revision_stamp': snapshot['revision_stamp']})

    storyboard_selection, provenance_reference = await build_moment_storyboard(runtime, available)
    _, raw = await cloud.read(project_id='test-project', user_id=db.user,
        artifact_id=provenance_reference['artifact_id'])
    provenance = json.loads(raw)

    assert storyboard_selection.reference['artifact_id'] == provenance['board']['artifact_id']
    assert provenance['moment_authority'] == 'morpheus.director_moments/v1'
    assert provenance['moments'] == [{
        'decision_id': 'decision-1', 'moment_id': 'moment-1',
        'generated_media_id': slot['generated_media_id'], 'artifact_reference': frame.reference()}]
    cell = provenance['board']['cells'][0]
    assert cell['generated_media_id'] == slot['generated_media_id']
    assert cell['source_artifact_id'] == frame.artifact_id
    assert not any('accept' in key.lower() or 'review' in key.lower()
        for row in provenance['moments'] + [cell] for key in row)


@pytest.mark.parametrize('mutation', ['missing_fact', 'wrong_fact_id', 'missing_artifact'])
def test_video_context_rejects_stale_or_incomplete_generated_media(mutation):
    slot = {'id': 'moment-1', 'position': 1, 'decision_reference': {'decision_id': 'decision-1'},
        'generated_media_id': 'media-1', 'generated_media': {'id': 'media-1', 'record': {
            'artifact': {'artifact_id': 'artifact-1', 'sha256': 'a' * 64}}}}
    row = deepcopy(slot)
    if mutation == 'missing_fact':
        row['generated_media'] = None
    elif mutation == 'wrong_fact_id':
        row['generated_media']['id'] = 'different-media'
    else:
        row['generated_media']['record'].pop('artifact')
    with pytest.raises(VideoDecisionError, match='exact committed selected moment'):
        available_moments({'finished': True, 'moments': [row]})


def test_video_selection_preserves_generated_media_identity_and_rejects_borrowed_artifact():
    source = {'moment_id': 'moment-1', 'position': 1, 'decision_id': 'decision-1',
        'generated_media_id': 'media-1', 'artifact_reference': {
            'artifact_id': 'artifact-1', 'sha256': 'a' * 64}}
    selected = [{'decision_id': 'decision-1', 'artifact_reference': deepcopy(source['artifact_reference']),
        'role': 'opening_anchor'}]
    result = validate_selected_moments(selected, [source])
    assert result[0]['generated_media_id'] == 'media-1'
    assert result[0]['artifact_reference'] == source['artifact_reference']
    with pytest.raises(VideoDecisionError, match='differs from its selected generated moment'):
        validate_selected_moments([{**selected[0], 'artifact_reference': {
            'artifact_id': 'borrowed-artifact', 'sha256': 'b' * 64}}], [source])
