import json
import unittest
from copy import deepcopy
from pathlib import Path

from storyatom.contracts import ContractError
from storyatom.contracts.intent_authoring import (
    accept_intent_authoring,
    prepare_intent_authoring,
)
from storyatom.package.director_context import compile_director_context
from storyatom.package.projected_store import ProjectedStore

FIXTURES = Path(__file__).parent / 'fixtures/ms_handoff'


def fixture(name):
    return json.loads((FIXTURES / (name + '.json')).read_text(encoding='utf-8'))


class IntentAuthoringTests(unittest.TestCase):
    def setUp(self):
        graph = {'nodes': [
            {'cid': 'scene_01', 'scope': 'full-feature', 'fields': {'number': 1}},
            {'cid': 'chr_0002', 'scope': 'full-feature', 'fields': {}},
            {'cid': 'evt_0002', 'scope': 'full-feature', 'fields': {'chr_ids': ['chr_0002']}},
            {'cid': 'beat_0001', 'scope': 'full-feature', 'fields': {}},
            {'cid': 'frame_0002', 'scope': 'full-feature', 'authored_by': 'frame_agent',
             'fields': {'container_id': 'scene_01', 'delivery_order': 1, 'chr_ids': ['chr_0002'],
                'evt_id': 'evt_0002', 'beat_id': 'beat_0001', 'composition': 'Mara notices the key on the table.'}},
        ]}
        source = compile_director_context(ProjectedStore(graph), target_id='frame_0002', scope='full-feature')
        self.intent = fixture('valid-frame-intent')
        self.intent['ordinal'] = 1
        assignment = {key: value for key, value in self.intent.items() if key not in (
            'narrative_purpose', 'base_shot', 'required_actions', 'constraints')}
        context = fixture('valid-context')
        context['required_ids'] = list(dict.fromkeys(context['required_ids'] + source['required_ids']))
        context['loaded_ids'] = context['required_ids'][:]
        self.args = {'source_context': source, 'contract_type': 'FrameIntent', 'request_id': 'author_request_1',
            'assignment': assignment, 'context_manifest': context, 'look_snapshot': fixture('valid-look-snapshot'),
            'catalog': fixture('valid-catalog'), 'budget_plan': fixture('valid-budget')}
        def cloud_fixture(value):
            if isinstance(value, dict):
                if 'durable_uri' in value:
                    value['durable_uri'] = 'supabase://project-assets/project_fixture/' + value['artifact_id']
                for item in value.values():
                    cloud_fixture(item)
            elif isinstance(value, list):
                for item in value:
                    cloud_fixture(item)
        cloud_fixture(self.args['catalog'])

    def prepared(self):
        return prepare_intent_authoring(**self.args)

    def response(self):
        return {'request_id': self.args['request_id'],
            'source_context_sha256': self.args['source_context']['source_context_sha256'],
            'status': 'ready', 'result': deepcopy(self.intent), 'missing_ids': [], 'errors': [],
            'decision_summary': 'Preserve the authored recognition interval.'}

    def accept(self, value=None, prepared=None):
        return accept_intent_authoring(prepared=prepared or self.prepared(), raw_response=json.dumps(value or self.response()))

    def test_request_separates_full_source_data_and_exact_schema(self):
        prepared = self.prepared()
        self.assertEqual(prepared['owner'], 'frame_agent')
        self.assertIn('FrameIntent', prepared['response_schema']['$defs'])
        self.assertEqual(prepared['task']['source_context'], self.args['source_context'])
        self.assertNotIn('Mara notices the key on the table.', prepared['instruction'])

    def test_valid_author_response_is_retained_and_hashed(self):
        receipt = self.accept()
        self.assertEqual(receipt['status'], 'accepted')
        self.assertEqual(receipt['intent'], self.intent)
        self.assertEqual(json.loads(receipt['raw_response'])['result'], self.intent)
        self.assertEqual(len(receipt['intent_sha256']), 64)

    def test_changed_assignment_and_invalid_output_are_auditable_rejections(self):
        response = self.response()
        response['result']['chr_ids'] = ['chr_future']
        receipt = self.accept(response)
        self.assertEqual(receipt['status'], 'rejected')
        self.assertEqual(receipt['diagnostic']['code'], 'ASSIGNMENT_CHANGED')
        self.assertEqual(json.loads(receipt['raw_response']), response)
        self.assertIsNone(receipt['intent'])
        malformed = '{incomplete JSON'
        receipt = accept_intent_authoring(prepared=self.prepared(), raw_response=malformed)
        self.assertEqual(receipt['status'], 'rejected')
        self.assertEqual(receipt['raw_response'], malformed)

    def test_duplicate_fields_and_nonfinite_numbers_are_rejected(self):
        for raw in ('{"status":"ready","status":"blocked"}', '{"bad":NaN}'):
            receipt = accept_intent_authoring(prepared=self.prepared(), raw_response=raw)
            self.assertEqual(receipt['status'], 'rejected')
            self.assertEqual(receipt['raw_response'], raw)

    def test_nonready_response_remains_nonexecutable(self):
        response = self.response()
        response.update(status='needs_replan', result=None, errors=[{'code': 'CANON_CONFLICT',
            'object_id': 'frame_0002', 'pointer': '/required_actions', 'message': 'Action conflicts with the authored exit.',
            'owner': 'frame_agent', 'severity': 'blocking'}])
        receipt = self.accept(response)
        self.assertEqual(receipt['status'], 'needs_replan')
        self.assertIsNone(receipt['intent'])

    def test_source_hash_missing_runtime_dependency_and_revision_fail_before_owner_call(self):
        self.args['source_context']['coverage_edges'][0]['chr_ids'] = ['chr_future']
        with self.assertRaisesRegex(ContractError, 'STALE_SOURCE_CONTEXT'):
            self.prepared()
        self.setUp()
        self.args['context_manifest']['loaded_ids'].remove('chr_0002')
        with self.assertRaises(ContractError):
            self.prepared()
        self.setUp()
        self.args['look_snapshot']['look_revision'] = 'look_other'
        with self.assertRaisesRegex(ContractError, 'STALE_CONTEXT'):
            self.prepared()

    def test_author_cannot_expand_permissions_or_use_other_request(self):
        response = self.response()
        response['result']['allowed_changes'] = []
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'ASSIGNMENT_CHANGED')
        response = self.response()
        response['request_id'] = 'another_request'
        self.assertEqual(self.accept(response)['diagnostic']['code'], 'STALE_SOURCE_CONTEXT')

    def test_prepared_request_tampering_is_recorded(self):
        prepared = self.prepared()
        prepared['task']['assignment']['chr_ids'] = ['chr_future']
        receipt = self.accept(prepared=prepared)
        self.assertEqual(receipt['diagnostic']['code'], 'STALE_AUTHORING_REQUEST')


if __name__ == '__main__':
    unittest.main()
