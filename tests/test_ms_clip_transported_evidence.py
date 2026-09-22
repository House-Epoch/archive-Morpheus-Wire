"""Clip requests cite only observations whose pixels are attached."""
from pipeline.directing.media import ImageSelection
from pipeline.directing.runtime import _clip_transported_evidence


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
