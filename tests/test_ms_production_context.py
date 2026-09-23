from pipeline.directing.production_context import project_video_story_context


def test_video_context_projects_read_only_canonical_sources_and_verbatim_dialogue():
    graph = {'nodes': [
        {'cid': 'chr_1', 'type': 'Chronicle', 'scope': 'scene_1',
         'fields': {'line': 'She finds the note.', 'lane_seq': 1}, 'locked': []},
        {'cid': 'dlg_1', 'type': 'Dialogue', 'scope': 'scene_1',
         'fields': {'line': 'Stay here.', 'speaker_id': 'cast_1'}, 'locked': ['line']},
    ], 'edges': []}
    intent = {'clip_id': 'clip_1', 'scene_id': 'scene_1', 'look_snapshot_id': 'look_1',
        'chr_ids': ['chr_1'], 'offscreen_entity_ids': [], 'locks': [],
        'base_design': {'dialogue_timing': [{'utterance_id': 'dlg_1'}]}}
    manifest, story = project_video_story_context(graph=graph,
        source={'source_sha256': 'a' * 64, 'text': 'source', 'grid': {}}, intent=intent,
        context_manifest_id='context_1', revision={'story_revision': 'r1'},
        source_reference={'artifact_id': 'source'}, graph_reference={'artifact_id': 'graph'})
    assert manifest == {'complete': True, 'unresolved_required_ids': [],
        'context_manifest_id': 'context_1', 'target_id': 'clip_1',
        'look_snapshot_id': 'look_1', 'revision': {'story_revision': 'r1'}}
    assert story['chronology_context'] == [{'chr_id': 'chr_1', 'line': 'She finds the note.',
        'lane_seq': 1}]
    assert story['utterances'] == [{'utterance_id': 'dlg_1', 'text': 'Stay here.',
        'speaker_id': 'cast_1', 'source_extent': None, 'authored_by': None}]
    dialogue_source = next(row for row in story['authored_sources'] if row['object_id'] == 'dlg_1')
    assert dialogue_source['locked'] == ['line']
    assert 'clip_plan' not in story
