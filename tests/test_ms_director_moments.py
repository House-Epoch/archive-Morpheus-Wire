import pytest
from jsonschema import Draft202012Validator
from pipeline.directing.director_moments import (
    FRAME_TURN_SCHEMA, LEGACY_FRAME_TURN_SCHEMA, LEGACY_FRAME_TURN_CONTRACT,
    chronology_context_from_story, next_chronology_context, validate_director_frame_result)


def test_story_graph_projection_is_context_only() -> None:
    assert chronology_context_from_story(
        graph={'chronology': [{'chr_id': 'chr_1', 'event': 'open'}, 'chr_2']}, source={}) == [
            {'chr_id': 'chr_1', 'event': 'open'}, {'chr_id': 'chr_2'}]


def test_canonical_rehydrated_story_atom_nodes_project_into_ordered_chronology():
    graph = {'nodes': [
        {'cid': 'cast_1', 'fields': {'name': 'A'}},
        {'cid': 'chr_02', 'type': 'Chronicle', 'fields': {'line': 'raw event 2', 'lane_seq': 2},
         'rehydrated': {'fields': {'line': 'Readable event 2', 'participants': ['cast_1']}}},
        {'cid': 'chr_01', 'type': 'Chronicle', 'fields': {'line': 'Readable event 1', 'lane_seq': 1}},
    ]}
    assert chronology_context_from_story(graph=graph, source={}) == [
        {'chr_id': 'chr_01', 'line': 'Readable event 1', 'lane_seq': 1},
        {'chr_id': 'chr_02', 'line': 'Readable event 2', 'participants': ['cast_1'],
         'lane_seq': 2, 'summary': 'Readable event 2'},
    ]


def test_first_selection_has_read_only_ordered_context_without_slots() -> None:
    value = next_chronology_context(
        chronology=[{'chr_id': 'chr_1'}, {'chr_id': 'chr_2'}], selected_positions=set(),
        frame_budget=3, selected_count=0)
    assert value.status == 'available'
    assert value.position == 1
    assert value.context == {'chr_id': 'chr_1'}


def test_director_can_skip_context_without_omit_record() -> None:
    value = next_chronology_context(
        chronology=[{'chr_id': 'chr_1'}, {'chr_id': 'chr_2'}, {'chr_id': 'chr_3'}],
        selected_positions={1}, frame_budget=3, selected_count=1)
    assert value.position == 2


def test_selection_finishes_when_budget_or_context_is_exhausted() -> None:
    assert next_chronology_context(chronology=[{'chr_id': 'chr_1'}], selected_positions=set(),
                                   frame_budget=0, selected_count=0).status == 'finished'
    assert next_chronology_context(chronology=[{'chr_id': 'chr_1'}], selected_positions={1},
                                   frame_budget=3, selected_count=1).status == 'finished'


def test_explicit_director_result_supports_sequence_complete_or_render_frame() -> None:
    assert validate_director_frame_result({'status': 'sequence_complete'}, frame_budget=3, selected_count=1) == {'status': 'sequence_complete'}
    result = validate_director_frame_result({'status': 'render_frame', 'chronology_context': {'chr_id': 'chr_2'},
        'prompt': 'A wide establishing image', 'reference_ids': ['ref_1'], 'model': 'image-model'},
        frame_budget=3, selected_count=1)
    assert result['status'] == 'render_frame' and result['chronology_context']['chr_id'] == 'chr_2'


@pytest.mark.parametrize('result', [
    {'status': 'sequence_complete'},
    {'status': 'render_frame', 'chronology_context': {'chr_id': 'chr_1'},
     'prompt': 'A wide shot', 'reference_ids': [], 'model': 'image-model'},
])
def test_frame_turn_schema_matches_local_result_validator(result):
    envelope = {'agent_role': 'image_director', 'status': 'ready', 'result': result}
    Draft202012Validator(FRAME_TURN_SCHEMA).validate(envelope)
    assert validate_director_frame_result(result, frame_budget=3, selected_count=0) == result


def test_frame_turn_schema_rejects_incomplete_render_branch():
    envelope = {'agent_role': 'image_director', 'status': 'ready',
                'result': {'status': 'render_frame'}}
    assert not Draft202012Validator(FRAME_TURN_SCHEMA).is_valid(envelope)


def test_legacy_paid_turn_keeps_its_frozen_finished_branch():
    result = {'status': 'finished'}
    envelope = {'agent_role': 'image_director', 'status': 'ready', 'result': result}
    Draft202012Validator(LEGACY_FRAME_TURN_SCHEMA).validate(envelope)
    assert not Draft202012Validator(FRAME_TURN_SCHEMA).is_valid(envelope)
    assert validate_director_frame_result(result, frame_budget=3, selected_count=1,
        contract=LEGACY_FRAME_TURN_CONTRACT) == result
    with pytest.raises(ValueError, match='sequence_complete'):
        validate_director_frame_result(result, frame_budget=3, selected_count=1)


def test_director_can_select_later_exact_chronology_context_and_configured_model() -> None:
    chronology = [{'chr_id': 'chr_1'}, {'chr_id': 'chr_2'}, {'chr_id': 'chr_3'}]
    result = validate_director_frame_result({
        'status': 'render_frame', 'chronology_context': chronology[2],
        'prompt': 'A close view of the final letter on the desk.',
        'reference_ids': ['look-1', 'prior-1'], 'model': 'image-model'},
        frame_budget=4, selected_count=0, chronology=chronology,
        available_reference_ids={'look-1', 'prior-1'}, allowed_models={'image-model'})
    assert result['chronology_context'] == {'chr_id': 'chr_3'}
    assert result['reference_ids'] == ['look-1', 'prior-1']


@pytest.mark.parametrize(('value', 'message'), [
    ({'status': 'render_frame', 'chronology_context': {'chr_id': 'unknown'},
      'prompt': 'A shot', 'reference_ids': [], 'model': 'image-model'}, 'chronology'),
    ({'status': 'render_frame', 'chronology_context': {'chr_id': 'chr_1'},
      'prompt': 'A shot', 'reference_ids': ['missing'], 'model': 'image-model'}, 'reference'),
    ({'status': 'render_frame', 'chronology_context': {'chr_id': 'chr_1'},
      'prompt': 'A shot', 'reference_ids': [], 'model': 'invented'}, 'model'),
])
def test_director_cannot_invent_chronology_references_or_models(value, message):
    with pytest.raises(ValueError, match=message):
        validate_director_frame_result(value, frame_budget=3, selected_count=0,
            chronology=[{'chr_id': 'chr_1'}], available_reference_ids={'asset_1'},
            allowed_models={'image-model'})


def test_explicit_director_result_rejects_implicit_slot_shape() -> None:
    with pytest.raises(ValueError, match='render_frame or sequence_complete'):
        validate_director_frame_result({'frame_id': 'frame_1'}, frame_budget=3, selected_count=0)
