"""Director decisions follow current frame-turn and selected-moment contracts."""
import pytest
from jsonschema import Draft202012Validator

from pipeline.directing.director_moments import FRAME_TURN_SCHEMA, validate_director_frame_result
from pipeline.production.video_decisions import VideoDecisionError, validate_selected_moments


def test_frame_envelope_selects_read_only_story_chronology_without_slot_authority():
    chronology = [{'chr_id': 'chr_1', 'summary': 'The key changes hands.'}]
    result = {'status': 'render_frame', 'chronology_context': chronology[0],
        'prompt': 'A close view of the key exchange.', 'reference_ids': ['look-1'], 'model': 'image-model'}
    envelope = {'agent_role': 'image_director', 'status': 'ready', 'result': result}

    Draft202012Validator(FRAME_TURN_SCHEMA).validate(envelope)
    validated = validate_director_frame_result(result, frame_budget=3, selected_count=0,
        chronology=chronology, available_reference_ids={'look-1'}, allowed_models={'image-model'})

    assert validated == result
    assert not {'frame_id', 'slot_id', 'acceptance', 'review'} & set(validated)


@pytest.mark.parametrize('extra', [
    {'frame_id': 'authored-slot'},
    {'locked_shot': {'camera': 'wide'}},
    {'acceptance': {'status': 'accepted'}},
])
def test_frame_decision_cannot_add_removed_slot_or_acceptance_fields(extra):
    result = {'status': 'render_frame', 'chronology_context': {'chr_id': 'chr_1'},
        'prompt': 'A wide view of the room.', 'reference_ids': [], 'model': 'image-model', **extra}
    envelope = {'agent_role': 'image_director', 'status': 'ready', 'result': result}

    assert not Draft202012Validator(FRAME_TURN_SCHEMA).is_valid(envelope)
    with pytest.raises(ValueError, match='exactly its declared fields'):
        validate_director_frame_result(result, frame_budget=3, selected_count=0)


def test_video_boundary_binds_selected_generated_media_and_does_not_invent_inspection():
    artifact = {'artifact_id': 'artifact-1', 'sha256': 'a' * 64}
    available = [{'moment_id': 'moment-1', 'position': 1, 'decision_id': 'decision-1',
        'generated_media_id': 'media-1', 'artifact_reference': artifact,
        'chronology_context': {'chr_id': 'chr_1'}}]
    selected = [{'decision_id': 'decision-1', 'artifact_reference': artifact, 'role': 'opening_anchor'}]

    validated = validate_selected_moments(selected, available)

    assert validated == [{**selected[0], 'moment_id': 'moment-1', 'generated_media_id': 'media-1'}]
    assert 'inspection' not in validated[0] and 'acceptance' not in validated[0]
    with pytest.raises(VideoDecisionError, match='selected generated moment'):
        validate_selected_moments([{**selected[0], 'artifact_reference': {
            'artifact_id': 'borrowed-artifact', 'sha256': 'b' * 64}}], available)
