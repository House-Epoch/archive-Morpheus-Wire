from copy import deepcopy
import json
import subprocess
import sys
import unittest

from storyatom.contracts import ContractError, director_v2_schema, schema
from storyatom.contracts.direction import validate_direction
from storyatom.contracts.direction_content import FORMAT, ASSIGNED_FORMAT, prepare_direction_content, compose_direction_content
from storyatom.contracts.director_semantics import VERSION
from tests import test_ms_director_duration_v2 as fixtures


class DirectionContentTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.FrameDirectorV2Tests(); fixture.setUp()
        self.original = fixture.envelope
        result = self.original['result']
        self.context = dict(intent=fixture.intent, context=fixture.context, decision_id=result['decision_id'],
            binding_ids=[ref['binding_id'] for ref in result['references']], director_contract_version=VERSION)
        self.prepared = prepare_direction_content(kind='frame', context=self.context, policy=FORMAT)

    def compose(self, value):
        return compose_direction_content(prepared=self.prepared, raw_response=json.dumps(value))

    def test_new_content_authors_summary_once_and_full_direction_still_validates(self):
        content = deepcopy(self.original); del content['result']['decision_summary']
        before = deepcopy(content)
        output = self.compose(content)
        self.assertEqual(content,before)
        self.assertEqual(output['decision'],self.original)
        self.assertEqual(output['composed_pointers'],['/result/decision_summary'])
        validate_direction(output['decision'],**self.context)

    def test_legacy_schema_and_existing_v2_schema_are_unchanged(self):
        old,new = deepcopy(schema()),deepcopy(director_v2_schema())
        prepare_direction_content(kind='frame',context=self.context,policy=FORMAT)
        self.assertEqual(schema(),old); self.assertEqual(director_v2_schema(),new)
        different = deepcopy(self.original);different['result']['decision_summary']='Another summary.'
        with self.assertRaisesRegex(ContractError,'STALE_CONTEXT.*decision_summary'):
            validate_direction(different,**self.context)

    def test_historical_dual_summaries_are_rejected_even_when_equal(self):
        for summary in (self.original['decision_summary'], 'Conflicting semantic meaning.'):
            archived = deepcopy(self.original); archived['result']['decision_summary'] = summary
            before = deepcopy(archived)
            with self.assertRaisesRegex(ContractError, 'INVALID_DIRECTOR_CONTENT'):
                self.compose(archived)
            self.assertEqual(archived, before)

    def content(self):
        value = deepcopy(self.original); del value['result']['decision_summary']
        return value

    def test_actual_stale_identifiers_and_locked_creative_content_remain_rejected(self):
        for key in ('context_manifest_id','decision_id','look_snapshot_id'):
            value=self.content();value['result'][key]='00000000-0000-4000-8000-000000000000'
            with self.subTest(key=key),self.assertRaises(ContractError):self.compose(value)
        value=self.content();value['result']['shot']['action']='Invent an unauthorized event.'
        with self.assertRaisesRegex(ContractError,'LOCKED_FIELD'):self.compose(value)
        value=self.content();value['result']['references'][0]['binding_id']='00000000-0000-4000-8000-000000000000'
        with self.assertRaisesRegex(ContractError,'BINDING_ID'):self.compose(value)

    def test_missing_summary_is_not_invented_and_frozen_context_cannot_change(self):
        value=self.content();del value['decision_summary']
        with self.assertRaises(ContractError):self.compose(value)
        self.prepared['context']['decision_id']='changed'
        with self.assertRaisesRegex(ContractError,'STALE_CONTEXT'):
            self.compose(self.content())

    def test_policy_and_authored_version_are_required(self):
        with self.assertRaisesRegex(ContractError,'DIRECTOR_CONTENT_POLICY_REQUIRED'):
            prepare_direction_content(kind='frame',context=self.context,policy=None)
        context=deepcopy(self.context);context.pop('director_contract_version')
        with self.assertRaisesRegex(ContractError,'DIRECTOR_CONTRACT_MISMATCH'):
            prepare_direction_content(kind='frame',context=context,policy=FORMAT)

    def test_video_composition_retains_route_duration_and_dialogue_authority(self):
        fixture=fixtures.DirectorDurationV2Tests();fixture.setUp();fixture.enable('fixed');fixture.check()
        prepared=prepare_direction_content(kind='video',context=fixture.context,policy=FORMAT)
        content=deepcopy(fixture.decision);del content['envelope']['result']['decision_summary']
        output=compose_direction_content(prepared=prepared,raw_response=json.dumps(content))
        self.assertEqual(output['decision'],fixture.decision)
        content['envelope']['result']['target_duration_ms']=4000
        with self.assertRaisesRegex(ContractError,'DURATION_OUTSIDE_AUTHORITY'):
            compose_direction_content(prepared=prepared,raw_response=json.dumps(content))

    def test_subprocess_default_stays_strict_and_composition_requires_explicit_operation(self):
        value=self.content();value['result']['decision_summary']='Different summary.'
        ordinary={'operation':'direction','envelope':value,'context':self.context}
        result=subprocess.run([sys.executable,'-m','storyatom.contracts'],input=json.dumps(ordinary),capture_output=True,text=True)
        self.assertEqual(result.returncode,2);self.assertEqual(json.loads(result.stdout)['code'],'STALE_CONTEXT')
        explicit={'operation':'compose_direction_content','prepared':self.prepared,'raw_response':json.dumps(self.content())}
        result=subprocess.run([sys.executable,'-m','storyatom.contracts'],input=json.dumps(explicit),capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout)
        explicit['archived_envelope'] = True
        result=subprocess.run([sys.executable,'-m','storyatom.contracts'],input=json.dumps(explicit),capture_output=True,text=True)
        self.assertEqual(result.returncode,2)

    def test_complete_unique_finite_json_required(self):
        raw = json.dumps(self.content())
        for invalid in (raw[:-1], raw + '{}', raw.replace('"decision_summary":', '"decision_summary":"other", "decision_summary":'),
                        raw.replace('"decision_summary":', '"extra": NaN, "decision_summary":')):
            with self.subTest(raw=invalid[:60]), self.assertRaisesRegex(ContractError, 'INVALID_JSON'):
                compose_direction_content(prepared=self.prepared, raw_response=invalid)

    def test_nonready_content_remains_nonready_without_a_composed_result(self):
        value = self.content()
        value.update(status='blocked', result=None, errors=[{'code': 'BUDGET_BLOCKED',
            'object_id': self.original['result']['frame_id'], 'pointer': '',
            'message': 'No authorized attempt.', 'owner': 'budget_service', 'severity': 'blocking'}])
        output = self.compose(value)
        self.assertEqual(output['decision'], value)
        self.assertEqual(output['composed_pointers'], [])

    def test_preparation_does_not_mutate_context_and_roundtrips_subprocess(self):
        original = deepcopy(self.context)
        request = {'operation': 'prepare_direction_content', 'context': {
            'kind': 'frame', 'context': self.context, 'policy': FORMAT}}
        result = subprocess.run([sys.executable, '-m', 'storyatom.contracts'],
            input=json.dumps(request), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(result.stdout)['result'], self.prepared)
        self.assertEqual(self.context, original)

    def test_derivative_is_deterministic_and_binds_raw_bytes(self):
        import hashlib
        from storyatom.contracts import digest
        raw = json.dumps(self.content(), ensure_ascii=False)
        first = compose_direction_content(prepared=self.prepared, raw_response=raw)
        self.assertEqual(first, compose_direction_content(prepared=deepcopy(self.prepared), raw_response=raw))
        self.assertEqual(first['raw_response_sha256'], hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual(first['decision_sha256'], digest(first['decision']))
        self.assertEqual(first['prepared_sha256'], digest(self.prepared))
        spaced = compose_direction_content(prepared=self.prepared, raw_response=raw+' ')
        self.assertNotEqual(first['raw_response_sha256'], spaced['raw_response_sha256'])
        self.assertEqual(first['decision_sha256'], spaced['decision_sha256'])

    def test_frozen_schema_policy_and_instructions_cannot_be_modified(self):
        for key in ('instruction', 'context_sha256', 'format', 'response_schema'):
            prepared = deepcopy(self.prepared); prepared[key] = 'changed'
            with self.subTest(key=key), self.assertRaises(ContractError):
                compose_direction_content(prepared=prepared, raw_response=json.dumps(self.content()))

    def assigned_content(self):
        value = self.content()
        for key in ('decision_id', 'revision', 'context_manifest_id', 'look_snapshot_id', 'frame_id', 'intent_sha256'):
            del value['result'][key]
        for key in list(value['result']['shot']):
            if key not in self.context['intent']['allowed_changes'] or key == 'dialogue_timing':
                del value['result']['shot'][key]
        return value

    def test_assigned_content_composes_identity_and_locked_fields_without_mutating_inputs(self):
        prepared = prepare_direction_content(kind='frame', context=self.context, policy=ASSIGNED_FORMAT)
        content = self.assigned_content()
        before = deepcopy((prepared, content))
        output = compose_direction_content(prepared=prepared, raw_response=json.dumps(content))
        self.assertEqual(output['decision'], self.original)
        self.assertEqual(output['policy'], ASSIGNED_FORMAT)
        self.assertIn('/result/frame_id', output['composed_pointers'])
        self.assertIn('/result/shot/action', output['composed_pointers'])
        self.assertEqual((prepared, content), before)
        validate_direction(output['decision'], **self.context)

    def test_assigned_content_rejects_model_supplied_identity_even_if_equal(self):
        prepared = prepare_direction_content(kind='frame', context=self.context, policy=ASSIGNED_FORMAT)
        for key in ('frame_id', 'revision', 'intent_sha256'):
            content = self.assigned_content()
            content['result'][key] = self.original['result'][key]
            with self.subTest(key=key), self.assertRaisesRegex(ContractError, 'INVALID_DIRECTOR_CONTENT'):
                compose_direction_content(prepared=prepared, raw_response=json.dumps(content))
        content = self.assigned_content()
        content['result']['shot']['action'] = 'Unauthorized action'
        with self.assertRaisesRegex(ContractError, 'INVALID_DIRECTOR_CONTENT'):
            compose_direction_content(prepared=prepared, raw_response=json.dumps(content))

    def test_assigned_content_does_not_invent_inspection(self):
        prepared = prepare_direction_content(kind='frame', context=self.context, policy=ASSIGNED_FORMAT)
        content = self.assigned_content()
        content['result']['observed_artifact_ids'] = []
        context = deepcopy(self.context)
        context['context']['prior_accepted_artifact_ids'] = ['00000000-0000-4000-8000-000000000001']
        prepared = prepare_direction_content(kind='frame', context=context, policy=ASSIGNED_FORMAT)
        with self.assertRaises(ContractError):
            compose_direction_content(prepared=prepared, raw_response=json.dumps(content))

    def test_assigned_video_preserves_exact_timing_and_tool_choice(self):
        fixture = fixtures.DirectorDurationV2Tests(); fixture.setUp(); fixture.enable('fixed'); fixture.check()
        prepared = prepare_direction_content(kind='video', context=fixture.context, policy=ASSIGNED_FORMAT)
        content = deepcopy(fixture.decision)
        result = content['envelope']['result']
        for key in ('decision_summary', 'decision_id', 'revision', 'context_manifest_id', 'look_snapshot_id', 'clip_id', 'chr_ids'):
            result.pop(key)
        intent = fixture.context['intent']
        for key in intent['base_design']:
            if key not in intent['allowed_changes'] or key == 'dialogue_timing':
                result.pop(key, None)
        output = compose_direction_content(prepared=prepared, raw_response=json.dumps(content))
        self.assertEqual(output['decision'], fixture.decision)
        self.assertEqual(output['decision']['selection'], content['selection'])
        self.assertEqual(output['decision']['envelope']['result']['dialogue_timing'], intent['base_design']['dialogue_timing'])


if __name__=='__main__':unittest.main()
