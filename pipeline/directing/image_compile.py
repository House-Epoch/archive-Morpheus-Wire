"""Lossless compilation for the explicitly selected single image profile."""
from __future__ import annotations

import base64
import hashlib
import json
from copy import deepcopy

from pipeline.directing.decision import validate_image_direction
from pipeline.directing.media import PreparedImageDirector
from pipeline.directing.prompts import DirectorInputError, LEGACY_RELEASE, SEMANTICS_RELEASES
from pipeline.production.board import canonical, digest

PROFILE_ID = 'replicate_nano_banana_2_lite_16x9_jpeg_v3'
_RECOVERY_PNG_PROFILE = 'replicate_nano_banana_2_lite_16x9_png_v2'
MODEL = 'google/nano-banana-2-lite'
SCHEMA_SHA256 = '832b0107a2e08bd45027d1d437d58ae34d0983ab0ff138ac3837b3180264f3cd'
SCHEMA_MODEL_VERSION = '8bd4298c0f1887a53a351a0b01d46c92ac8aceff14a16c743f958b291d5e5b40'
MAX_REFERENCES = 14
MAX_PROMPT_CHARACTERS = 30_000


def compile_image_request(*, prompt: str, references: list[dict], operation: str,
                          base_artifact_id: str | None, revision: dict,
                          director_contract_version: str | None = None) -> dict:
    return _compile_image_request(prompt=prompt, references=references, operation=operation,
        base_artifact_id=base_artifact_id, revision=revision, request_profile_id=PROFILE_ID,
        director_contract_version=director_contract_version)


def _compile_image_request(*, prompt, references, operation, base_artifact_id, revision, request_profile_id,
                           director_contract_version=None):
    if request_profile_id not in {PROFILE_ID, _RECOVERY_PNG_PROFILE}:
        raise DirectorInputError('Image profile is not installed for exact request recovery')
    if operation not in {'generate', 'edit'}:
        raise DirectorInputError('Only generate/edit submit an image request; reuse preserves its existing artifact')
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARACTERS:
        raise DirectorInputError('Image prompt exceeds its exact profile; request an authored rewrite without trimming')
    if len(references) > MAX_REFERENCES:
        raise DirectorInputError('Image profile reference limit exceeded; no images were dropped or packed')
    ids = [item.get('artifact_id') for item in references]
    if len(set(ids)) != len(ids) or any(not isinstance(item, str) or not item for item in ids):
        raise DirectorInputError('Image references require unique exact artifact identities')
    if operation == 'edit' and (not ids or ids[0] != base_artifact_id):
        raise DirectorInputError('Edit requires the exact base as the first selected image')
    if operation == 'generate' and base_artifact_id is not None:
        raise DirectorInputError('Generate cannot silently become an edit')
    if any(item.get('role') == 'previous_frame' for item in references):
        if references[0].get('role') != 'previous_frame':
            raise DirectorInputError('A previous frame must be the first renderer reference')
        if (director_contract_version != 'storyatom.director_semantics/v2'
                and not prompt.startswith('Edit image, get new. ')):
            raise DirectorInputError('Previous-frame directions must begin with the exact new-shot prefix')
    for item in references:
        media_type = item.get('media_type')
        prefix = 'data:' + str(media_type) + ';base64,'
        if media_type not in {'image/png', 'image/jpeg', 'image/webp'} or not item.get('uri', '').startswith(prefix):
            raise DirectorInputError('Image profile requires the exact full reference pixels')
        try:
            raw = base64.b64decode(item['uri'][len(prefix):], validate=True)
        except ValueError:
            raise DirectorInputError('Invalid reference pixel encoding') from None
        if hashlib.sha256(raw).hexdigest() != item.get('sha256'):
            raise DirectorInputError('Image reference pixels differ from their authorized hash')
    payload = {'input': {'prompt': prompt, 'image_input': [item['uri'] for item in references],
        'aspect_ratio': '16:9', 'output_format': 'jpg' if request_profile_id == PROFILE_ID else 'png'}}
    value = {'format': 'ms.compiled-image/1.0.0', 'request_profile_id': request_profile_id,
        'provider': 'replicate', 'model': MODEL, 'endpoint': '/v1/models/' + MODEL + '/predictions',
        'schema_sha256': SCHEMA_SHA256, 'schema_model_version': SCHEMA_MODEL_VERSION,
        'operation': operation, 'base_artifact_id': base_artifact_id, 'revision': deepcopy(revision),
        'references': deepcopy(references), 'payload': payload}
    if director_contract_version is not None:
        if director_contract_version != 'storyatom.director_semantics/v2':
            raise DirectorInputError('Unknown compiled image Director contract')
        value['director_contract_version'] = director_contract_version
    return {**value, 'request_digest': digest(value)}


def validate_compiled_image_request(value: dict, *, for_submission: bool = False) -> dict:
    if for_submission and value.get('request_profile_id') != PROFILE_ID:
        raise DirectorInputError('Previous image profile is recovery-only after its paid format mismatch')
    try:
        expected = _compile_image_request(prompt=value['payload']['input']['prompt'], references=value['references'],
            operation=value['operation'], base_artifact_id=value['base_artifact_id'], revision=value['revision'],
            request_profile_id=value['request_profile_id'],
            director_contract_version=value.get('director_contract_version'))
    except (KeyError, TypeError):
        raise DirectorInputError('Malformed compiled image request') from None
    if canonical(expected) != canonical(value):
        raise DirectorInputError('Compiled image request differs from its exact finite profile')
    return expected


async def compile_image_direction(prepared: PreparedImageDirector, envelope: dict) -> dict:
    direction = await validate_image_direction(prepared, envelope)
    task = json.loads(prepared.assembled.task_json)
    from pipeline.directing.director_moments import FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT
    if task['CALL'].get('frame_turn_contract') in {FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT}:
        if direction['status'] != 'render_frame':
            raise DirectorInputError('A finished Director turn has no image request to compile')
        if direction['model'] != MODEL:
            raise DirectorInputError('Selected image model has no matching configured renderer profile')
        attached = {image.artifact.artifact_id: image for image in prepared.attachments}
        references = []
        for artifact_id in direction['reference_ids']:
            image = attached.get(artifact_id)
            if image is None:
                raise DirectorInputError('Selected reference is absent from the exact Director input')
            role = ('previous_frame' if 'previous_frame' in image.allowed_reference_roles
                    else image.allowed_reference_roles[0] if image.allowed_reference_roles else 'reference')
            references.append({**image.artifact.reference(), 'role': role,
                'uri': 'data:' + image.artifact.media_type + ';base64,' + base64.b64encode(image.content).decode()})
        previous = next((row for row in references if row['role'] == 'previous_frame'), None)
        if previous is not None and references[0] is not previous:
            raise DirectorInputError('A prior generated frame must be the first selected render reference')
        return compile_image_request(prompt=direction['prompt'], references=references,
            operation='edit' if previous else 'generate',
            base_artifact_id=previous['artifact_id'] if previous else None,
            revision=task['CALL']['context_manifest']['revision'])
    if direction['operation'] == 'reuse':
        raise DirectorInputError('Reuse must retain the exact accepted image without paid rendering')
    catalog, look = task['CATALOG'].get('snapshot'), task['LOOK'].get('snapshot')
    if not isinstance(catalog, dict) or not isinstance(look, dict) or look.get('snapshot_id') != direction['look_snapshot_id']:
        raise DirectorInputError('Image rendering requires the canonical catalog and exact approved look')
    actual = {image.artifact.artifact_id: image for image in prepared.attachments}
    variants = {variant['variant_id']: (entry, variant) for entry in catalog['entries'] for variant in entry['variants']}
    subjects = []
    for identity in direction['visible_variant_ids']:
        if identity not in variants:
            raise DirectorInputError('Visible variant is absent from the canonical catalog')
        entry, variant = variants[identity]
        # Thin subject cards: catalog prose already lives on identity plates
        # attached as image refs. Dumping full entry.description (often a nested
        # Story Atom JSON blob) routinely pushes the compiled prompt past the
        # exact profile character ceiling mid-lane.
        subjects.append({'variant_id': identity, 'entity_id': entry['entity_id'],
            'display_name': entry['display_name'], 'component_ids': variant['component_ids'],
            'identity_locks': variant['identity_locks']})
    references, visual_map = [], []
    for index, binding in enumerate(direction['references'], 1):
        image = actual[binding['artifact_id']]
        references.append({**image.artifact.reference(), 'role': binding['role'],
            'uri': 'data:' + image.artifact.media_type + ';base64,' + base64.b64encode(image.content).decode()})
        # Keep transfer boundaries; drop free-text reason from the painter prompt.
        if prepared.assembled.prompt_release in SEMANTICS_RELEASES:
            thin_binding = {key: binding[key] for key in (
                'artifact_id', 'binding_id', 'role', 'variant_id', 'schema_version',
                'reason', 'preserve', 'allow_change', 'exclude_inheritance')
                if key in binding}
        else:
            thin_binding = dict(binding)
        visual_map.append({'input_index': index, **thin_binding, 'source_ids': list(image.source_ids)})
    authored_prompt = direction.get('renderer_prompt')
    if prepared.assembled.prompt_release in SEMANTICS_RELEASES and isinstance(authored_prompt, str) and authored_prompt.strip():
        # The frame director writes the painter prompt. Reference images were
        # assembled above from the selected bindings, in that order.
        prompt = authored_prompt.strip()
    elif prepared.assembled.prompt_release in {LEGACY_RELEASE, *SEMANTICS_RELEASES}:
        intent = task['TARGET_FRAME']['intent']
        look_values = look['values']
        if prepared.assembled.prompt_release in SEMANTICS_RELEASES:
            # Painter needs medium + grammar, not the full LookSnapshot bible dump.
            look_values = {key: look_values[key] for key in (
                'medium', 'output_color_space', 'grade_intent', 'lighting_grammar',
                'camera_grammar', 'forbidden_treatments') if key in look_values}
        prompt = json.dumps({'operation': direction['operation'], 'base_artifact_id': direction['base_artifact_id'],
            'shot': direction['shot'], 'visible_subjects': subjects, 'visual_inputs_in_order': visual_map,
            'preserve': direction['preserve'], 'change': direction['change'], 'approved_look': look_values,
            'authored_intent': {key: intent[key] for key in ('narrative_purpose', 'required_actions', 'constraints',
                'offscreen_entity_ids', 'story_time', 'dialogue_ids')},
            **({'director_contract_version': direction['director_contract_version'],
                'strategy': direction['strategy'], 'negative_constraints': direction['negative_constraints']}
               if prepared.assembled.prompt_release in SEMANTICS_RELEASES else {})},
            ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    else:
        prompt = direction['renderer_prompt']
    return compile_image_request(prompt=prompt, references=references, operation=direction['operation'],
        base_artifact_id=direction['base_artifact_id'], revision=direction['revision'],
        director_contract_version=direction.get('director_contract_version'))
