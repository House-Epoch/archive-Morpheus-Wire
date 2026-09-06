"""Complete typed operator fixture with real cloud pixels; no story acceptance."""
from __future__ import annotations

import json
from pathlib import Path

from pipeline.directing.image_compile import MODEL, PROFILE_ID
from pipeline.directing.media import ImageSelection, prepare_image_director
from pipeline.directing.prompts import COMMON_SECTIONS, RELEASE
from pipeline.production.board import canonical, digest
from pipeline.storyatom.contracts import contract_call


async def prepare(*, cloud, project_id, user_id, run_id, revision, plan, opening_reference, limits):
    def template(name):
        return json.loads((Path(__file__).resolve().parents[1]/'vendors/story_atom/tests/fixtures/ms_handoff'/
            ('valid-'+name+'.json')).read_text(encoding='utf-8'))
    async def put(value, role):
        return (await cloud.put(project_id=project_id, user_id=user_id, content=canonical(value),
            media_type='application/json', role=role)).reference()
    intent = template('frame-intent')
    intent.update(frame_id='canary_reasoning_frame', ordinal=1, chr_ids=['chr_canary_1'], evt_ids=['evt_canary_1'],
        beat_ids=['beat_canary_1'], offscreen_entity_ids=[], locks=[],
        narrative_purpose='Establish the archivist noticing a brass key on her desk.',
        required_actions=['The archivist notices the brass key, which remains on the desk.'],
        constraints=['The archivist has not picked up the key yet.'],
        eligible_variant_ids=['variant_mara_coat', 'variant_key_brass'])
    intent['story_time']['checkpoint_chr_id']='chr_canary_1'
    intent['base_shot'].update(camera_axis='Archivist beside the desk; lamp on the right.',
        composition='Medium view of archivist and desk, with brass key readable.',
        focus='Archivist eyes and key silhouette', action='The archivist notices the key on the desk.',
        camera_height='Standing eye height')
    catalog=template('catalog')
    catalog.update(project_id=project_id, story_revision=revision['story_revision'],
        catalog_revision=revision['catalog_revision'], look_revision=revision['look_revision'])
    catalog['entries']=[entry for entry in catalog['entries'] if entry['entity_id']!='cast_guard']
    for entry in catalog['entries']:
        entry['display_name']='Archivist' if entry['kind']=='cast' else 'Brass key'
        entry['description']=('Fictional adult archivist, forty, short dark curls and ochre work jacket.'
            if entry['kind']=='cast' else 'One large antique brass key lying on the walnut desk.')
        for variant in entry['variants']:
            variant.update(availability='text_only', assets=[], checkpoint_ids=['chr_canary_1'],
                identity_locks=['Use this authored description consistently.'])
    look=template('look-snapshot')
    look['look_revision']=revision['look_revision']
    look['values'].update(medium='Restrained natural photographic realism',
        shape_material_grammar=['Natural skin, cloth, walnut and brass materials.'],
        lighting_grammar=['Warm desk lamp on the right; cool window fill.'],
        animation_grammar=['Natural physical movement; this target is a still.'],
        output_color_space='sRGB')
    for origin in look['field_origins']: origin['source_revision']=revision['look_revision']
    context=template('context')
    required=[intent['frame_id'],'chr_canary_1',*intent['required_variant_ids'],intent['look_snapshot_id'],opening_reference['artifact_id']]
    context.update(context_manifest_id='context_canary_reasoning_v1', revision=revision, target_id=intent['frame_id'],
        required_ids=required, loaded_ids=required, prior_accepted_artifact_ids=[], observation_ids=[],
        board_id='board_canary_reasoning_v1', capability_id=revision['capability_revision'],
        budget_snapshot_id=revision['budget_revision'])
    capability=template('image-capability')
    capability.update(capability_revision=revision['capability_revision'], provider_id='replicate', model_id=MODEL,
        max_input_images=14, min_output_duration_ms=0, max_output_duration_ms=0,
        allowed_resolutions=['provider_default'], tariff_revision=plan['tariff_revision'], canary_status='passed',
        evidence_url='https://replicate.com/google/nano-banana-2-lite/api/schema')
    for kind,value in [('FrameIntent',intent),('EntityCatalog',catalog),('LookSnapshot',look),
        ('ContextManifest',context),('ProviderCapability',capability)]:
        await contract_call({'operation':'validate','type':kind,'value':value})
    task={section:{} for section in COMMON_SECTIONS}
    task.update(CALL={'prompt_release':RELEASE,'agent_role':'image_director','execution_mode':'production',
        'decision_id':'direction_canary_reasoning_v1','reference_binding_ids':['ref_opening'], 'context_manifest':context},
        PROJECT={'project_id':project_id,'production_run_id':run_id,'scope':'Operator transport fixture; no story or human acceptance'},
        TARGET_FRAME={'intent':intent,'intent_sha256':digest(intent),'pinned_references':None},
        CATALOG={'reference':await put(catalog,'catalog'),'snapshot':catalog},
        LOOK={'reference':await put(look,'look'),'snapshot':look},
        STORY_SLICE={'source':'A fictional archivist notices a brass key on a walnut desk in a quiet archive. She has not reached for it.',
            'events':[{'chr_id':'chr_canary_1','evt_id':'evt_canary_1','action':intent['required_actions'][0]}],
            'dialogue':[], 'scope':'Complete self-contained operator fixture, not a production story projection'},
        CONTINUITY={'previous_frame_artifact_id':None,'previous_observation_id':None,'observations':[],
            'policy':'First independent fixture frame. The attached opening image is unaccepted visual evidence, not a predecessor.'},
        EXECUTION={'operation_options':[{'capability':capability,'request_profile_id':PROFILE_ID,
            'enabled':True,'eligibility':'eligible','exclusion_reasons':[]}],'budget_plan':plan},
        USER_NOTES={'text':'Generate a first frame from the complete authored descriptions. No reference assets or takes have human approval. '
            'The real attached image may be inspected as optional opening composition evidence; it must not be treated as accepted identity truth.'})
    prepared=await prepare_image_director(cloud=cloud,project_id=project_id,user_id=user_id,task=task,
        selections=[ImageSelection(opening_reference,('canary_opening',),('opening_anchor',))],
        required_visual_artifact_ids=[opening_reference['artifact_id']],limits=limits)
    return await put(prepared.record(),'manifest')
