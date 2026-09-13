"""Pure representation and packaged-release tests; no provider or storage calls."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator, ValidationError

from pipeline.directing.frame_prompt_contract import (
    FRAME_PROMPT_RELEASE, FRAME_PROMPT_POLICY, FRAME_PROMPT_SCHEMA_ID,
    MAX_RENDERER_PROMPT_CHARACTERS, FramePromptContractError,
    authored_frame_prompt_enabled, frame_prompt_response_schema, validate_authored_renderer_prompt,
)
from pipeline.directing import prompts


def base_schema():
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
        '$ref': '#/$defs/AgentEnvelopeV2', '$defs': {
            'FrameDirectionV2': {'type': 'object', 'additionalProperties': False,
                'properties': {'operation': {'enum': ['generate','edit','reuse']},
                    'decision_summary': {'type': 'string'}, 'negative_constraints': {'type': 'array'}},
                'required': ['operation', 'decision_summary', 'negative_constraints']},
            'AgentEnvelopeV2': {'type': 'object', 'additionalProperties': False,
                'properties': {'agent_role': {'type':'string'},
                    'result': {'anyOf': [{'$ref':'#/$defs/FrameDirectionV2'}, {'type':'null'}]}},
                'required':['agent_role','result']},
            'UnrelatedDefinition': {'const':'unchanged'}}}


def value(operation='generate', prompt='A complete still.'):
    return {'agent_role':'image_director', 'result': {'operation':operation,
        'decision_summary':'One still.', 'negative_constraints':[], 'renderer_prompt':prompt}}


def call():
    return {'agent_role':'image_director', 'prompt_release':FRAME_PROMPT_RELEASE,
            'renderer_prompt_policy':FRAME_PROMPT_POLICY}


def task():
    result={key:{} for key in prompts.COMMON_SECTIONS}
    result['CALL']={**call(), 'director_contract_version':'storyatom.director_semantics/v2',
        'execution_mode':'production', 'decision_id':'direction_fixture',
        'reference_binding_ids':[], 'reference_candidates':[], 'context_manifest':{}}
    result['TARGET_FRAME']={'intent':{'director_contract_version':'storyatom.director_semantics/v2'}}
    result['EXECUTION']={'operation_options':[], 'director_response_schema':frame_prompt_response_schema(base_schema())}
    return result


class FramePromptContractTests(unittest.TestCase):
    def test_explicit_policy_selects_only_new_release(self):
        self.assertTrue(authored_frame_prompt_enabled(call()))
        self.assertFalse(authored_frame_prompt_enabled({'prompt_release':prompts.SEMANTICS_RELEASE}))

    def test_missing_wrong_or_null_policy_cannot_select_new_release(self):
        for policy in (None, '', 'future'):
            with self.subTest(policy=policy), self.assertRaises(FramePromptContractError):
                authored_frame_prompt_enabled({**call(),'renderer_prompt_policy':policy})
        with self.assertRaises(FramePromptContractError):
            authored_frame_prompt_enabled({'prompt_release':FRAME_PROMPT_RELEASE,'agent_role':'image_director'})

    def test_policy_cannot_change_legacy_interpretation(self):
        with self.assertRaises(FramePromptContractError):
            authored_frame_prompt_enabled({**call(),'prompt_release':prompts.SEMANTICS_RELEASE})

    def test_video_cannot_select_image_only_contract(self):
        with self.assertRaises(FramePromptContractError):
            authored_frame_prompt_enabled({**call(),'agent_role':'video_director'})

    def test_schema_is_valid_and_preserves_base(self):
        original=base_schema();before=deepcopy(original);extended=frame_prompt_response_schema(original)
        Draft202012Validator.check_schema(extended)
        self.assertEqual(original,before)
        self.assertEqual(extended['$defs']['UnrelatedDefinition'],before['$defs']['UnrelatedDefinition'])
        self.assertEqual(extended['$id'],FRAME_PROMPT_SCHEMA_ID)
        self.assertEqual(extended['$defs']['FrameDirectionV2']['required'][:-1],before['$defs']['FrameDirectionV2']['required'])

    def test_old_schema_still_rejects_renderer_prompt(self):
        with self.assertRaises(ValidationError):Draft202012Validator(base_schema()).validate(value())

    def test_generate_edit_and_reuse_schema_cases(self):
        validator=Draft202012Validator(frame_prompt_response_schema(base_schema()))
        for operation,prompt in [('generate','full'),('edit','change gaze'),('reuse',None)]:
            validator.validate(value(operation,prompt))

    def test_missing_blank_null_and_oversized_prompt_schema_cases(self):
        validator=Draft202012Validator(frame_prompt_response_schema(base_schema()))
        cases=[value(prompt=p) for p in ['', ' \n\t', None, 'x'*(MAX_RENDERER_PROMPT_CHARACTERS+1)]]
        missing=value();missing['result'].pop('renderer_prompt');cases.append(missing)
        for item in cases:
            with self.subTest(size=len(str(item))), self.assertRaises(ValidationError):validator.validate(item)

    def test_reuse_schema_requires_null(self):
        with self.assertRaises(ValidationError):
            Draft202012Validator(frame_prompt_response_schema(base_schema())).validate(value('reuse','do not send'))

    def test_semantic_fields_remain_required(self):
        item=value();item['result'].pop('negative_constraints')
        with self.assertRaises(ValidationError):
            Draft202012Validator(frame_prompt_response_schema(base_schema())).validate(item)

    def test_unknown_base_shapes_fail_without_widening(self):
        cases=[None,{}, {'$ref':'#/$defs/VideoToolDecisionV2'}]
        changed=base_schema();changed['$defs']['FrameDirectionV2']['additionalProperties']=True;cases.append(changed)
        for item in cases:
            with self.subTest(item=item),self.assertRaises(FramePromptContractError):frame_prompt_response_schema(item)

    def test_already_extended_schema_cannot_be_reinterpreted(self):
        with self.assertRaises(FramePromptContractError):
            frame_prompt_response_schema(frame_prompt_response_schema(base_schema()))

    def test_exact_prompt_validation_does_not_normalize_text(self):
        item=value(prompt='  Cámara: close-up.\nKeep the coat.\n  ')['result'];before=deepcopy(item)
        validate_authored_renderer_prompt(item)
        self.assertEqual(item,before)

    def test_runtime_validator_matches_operation_constraints(self):
        for operation,prompt in [('generate',None),('generate','   '),('edit',False),('reuse','text'),('unknown','text')]:
            with self.subTest(operation=operation,prompt=prompt),self.assertRaises(FramePromptContractError):
                validate_authored_renderer_prompt({'operation':operation,'renderer_prompt':prompt})
        validate_authored_renderer_prompt({'operation':'reuse','renderer_prompt':None})

    def test_exact_character_boundary_and_redacted_error(self):
        validate_authored_renderer_prompt({'operation':'generate','renderer_prompt':'x'*30000})
        with self.assertRaises(FramePromptContractError) as raised:
            validate_authored_renderer_prompt({'operation':'generate','renderer_prompt':'PRIVATE_'*5000})
        self.assertNotIn('PRIVATE_',str(raised.exception))

    def test_new_packaged_release_hashes_verify(self):
        release=prompts.verify_release(FRAME_PROMPT_RELEASE)
        self.assertEqual(release['roles'],['image_director'])

    def test_new_instruction_and_task_are_frozen_without_rewriting(self):
        item=task();before=deepcopy(item);assembled=prompts.assemble('image_director',item)
        self.assertEqual(item,before)
        self.assertEqual(json.loads(assembled.task_json),before)
        self.assertIn('renderer receives this string unchanged',assembled.instruction)
        self.assertNotIn('do not output renderer_prompt',assembled.instruction)
        self.assertIn('existing cast plates',assembled.instruction)

    def test_bad_request_policy_and_schema_id_fail_assembly(self):
        item=task();item['CALL'].pop('renderer_prompt_policy')
        with self.assertRaises(prompts.DirectorInputError):prompts.assemble('image_director',item)
        item=task();item['EXECUTION']['director_response_schema'].pop('$id')
        with self.assertRaises(prompts.DirectorInputError):prompts.assemble('image_director',item)

    def test_new_release_does_not_replace_old_defaults(self):
        self.assertEqual(prompts.SEMANTICS_RELEASE,'ms.director-semantics/2.0.1')
        self.assertNotIn(FRAME_PROMPT_RELEASE,prompts.SEMANTICS_RELEASES)
        self.assertEqual(prompts.RELEASE,'ms.directors/1.1.0')

    def test_manifest_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);relative=Path('agent_prompts/releases/ms.frame-prompts-2.0.0')
            shutil.copytree(prompts.ROOT/relative,root/relative)
            (root/relative/'frame.md').write_text('Altered instructions.')
            with patch.object(prompts,'ROOT',root),self.assertRaises(prompts.DirectorInputError):
                prompts.verify_release(FRAME_PROMPT_RELEASE)


if __name__=='__main__':unittest.main()
