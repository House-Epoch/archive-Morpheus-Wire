import json
import subprocess
import sys
import unittest
from copy import deepcopy

from storyatom.contracts import ContractError
from storyatom.contracts.look import resolve_look
from storyatom.contracts.visual_authoring import (
    accept_visual_development,
    prepare_visual_development,
    production_catalog_sources,
)
from tests.test_ms_intent_authoring import fixture
from tests.test_ms_production_authoring import inputs


class VisualAuthoringTests(unittest.TestCase):
    def setUp(self):
        self.args = inputs()
        runtime = self.args['runtime_context']
        runtime['phase'], runtime['bible_id'] = 'visuals', 'bible_assigned_1'
        self.args['source_grid'] = runtime['source_grid']

    def prepared(self):
        return prepare_visual_development(**self.args)

    def response(self):
        bible = fixture('valid-visual-bible')
        bible.update(bible_id='bible_assigned_1', approval='draft', source_ids=['chr_0001', 'cast_mara'])
        return {'request_id': self.args['runtime_context']['request_id'], 'status': 'ready',
            'result': bible, 'missing_ids': [], 'errors': [], 'decision_summary': 'Draft visual interpretation for human review.'}

    def accept(self, value):
        return accept_visual_development(prepared=self.prepared(), raw_response=json.dumps(value))

    def test_visuals_need_complete_source_but_no_fabricated_approved_look(self):
        self.args['runtime_context'].pop('catalog')
        self.args['runtime_context'].pop('look_snapshots')
        prepared = self.prepared()
        self.assertEqual(prepared['task']['context_manifest']['format'], 'storyatom.source_owner_context/v1')
        self.assertNotIn('look_snapshot_id', prepared['task']['context_manifest'])
        self.assertEqual(self.accept(self.response())['status'], 'accepted')

    def test_model_cannot_approve_its_own_bible(self):
        value = self.response()
        value['result']['approval'] = 'approved'
        self.assertEqual(self.accept(value)['diagnostic']['code'], 'HUMAN_APPROVAL_REQUIRED')
        with self.assertRaisesRegex(ContractError, 'LOOK_APPROVAL_REQUIRED'):
            resolve_look(self.response()['result'], scene_id='scene_01', snapshot_id='look_approved_1')

    def test_automatic_visual_owner_resolves_authorized_choices_but_cannot_self_approve(self):
        historical = self.prepared()
        self.assertIn('explicit human review', historical['instruction'])
        self.args['runtime_context']['review_policy'] = 'automatic_clear'
        automatic = self.prepared()
        self.assertIn('separate backend machine reviewer', automatic['instruction'])
        self.assertIn('nonblocking uncertainty in decision_summary', automatic['instruction'])
        self.assertNotIn('Only the authenticated human owner can approve', automatic['instruction'])
        self.assertNotEqual(automatic['request_sha256'], historical['request_sha256'])
        value = self.response()
        self.assertEqual(self.accept(value)['status'], 'accepted')
        value['result']['approval'] = 'approved'
        self.assertEqual(self.accept(value)['diagnostic']['code'], 'HUMAN_APPROVAL_REQUIRED')

    def test_unknown_canon_or_fake_visual_reference_is_rejected(self):
        for field, values in [('source_ids', ['cast_fabricated']), ('reference_artifact_ids', ['fake_image'])]:
            value = self.response()
            value['result'][field] = values
            self.assertEqual(self.accept(value)['diagnostic']['code'], 'UNKNOWN_SOURCE_ID')

    def test_invalid_response_is_preserved(self):
        raw = '{"status":"ready","status":"blocked"}'
        result = accept_visual_development(prepared=self.prepared(), raw_response=raw)
        self.assertEqual(result['status'], 'rejected')
        self.assertEqual(result['raw_response'], raw)

    def test_complete_catalog_source_census_preserves_distinct_components(self):
        identities = ['cast_clerk', 'age_clerk_young', 'state_clerk_wet', 'xtr_watchman', 'crd_crowd',
            'prop_key_second', 'mode_key_second_hidden', 'loc_hall', 'subloc_exit', 'spc_bird',
            'cul_station', 'vis_main', 'aes_main', 'syn_main', 'exp_main']
        self.args['projected_graph']['nodes'].extend({'cid': cid, 'fields': {'name': cid}} for cid in identities)
        rows = {row['cid']: row['fields'] for row in self.args['projected_graph']['nodes']}
        rows['cast_clerk']['ages'] = ['age_clerk_young']
        rows['cast_clerk']['tags'] = {'wave': '2', 'kind': 'declare', 'authored_by': 'cast_agent'}
        rows['state_clerk_wet'].update(cast_id='cast_clerk', age_id='age_clerk_young')
        rows['prop_key_second']['modes'] = ['mode_key_second_hidden']
        rows['prop_key_second']['tags'] = {'wave': '2', 'kind': 'declare', 'authored_by': 'prop_agent'}
        edge = {'from_cid': 'subloc_exit', 'to_cid': 'loc_hall', 'type': 'belongs_to'}
        self.args['projected_graph']['edges'] = [edge]
        result = production_catalog_sources(**self.args)
        self.assertTrue(set(identities) <= {row['object_id'] for row in result['records']})
        self.assertEqual(len(result['records']), len({row['object_id'] for row in result['records']}))
        self.assertEqual(result['issues'], [])
        entries = {row['entity_id']: row for row in result['catalog']['entries']}
        self.assertTrue(set(identities) - {'age_clerk_young', 'state_clerk_wet', 'mode_key_second_hidden'} <= set(entries))
        self.assertEqual(entries['subloc_exit']['variants'][0]['component_ids'], ['loc_hall', 'subloc_exit'])
        self.assertEqual(result['authored_edges'], [edge])
        self.assertEqual(self.prepared()['task']['authored_edges'], [edge])

    def test_missing_source_referenced_only_by_edge_blocks_before_spend(self):
        self.args['projected_graph']['edges'] = [
            {'from_cid': 'cast_mara', 'to_cid': 'cul_missing', 'type': 'belongs_to'}]
        with self.assertRaisesRegex(ContractError, 'SOURCE_CLOSURE_MISSING'):
            self.prepared()

    def test_bad_source_extent_blocks_visual_owner_before_spend(self):
        self.args['projected_graph']['nodes'][-1]['fields']['extent'] = [9, 10]
        with self.assertRaisesRegex(ContractError, 'SOURCE_EXTENT_BOUNDS'):
            self.prepared()

    def test_real_subprocess_request_and_response_wrappers(self):
        response = subprocess.run([sys.executable, '-m', 'storyatom.contracts'], input=json.dumps({
            'operation': 'prepare_visual_development', 'context': self.args}), text=True, capture_output=True, check=False)
        self.assertEqual(response.returncode, 0, response.stdout)
        prepared = json.loads(response.stdout)['result']
        self.assertEqual(prepared['phase'], 'visuals')
        approved = deepcopy(self.response()['result'])
        approved['approval'] = 'approved'  # explicit synthetic human-approval fixture
        response = subprocess.run([sys.executable, '-m', 'storyatom.contracts'], input=json.dumps({
            'operation': 'resolve_look', 'context': {'bible': approved, 'scene_id': 'scene_01', 'snapshot_id': 'look_approved_1'}}),
            text=True, capture_output=True, check=False)
        self.assertEqual(response.returncode, 0, response.stdout)
        self.assertEqual(json.loads(response.stdout)['result']['source_bible_id'], approved['bible_id'])
