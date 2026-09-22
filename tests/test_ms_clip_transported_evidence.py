"""Clip requests cite only observations whose pixels are attached."""
import pytest

from pipeline.directing.media import ImageSelection
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.runtime import _clip_board_selection, _clip_transported_evidence


def _selection(artifact_id: str):
    return ImageSelection(
        {'artifact_id': artifact_id, 'sha256': 'a' * 64, 'media_type': 'image/jpeg', 'durable_uri': 'mem://' + artifact_id},
        ('frame_' + artifact_id,), ('opening_anchor',))


def _observation(artifact_id: str):
    return {'artifact_id': artifact_id, 'intent_id': 'frame_' + artifact_id, 'modality': 'still'}


def test_clip_evidence_keeps_attached_frames_and_leaves_chronicle_only_frames_out():
    attached, chronicle = 'frame-a', 'frame-b'
    refs, observations, prior = _clip_transported_evidence(
        [_selection(attached)],
        [{'artifact_id': attached}, {'artifact_id': chronicle}],
        [_observation(attached), _observation(chronicle)],
        [attached, chronicle])
    assert refs == [{'artifact_id': attached}]
    assert observations == [_observation(attached)]
    assert prior == [attached]


def test_clip_evidence_keeps_the_accepted_predecessor_clip():
    still, chronicle, clip = 'frame-a', 'frame-b', 'clip-1'
    refs, observations, prior = _clip_transported_evidence(
        [_selection(still)],
        [{'artifact_id': still}, {'artifact_id': chronicle}, {'artifact_id': clip}],
        [_observation(still), _observation(chronicle), _observation(clip)],
        [still, chronicle, clip],
        retain_artifact_ids=(clip,))
    assert [row['artifact_id'] for row in refs] == [still, clip]
    assert prior == [still, clip]


def test_clip_board_selection_names_the_derived_board_and_every_panel():
    selection = _clip_board_selection({
        'panel_order': ['frame_0001', 'frame_0002'],
        'board': {'artifact_id': 'board-1', 'sha256': 'b' * 64, 'media_type': 'image/png',
                  'durable_uri': 'mem://board', 'cells': []},
    })
    assert selection.reference['artifact_id'] == 'board-1'
    assert selection.source_ids == ('frame_0001', 'frame_0002')
    assert selection.allowed_reference_roles == ()


def test_clip_board_selection_rejects_a_missing_board():
    with pytest.raises(DirectorInputError):
        _clip_board_selection({'panel_order': ['frame_0001'], 'board': {}})
