"""Product invariants at the existing server presentation boundary."""
import copy
import json
import pytest
from pipeline.storyatom.presentation import (
    authoring_commit_receipt,
    authoring_store_projection,
    project_document,
)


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


def test_authoring_commit_receipt_reads_store_before_graph_projection_exists(tmp_path):
    import sqlite3

    project_id = 'proj_live_receipt'
    store = tmp_path / 'story_atom' / project_id / 'store.db'
    store.parent.mkdir(parents=True)
    with sqlite3.connect(store) as db:
        db.execute('''CREATE TABLE authoring_calls (
            sequence INTEGER PRIMARY KEY, project TEXT, run TEXT, agent TEXT,
            wave TEXT, status TEXT, accepted_artifact TEXT, superseded_by TEXT
        )''')
        db.executemany('INSERT INTO authoring_calls VALUES (?, ?, ?, ?, ?, ?, ?, ?)', [
            (1, project_id, 'run-live', 'synopsis_agent', '1', 'complete', 'artifact-1', ''),
            (2, project_id, 'run-live', 'cast_agent', '2', 'started', '', ''),
        ])
        db.execute('''CREATE TABLE nodes (
            cid TEXT, type TEXT, wave TEXT, scope TEXT, authored_by TEXT, run TEXT,
            fields TEXT, body TEXT, project TEXT, is_current INTEGER
        )''')
        db.execute('''CREATE TABLE edges (
            from_cid TEXT, to_cid TEXT, type TEXT, evidence TEXT, span_from INTEGER,
            span_to INTEGER, authored_by TEXT, run TEXT, project TEXT, is_current INTEGER, id INTEGER
        )''')
        db.executemany('INSERT INTO nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [
            ('chr_accepted', 'chronicle', '3', None, 'synopsis_agent', 'run-live',
             json.dumps({'line': 'Committed moment.'}), '', project_id, 1),
            ('cast_pending', 'cast', '2', None, 'cast_agent', 'run-live',
             json.dumps({'name': 'Unaccepted character.'}), '', project_id, 1),
        ])
        db.executemany('INSERT INTO edges VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [
            ('chr_accepted', 'cast_accepted', 'cites', 'accepted source', None, None,
             'synopsis_agent', 'run-live', project_id, 1, 1),
            ('chr_pending', 'cast_pending', 'cites', 'unaccepted source', None, None,
             'cast_agent', 'run-live', project_id, 1, 2),
        ])

    result = authoring_commit_receipt(tmp_path, project_id)
    assert result == {
        'commitSequence': 1,
        'storeRevision': 4,
        'completedCallCount': 1,
        'receipt': {
            'sequence': 1, 'runId': 'run-live', 'agent': 'synopsis_agent',
            'wave': '1', 'acceptedArtifact': 'artifact-1',
        },
    }
    live = authoring_store_projection(tmp_path, project_id)
    assert live['hasStore'] and live['hasInFlightCall']
    assert [node['cid'] for node in live['nodes']] == ['chr_accepted']
    assert [edge['from_cid'] for edge in live['edges']] == ['chr_accepted']


def test_unaccepted_dialogue_extraction_never_projects_events_as_silent():
    data = fixture()
    data['dialogue_extraction'] = {'sequence': 23, 'state': 'incomplete', 'needsAttention': True}
    result = project_document(**data)
    assert result['dialogueExtraction']['state'] == 'incomplete'
    assert all(event['dialogueState'] == 'missing' for event in result['events'] if not event['dialogue'])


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


def test_authored_chronicle_participants_are_classified_by_exact_graph_identity():
    data = fixture()
    data['nodes'][0]['participants'] = [
        'cast_mei', 'xtr_vendor', 'crd_market', 'loc_market',
        'subloc_stall', 'prop_coin', 'cast_mei', 'age_mei_adult',
        'state_mei_running', 'untyped visitor',
        'cast_mei at age_mei_adult',
    ]
    data['outline_surface']['values']['outline.items'][0]['participants'] = [
        'Mei', 'Market', 'cast_imposter',
    ]
    data['outline_packet'] = {'events': [{
        'cid': 'chr_0001', 'bodies': [{'cid': 'cast_imposter'}],
        'places': [{'cid': 'loc_market'}], 'props': [{'cid': 'prop_coin'}],
    }]}
    before = json.dumps(data, sort_keys=True, separators=(',', ':')).encode()
    result = project_document(**data)
    event = result['events'][0]
    assert event['participants'] == ['cast_mei', 'xtr_vendor', 'crd_market']
    assert event['locations'] == ['loc_market', 'subloc_stall']
    assert event['props'] == ['prop_coin']
    assert {d['sourceId'] for d in result['diagnostics']
            if d['code'] == 'UNKNOWN_ENTITY_REFERENCE'} == {
                'chr_0001:chr:age_mei_adult',
                'chr_0001:chr:state_mei_running',
                'chr_0001:chr:untyped visitor',
                'chr_0001:chr:cast_mei at age_mei_adult',
            }
    assert json.dumps(data, sort_keys=True, separators=(',', ':')).encode() == before


def test_explicit_empty_authored_participants_override_all_display_and_packet_cast():
    data = fixture()
    data['nodes'][0]['participants'] = []
    data['outline_surface']['values']['outline.items'][0]['participants'] = ['cast_wrong']
    data['outline_packet'] = {'events': [{
        'cid': 'chr_0001', 'bodies': [{'cid': 'cast_wrong'}],
        'extras': [{'cid': 'xtr_wrong'}], 'places': [{'cid': 'loc_real'}],
    }]}
    event = project_document(**data)['events'][0]
    assert event['participants'] == []
    assert event['locations'] == ['loc_real']


def test_legacy_packet_fallback_accepts_only_canonical_ids_and_explicit_cast_binding():
    data = fixture()
    data['outline_surface']['values']['outline.items'][0]['participants'] = [
        'cast_mei', 'Mei', 'loc_market', 'cast_mei',
    ]
    data['outline_packet'] = {'events': [{
        'cid': 'chr_0001',
        'bodies': [{'cid': 'cast_mei'}, {'cid': 'age_mei_adult', 'cast_id': 'cast_mei'},
                   {'cid': 'age_unknown'}, {'cid': 'cast_bad', 'type': 'loc'},
                   {'strings': {'name': 'Invented Name'}}],
        'extras': [{'cid': 'xtr_vendor'}, {'cid': 'crd_market'}],
        'places': [{'cid': 'subloc_stall'}], 'props': [{'cid': 'prop_coin'}],
    }]}
    result = project_document(**data)
    event = result['events'][0]
    assert event['participants'] == ['cast_mei', 'xtr_vendor', 'crd_market']
    assert event['locations'] == ['loc_market', 'subloc_stall']
    assert event['props'] == ['prop_coin']
    assert any(d['code'] == 'UNKNOWN_ENTITY_REFERENCE' and
               d['sourceId'] == 'chr_0001:outline:Mei' for d in result['diagnostics'])
    assert any(d['code'] == 'UNKNOWN_ENTITY_REFERENCE' and
               d['sourceId'] == 'chr_0001:bodies:age_unknown' for d in result['diagnostics'])
    assert any(d['code'] == 'UNKNOWN_ENTITY_REFERENCE' and
               d['sourceId'] == 'chr_0001:bodies:cast_bad' for d in result['diagnostics'])
    assert 'Invented Name' not in event['participants']


def test_outline_variants_resolve_only_through_exact_graph_ownership_edges():
    data = fixture()
    data['nodes'].extend([
        {'cid': 'cast_mei'},
        {'cid': 'age_mei_adult'},
        {'cid': 'state_mei_running'},
    ])
    data['edges'] = [
        {'from_cid': 'age_mei_adult', 'to_cid': 'cast_mei', 'type': 'belongs_to'},
        {'from_cid': 'state_mei_running', 'to_cid': 'cast_mei', 'type': 'belongs_to'},
    ]
    data['outline_packet'] = {'events': [{
        'cid': 'chr_0001',
        'bodies': [
            {'cid': 'age_mei_adult', 'kind': 'age'},
            {'cid': 'state_mei_running', 'kind': 'state',
             'strings': {'cast_id': 'cast_mei'}},
        ],
    }]}
    result = project_document(**data)
    assert result['events'][0]['participants'] == ['cast_mei']
    assert not any(d['code'] == 'UNKNOWN_ENTITY_REFERENCE' for d in result['diagnostics'])


def test_outline_variant_identity_or_owner_mismatch_stays_diagnostic():
    data = fixture()
    data['nodes'].extend([{'cid': 'cast_mei'}, {'cid': 'age_mei_adult'}])
    data['edges'] = [
        {'from_cid': 'age_mei_adult', 'to_cid': 'cast_mei', 'type': 'belongs_to'},
    ]
    data['outline_packet'] = {'events': [{
        'cid': 'chr_0001',
        'bodies': [{'cid': 'age_mei_adult', 'kind': 'state'}],
    }]}
    result = project_document(**data)
    assert result['events'][0]['participants'] == []
    assert any(d['code'] == 'UNKNOWN_ENTITY_REFERENCE'
               and d['sourceId'] == 'chr_0001:bodies:age_mei_adult'
               for d in result['diagnostics'])
