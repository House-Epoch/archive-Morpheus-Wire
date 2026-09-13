import hashlib
import json
import unittest
from copy import deepcopy

from storyatom.contracts import ContractError
from storyatom.contracts.production_authoring import (
    accept_production_authoring,
    compose_coverage_content,
    COVERAGE_IDENTITY_FIELDS,
    COVERAGE_IDENTITY_POLICY,
    prepare_production_authoring,
    production_source,
    production_target_context,
)
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from tests.test_ms_intent_authoring import fixture


def inputs():
    intent = fixture('valid-frame-intent')
    text = 'The clerk watches the crowd. Mara notices the key.\nWait here.'
    graph = {'nodes': [{'cid': cid, 'scope': 'full-feature', 'fields': {}} for cid in
        ['scene_01', 'lane_main', 'evt_0002', 'beat_0001', 'cast_mara', 'cast_guard', 'prop_key']
        + ['chr_' + str(index).zfill(4) for index in range(1, 12)]
        + ['frame_old_' + str(index) for index in range(6)]]}
    graph['nodes'].append({'cid': 'dlg_0001', 'scope': 'full-feature', 'authored_by': 'dialogue_extract_agent',
        'fields': {'mode': 'quoted', 'line': 'Wait here.', 'speaker': 'cast_guard', 'extent': [2, 2]}})
    catalog = fixture('valid-catalog')
    for entry in catalog['entries']:
        for variant in entry['variants']:
            for asset in variant['assets']:
                asset['artifact']['durable_uri'] = 'supabase://bucket/project_fixture/' + asset['artifact']['artifact_id']
    budget = fixture('valid-budget')
    budget.update(frame_mode='exact', requested_frames=6, lower_frames=6, upper_frames=6, reserve_slots=0,
        scene_allocations=[{'scene_id': 'scene_01', 'minimum': 6, 'target': 6, 'maximum': 6}])
    ref = lambda role: {'artifact_id': 'asset_' + role, 'sha256': 'a'*64, 'media_type': 'application/json',
        'durable_uri': 'supabase://bucket/project_fixture/' + role}
    runtime = {'format': 'storyatom.director_runtime/v1', 'phase': 'coverage', 'project_id': 'project_fixture',
        'scope': 'full-feature', 'revision_stamp': fixture('valid-context')['revision'], 'catalog': catalog,
        'budget_plan': budget, 'look_snapshots': {'scene_01': fixture('valid-look-snapshot')},
        'source_reference': ref('source'), 'graph_reference': ref('graph'),
        'source_sha256': hashlib.sha256(text.encode()).hexdigest(),
        'source_grid': Grid(rows=reflow(text, 'source.txt'), files=['source.txt']).to_dict(),
        'request_id': 'owner_coverage_1', 'context_manifest_id': 'context_owner_1', 'board_id': 'board_allocated_1',
        'capability_id': 'cap_fixture_image_v1', 'budget_snapshot_id': 'budget_v1',
        'assignment': {'coverage_revision': 'coverage_v1', 'parent_revision': None,
            'scene_allocations': budget['scene_allocations'], 'frame_policy': {
                'allowed_changes': intent['allowed_changes'], 'locks': intent['locks']}}}
    return {'projected_graph': graph, 'source_text': text, 'runtime_context': runtime}


class ProductionAuthoringTests(unittest.TestCase):
    def setUp(self):
        self.args = inputs()

    def prepared(self):
        return prepare_production_authoring(**self.args)

    def response(self):
        prepared = self.prepared()
        frames = []
        for index in range(6):
            frame = fixture('valid-frame-intent')
            chr_ids = ['chr_' + str(value).zfill(4) for value in range(index*2+1, min(index*2+3, 12))]
            frame.update(frame_id='frame_new_' + str(index), ordinal=index+1, chr_ids=chr_ids)
            frame['story_time']['checkpoint_chr_id'] = chr_ids[0]
            frames.append(frame)
        result = {'schema_version': '1.0.0', 'coverage_revision': 'coverage_v1', 'parent_revision': None,
            'budget_revision': 'budget_v1', 'scene_allocations': self.args['runtime_context']['budget_plan']['scene_allocations'],
            'frame_intents': frames, 'moment_accounts': [{'chr_id': cid, 'treatment': 'shown',
                'frame_ids': [frame['frame_id'] for frame in frames if cid in frame['chr_ids']], 'clip_ids': [],
                'author_id': 'coverage_planner', 'reason': 'Preserve full source.'}
                for cid in prepared['task']['complete_chronology_ids']],
            'unmet_required_chr_ids': [], 'change_summary': 'Cover all eleven moments in six authored slots.'}
        return {'request_id': prepared['request_id'], 'status': 'ready', 'result': result,
            'missing_ids': [], 'errors': [], 'decision_summary': 'Complete authored many-to-many coverage.'}

    def accept(self, response):
        return accept_production_authoring(prepared=self.prepared(), raw_response=json.dumps(response))

    def test_graph_authority_v2_has_no_viewer_requirement_and_legacy_cannot_block_it(self):
        self.args['projected_graph']['graph_contract'] = 'storyatom.graph/v2'
        before = self.prepared()
        self.assertNotIn('vw_', json.dumps(before))
        self.args['projected_graph']['nodes'].append({'cid':'vw_0001','stale':True,'fields':{'text':'Historical'}})
        self.args['projected_graph']['unfinished_authoring_calls'] = [{'agent':'viewer_agent','old_protocol':True}]
        self.assertEqual(self.prepared(),before)
        self.assertEqual(self.accept(self.response())['status'],'accepted')

    def test_whole_chronology_independent_of_legacy_selected_frames(self):
        prepared = self.prepared()
        self.assertEqual(len(prepared['task']['complete_chronology_ids']), 11)
        self.assertEqual(self.accept(self.response())['status'], 'accepted')

    def test_server_owned_schema_excludes_identity_and_restores_exactly(self):
        self.args['runtime_context']['coverage_identity_policy'] = COVERAGE_IDENTITY_POLICY
        prepared = self.prepared()
        coverage = prepared['response_schema']['$defs']['CoveragePlan']
        self.assertTrue(set(COVERAGE_IDENTITY_FIELDS).isdisjoint(coverage['properties']))
        self.assertTrue(set(COVERAGE_IDENTITY_FIELDS).isdisjoint(coverage['required']))
        self.assertIn('server-owned', prepared['instruction'])
        self.assertEqual(prepare_production_authoring(**self.args), prepared)
        response = self.response()
        expected = deepcopy(response['result'])
        for field in COVERAGE_IDENTITY_FIELDS:
            del response['result'][field]
        accepted = self.accept(response)
        self.assertEqual(accepted['status'], 'accepted')
        self.assertEqual(accepted['result'], expected)

    def test_server_identity_overrides_untrusted_echo_without_changing_content(self):
        self.args['runtime_context']['coverage_identity_policy'] = COVERAGE_IDENTITY_POLICY
        response = self.response()
        expected = deepcopy(response['result'])
        for field in COVERAGE_IDENTITY_FIELDS:
            response['result'][field] = 'model-has-no-authority'
        raw = json.dumps(response)
        prepared = self.prepared()
        accepted = accept_production_authoring(prepared=prepared, raw_response=raw)
        self.assertEqual(accepted['status'], 'accepted')
        self.assertEqual(accepted['result'], expected)
        self.assertEqual(accepted['raw_response'], raw)
        self.assertEqual(accepted['response']['result'], expected)
        self.assertEqual(accepted['raw_response_sha256'], hashlib.sha256(raw.encode()).hexdigest())
        projection = accepted['coverage_identity_projection']
        self.assertEqual(projection['source_request_sha256'], prepared['request_sha256'])
        self.assertEqual(projection['discarded_model_fields'], list(COVERAGE_IDENTITY_FIELDS))
        self.assertEqual(response['result']['coverage_revision'], 'model-has-no-authority')

    def test_archived_strict_acceptance_is_unchanged_but_explicit_content_projection_reuses_response(self):
        prepared, response = self.prepared(), self.response()
        expected = deepcopy(response['result'])
        response['result']['coverage_revision'] = 'wrong-model-revision'
        raw = json.dumps(response)
        prior = deepcopy(prepared)
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'ASSIGNMENT_CHANGED')
        accepted = compose_coverage_content(prepared=prepared, raw_response=raw)
        self.assertEqual(accepted['status'], 'accepted')
        self.assertEqual(accepted['result'], expected)
        self.assertEqual(accepted['raw_response'], raw)
        self.assertEqual(prepared, prior)
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'ASSIGNMENT_CHANGED')

    def test_identity_composition_does_not_bypass_semantic_or_authority_validation(self):
        prepared = self.prepared()
        for change, code in (
            (lambda r: r['result']['frame_intents'][0]['chr_ids'].append('chr_unknown'), 'UNKNOWN_SOURCE_ID'),
            (lambda r: r['result']['moment_accounts'].pop(), 'COVERAGE_INCOMPLETE'),
            (lambda r: r['result']['frame_intents'][0]['allowed_changes'].append('camera_axis'), 'DIRECTOR_POLICY_CHANGED'),
            (lambda r: r['result'].update(unexpected='value'), 'INVALID_SHAPE'),
            (lambda r: r.update(request_id='another-request'), 'WRONG_REQUEST'),
        ):
            with self.subTest(code=code):
                response = self.response()
                response['result']['coverage_revision'] = 'wrong-model-revision'
                change(response)
                receipt = compose_coverage_content(prepared=prepared, raw_response=json.dumps(response))
                self.assertEqual(receipt['status'], 'rejected')
                self.assertEqual(receipt['diagnostic']['code'], code)

    def test_identity_composition_rejects_tampered_preparation(self):
        prepared = self.prepared()
        prepared['task']['runtime_context']['assignment']['coverage_revision'] = 'tampered'
        receipt = compose_coverage_content(prepared=prepared, raw_response=json.dumps(self.response()))
        self.assertEqual(receipt['diagnostic']['code'], 'STALE_OWNER_REQUEST')

    def test_sequential_coverage_does_not_turn_adapter_padding_into_scene_quotas(self):
        runtime = self.args['runtime_context']
        budget = runtime['budget_plan']
        budget.update(requested_frames=1, lower_frames=1, upper_frames=1)
        budget['scene_allocations'][0].update(minimum=1, target=1, maximum=1)
        response = self.response()  # six truthful frames, eleven source moments
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'FRAME_ALLOCATION')
        runtime.update(coverage_policy='ms.sequential_coverage/v1', production_guidance={'desired_frame_count': 2},
            spend_authorization={'format': 'ms.spend_authorization/v1', 'budget_revision': 'budget_v1', 'scene_ids': ['scene_01']})
        self.assertIn('NOT scene quotas', self.prepared()['instruction'])
        self.assertEqual(self.accept(response)['status'], 'accepted')
        response['result']['moment_accounts'].pop()
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'COVERAGE_INCOMPLETE')
        runtime['spend_authorization']['scene_ids'] = ['scene_other']
        with self.assertRaisesRegex(ContractError, 'STALE_BUDGET'):
            self.prepared()

    def test_omitted_moment_is_rejected_with_raw_response(self):
        response = self.response()
        response['result']['moment_accounts'].pop()
        result = self.accept(response)
        self.assertEqual(result['diagnostic']['code'], 'COVERAGE_INCOMPLETE')
        self.assertEqual(json.loads(result['raw_response']), response)

    def test_implicit_coverage_is_not_default_permission(self):
        for treatment in ['approved_omission', 'audio', 'implied']:
            response = self.response()
            response['result']['moment_accounts'][0]['treatment'] = treatment
            self.assertEqual(self.accept(response)['diagnostic']['code'], 'OMISSION_UNAUTHORIZED')

    def test_choreography_extent_beyond_source_is_refused_without_clamping(self):
        self.args['projected_graph']['nodes'].append({
            'cid': 'cho_0006', 'scope': 'full-feature', 'fields': {'extent': [2782, 2790]}})
        with self.assertRaisesRegex(ContractError, 'SOURCE_EXTENT_BOUNDS at /nodes/cho_0006/extent'):
            self.prepared()
        self.args['projected_graph']['nodes'][-1]['fields']['extent'] = [1, 1]
        self.prepared()

    def test_bad_source_extent_blocks_but_extracted_line_is_authoritative(self):
        node = self.args['projected_graph']['nodes'][-1]
        node['fields']['extent'] = [100, 102]
        with self.assertRaisesRegex(ContractError, 'SOURCE_EXTENT_BOUNDS'):
            self.prepared()
        node['fields']['extent'] = [1, 1]
        self.prepared()

    def test_authored_extent_string_lists_preserved_and_bad_dialogue_bounds_rejected(self):
        node = next(row for row in self.args['projected_graph']['nodes'] if row['cid'] == 'chr_0001')
        node['fields']['extent'] = ['r0001-r0002']
        prepared = self.prepared()
        source = next(row for row in prepared['task']['authored_sources'] if row['object_id'] == 'chr_0001')
        self.assertEqual(source['fields']['extent'], ['r0001-r0002'])
        self.args['projected_graph']['nodes'][-1]['fields']['extent'] = [413, 413]
        with self.assertRaisesRegex(ContractError, 'SOURCE_EXTENT_BOUNDS at /nodes/dlg_0001/extent'):
            self.prepared()
        node['fields']['extent'].append('malformed')
        with self.assertRaisesRegex(ContractError, 'SOURCE_EXTENT_INVALID'):
            self.prepared()

    def test_original_text_hash_not_wrapper_hash(self):
        self.assertNotEqual(self.args['runtime_context']['source_sha256'], self.args['runtime_context']['source_reference']['sha256'])
        self.prepared()
        self.args['source_text'] += ' changed'
        with self.assertRaisesRegex(ContractError, 'SOURCE_HASH'):
            self.prepared()

    def test_unknown_source_and_stale_graph_fail_closed(self):
        self.args['projected_graph']['nodes'][0]['fields']['chr_ids'] = ['chr_missing']
        with self.assertRaisesRegex(ContractError, 'SOURCE_CLOSURE_MISSING'):
            self.prepared()
        self.setUp()
        self.args['projected_graph']['nodes'][0]['stale'] = True
        with self.assertRaisesRegex(ContractError, 'STALE_SOURCE'):
            self.prepared()

    def test_derived_history_cannot_add_source_claims_or_stale_source_blockers(self):
        graph = self.args['projected_graph']
        derived_ids = [prefix + 'legacy' for prefix in ('frame_', 'image_', 'video_', 'media_')]
        graph['nodes'].extend({'cid': cid, 'scope': 'full-feature', 'stale': True,
            'stale_reason': 'Old production is superseded', 'fields': {'extent': [413, 414],
                'presence': ['xtr_undefined_legacy']}} for cid in derived_ids)
        graph['edges'] = [{'from_cid': cid, 'to_cid': 'xtr_undefined_legacy', 'type': 'includes_background'} for cid in derived_ids]
        guard = next(row for row in graph['nodes'] if row['cid'] == 'cast_guard')
        guard.update(locked=['wardrobe'], fields={'wardrobe': 'Keep the authored cream apron.'})
        original = deepcopy(graph)
        prepared = self.prepared()
        required = prepared['task']['context_manifest']['required_ids']
        self.assertNotIn('xtr_undefined_legacy', required)
        self.assertTrue(set(derived_ids).isdisjoint(required))
        self.assertEqual(graph, original)
        sources = {row['object_id']: row for row in prepared['task']['authored_sources']}
        self.assertTrue(all(sources[cid]['stale'] for cid in derived_ids))
        self.assertEqual(sources['cast_guard']['locked'], ['wardrobe'])
        self.assertEqual(sources['cast_guard']['fields']['wardrobe'], 'Keep the authored cream apron.')
        self.assertEqual(len(prepared['task']['complete_chronology_ids']), 11)

    def test_every_canonical_story_edge_and_stale_record_remains_required(self):
        for cid in ('chr_0001', 'cast_guard', 'prop_key', 'scene_01', 'dlg_0001'):
            with self.subTest(cid=cid):
                self.setUp()
                self.args['projected_graph']['edges'] = [{'from_cid': cid, 'to_cid': 'xtr_missing', 'type': 'cites'}]
                with self.assertRaisesRegex(ContractError, 'SOURCE_CLOSURE_MISSING'):
                    self.prepared()
                self.args['projected_graph']['edges'] = []
                next(row for row in self.args['projected_graph']['nodes'] if row['cid'] == cid)['stale'] = True
                with self.assertRaisesRegex(ContractError, 'STALE_SOURCE'):
                    self.prepared()

    def test_canonical_reference_to_existing_derived_record_is_not_erased(self):
        self.args['projected_graph']['edges'] = [{'from_cid': 'chr_0001', 'to_cid': 'frame_old_0', 'type': 'cites'}]
        self.assertIn('frame_old_0', self.prepared()['task']['context_manifest']['required_ids'])

    def test_stale_derived_record_required_by_canonical_source_still_blocks(self):
        for mechanism in ('edge', 'field'):
            with self.subTest(mechanism=mechanism):
                self.setUp()
                graph = self.args['projected_graph']
                if mechanism == 'edge':
                    graph['edges'] = [{'from_cid': 'chr_0001', 'to_cid': 'frame_old_0', 'type': 'cites'}]
                else:
                    next(row for row in graph['nodes'] if row['cid'] == 'chr_0001')['fields']['reference'] = 'frame_old_0'
                next(row for row in graph['nodes'] if row['cid'] == 'frame_old_0')['stale'] = True
                with self.assertRaisesRegex(ContractError, 'STALE_SOURCE at /required_ids'):
                    self.prepared()

    def test_extra_scene_allocation_and_unknown_variant_rejected(self):
        response = self.response()
        response['result']['frame_intents'][0]['scene_id'] = 'scene_unknown'
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'FRAME_ALLOCATION')
        response = self.response()
        response['result']['frame_intents'][0]['eligible_variant_ids'].append('variant_unknown')
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'UNKNOWN_SOURCE_ID')

    def test_accepted_scene_look_lock_remains_resolvable_at_frame_handoff(self):
        response = self.response()
        intent = response['result']['frame_intents'][0]
        intent['locks'].append({'pointer': '/look_snapshot_id', 'source_id': intent['look_snapshot_id'],
            'reason': 'Preserve the exact approved scene look.'})
        self.assertEqual(self.accept(response)['status'], 'accepted')
        production_target_context(**self.args, source_grid=self.args['runtime_context']['source_grid'], intent=intent)
        intent['locks'][-1]['pointer'] = '/base_shot/action'
        with self.assertRaisesRegex(ContractError, 'LOOK_LOCK_AUTHORITY'):
            production_target_context(**self.args, source_grid=self.args['runtime_context']['source_grid'], intent=intent)
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'LOOK_LOCK_AUTHORITY')
        intent['locks'][-1]['source_id'] = 'look_unrelated'
        with self.assertRaisesRegex(ContractError, 'UNKNOWN_SOURCE_ID'):
            production_target_context(**self.args, source_grid=self.args['runtime_context']['source_grid'], intent=intent)

    def test_new_target_context_does_not_need_old_package_target(self):
        intent = self.response()['result']['frame_intents'][0]
        intent['dialogue_ids'] = ['dlg_0001']
        result = production_target_context(**self.args, source_grid=self.args['runtime_context']['source_grid'], intent=intent)
        self.assertEqual(result['context_manifest']['target_id'], 'frame_new_0')
        self.assertEqual(len(result['story_slice']['complete_chronology_ids']), 11)
        self.assertEqual(result['story_slice']['utterances'][0]['text'], 'Wait here.')
        self.assertEqual(result['story_slice']['utterances'][0]['speaker_id'], 'cast_guard')

    def test_cached_graph_is_stable_while_target_slice_follows_chr(self):
        first = self.response()['result']['frame_intents'][0]
        second = self.response()['result']['frame_intents'][1]
        first['dialogue_ids'] = ['dlg_0001']
        for row in self.args['projected_graph']['nodes']:
            if row['cid'] == 'chr_0001':
                row['fields'] = {**row.get('fields', {}), 'participants': ['cast_mara']}
            if row['cid'] == 'chr_0003':
                row['fields'] = {**row.get('fields', {}), 'participants': ['cast_guard']}
        self.args['projected_graph']['nodes'].append({
            'cid': 'mov_chr_0003_0001', 'scope': 'full-feature',
            'fields': {'chr_events': ['chr_0003']},
        })
        first_ctx = production_target_context(
            **self.args, source_grid=self.args['runtime_context']['source_grid'], intent=first
        )
        second_ctx = production_target_context(
            **self.args, source_grid=self.args['runtime_context']['source_grid'], intent=second
        )
        self.assertEqual(
            first_ctx['cached_story_context']['graph_sha256'],
            second_ctx['cached_story_context']['graph_sha256'],
        )
        self.assertEqual(first_ctx['target_slice']['chr_ids'], first['chr_ids'])
        self.assertEqual(second_ctx['target_slice']['chr_ids'], second['chr_ids'])
        self.assertIn('cast_mara', first_ctx['target_slice']['focus']['required_entities'])
        self.assertIn('mov_chr_0003_0001', second_ctx['target_slice']['focus']['required_motion'])
        self.assertNotEqual(first_ctx['target_slice'], second_ctx['target_slice'])

    def test_prepared_schema_or_response_tampering_is_auditable(self):
        prepared = self.prepared()
        prepared['response_schema'] = {}
        result = accept_production_authoring(prepared=prepared, raw_response='{}')
        self.assertEqual(result['diagnostic']['code'], 'STALE_OWNER_REQUEST')
        for raw in ['not json', '{"status":"ready","status":"blocked"}', '{"x":NaN}']:
            result = accept_production_authoring(prepared=self.prepared(), raw_response=raw)
            self.assertEqual(result['status'], 'rejected')
            self.assertEqual(result['raw_response'], raw)

    def test_source_wrapper_binds_actual_intake_grid(self):
        source = production_source(source_files=[{'name': 'source.txt', 'text': self.args['source_text'],
            'source_sha256': self.args['runtime_context']['source_sha256']}], source_grid=self.args['runtime_context']['source_grid'])
        self.assertEqual(source['text'], self.args['source_text'])
        bad = deepcopy(self.args['runtime_context']['source_grid'])
        bad['rows'][0]['text'] = 'another source'.ljust(72)
        with self.assertRaisesRegex(ContractError, 'SOURCE_GRID_MISMATCH'):
            production_source(source_files=[{'name': 'source.txt', 'text': self.args['source_text'],
                'source_sha256': self.args['runtime_context']['source_sha256']}], source_grid=bad)

    def test_scene_scope_alias_requires_unique_authored_medium(self):
        intent = self.response()['result']['frame_intents'][0]
        self.args['runtime_context']['scope'] = 'scene_01'
        result = production_target_context(**self.args, source_grid=self.args['runtime_context']['source_grid'], intent=intent)
        self.assertEqual(result['story_slice']['scope'], 'full-feature')
        self.args['projected_graph']['nodes'].append({'cid': 'scene_01', 'scope': 'trailer', 'fields': {}})
        with self.assertRaisesRegex(ContractError, 'AMBIGUOUS_SCOPE'):
            production_target_context(**self.args, source_grid=self.args['runtime_context']['source_grid'], intent=intent)

    def clips(self):
        frames = self.response()['result']['frame_intents']
        frames[0]['dialogue_ids'] = ['spk_dlg_0001_0001']
        self.args['projected_graph']['nodes'].append({'cid': 'spk_dlg_0001_0001', 'fields': {
            'parent': 'dlg_0001', 'text': 'Wait here.', 'speaker': 'cast_guard'}})
        accepted = [{'frame_id': frame['frame_id'], 'intent': frame, 'acceptance_id': 'accepted_'+str(index),
            'record': {'artifact': {'artifact_id': 'take_'+str(index), 'sha256': 'b'*64,
                'media_type': 'image/png', 'durable_uri': 'supabase://bucket/project_fixture/take_'+str(index)}}}
            for index, frame in enumerate(frames)]
        plans = {'video_clip_plan_v2': {'container_id': 'scene_01', 'clip_count': 6, 'clips': [
            {'clip_id': 'clip_'+str(index), 'sequence': index+1, 'frames': [{'frame_id': frame['frame_id'], 'role': 'opening_anchor', 'order': 1}],
             'primary_duration_s': 5, 'extension_budget_s': 0,
             'speech': [{'dialogue_id': 'spk_dlg_0001_0001', 'segment': 'primary'}] if index == 0 else [],
             'tail_state': {'intent': 'The key remains visible.'}} for index, frame in enumerate(frames)]},
            'video_acting_plan_v2': {'container_id': 'scene_01', 'findings': [], 'dialogue_ownership': [
                {'clip_id': 'clip_0', 'dialogue_id': 'spk_dlg_0001_0001', 'speaker_id': 'cast_guard',
                 'segment': 'primary', 'start_s': 1.2, 'end_s': 2.1, 'delivery': 'quietly'}]},
            'video_motion_plan_v2': {'container_id': 'scene_01', 'clips': [
                {'clip_id': 'clip_'+str(index), 'primary': {'direction': 'Hold the authored reaction.'}, 'extension': None}
                for index in range(6)]}}
        self.args['projected_graph']['nodes'].append({'cid': 'video_frame_new_0', 'scope': 'full-feature', 'fields': plans})
        runtime = self.args['runtime_context']
        runtime['phase'] = 'clips'
        runtime['assignment'].update(accepted_frames=accepted, clip_policy={'allowed_changes': ['operation', 'references', 'camera_motion'], 'locks': []})
        return plans

    def test_clip_producer_preserves_actual_authored_clock_and_is_restorable(self):
        self.clips()
        prepared = self.prepared()
        pinned = prepared['task']['runtime_context']['assignment']['clip_assignments']
        self.assertEqual(pinned[0]['base_design']['dialogue_timing'], [
            {'utterance_id': 'spk_dlg_0001_0001', 'start_ms': 1200, 'end_ms': 2100, 'delivery': 'quietly'}])
        restored = prepare_production_authoring(projected_graph=self.args['projected_graph'], source_text=self.args['source_text'],
            runtime_context=prepared['task']['runtime_context'])
        self.assertEqual(restored, prepared)
        clips = []
        for index, row in enumerate(pinned):
            clip = fixture('valid-clip-intent')
            clip.update({key: value for key, value in row.items() if key != 'base_design'})
            clip['base_design'].update(row['base_design'])
            clip['base_design']['references'][0]['artifact_id'] = 'take_'+str(index)
            clips.append(clip)
        response = {'request_id': prepared['request_id'], 'status': 'ready',
            'result': {'format': 'morpheus.clip_lane/v1', 'clip_intents': clips}, 'missing_ids': [], 'errors': [],
            'decision_summary': 'Preserve complete source-owned clocks and accepted frames.'}
        self.assertEqual(self.accept(response)['status'], 'accepted')
        response['result']['clip_intents'][0]['base_design']['dialogue_timing'][0]['end_ms'] = 2200
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'ASSIGNMENT_CHANGED')

    def test_clip_clock_partition_and_speaker_missing_block_before_paid_call(self):
        plans = self.clips()
        plans['video_acting_plan_v2']['dialogue_ownership'][0]['end_s'] = 8
        with self.assertRaisesRegex(ContractError, 'TIMING_CONFLICT'):
            self.prepared()
        plans['video_acting_plan_v2']['dialogue_ownership'][0]['end_s'] = 2.1
        plans['video_clip_plan_v2']['clips'][-1]['frames'][0]['frame_id'] = 'frame_old_5'
        with self.assertRaisesRegex(ContractError, 'CLIP_PARTITION'):
            self.prepared()

    def test_legacy_clip_assignment_cannot_reuse_stale_clock(self):
        self.clips()
        self.args['projected_graph']['nodes'][-1]['stale'] = True
        with self.assertRaisesRegex(ContractError, 'STALE_VIDEO_CLOCK'):
            self.prepared()

    def test_omitted_delivered_dialogue_cannot_disappear_from_coverage(self):
        response = self.response()
        self.args['projected_graph']['nodes'].append({'cid': 'spk_dlg_0001_0001', 'fields': {
            'parent': 'dlg_0001', 'text': 'Wait here.', 'speaker': 'cast_guard'}})
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'DIALOGUE_COVERAGE_INCOMPLETE')
        response['result']['frame_intents'][0]['dialogue_ids'] = ['spk_dlg_0001_0001']
        self.assertEqual(self.accept(response)['status'], 'accepted')
