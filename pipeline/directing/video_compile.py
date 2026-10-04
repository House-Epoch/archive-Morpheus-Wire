"""Project exact director decisions into bounded renderer instructions.

Full source descriptions and acceptance provenance stay in the immutable input.
Semantics video prompts stay under profile ceilings (Seedance 2000 / xAI 4096)
by omitting look/catalog/reason prose, preserve/change instruction text, and
opening-anchor inheritance lists from the provider body while retaining visual
bindings, pictured subjects, and required creative anchors. Dialogue lock cards
stay pointer-only in thin mode; exact speech rides in dialogue_verbatim.
"""
from __future__ import annotations

import base64
import json

from pipeline.directing.decision import validate_video_direction
from pipeline.directing.prompts import DirectorInputError, SEMANTICS_RELEASES
from pipeline.directing.contract_version import version
from pipeline.directing.video_media import PreparedVideoDirector
from pipeline.directing.video_routes import (
    VideoProfileError,
    compile_video_request,
    get_video_profile,
    provider_visual_binding,
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def renderer_envelope_floor(look_values: dict) -> dict:
    """Unconditional renderer structure with deliberately empty content slots.

    These are lower bounds, not a valid clip or substituted source content.
    Actual compilation below retains every authored value and visual binding.
    Keep this version frozen: recorded owner evidence must restore identically.
    """
    return {
        'visual_input_mode': '', 'visual_guidance': '', 'visual_inputs_in_order': [],
        'creative_direction': {key: '' for key in (
            'start_condition', 'end_condition', 'camera_motion', 'performance', 'transition')} | {
                'preserve': [], 'change': []},
        'authored_intent': {'narrative_purpose': '', 'required_start_facts': [],
            'required_progression': [], 'required_end_facts': [], 'constraints': [], 'offscreen_entity_ids': []},
        'dialogue_verbatim': [], 'approved_look': look_values, 'render_locks': []}


def _pointer(value, path):
    if not isinstance(path, str) or not path.startswith('/'):
        raise DirectorInputError('Renderer lock requires an exact authored JSON pointer')
    try:
        for token in path[1:].split('/'):
            key = token.replace('~1', '/').replace('~0', '~')
            value = value[int(key)] if isinstance(value, list) else value[key]
        return value
    except (KeyError, IndexError, TypeError, ValueError):
        raise DirectorInputError('Renderer lock does not resolve in the exact authored intent: ' + path) from None


def _catalog(task):
    catalog = task['CATALOG'].get('snapshot')
    if not isinstance(catalog, dict):
        raise DirectorInputError('Renderer compilation requires the canonical catalog')
    entities = {entry['entity_id']: entry for entry in catalog['entries']}
    variants = {variant['variant_id']: (entry, variant) for entry in catalog['entries'] for variant in entry['variants']}
    if len(entities) != len(catalog['entries']) or len(variants) != sum(len(entry['variants']) for entry in catalog['entries']):
        raise DirectorInputError('Renderer catalog contains ambiguous canonical identities')
    return entities, variants


def _subjects(metadata, binding, entities, variants, *, thin=False):
    """Copy accepted-frame/cell mappings or the exact selected catalog variant."""
    if metadata.get('accepted') and any(key not in metadata for key in ('entity_ids', 'variant_ids', 'component_ids', 'state_ids')):
        raise DirectorInputError('Accepted renderer frame lacks its canonical subject/state mapping')
    source_ids = metadata.get('source_ids', [])
    if 'variant_ids' in metadata:
        variant_ids = list(metadata['variant_ids'])
        if binding.get('variant_id') and binding['variant_id'] not in variant_ids:
            raise DirectorInputError('Reference variant differs from the accepted frame subjects')
    elif binding.get('variant_id'):
        variant_ids = [binding['variant_id']]
    else:
        variant_ids = [identity for identity in source_ids if identity in variants and any(
            asset['artifact']['artifact_id'] == metadata.get('artifact_id') for asset in variants[identity][1]['assets'])]
    entity_ids = list(dict.fromkeys([*metadata.get('entity_ids', []),
        *[identity for identity in source_ids if identity in entities]]))
    for identity in variant_ids:
        if identity not in variants:
            raise DirectorInputError('Renderer variant is absent from the canonical catalog: ' + identity)
        if variants[identity][0]['entity_id'] not in entity_ids:
            entity_ids.append(variants[identity][0]['entity_id'])
    subjects = []
    for identity in entity_ids:
        if identity not in entities:
            raise DirectorInputError('Renderer subject is absent from the canonical catalog: ' + identity)
        selected = [variants[key][1] for key in variant_ids if variants[key][0]['entity_id'] == identity]
        if thin:
            subjects.append({'entity_id': identity,
                'variant_ids': [item['variant_id'] for item in selected]})
        else:
            subjects.append({'entity_id': identity, 'display_name': entities[identity]['display_name'],
                'variants': [{'variant_id': item['variant_id'], 'component_ids': item['component_ids']} for item in selected]})
    components = {part for identity in variant_ids for part in variants[identity][1]['component_ids']}
    if metadata.get('state_ids') and not set(metadata['state_ids']) <= components:
        raise DirectorInputError('Renderer state mapping differs from its exact canonical variants')
    return subjects, variant_ids


def _dialogue(task, timing):
    utterances = task['STORY_SLICE'].get('utterances', [])
    by_id = {row.get('utterance_id'): row for row in utterances}
    if len(by_id) != len(utterances):
        raise DirectorInputError('Ambiguous canonical dialogue utterance identities')
    result = []
    for interval in timing:
        row = by_id.get(interval['utterance_id'])
        if not row or not isinstance(row.get('text'), str) or not row['text'] or not row.get('speaker_id'):
            raise DirectorInputError('Story Atom must supply exact dialogue text and speaker for ' + interval['utterance_id'])
        result.append({**interval, 'text': row['text'], 'speaker_id': row['speaker_id']})
    return result


def _locks(task, variant_ids, dialogue, *, thin=False):
    intent = task['TARGET_CLIP']['intent']
    _, variants = _catalog(task)
    identities = set(intent['chr_ids']) | set(intent['offscreen_entity_ids'])
    identities.update(row['speaker_id'] for row in dialogue)
    result = []
    for lock in intent['locks']:
        # Speech clips used to embed the full dialogue_timing array once per
        # lock (often twice) on top of dialogue_verbatim — pure ceiling burn.
        if thin and lock.get('pointer') == '/base_design/dialogue_timing':
            row = {key: lock[key] for key in lock if key != 'reason'}
            result.append(row)
            continue
        row = {**lock, 'value': _pointer(intent, lock['pointer'])}
        if thin:
            row.pop('reason', None)
        result.append(row)
    identities.update(lock['source_id'] for lock in intent['locks'])
    for identity in dict.fromkeys([*intent['required_variant_ids'], *variant_ids]):
        if identity not in variants:
            raise DirectorInputError('Required render lock variant is absent from the canonical catalog: ' + identity)
        entry, variant = variants[identity]
        identities.update([entry['entity_id'], *variant['component_ids']])
        if variant['identity_locks']:
            result.append({'variant_id': identity, 'identity_locks': variant['identity_locks']})
    for source in task['STORY_SLICE'].get('authored_sources', []):
        if source['object_id'] not in identities:
            continue
        for field in source.get('locked', []):
            # The canonical source protocol locks whole fields; body is stored
            # separately. A locked absent field remains absent.
            present = field == 'body' or field in source['fields']
            if thin:
                # Canonical source bodies remain pinned in the Director input.
                # The renderer only needs a lock card; dialogue words are
                # carried separately by dialogue_verbatim.
                result.append({'source_id': source['object_id'], 'field': field,
                    'locked': True, **({} if present else {'absent': True})})
            else:
                result.append({'source_id': source['object_id'], 'field': field,
                    **({'value': source['body'] if field == 'body' else source['fields'][field]}
                       if present else {'absent': True})})
    return result


def _creative_cards(rows):
    """Provider cards keep subject/property; instruction prose stays on the decision."""
    result = []
    for row in rows:
        if isinstance(row, dict) and ('subject_id' in row or 'property' in row):
            result.append({key: row[key] for key in ('subject_id', 'property') if key in row})
        else:
            result.append(row)
    return result


def _fixed(task, direction, variant_ids, *, thin=False):
    intent = task['TARGET_CLIP']['intent']
    look = task['LOOK'].get('snapshot')
    if not isinstance(look, dict) or look.get('snapshot_id') != direction['look_snapshot_id']:
        raise DirectorInputError('Renderer compilation requires the exact approved look snapshot')
    dialogue = _dialogue(task, direction['dialogue_timing'])
    if thin:
        # Video ceilings are 2k/4k — keep medium/grade only. Lighting and camera
        # grammar already live in the opening anchor pixels + creative_direction.
        look_values = {key: look['values'][key] for key in (
            'medium', 'output_color_space', 'grade_intent') if key in look['values']}
    else:
        authored = {key: intent[key] for key in ('narrative_purpose', 'required_start_facts',
            'required_progression', 'required_end_facts', 'constraints', 'offscreen_entity_ids')} | (
            {'negative_constraints': intent['negative_constraints']} if version(intent) else {})
        look_values = look['values']
    return {**({'authored_intent': authored} if not thin else {}),
        **({'dialogue_verbatim': dialogue} if dialogue or not thin else {}),
        'approved_look': look_values, 'render_locks': _locks(task, variant_ids, dialogue, thin=thin)}


def video_renderer_capacity(task: dict) -> dict:
    """Measure immutable content while leaving the director its real allowance."""
    if 'director_renderer_prompt' in task['EXECUTION']:
        from pipeline.directing.director_renderer_prompt import validate_policy
        validate_policy(task['EXECUTION']['director_renderer_prompt'])
        return {'format': 'ms.renderer_prompt_preflight/v2', 'mode': 'director_authored',
            'compiler_appended_characters': 0, 'profiles': [
                {'request_profile_id': option['request_profile_id'],
                 'maximum_characters': get_video_profile(option['request_profile_id']).prompt_max_characters}
                for option in task['EXECUTION']['operation_options']
                if option.get('enabled') and option.get('eligibility') == 'eligible']}
    intent = task['TARGET_CLIP']['intent']
    design = {**intent['base_design'], 'look_snapshot_id': intent['look_snapshot_id']}
    creative = {key: value for key, value in design.items() if key in
        ('start_condition', 'end_condition', 'camera_motion', 'performance', 'transition') and key not in intent['allowed_changes']}
    thin = task['CALL'].get('prompt_release') in SEMANTICS_RELEASES
    count = len(_json({**_fixed(task, design, [], thin=thin), 'creative_direction': creative}))
    options = []
    for option in task['EXECUTION']['operation_options']:
        if not option.get('enabled') or option.get('eligibility') != 'eligible':
            continue
        profile = get_video_profile(option['request_profile_id'])
        if 'operation' not in intent['allowed_changes'] and profile.operation != design['operation']:
            continue
        if not profile.minimum_duration_ms <= design['target_duration_ms'] <= profile.maximum_duration_ms:
            continue
        options.append({'request_profile_id': profile.request_profile_id,
            'immutable_floor_characters': count, 'maximum_characters': profile.prompt_max_characters,
            'remaining_characters_upper_bound': max(0, profile.prompt_max_characters-count),
            'fits_immutable_floor': count <= profile.prompt_max_characters})
    return {'format': 'ms.renderer_prompt_preflight/v1', 'profiles': options}


def preflight_video_renderer(prepared: PreparedVideoDirector) -> dict:
    """Reject impossible immutable floors; final compilation checks all content."""
    result = video_renderer_capacity(json.loads(prepared.assembled.task_json))
    if result.get('mode') == 'director_authored':
        return result
    options = result['profiles']
    if options and not any(row['fits_immutable_floor'] for row in options):
        count = options[0]['immutable_floor_characters']
        raise VideoProfileError('Immutable renderer constraints require at least ' + str(count)
            + ' Unicode characters; eligible profile limits are ' + ', '.join(
                row['request_profile_id'] + '=' + str(row['maximum_characters']) for row in options)
            + '. Source-owner replan or another eligible profile required; no content was dropped.')
    return result


async def compile_video_direction(prepared: PreparedVideoDirector, decision: dict, *,
                                  reference_urls: dict[str, str] | None = None) -> dict:
    decision = await validate_video_direction(prepared, decision)
    task = json.loads(prepared.assembled.task_json)
    semantics = prepared.assembled.prompt_release in SEMANTICS_RELEASES
    selection, direction = decision['selection'], decision['envelope']['result']
    if reference_urls is not None and set(reference_urls) != {
            binding['artifact_id'] for binding in direction['references']}:
        raise DirectorInputError('Renderer URLs must cover exactly the selected original images')
    actual = {image.artifact.artifact_id: image for image in prepared.attachments}
    media = {row['artifact_id']: row for row in task['MEDIA']['artifacts']}
    boards = {row['artifact_id']: row for row in task['BOARDS'].get('manifests', [])}
    entities, variants = _catalog(task)
    references, visual_map, selected_variants = [], [], []
    for index, binding in enumerate(direction['references']):
        image = actual.get(binding['artifact_id'])
        if image is None:
            raise DirectorInputError('Selected renderer input has no full image transport; this route needs another adapter')
        metadata = media[image.artifact.artifact_id]
        board = boards.get(image.artifact.artifact_id)
        references.append({**image.artifact.reference(), 'role': binding['role'],
            'annotation_mode': board['annotation_mode'] if board else 'none',
            'uri': (reference_urls[image.artifact.artifact_id] if reference_urls is not None else
                'data:' + image.artifact.media_type + ';base64,' + base64.b64encode(image.content).decode())})
        if get_video_profile(selection['request_profile_id']).provider == 'higgsfield':
            matches = [row for row in task['CALL'].get('available_video_moments', [])
                if row['decision_id'] in direction['selected_frame_ids']
                and row['artifact_reference']['artifact_id'] == binding['artifact_id']]
            if len(matches) != 1:
                raise DirectorInputError('Higgsfield renderer original must bind one exact selected moment decision')
            references[-1]['entity_id'] = matches[0]['decision_id']
        subjects, identities = _subjects(metadata, binding, entities, variants, thin=semantics)
        selected_variants.extend(identities)
        item = {'input_index': index+1, **provider_visual_binding(selection['request_profile_id'], index, binding['role']),
            'role': binding['role'], 'pictured_subjects': subjects}
        # V2 transfer boundaries belong on the visual input even in thin mode.
        # creative_direction cards are the prose form; they do not replace the
        # per-binding keep/change lists the painter must honor.
        if version(direction):
            item.update({key: binding[key] for key in (
                'preserve', 'allow_change', 'exclude_inheritance') if key in binding})
        if not semantics:
            item.update(reason=binding['reason'], canonical_source_ids=metadata['source_ids'],
                state_ids=metadata.get('state_ids', []))
        if board:
            cells = {cell['cell_id']: cell for cell in board['cells']}
            ordered = []
            for cell_id in board['reading_order']:
                cell = cells[cell_id]
                cell_subjects, identities = _subjects(cell, {}, entities, variants, thin=semantics)
                selected_variants.extend(identities)
                ordered.append({key: cell[key] for key in ('cell_id', 'frame_id', 'chr_ids', 'state_ids', 'bbox')} |
                               {'pictured_subjects': cell_subjects})
            item['board'] = {'annotation_mode': board['annotation_mode'], 'cells_in_reading_order': ordered}
        visual_map.append(item)
    creative = {key: direction[key] for key in (
        'start_condition', 'end_condition', 'camera_motion', 'performance', 'transition')}
    if semantics:
        creative['preserve'] = _creative_cards(direction['preserve'])
        creative['change'] = _creative_cards(direction['change'])
    else:
        creative['preserve'] = direction['preserve']
        creative['change'] = direction['change']
    body = {'visual_input_mode': selection['visual_input_mode'],
        'visual_inputs_in_order': visual_map, 'creative_direction': creative,
        **_fixed(task, direction, selected_variants, thin=semantics)}
    if not semantics:
        # Semantics omits selection.visual_guidance from the provider prompt —
        # it duplicates creative_direction and routinely blows the 4k ceiling.
        body['visual_guidance'] = selection['visual_guidance']
    duration_execution = None
    provider_duration = direction['target_duration_ms']
    if version(direction):
        from pipeline.directing.duration import normalize_duration, profile_durations
        duration_execution = normalize_duration(intent=task['TARGET_CLIP']['intent'],
            target_duration_ms=direction['target_duration_ms'], duration_reason=direction['duration_reason'],
            provider_supported_ms=profile_durations(get_video_profile(selection['request_profile_id'])))
        provider_duration = duration_execution['provider_execution_duration_ms']
        body['negative_constraints'] = direction['negative_constraints']
        body['execution_duration_ms'] = provider_duration
    guidance = selection.get('visual_guidance') if isinstance(selection, dict) else None
    if semantics and isinstance(guidance, str) and guidance.strip():
        # The video director writes the provider prompt after inspecting the
        # accepted frames and the story. Structured fields stay on the decision
        # for validation. Reference images are attached separately, in order.
        projection, prompt = None, guidance.strip()
    else:
        projection, prompt = None, _json(body)
        if 'director_renderer_prompt' in task['EXECUTION']:
            from pipeline.directing.director_renderer_prompt import project_director_prompt
            projection, prompt = project_director_prompt(task, body, input_digest=prepared.input_digest,
                decision=decision, references=references)
        elif 'renderer_projection' in task['EXECUTION']:
            from pipeline.directing.renderer_projection import project_renderer_body
            from pipeline.production.board import digest
            projection, prompt = project_renderer_body(
                task, body, input_digest=prepared.input_digest,
                decision_digest=digest(decision), references=references)
    compiled = compile_video_request(request_profile_id=selection['request_profile_id'], prompt=prompt,
        references=references, selected_frame_ids=direction['selected_frame_ids'],
        target_duration_ms=provider_duration,
        duration_execution=duration_execution,
        expected_artifact_ids=[row['artifact_id'] for row in direction['references']],
        branch_revision=direction['revision'], visual_input_mode=selection['visual_input_mode'],
        renderer_projection=projection)
    if compiled['route_id'] != selection['route_id']:
        raise DirectorInputError('Compiled renderer differs from the exact selected route')
    return compiled
