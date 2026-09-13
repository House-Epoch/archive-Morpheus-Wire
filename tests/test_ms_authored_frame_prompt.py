"""Full-checkout regression: new prompt release through actual cloud/SDK/compiler.

StorageDouble supplies isolation. This is not live Supabase, a provider purchase,
actual narrative quality, or proof that the scene-free scheduler is implemented.
"""
from copy import deepcopy
from unittest.mock import AsyncMock
from jsonschema import Draft202012Validator, ValidationError

import pytest

from pipeline.directing.contract_version import DIRECTOR_V2
from pipeline.directing.frame_prompt_contract import (
    FRAME_PROMPT_RELEASE, FRAME_PROMPT_POLICY, MAX_RENDERER_PROMPT_CHARACTERS,
    frame_prompt_response_schema,
)
from pipeline.directing.prompts import DirectorInputError, SEMANTICS_RELEASE
from pipeline.directing.media import prepare_image_director, restore_image_director
from pipeline.directing.decision import validate_image_direction
from pipeline.directing.image_compile import compile_image_direction, MAX_PROMPT_CHARACTERS
from pipeline.directing.reference_bindings import scheduler_bindings
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.storyatom.contracts import contract_call, HandoffContractError
from tests.test_ms_director_media import setup_inputs, args, fixture, LIMITS


PROMPT = '  Cinematic 16:9 still.\nCámara at eye level: preserve the supplied coat and prop.\nNo direct eye contact.  '


@pytest.mark.asyncio
async def test_actual_vendor_bundle_selects_and_validates_the_envelope_root():
    base = (await contract_call({'operation': 'schema', 'type': 'AgentEnvelopeV2'}))['result']
    original = deepcopy(base)
    schema = frame_prompt_response_schema(base)
    assert base == original
    assert schema['$ref'] == '#/$defs/AgentEnvelopeV2'
    Draft202012Validator.check_schema(schema)
    with pytest.raises(ValidationError):
        Draft202012Validator(schema).validate({})


async def authored_inputs():
    db, cloud, raw, prior, receipt, value = await setup_inputs()
    intent=value['TARGET_FRAME']['intent']
    intent.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
                  negative_constraints=['no direct eye contact'])
    value['TARGET_FRAME']['intent_sha256']=digest(intent)
    value['CALL'].update(prompt_release=FRAME_PROMPT_RELEASE,
        renderer_prompt_policy=FRAME_PROMPT_POLICY, director_contract_version=DIRECTOR_V2,
        decision_id='decision_frame_0002')
    options=args(db,cloud,prior,receipt,value)
    candidates=scheduler_bindings(options['selections'])
    value['CALL']['reference_candidates']=candidates
    value['CALL']['reference_binding_ids']=[row['binding_id'] for row in candidates]
    binding={'schema_version':'2.0.0','binding_id':candidates[0]['binding_id'],
        'artifact_id':prior.artifact_id,'role':'previous_frame','variant_id':None,
        'reason':'Preserve accepted visual continuity.','preserve':['wardrobe'],
        'allow_change':['gaze'],'exclude_inheritance':['prior_pose']}
    value['TARGET_FRAME']['pinned_references']=[deepcopy(binding)]
    base=(await contract_call({'operation':'schema','type':'AgentEnvelopeV2'}))['result']
    value['EXECUTION']['director_response_schema']=frame_prompt_response_schema(base)
    value['CATALOG']['snapshot']=fixture('catalog')
    value['LOOK']['snapshot']=fixture('look-snapshot')
    envelope=fixture('agent-envelope')
    envelope.update(schema_version='2.0.0',director_contract_version=DIRECTOR_V2)
    envelope['result'].update(schema_version='2.0.0',director_contract_version=DIRECTOR_V2,
        strategy='reference_guided_generation',negative_constraints=intent['negative_constraints'],
        intent_sha256=digest(intent),decision_id=value['CALL']['decision_id'],
        references=[deepcopy(binding)],observed_artifact_ids=[prior.artifact_id],
        decision_summary=envelope['decision_summary'],renderer_prompt=PROMPT)
    return db,cloud,prior,value,options,envelope


@pytest.mark.asyncio
async def test_exact_prompt_and_ordered_reference_bytes_reach_compiled_request():
    _,_,prior,value,options,envelope=await authored_inputs()
    original=deepcopy((value,envelope))
    prepared=await prepare_image_director(**options)
    compiled=await compile_image_direction(prepared,envelope)
    assert compiled['payload']['input']['prompt']==PROMPT
    assert compiled['payload']['input']['aspect_ratio']=='16:9'
    assert compiled['references'][0]['artifact_id']==prior.artifact_id
    assert compiled['payload']['input']['image_input']==[row['uri'] for row in compiled['references']]
    assert len(compiled['references'])==1
    assert (value,envelope)==original
    assert MAX_PROMPT_CHARACTERS==MAX_RENDERER_PROMPT_CHARACTERS


@pytest.mark.asyncio
async def test_new_input_restores_identically_before_compiling_same_prompt():
    db,cloud,_,_,options,envelope=await authored_inputs()
    prepared=await prepare_image_director(**options)
    expected=prepared.record()
    artifact=await cloud.put(project_id='test-project',user_id=db.user,
        content=canonical(expected),media_type='application/json',role='manifest')
    del prepared
    restored=await restore_image_director(cloud=CloudArtifacts(db,namespace=cloud.namespace),
        project_id='test-project',user_id=db.user,input_reference=artifact.reference(),limits=LIMITS)
    assert restored.record()==expected
    assert (await compile_image_direction(restored,envelope))['payload']['input']['prompt']==PROMPT


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt',[None,'', ' \n\t', 'x'*(MAX_RENDERER_PROMPT_CHARACTERS+1)])
async def test_invalid_renderer_text_is_rejected_without_rewriting(prompt):
    _,_,_,_,options,envelope=await authored_inputs()
    prepared=await prepare_image_director(**options)
    envelope['result']['renderer_prompt']=prompt
    before=deepcopy(envelope)
    with pytest.raises(DirectorInputError):await compile_image_direction(prepared,envelope)
    assert envelope==before


@pytest.mark.asyncio
async def test_missing_renderer_field_is_not_reconstructed_from_structured_shot():
    _,_,_,_,options,envelope=await authored_inputs()
    prepared=await prepare_image_director(**options)
    envelope['result'].pop('renderer_prompt')
    with pytest.raises(DirectorInputError,match='renderer_prompt'):
        await compile_image_direction(prepared,envelope)


@pytest.mark.asyncio
async def test_reuse_text_cannot_create_an_implicit_paid_renderer_request():
    _,_,_,_,options,envelope=await authored_inputs()
    prepared=await prepare_image_director(**options)
    envelope['result']['operation']='reuse'
    with pytest.raises(DirectorInputError,match='Reuse'):
        await validate_image_direction(prepared,envelope)


@pytest.mark.asyncio
async def test_wrong_full_schema_is_rejected_before_cloud_reads():
    _,cloud,_,value,options,_=await authored_inputs()
    value['EXECUTION']['director_response_schema']['$defs']['FrameDirectionV2']['required'].remove('negative_constraints')
    cloud.read=AsyncMock(side_effect=AssertionError('No cloud read before schema admission'))
    with pytest.raises(DirectorInputError,match='schema differs'):
        await prepare_image_director(**options)
    cloud.read.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_saved_policy_is_rejected_before_cloud_reads():
    _,cloud,_,value,options,_=await authored_inputs()
    value['CALL'].pop('renderer_prompt_policy')
    cloud.read=AsyncMock(side_effect=AssertionError('No cloud read before policy admission'))
    with pytest.raises(DirectorInputError,match='saved image-only policy'):
        await prepare_image_director(**options)
    cloud.read.assert_not_awaited()


@pytest.mark.asyncio
async def test_legacy_v2_still_rejects_renderer_prompt_extension():
    _,_,_,value,options,envelope=await authored_inputs()
    value['CALL'].update(prompt_release=SEMANTICS_RELEASE)
    value['CALL'].pop('renderer_prompt_policy')
    value['EXECUTION']['director_response_schema']=(await contract_call(
        {'operation':'schema','type':'AgentEnvelopeV2'}))['result']
    prepared=await prepare_image_director(**options)
    with pytest.raises(DirectorInputError,match='legacy renderer_prompt'):
        await compile_image_direction(prepared,envelope)


@pytest.mark.asyncio
async def test_exact_renderer_prompt_does_not_waive_semantic_constraints():
    _,_,_,_,options,envelope=await authored_inputs()
    prepared=await prepare_image_director(**options)
    envelope['result']['negative_constraints']=[]
    with pytest.raises(HandoffContractError):await compile_image_direction(prepared,envelope)


@pytest.mark.asyncio
async def test_valid_prompt_does_not_waive_reference_identity():
    _,_,_,_,options,envelope=await authored_inputs()
    prepared=await prepare_image_director(**options)
    envelope['result']['references'][0]['binding_id']='never_issued'
    with pytest.raises(HandoffContractError):await compile_image_direction(prepared,envelope)
