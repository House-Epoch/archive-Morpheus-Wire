"""Preserve audiovisual semantics while binding duplicated binary transport to pixels."""
from __future__ import annotations

import base64
import hashlib
from copy import deepcopy

from pipeline.directing.av_profiles import AVAuditError
from pipeline.production.board import canonical

COMPILED_MAX_BYTES = 32_000_000
CONTEXT_FORMAT = 'ms.operator_av_semantic_context/v1'
_REFERENCE_KEYS = ('artifact_id', 'sha256', 'media_type', 'durable_uri')


def compiled_context(compiled: dict, original_reference: dict, image_references: list[dict]) -> dict:
    """No text is shortened. Only exact image URI fields become owned bindings."""
    if compiled.get('format') not in {'ms.compiled-video/2.0.0', 'ms.compiled-video/3.0.0', 'ms.compiled-video/4.0.0', 'ms.compiled-video/5.0.0'}:
        raise AVAuditError('Audiovisual context requires a supported immutable compiled video request')
    if len(canonical(compiled)) > COMPILED_MAX_BYTES:
        raise AVAuditError('Original compiled request exceeds the explicit 32 MB audit resource bound')
    projected = deepcopy(compiled)
    refs = compiled['references']
    replacements = []
    bindings = []
    for index, ref in enumerate(refs):
        reference = {key: ref[key] for key in _REFERENCE_KEYS}
        if reference not in image_references:
            raise AVAuditError('Compiled visual input is absent from the complete audit image bindings')
        uri = ref.get('uri')
        prefix = 'data:'+reference['media_type']+';base64,'
        if not isinstance(uri, str) or not uri.startswith(prefix):
            raise AVAuditError('Compiled audit image transport must contain exact original image bytes')
        try:
            raw = base64.b64decode(uri[len(prefix):], validate=True)
        except ValueError as exc:
            raise AVAuditError('Compiled image encoding is invalid') from exc
        if len(raw) > 7_000_000 or hashlib.sha256(raw).hexdigest() != reference['sha256']:
            raise AVAuditError('Compiled image encoding differs from its exact original artifact hash')
        binding = {'format': 'ms.av_original_image_binding/v1', 'image_index': image_references.index(reference)+1,
            'reference': reference, 'original_uri_sha256': hashlib.sha256(uri.encode()).hexdigest()}
        bindings.append(binding)
        projected['references'][index]['uri'] = deepcopy(binding)
        replacements.append(['references', index, 'uri'])

    payload_path = ['payload', 'input'] if compiled['profile']['provider'] == 'replicate' else ['payload']
    payload = projected['payload']['input'] if len(payload_path) == 2 else projected['payload']
    original_payload = compiled['payload']['input'] if len(payload_path) == 2 else compiled['payload']
    field = compiled['profile']['api_field']
    if field == 'image':
        slots = [('image', 0)]
    elif field == 'image+last_frame_image':
        slots = [('image', 0), ('last_frame_image', 1)]
    elif field == 'reference_images':
        slots = [('reference_images', index) for index in range(len(refs))]
        if len(original_payload.get('reference_images', [])) != len(refs):
            raise AVAuditError('Compiled provider image count differs from the original bindings')
    else:
        raise AVAuditError('Compiled audit requires a verified image-input projection adapter')
    for name, index in slots:
        actual = original_payload[name][index] if name == 'reference_images' else original_payload[name]
        url_wrapped = isinstance(actual, dict)
        if (actual.get('url') if url_wrapped else actual) != refs[index]['uri']:
            raise AVAuditError('Provider image slot differs from its ordered original compiled reference')
        replacement = {**actual, 'url': deepcopy(bindings[index])} if url_wrapped else deepcopy(bindings[index])
        if name == 'reference_images':
            payload[name][index] = replacement
        else:
            payload[name] = replacement
        replacements.append([*payload_path, name, *([index] if name == 'reference_images' else []), *(['url'] if url_wrapped else [])])
    return {'format': 'ms.operator_av_compiled_projection/v1', 'original_reference': original_reference,
        'projection': 'exact_binary_image_slots_to_hash_bound_pixels', 'replaced_paths': replacements,
        'compiled_fields': projected}
