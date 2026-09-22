from copy import deepcopy
from pathlib import Path

import pytest

from pipeline.directing.clip_selection_contract import (
    clip_selection_repair_instruction,
    route_selection_contract,
)
from pipeline.directing.contract_version import DIRECTOR_V2, require_same_version, type_for, version
from pipeline.directing.prompts import SEMANTICS_SPEC, DirectorInputError, SEMANTICS_RELEASE, assemble, verify_release
from tests.test_ms_director_release import task


def test_archived_objects_never_upgrade_from_installed_vendor():
    original = {'schema_version': '1.0.0'}
    restored = deepcopy(original)
    assert type_for('FrameIntent', restored) == 'FrameIntent'
    assert require_same_version({}, restored) is None
    assert restored == original


def test_new_version_restores_exactly_and_mixed_context_rejected():
    value = {'director_contract_version': DIRECTOR_V2}
    assert require_same_version(value, deepcopy(value)) == DIRECTOR_V2
    assert type_for('ClipIntent', value) == 'ClipIntentV2'
    with pytest.raises(DirectorInputError):
        require_same_version({}, value)
    with pytest.raises(DirectorInputError):
        version({'director_contract_version': None})


@pytest.mark.parametrize('role', ['image_director', 'video_director'])
def test_v2_prompt_teaches_authority_and_requires_explicit_input_version(role):
    value = task(role)
    target = 'TARGET_FRAME' if role == 'image_director' else 'TARGET_CLIP'
    value['CALL'].update(prompt_release=SEMANTICS_RELEASE, director_contract_version=DIRECTOR_V2)
    value[target]['intent'] = {'director_contract_version': DIRECTOR_V2}
    value['EXECUTION']['operation_options'] = []
    value['CALL']['reference_candidates'] = []
    value['EXECUTION']['director_response_schema'] = {'type': 'object'}
    instruction = assemble(role, value).instruction
    assert 'Accepted observed state outranks intended predecessor state' in instruction
    assert 'do_not_assume' in instruction
    assert 'Select references intentionally' in instruction
    assert 'negative_constraints' in instruction
    assert 'blocked' in instruction
    if role == 'video_director':
        assert 'For fixed mode copy fixed_ms exactly; there is no duration choice' in instruction
        assert 'On a ready clip, `selection` is a route choice and is never null.' in instruction
        assert '`visual_guidance` — nonempty complete provider prompt' in instruction
        assert 'Returning `ready` while `selection` is null' in instruction
        assert 'director_selectable mode deliberately return target_duration_ms' in instruction
        assert 'duration_reason' in instruction
        assert 'Range intersection alone does not establish executability' in instruction
    else:
        assert 'exactly one next cinematic still' in instruction
        assert 'angle_variation' in instruction
        assert 'On a ready frame, `visible_variant_ids` names the variants in this still.' in instruction
        assert 'Copy each id from the supplied intent field `eligible_variant_ids`.' in instruction
        assert 'Include every id from `required_variant_ids`.' in instruction
    assert 'shot.action' in instruction
    assert '`action` — nonempty present-tense description' in instruction
    assert 'Returning `ready` while a schema-required shot field is absent is not a decision.' in instruction
    assert '`context_id` is the supplied context manifest id.' in instruction
    del value['CALL']['director_contract_version']
    with pytest.raises(DirectorInputError):
        assemble(role, value)
    assert verify_release(SEMANTICS_RELEASE)['release'] == SEMANTICS_RELEASE


def test_ready_clip_selection_matches_story_atom_route_contract(monkeypatch):
    """emit.md, the repair prompt, and Story Atom agree on a ready selection."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'vendors/story_atom'))
    from jsonschema import Draft202012Validator
    from storyatom.contracts import director_v2_schema

    schema = director_v2_schema()
    route = schema['$defs']['RouteSelection']
    contract = route_selection_contract()
    assert contract['required'] == tuple(route['required'])
    assert contract['modes'] == tuple(route['properties']['visual_input_mode']['enum'])
    section = (SEMANTICS_SPEC / 'emit.md').read_text(encoding='utf-8').split('## Clip selection', 1)[1]
    for field in contract['required']:
        assert f'`{field}`' in section
    for mode in contract['modes']:
        assert f'`{mode}`' in section
    assert 'On a ready clip, `selection` is a route choice and is never null.' in section
    assert 'A non-ready status keeps `selection` null.' in section
    repair = clip_selection_repair_instruction(pointer='/selection', code='INVALID_DIRECTOR_CONTENT')
    for field in contract['required']:
        assert field in repair
    for mode in contract['modes']:
        assert mode in repair
    assert 'never null' in repair
    tool = schema['$defs']['VideoToolDecisionV2']
    validator = Draft202012Validator({'$defs': schema['$defs'], 'allOf': tool['allOf']})
    rejected = sorted(
        validator.iter_errors({'selection': None, 'envelope': {'status': 'ready'}}),
        key=lambda error: [str(part) for part in error.path])
    assert rejected
    assert '/' + '/'.join(str(part) for part in rejected[0].path) == '/selection'
    concrete = {
        'route_id': 'xai.image_to_video.v2',
        'request_profile_id': 'xai_i2v_480p_native_v2',
        'visual_input_mode': 'single_frame',
        'board_artifact_id': None,
        'visual_guidance': 'Hold the accepted opening still and move only the authorized beat.',
    }
    assert list(validator.iter_errors({'selection': concrete, 'envelope': {'status': 'ready'}})) == []
    assert list(validator.iter_errors({'selection': None, 'envelope': {'status': 'blocked'}})) == []
    storyboard = {**concrete, 'visual_input_mode': 'storyboard', 'board_artifact_id': None}
    assert list(validator.iter_errors({'selection': storyboard, 'envelope': {'status': 'ready'}}))
    value = task('video_director')
    value['CALL'].update(prompt_release=SEMANTICS_RELEASE, director_contract_version=DIRECTOR_V2)
    value['TARGET_CLIP']['intent'] = {'director_contract_version': DIRECTOR_V2}
    value['EXECUTION']['operation_options'] = []
    value['CALL']['reference_candidates'] = []
    value['EXECUTION']['director_response_schema'] = {'type': 'object'}
    instruction = assemble('video_director', value).instruction
    assert section.strip() in instruction


@pytest.mark.asyncio
@pytest.mark.parametrize('content_policy', [False, True])
async def test_v2_frame_cloud_restore_and_semantic_provider_compilation(content_policy):
    import json
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.production.board import canonical, digest
    from pipeline.directing.media import ImageSelection, prepare_image_director, restore_image_director
    from pipeline.directing.image_compile import compile_image_direction
    from pipeline.directing.reference_bindings import scheduler_bindings
    from pipeline.storyatom.contracts import contract_call, HandoffContractError
    from tests.test_ms_director_media import setup_inputs, args, fixture, pixels, LIMITS
    db, cloud, raw, prior, receipt, value = await setup_inputs()
    intent = value['TARGET_FRAME']['intent']
    intent.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
                  negative_constraints=['no direct eye contact'])
    value['TARGET_FRAME']['intent_sha256'] = digest(intent)
    value['CALL'].update(prompt_release=SEMANTICS_RELEASE, director_contract_version=DIRECTOR_V2,
                         decision_id='decision_frame_0002')
    alternative = await cloud.put(project_id='test-project', user_id=db.user, content=pixels('blue'),
                                  role='frame', media_type='image/png')
    options = args(db, cloud, prior, receipt, value)
    options['selections'].append(ImageSelection(alternative.reference(), ('frame_0001',), ('previous_frame',)))
    candidates = scheduler_bindings(options['selections'])
    value['CALL']['reference_candidates'] = candidates
    value['CALL']['reference_binding_ids'] = [row['binding_id'] for row in candidates]
    selected = candidates[0]
    binding = {'schema_version': '2.0.0', 'binding_id': selected['binding_id'],
        'artifact_id': selected['artifact_id'], 'role': 'previous_frame', 'variant_id': None,
        'reason': 'Preserve the accepted visual continuity.',
        'preserve': ['wardrobe'], 'allow_change': ['gaze'], 'exclude_inheritance': ['prior_pose']}
    value['TARGET_FRAME']['pinned_references'] = [deepcopy(binding)]
    value['EXECUTION']['director_response_schema'] = (await contract_call(
        {'operation': 'schema', 'type': 'AgentEnvelopeV2'}))['result']
    value['CATALOG']['snapshot'] = fixture('catalog')
    value['LOOK']['snapshot'] = fixture('look-snapshot')
    if content_policy:
        value['CALL']['direction_content_contract'] = 'storyatom.director_content/v1'
    prepared = await prepare_image_director(**options)
    record = await cloud.put(project_id='test-project', user_id=db.user, content=canonical(prepared.record()),
                             role='manifest', media_type='application/json')
    expected = prepared.record()
    frozen_task = json.loads(prepared.assembled.task_json)
    assert ('direction_content' in frozen_task['EXECUTION']) is content_policy
    if content_policy:
        assert frozen_task['EXECUTION']['director_response_schema'] == frozen_task['EXECUTION']['direction_content']['response_schema']
    del prepared, cloud
    cloud = CloudArtifacts(db, namespace='test-director')
    restored = await restore_image_director(cloud=cloud, project_id='test-project', user_id=db.user,
        input_reference=record.reference(), limits=LIMITS)
    assert restored.record() == expected
    restored_call = json.loads(restored.assembled.task_json)['CALL']
    assert restored_call['reference_candidates'] == candidates
    assert binding['binding_id'] in restored_call['reference_binding_ids']
    assert selected['artifact_id'] == binding['artifact_id'] == prior.artifact_id
    envelope = fixture('agent-envelope')
    envelope.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2)
    direction = envelope['result']
    direction.pop('renderer_prompt')
    direction.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
        strategy='reference_guided_generation', negative_constraints=intent['negative_constraints'],
        intent_sha256=digest(intent), decision_id=value['CALL']['decision_id'], references=[deepcopy(binding)],
        observed_artifact_ids=[prior.artifact_id], decision_summary=envelope['decision_summary'])
    if content_policy:
        from pipeline.directing.decision import validate_image_direction
        with pytest.raises(HandoffContractError):
            await validate_image_direction(restored, deepcopy(envelope))
        direction.pop('decision_summary', None)
    saved = await cloud.put(project_id='test-project', user_id=db.user, content=canonical(envelope),
                            role='observation', media_type='application/json')
    del envelope, direction
    artifact, content = await CloudArtifacts(db, namespace='test-director').read(
        project_id='test-project', user_id=db.user, artifact_id=saved.artifact_id)
    assert artifact.reference() == saved.reference()
    retained = json.loads(content)
    assert retained['result']['references'] == [binding]
    compiled = await compile_image_direction(restored, retained)
    body = json.loads(compiled['payload']['input']['prompt'])
    assert body['negative_constraints'] == ['no direct eye contact']
    actual = body['visual_inputs_in_order'][0]
    for key in ('binding_id', 'artifact_id', 'role', 'reason', 'preserve', 'allow_change', 'exclude_inheritance'):
        assert actual[key] == binding[key]
    assert [row['artifact_id'] for row in compiled['references']] == [prior.artifact_id]
    assert len(compiled['payload']['input']['image_input']) == 1
    forged = deepcopy(retained)
    forged['result']['references'][0]['binding_id'] = 'never_issued'
    with pytest.raises(HandoffContractError, match='BINDING_ID'):
        await compile_image_direction(restored, forged)
    substituted = deepcopy(retained)
    substituted['result']['references'][0]['artifact_id'] = alternative.artifact_id
    with pytest.raises(DirectorInputError, match='substituted its scheduler-authorized artifact'):
        await compile_image_direction(restored, substituted)
    expanded = deepcopy(retained)
    expanded['result']['references'][0]['allow_change'].append('character_identity')
    with pytest.raises(HandoffContractError, match='REFERENCE_AUTHORITY_EXPANDED'):
        await compile_image_direction(restored, expanded)
    prompt_override = deepcopy(retained)
    prompt_override['result']['renderer_prompt'] = 'A close three-quarter of the accepted doorway, rain on the glass.'
    prompted = await compile_image_direction(restored, prompt_override)
    assert prompted['payload']['input']['prompt'] == 'A close three-quarter of the accepted doorway, rain on the glass.'
    assert [row['artifact_id'] for row in prompted['references']] == [prior.artifact_id]
    for key in ('preserve', 'exclude_inheritance'):
        weakened = deepcopy(retained)
        weakened['result']['references'][0][key] = []
        with pytest.raises(HandoffContractError):
            await compile_image_direction(restored, weakened)
    dropped = deepcopy(retained)
    dropped['result']['negative_constraints'] = []
    with pytest.raises(HandoffContractError):
        await compile_image_direction(restored, dropped)


@pytest.mark.asyncio
@pytest.mark.parametrize('content_policy', [False, True])
async def test_v2_video_real_contract_compile_and_cold_restore(monkeypatch, content_policy):
    import json
    from pipeline.production.board import digest
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.directing.video_media import prepare_video_director, restore_video_director
    from pipeline.directing.video_compile import compile_video_direction
    from pipeline.directing.video_routes import video_operation_options
    from pipeline.storyatom.contracts import contract_call
    from tests.test_ms_video_media import setup, LIMITS
    from tests.test_ms_director_media import fixture
    db, cloud, _, _, frame, _, options, put = await setup(monkeypatch)
    value = options['task']
    intent = value['TARGET_CLIP']['intent']
    intent.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2, negative_constraints=['no wardrobe drift'],
        duration_authority={'mode': 'director_selectable', 'fixed_ms': None, 'minimum_ms': 3000,
                            'maximum_ms': 6000, 'locked_dialogue_ms': 0})
    intent['allowed_changes'].append('target_duration_ms')
    intent['base_design'].update(director_contract_version=DIRECTOR_V2)
    for binding in intent['base_design']['references']:
        binding.update(schema_version='2.0.0', preserve=['wardrobe'], exclude_inheritance=['prior_pose'])
    value['TARGET_CLIP']['intent_sha256'] = digest(intent)
    lane = await put({'format': 'morpheus.clip_lane/v2', 'director_contract_version': DIRECTOR_V2,
                      'clip_intents': [intent]}, 'intent')
    db.clip_snapshot['lane']['intent_reference'] = lane.reference()
    value['CALL'].update(prompt_release=SEMANTICS_RELEASE, director_contract_version=DIRECTOR_V2,
        reference_binding_ids=['ref_1'])
    from pipeline.directing.reference_bindings import scheduler_bindings
    candidates = scheduler_bindings(options['selections'])
    value['CALL']['reference_candidates'] = candidates
    value['CALL']['reference_binding_ids'] = [row['binding_id'] for row in candidates]
    value['EXECUTION']['operation_options'] = video_operation_options(evidence={
        'xai_i2v_480p_native_v2': {'account_access': True, 'budget_authorized': True,
            'transport_canary_passed': True, 'tariff_revision': 't1', 'capability_revision': 'c1'}})
    value['EXECUTION']['director_response_schema'] = (await contract_call({'operation': 'schema', 'type': 'VideoToolDecisionV2'}))['result']
    if content_policy:
        value['CALL']['direction_content_contract'] = 'storyatom.director_content/v1'
    prepared = await prepare_video_director(**options)
    ref = await put(prepared.record(), 'manifest')
    expected = prepared.record()
    frozen_task = json.loads(prepared.assembled.task_json)
    assert ('direction_content' in frozen_task['EXECUTION']) is content_policy
    if content_policy:
        assert frozen_task['EXECUTION']['director_response_schema'] == frozen_task['EXECUTION']['direction_content']['response_schema']
    del prepared
    restored = await restore_video_director(cloud=CloudArtifacts(db, namespace=cloud.namespace),
        project_id='test-project', user_id=db.user, input_reference=ref.reference(), limits=LIMITS)
    assert restored.record() == expected
    from dataclasses import replace
    fat = json.loads(restored.assembled.task_json)
    sentinel = 'LOOK_BIBLE_AND_CATALOG_DESCRIPTION_MUST_NOT_REACH_PROVIDER_' * 80
    fat['LOOK']['snapshot']['values']['shape_material_grammar'] = [sentinel]
    fat['CATALOG']['snapshot']['entries'][0]['description'] = sentinel
    fat['STORY_SLICE']['authored_sources'] = [{'object_id': intent['chr_ids'][0],
        'fields': {}, 'body': sentinel, 'locked': ['body']}]
    restored = replace(restored, assembled=replace(restored.assembled, task_json=json.dumps(fat)))
    decision = fixture('video-tool-decision')
    decision.update(format='ms.video-tools/3.0.0', director_contract_version=DIRECTOR_V2)
    decision['selection'].update(route_id='xai.image_to_video.v2', request_profile_id='xai_i2v_480p_native_v2')
    envelope = decision['envelope']
    envelope.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
        context_id=value['CALL']['context_manifest']['context_manifest_id'])
    direction = envelope['result']
    direction.update(schema_version='2.0.0', director_contract_version=DIRECTOR_V2,
        target_duration_ms=4200, duration_reason='Hold the authorized recognition beat.',
        decision_id=value['CALL']['decision_id'],
        context_manifest_id=envelope['context_id'], revision=deepcopy(value['CALL']['context_manifest']['revision']),
        decision_summary=envelope['decision_summary'],
        negative_constraints=intent['negative_constraints'])
    if content_policy:
        direction.pop('decision_summary', None)
    direction['references'] = deepcopy(intent['base_design']['references'])
    direction['references'][0]['binding_id'] = candidates[0]['binding_id']
    if content_policy:
        envelope.pop('director_contract_version')
        direction['start_condition'] = 'Model paraphrase of a locked condition'
        direction['references'][0]['preserve'] = []
        direction['references'][0]['exclude_inheritance'] = []
    compiled = await compile_video_direction(restored, decision)
    assert compiled['payload']['duration'] == 4
    assert compiled['duration_execution']['director_target_duration_ms'] == 4200
    prompt = compiled['payload']['prompt']
    assert prompt == decision['selection']['visual_guidance']
    assert len(prompt) <= 2000
    assert sentinel not in prompt
    assert compiled['references']
    assert 'authored_intent' not in prompt


@pytest.mark.parametrize('marker', [None, 'unknown-policy'])
def test_content_policy_rejects_unknown_or_null_marker(marker):
    from pipeline.directing.direction_content import content_policy
    with pytest.raises(DirectorInputError, match='Unsupported Director content'):
        content_policy({'CALL': {'direction_content_contract': marker,
                                 'director_contract_version': DIRECTOR_V2}})


def test_assigned_content_policy_lets_the_server_compose_locked_fields():
    from pipeline.directing.direction_content import ASSIGNED_POLICY, content_policy
    assert content_policy({'CALL': {
        'direction_content_contract': ASSIGNED_POLICY,
        'director_contract_version': DIRECTOR_V2,
    }}) is True
