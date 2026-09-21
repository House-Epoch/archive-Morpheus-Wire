"""Product invariants at the existing server presentation boundary."""
import copy
import pytest
from pipeline.storyatom.presentation import project_document


def fixture(status='complete', comic=False):
    return {
        'project_id': 'fixture-comic' if comic else 'fixture-film', 'status': status,
        'nodes': [
            {'cid': 'chr_0001', 'line': 'A visitor arrives.', 'lane_seq': 1, 'lane': 'lane_now'},
            {'cid': 'chr_0002', 'line': 'A visitor arrives.', 'lane_seq': 1, 'lane': 'lane_before'},
            {'cid': 'evt_beat_scene_001_001', 'source_event_id': 'chr_0001'},
            {'cid': 'dlgx_001', 'chr_id': 'chr_0001', 'speaker': 'cast_visitor', 'text': 'Hello.'},
            {'cid': 'dlgx_002', 'chr_id': 'chr_0001', 'speaker': 'cast_visitor', 'text': 'Hello.'},
        ],
        'outline_surface': {'values': {'outline.items': [
            {'id': 'chr_0001', 'line': 'A visitor arrives.', 'lane_seq': 1},
            {'id': 'chr_0002', 'line': 'A visitor arrives.', 'lane_seq': 1},
        ]}},
        'outline_packet': None,
        'scripts_packet': {'events': [], 'containers': [{'cid': 'page_001' if comic else 'scene_001', 'frames': [
            {'cid': 'panel_001' if comic else 'frame_001', 'picture': {'strings': {'evt_id': 'evt_beat_scene_001_001', 'delivery_order': 1}},
             'dialogue': [{'cid': 'dlgx_001', 'strings': {'speaker': 'cast_visitor', 'text': 'Hello.'}}]},
        ]}]},
    }


@pytest.mark.parametrize('comic', [False, True])
def test_completed_mixed_ids_preserve_unique_events_and_distinct_identical_speech(comic):
    data = fixture(comic=comic)
    original = copy.deepcopy(data)
    result = project_document(**data)
    assert data == original
    assert [event['id'] for event in result['events']] == ['chr_0001', 'chr_0002']
    assert [event['sequence'] for event in result['events']] == [1, 2]
    assert [line['id'] for line in result['events'][0]['dialogue']] == ['dlgx_001', 'dlgx_002']
    assert all(event['dialogueState'] != 'generating' for event in result['events'])


def test_later_content_enriches_same_identity_without_gate_hiding():
    early = fixture('generating_script')
    early['scripts_packet'] = None
    early['nodes'] = early['nodes'][:2]
    before = project_document(**early)
    after = project_document(**fixture())
    assert [e['id'] for e in before['events']] == [e['id'] for e in after['events']]
    assert before['events'][0]['dialogue'] == []
    assert after['events'][0]['dialogue']


def test_ambiguous_ownership_is_not_guessed_from_same_text_or_sequence():
    data = fixture()
    data['nodes'][2] = {'cid': 'evt_beat_scene_001_001', 'source_events': ['chr_0001', 'chr_0002']}
    result = project_document(**data)
    assert len(result['events']) == 3
    assert 'AMBIGUOUS_EVENT_MATCH' in [d['code'] for d in result['diagnostics']]
    assert sum(line['id'] == 'dlgx_001' for e in result['events'] for line in e['dialogue']) == 1


def test_dialogue_rewrite_replaces_only_explicit_source():
    data = fixture()
    data['nodes'] += [{'cid': 'dlg_original', 'chr_id': 'chr_0001', 'line': 'Old words.', 'speaker': 'cast_visitor'},
                      {'cid': 'dlgx_rewrite', 'chr_id': 'chr_0001', 'text': 'New words.', 'rewords': ['dlg_original'], 'speaker': 'cast_visitor'}]
    lines = project_document(**data)['events'][0]['dialogue']
    assert 'dlg_original' not in [line['id'] for line in lines]
    assert 'dlgx_rewrite' in [line['id'] for line in lines]


def test_explicit_canonical_identity_precedes_lower_priority_packet_alias():
    data = fixture()
    data['nodes'].append({'cid': 'frame_001', 'canonical_event_id': 'chr_0002'})
    result = project_document(**data)
    assert len(result['events']) == 2
    assert result['events'][1]['frameIds'] == ['frame_001']
    assert not any(d['code'] == 'AMBIGUOUS_EVENT_MATCH' for d in result['diagnostics'])


def test_explicit_graph_edge_and_beat_lineage_are_read_without_id_spelling_guesses():
    data = fixture()
    data['nodes'][2] = {'cid': 'evt_beat_scene_001_001'}
    data['nodes'].append({'cid': 'beat_authored', 'events': ['evt_beat_scene_001_001'], 'source_events': ['chr_0001']})
    assert len(project_document(**data)['events']) == 2
    data['nodes'].pop()
    data['edges'] = [{'from_cid': 'evt_beat_scene_001_001', 'to_cid': 'chr_0001', 'type': 'cites'}]
    assert len(project_document(**data)['events']) == 2


def test_partial_failure_and_explicit_silent_event_never_claim_activity():
    data = fixture('failed')
    data['nodes'][1]['dialogue_state'] = 'not_applicable'
    result = project_document(**data)
    assert result['events'][1]['dialogueState'] == 'not_applicable'
    assert all(event['state'] == 'failed' for event in result['events'])
    assert all(event['dialogueState'] != 'generating' for event in result['events'])


def test_serialized_browser_fixtures_match_server_projection():
    import json
    from pathlib import Path
    root = Path(__file__).parents[1]
    browser = json.loads((root / 'apps/morpheus-studio/e2e/fixtures/project-documents.json').read_text())
    for path in (root / 'tests/fixtures/project_document').glob('*.json'):
        assert project_document(**json.loads(path.read_text())) == browser[path.stem]


def test_sanitized_actual_persisted_film_resolves_five_events_from_seven_pictures():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).parent / 'fixtures/project_document/completed-film-mixed-event-ids.json').read_text())
    result = project_document(**data)
    assert len(result['events']) == 5
    assert sum(len(e['frameIds']) for e in result['events']) == 7
    assert [len(e['dialogue']) for e in result['events']] == [0, 1, 1, 0, 1]
    assert sum(e['dialogueState'] == 'not_applicable' for e in result['events']) == 2
    assert result['diagnostics'] == []


@pytest.mark.parametrize('source', [
    {'canonical_event_id': 'chr_missing'},
    {'chr_ids': ['chr_0001', 'chr_missing']},
])
def test_broken_explicit_identity_does_not_fall_through_to_known_delivery_alias(source):
    data = fixture()
    data['nodes'].append({'cid': 'frame_001', **source})
    result = project_document(**data)
    assert result['events'][0]['frameIds'] == []
    assert result['events'][-1]['id'] == 'evt_beat_scene_001_001'
    assert result['events'][-1]['frameIds'] == ['frame_001']
    assert {'code': 'UNMATCHED_EVENT_SOURCE', 'sourceId': 'frame_001'} in result['diagnostics']


def test_existing_shot_and_motion_details_survive_canonical_projection():
    data = fixture()
    frame = data['scripts_packet']['containers'][0]['frames'][0]
    frame['picture']['strings'].update(shot='close-up', angle='low angle')
    frame['motion'] = [{'strings': {'path': 'Crosses the room.'}}]
    event = project_document(**data)['events'][0]
    assert event['production'] == ['close-up \u00b7 low angle', 'Frame 1']
    assert 'Crosses the room.' in event['action']
