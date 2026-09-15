"""Finite video renderer profiles and lossless, side-effect-free compilation.

This catalog is evidence, not spend authority. Runtime eligibility requires the
caller's account, tariff and canary evidence. No arbitrary endpoint, settings,
fallback, input cropping or second provider submission exists in this module.
See docs/01-architecture/MS Video Renderer Profiles.md.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlparse

_QUALITY_PROFILES = {'xai_i2v_1080p_native_v3', 'xai_r2v_720p_native_v3'}
# Product lock 2026-09-14: default / automatic_clear clip generation is 480p
# for every live provider. Higher tiers stay catalogued for explicit auth only.
DEFAULT_PRODUCTION_RESOLUTION = '480p'
HIGHER_RESOLUTION_PROFILES = frozenset(_QUALITY_PROFILES)
_HIGHER_RESOLUTION_REASON = 'higher_resolution_requires_explicit_authorization'
SEEDANCE_ADAPTIVE_PROFILE = 'seedance_i2v_adaptive_480p_v3'
_RETIRED_PROFILES = {'seedance_i2v_v2': 'opening_frame_requires_adaptive_aspect_ratio'}


#: Recoverable director-emit classes. A tagged condition is something the
#: authoring agent can fix by re-deciding against the selected profile's
#: declared contract; everything else stays a terminal park. The tag exists so
#: the automatic_clear repair walk never has to match on message prose.
RENDERER_PROMPT_OVERFLOW = 'renderer_prompt_overflow'
REFERENCE_SLOT_CONTRACT = 'reference_slot_contract'
DURATION_PROFILE_CONTRACT = 'duration_profile_contract'
REPAIR_CLASSES = (RENDERER_PROMPT_OVERFLOW, REFERENCE_SLOT_CONTRACT, DURATION_PROFILE_CONTRACT)


class VideoProfileError(ValueError):
    """A selected request cannot execute without an explicit input correction."""

    def __init__(self, *args, repair_class: str | None = None):
        super().__init__(*args)
        if repair_class is not None and repair_class not in REPAIR_CLASSES:
            raise ValueError('Unknown renderer repair class: ' + str(repair_class))
        self.repair_class = repair_class


@dataclass(frozen=True)
class VideoRouteProfile:
    route_id: str
    request_profile_id: str
    provider: str
    model: str
    operation: str
    endpoint: str
    api_field: str
    roles: tuple[str, ...]
    maximum_inputs: int
    minimum_duration_ms: int
    maximum_duration_ms: int
    resolution: str
    aspect_ratio: str
    audio_behavior: str
    prompt_max_characters: int
    visual_modes: tuple[str, ...]
    evidence_url: str
    exclusion_reasons: tuple[str, ...] = ()


_XAI_DOCS = 'https://docs.x.ai/developers/model-capabilities/video/'
_SEEDANCE_DOCS = 'https://replicate.com/bytedance/seedance-2.5/api/schema'
_SEEDANCE_SCHEMA_SHA256 = 'fb6db78b297b61a8871f10117b687b418271d43bee3b59b4b6756522a399f4db'
_REF_ROLES = ('identity', 'state', 'place', 'look', 'previous_frame', 'action_beat', 'storyboard')
_PROFILES = (
    VideoRouteProfile('seedance.image_to_video.adaptive.480p.v3', SEEDANCE_ADAPTIVE_PROFILE, 'replicate',
        'bytedance/seedance-2.5', 'image_to_video', '/models/bytedance/seedance-2.5/predictions',
        'image', ('opening_anchor',), 1, 4000, 30000, '480p', 'adaptive', 'native', 2000,
        ('single_frame',), _SEEDANCE_DOCS),
    VideoRouteProfile('xai.image_to_video.v2', 'xai_i2v_480p_native_v2', 'xai',
        'grok-imagine-video-1.5', 'image_to_video', '/videos/generations', 'image',
        ('opening_anchor',), 1, 1000, 15000, '480p', 'inherit', 'native', 4096,
        ('single_frame',), _XAI_DOCS + 'image-to-video'),
    VideoRouteProfile('xai.reference_to_video.v2', 'xai_r2v_480p_native_v2', 'xai',
        'grok-imagine-video-1.5', 'reference_to_video', '/videos/generations', 'reference_images',
        _REF_ROLES, 7, 1000, 15000, '480p', '16:9', 'native', 4096,
        ('reference_set', 'storyboard'), _XAI_DOCS + 'reference-to-video'),
    VideoRouteProfile('xai.image_to_video.1080p.v3', 'xai_i2v_1080p_native_v3', 'xai',
        'grok-imagine-video-1.5', 'image_to_video', '/videos/generations', 'image',
        ('opening_anchor',), 1, 1000, 15000, '1080p', 'inherit', 'native', 4096,
        ('single_frame',), _XAI_DOCS + 'image-to-video'),
    VideoRouteProfile('xai.reference_to_video.720p.v3', 'xai_r2v_720p_native_v3', 'xai',
        'grok-imagine-video-1.5', 'reference_to_video', '/videos/generations', 'reference_images',
        _REF_ROLES, 7, 1000, 15000, '720p', '16:9', 'native', 4096,
        ('reference_set', 'storyboard'), _XAI_DOCS + 'reference-to-video'),
    VideoRouteProfile('xai.edit_video.v2', 'xai_edit_inherit_v2', 'xai',
        'grok-imagine-video', 'edit_video', '/videos/edits', 'video', ('previous_clip',),
        1, 1, 8700, 'inherit_capped_720p', 'inherit', 'route_specific', 4096,
        ('video_source',), _XAI_DOCS + 'editing',
        ('exact_source_audio_and_finishing_contract_unverified',)),
    VideoRouteProfile('xai.extend.v2', 'xai_extend_inherit_v2', 'xai',
        'grok-imagine-video', 'extend', '/videos/extensions', 'video', ('previous_clip',),
        1, 4000, 25000, 'inherit_capped_720p', 'inherit', 'route_specific', 4096,
        ('video_source',), _XAI_DOCS + 'extension',
        ('source_limits_and_legacy_dialogue_timeline_mapping_unverified',
         'exact_source_audio_and_finishing_contract_unverified')),
    *(VideoRouteProfile(f'seedance.{operation}.v2', f'seedance_{slug}_v2', 'replicate',
        'bytedance/seedance-2.5', operation,
        '/models/bytedance/seedance-2.5/predictions', api_field, roles,
        maximum, 4000, 30000, '480p', aspect, 'native', 2000, modes, _SEEDANCE_DOCS)
      for operation, slug, api_field, roles, maximum, modes, aspect in (
        ('image_to_video', 'i2v', 'image', ('opening_anchor',), 1, ('single_frame',), '16:9'),
        ('temporal_anchors', 'anchors', 'image+last_frame_image', ('opening_anchor', 'closing_anchor'), 2, ('reference_set',), 'adaptive'),
        ('reference_to_video', 'references', 'reference_images', _REF_ROLES, 30, ('reference_set', 'storyboard'), '16:9'),
      )),
    *(VideoRouteProfile(f'seedance.{operation}.v2', f'seedance_{slug}_v2', 'replicate',
        'bytedance/seedance-2.5', operation,
        '/models/bytedance/seedance-2.5/predictions', 'reference_videos', ('previous_clip',),
        10, 4000, 30000, '480p', 'adaptive', 'route_specific', 2000,
        ('video_source',), _SEEDANCE_DOCS,
        ('exact_source_audio_edit_and_extension_timeline_contract_unverified',))
      for operation, slug in (
        ('edit_video', 'edit'), ('extend', 'extend'),
      )),
)


def get_video_profile(request_profile_id: str) -> VideoRouteProfile:
    for profile in _PROFILES:
        if profile.request_profile_id == request_profile_id:
            return profile
    raise VideoProfileError(f'Unknown renderer request profile: {request_profile_id}')


def provider_visual_binding(request_profile_id: str, index: int, role: str) -> dict:
    """Exact zero-based input slot and only provider-documented image aliases."""
    profile = get_video_profile(request_profile_id)
    if type(index) is not int or not 0 <= index < profile.maximum_inputs or role not in profile.roles:
        raise VideoProfileError('Reference index or role differs from its selected provider slot',
            repair_class=REFERENCE_SLOT_CONTRACT)
    if profile.operation == 'temporal_anchors':
        if role != ('opening_anchor', 'closing_anchor')[index]:
            raise VideoProfileError('Temporal anchors must contain the opening image then the closing image',
                repair_class=REFERENCE_SLOT_CONTRACT)
        field = ('image', 'last_frame_image')[index]
    elif profile.api_field == 'image':
        field = 'image'
    elif profile.api_field == 'reference_images':
        field = f'reference_images[{index}]'
    else:
        raise VideoProfileError('Selected profile has no installed image input mapping')
    return {'provider_input_path': ('input.' if profile.provider == 'replicate' else '') + field,
        **({'provider_alias': f'[Image{index + 1}]'} if profile.provider == 'replicate' and profile.api_field == 'reference_images' else {})}


def video_payload_input(request: Mapping[str, Any]) -> dict:
    return request['payload']['input'] if request['profile']['provider'] == 'replicate' else request['payload']


def video_operation_options(*, evidence: Mapping[str, Mapping[str, Any]] | None = None) -> list[dict]:
    """Expose all researched routes, keeping missing runtime evidence ineligible.

    ``evidence`` must come from the execution service's durable account/budget
    records, never the director's output. A profile canary proves transport;
    annotated storyboard quality is a separate required evaluation.
    """
    options = []
    for profile in _PROFILES:
        fact = dict((evidence or {}).get(profile.request_profile_id, {}))
        reasons = list(profile.exclusion_reasons)
        if profile.request_profile_id in _RETIRED_PROFILES:
            reasons.append(_RETIRED_PROFILES[profile.request_profile_id])
        if (profile.request_profile_id in HIGHER_RESOLUTION_PROFILES
                and fact.get('explicit_resolution_authorized') is not True):
            reasons.append(_HIGHER_RESOLUTION_REASON)
        for name in ('account_access', 'budget_authorized', 'transport_canary_passed'):
            if fact.get(name) is not True:
                reasons.append(f'{name}_unverified')
        if profile.provider == 'replicate' and fact.get('schema_sha256') != _SEEDANCE_SCHEMA_SHA256:
            reasons.append('provider_schema_revision_unverified')
        if not fact.get('tariff_revision'):
            reasons.append('tariff_revision_unknown')
        if not fact.get('capability_revision'):
            reasons.append('capability_revision_unknown')
        capability = {
            'schema_version': '1.0.0',
            'capability_revision': fact.get('capability_revision') or 'video_profiles_unverified_v2',
            'provider_id': profile.provider, 'model_id': profile.model,
            'operation': profile.operation,
            'max_input_images': 0 if profile.api_field in ('video', 'reference_videos') else profile.maximum_inputs,
            'supports_temporal_anchors': profile.operation == 'temporal_anchors',
            'first_frame_conditioning': profile.operation in ('image_to_video', 'temporal_anchors'),
            'min_output_duration_ms': profile.minimum_duration_ms,
            'max_output_duration_ms': profile.maximum_duration_ms,
            'allowed_resolutions': [] if profile.resolution == 'unknown' else [profile.resolution],
            'allowed_aspect_ratios': [] if profile.aspect_ratio == 'unknown' else [profile.aspect_ratio],
            'audio_behavior': profile.audio_behavior,
            'idempotency': 'unknown', 'reconciliation': 'request_id',
            'tariff_revision': fact.get('tariff_revision') or 'unknown',
            'canary_status': 'passed' if fact.get('transport_canary_passed') is True else 'unverified',
            'evidence_url': profile.evidence_url, 'checked_at': '2026-09-05T00:00:00Z',
        }
        options.append({
            'route_id': profile.route_id, 'request_profile_id': profile.request_profile_id,
            'capability': capability, 'enabled': not reasons,
            'eligibility': 'eligible' if not reasons else 'ineligible', 'exclusion_reasons': reasons,
            'permitted_visual_modes': list(profile.visual_modes), 'annotated_board_allowed': False,
            'input_slots': ([{'api_field': field, 'media_type': 'image', 'roles': [role],
                'min_count': 1, 'max_count': 1, 'max_bytes': None, 'max_duration_ms': None,
                'allowed_combinations': ['image', 'last_frame_image']}
                for field, role in zip(('image', 'last_frame_image'), profile.roles, strict=True)]
                if profile.operation == 'temporal_anchors' else [{'api_field': profile.api_field, 'media_type': 'video' if 'video' in profile.api_field and profile.api_field != 'reference_images' else 'image',
                'roles': list(profile.roles), 'min_count': 1, 'max_count': profile.maximum_inputs,
                'max_bytes': None, 'max_duration_ms': 8700 if profile.operation == 'edit_video' else None,
                'allowed_combinations': [profile.api_field]}]),
            'output_contract': {'resolution': profile.resolution, 'aspect_ratio': profile.aspect_ratio,
                'fps': '24/1' if profile.request_profile_id in _QUALITY_PROFILES | {SEEDANCE_ADAPTIVE_PROFILE} else None,
                'returned_timeline': 'source_plus_extension' if profile.operation == 'extend' else 'new_clip'},
            'timing_profile': {'id': profile.request_profile_id + '.timing',
                'duration_unit': 'milliseconds', 'requires_explicit_delivery_range': profile.operation == 'extend'},
            'prompt_contract': {'length_unit': 'unicode_characters', 'maximum': profile.prompt_max_characters,
                'maximum_source': 'application_transport_bound',
                'alias_pattern': '[Image{index}]' if profile.api_field == 'reference_images' and profile.provider == 'replicate' else None,
                'alias_index_base': 1 if profile.api_field == 'reference_images' and profile.provider == 'replicate' else None,
                'annotated_board_evaluation': 'unverified'},
            'audio_plan': {'behavior': profile.audio_behavior, 'automatic_fallback': False},
            'budget_assessment': fact,
            'evidence': {'official_schema': profile.evidence_url, 'transport_canary': capability['canary_status'],
                'media_quality': 'unverified', 'adapter_revision': 'ms.video-adapter/2.0.0',
                **({'official_schema_sha256': _SEEDANCE_SCHEMA_SHA256, 'provider_model_version': 'mutable_official_named_endpoint'}
                    if profile.provider == 'replicate' else {})},
            'preference': {
                'preferred_resolution': DEFAULT_PRODUCTION_RESOLUTION,
                'preferred_for': (
                    'default automatic_clear production (480p cost lock)'
                    if profile.resolution == DEFAULT_PRODUCTION_RESOLUTION
                    else 'explicit higher-resolution authorization only'
                    if profile.request_profile_id in HIGHER_RESOLUTION_PROFILES
                    else 'eligible original animation or people-free shots'
                    if profile.provider == 'replicate' else ''),
                'overrides_eligibility': False},
        })
    return options



def default_production_eligible_profiles(
        options: Sequence[Mapping[str, Any]] | None = None,
        *, evidence: Mapping[str, Mapping[str, Any]] | None = None) -> list[str]:
    """Eligible request profiles for default 480p automatic_clear selection."""
    rows = list(options) if options is not None else video_operation_options(evidence=evidence)
    return [row['request_profile_id'] for row in rows
            if row.get('enabled') and row.get('eligibility') == 'eligible'
            and row.get('output_contract', {}).get('resolution') == DEFAULT_PRODUCTION_RESOLUTION]



def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def compile_video_request(
    *, request_profile_id: str, prompt: str,
    references: Sequence[Mapping[str, Any]], selected_frame_ids: Sequence[str],
    target_duration_ms: int, expected_artifact_ids: Sequence[str],
    branch_revision: Mapping[str, Any], visual_input_mode: str,
    source_duration_ms: int | None = None, delivered_start_ms: int = 0,
    delivered_end_ms: int | None = None, include_output_timing_policy: bool = True,
    include_output_geometry_policy: bool = True, renderer_projection: dict | None = None,
    duration_execution: dict | None = None,
) -> dict:
    """Compile exact already-hydrated inputs. Does not authorize or submit.

    URLs must identify bytes whose cloud artifact/hash the preparation service
    verified. Their complete ordered identities and roles become digest inputs.
    Text is accepted whole or rejected; it is never shortened or put in pixels.
    """
    profile = get_video_profile(request_profile_id)
    if profile.exclusion_reasons:
        raise VideoProfileError('; '.join(profile.exclusion_reasons))
    if not isinstance(prompt, str) or not prompt.strip():
        raise VideoProfileError('Renderer prompt must be nonempty text')
    if len(prompt) > profile.prompt_max_characters:
        raise VideoProfileError(f'Prompt has {len(prompt)} Unicode characters; profile permits {profile.prompt_max_characters}. Authorized rewrite required; no content was dropped.',
            repair_class=RENDERER_PROMPT_OVERFLOW)
    if visual_input_mode not in profile.visual_modes:
        raise VideoProfileError('Visual input mode does not match selected profile')
    if not selected_frame_ids or len(set(selected_frame_ids)) != len(selected_frame_ids):
        raise VideoProfileError('Every clip requires distinct selected accepted frame IDs')
    if not branch_revision or not branch_revision.get('branch_id'):
        raise VideoProfileError('Renderer request requires its pinned branch revision')
    if isinstance(target_duration_ms, bool) or not isinstance(target_duration_ms, int):
        raise VideoProfileError('Duration must be integer milliseconds', repair_class=DURATION_PROFILE_CONTRACT)
    if not profile.minimum_duration_ms <= target_duration_ms <= profile.maximum_duration_ms or target_duration_ms % 1000:
        raise VideoProfileError('Duration is outside the exact profile range or whole-second increment; no implicit clamp or trim',
            repair_class=DURATION_PROFILE_CONTRACT)
    refs = [dict(ref) for ref in references]
    if not 1 <= len(refs) <= profile.maximum_inputs:
        raise VideoProfileError('Complete reference list exceeds selected profile input slots',
            repair_class=REFERENCE_SLOT_CONTRACT)
    if profile.operation == 'temporal_anchors' and [ref.get('role') for ref in refs] != ['opening_anchor', 'closing_anchor']:
        raise VideoProfileError('Temporal anchors require exactly the opening image then the closing image',
            repair_class=REFERENCE_SLOT_CONTRACT)
    actual_ids = [ref.get('artifact_id') for ref in refs]
    if actual_ids != list(expected_artifact_ids) or len(set(actual_ids)) != len(actual_ids):
        raise VideoProfileError('Reference order or complete selection differs from the direction')
    if renderer_projection is not None:
        from pipeline.directing.renderer_projection import projection_prompt
        if prompt != projection_prompt(renderer_projection):
            raise VideoProfileError('Renderer prompt differs from its exact canonical projection')
        from pipeline.directing.director_renderer_prompt import FORMAT
        if renderer_projection.get('format') == FORMAT:
            selection = renderer_projection['director_decision']['selection']
            if (selection['request_profile_id'] != request_profile_id or selection['route_id'] != profile.route_id):
                raise VideoProfileError('Complete director prompt belongs to another provider profile')
        provenance = renderer_projection['provenance']
        if (provenance['revision_stamp'] != branch_revision
                or provenance['reference_artifacts'] != [{key: value for key, value in ref.items() if key != 'uri'} for ref in refs]
                or renderer_projection['semantic_body']['visual_input_mode'] != visual_input_mode):
            raise VideoProfileError('Renderer projection differs from exact selected inputs or revision')
        for index, (binding, reference) in enumerate(zip(renderer_projection['canonical_inputs'], refs, strict=True)):
            if binding['role'] != reference['role'] or any(
                    binding.get(key) != value for key, value in
                    provider_visual_binding(request_profile_id, index, reference['role']).items()):
                raise VideoProfileError('Renderer projection changed an exact provider input role or slot',
                    repair_class=REFERENCE_SLOT_CONTRACT)
    for ref in refs:
        if ref.get('role') not in profile.roles:
            raise VideoProfileError(f'Role {ref.get("role")} is not supported by selected input slot',
                repair_class=REFERENCE_SLOT_CONTRACT)
        if not re.fullmatch(r'[a-f0-9]{64}', str(ref.get('sha256', ''))):
            raise VideoProfileError('Every provider input requires its verified cloud SHA-256')
        if ref.get('media_type') not in ('image/png', 'image/jpeg', 'image/webp'):
            raise VideoProfileError('Profile accepts verified PNG/JPEG/WebP images only')
        uri = str(ref.get('uri', ''))
        parsed = urlparse(uri)
        if not (parsed.scheme == 'https' and parsed.hostname and not parsed.username
                or uri.startswith(f'data:{ref["media_type"]};base64,')):
            raise VideoProfileError('Input must be a verified HTTPS asset or exact image data URI')
        if uri.startswith('data:'):
            try:
                pixels = base64.b64decode(uri.split(',', 1)[1], validate=True)
            except ValueError:
                raise VideoProfileError('Provider image data URI is malformed') from None
            if hashlib.sha256(pixels).hexdigest() != ref['sha256']:
                raise VideoProfileError('Provider image bytes differ from the selected cloud SHA-256')
        if ref.get('annotation_mode', 'none') != 'none':
            raise VideoProfileError('Annotated provider boards have no passed profile evaluation')
        if profile.operation == 'image_to_video' and ref.get('role') == 'storyboard':
            raise VideoProfileError('An opening anchor must be a clean accepted frame',
                repair_class=REFERENCE_SLOT_CONTRACT)
    if source_duration_ms is not None:
        raise VideoProfileError('Selected profile has no source-video input')
    end_ms = target_duration_ms if delivered_end_ms is None else delivered_end_ms
    if delivered_start_ms != 0 or end_ms != target_duration_ms:
        raise VideoProfileError('Generation profile delivers its full range; derived trims require their own durable plan')
    payload: dict[str, Any] = {'prompt': prompt,
        'duration': target_duration_ms // 1000, 'resolution': profile.resolution}
    if profile.provider == 'xai':
        payload['model'] = profile.model
    else:
        payload.update(generate_audio=True, watermark=False, output_format='mp4')
    if profile.aspect_ratio != 'inherit':
        payload['aspect_ratio'] = profile.aspect_ratio
    if profile.api_field == 'image':
        payload['image'] = {'url': refs[0]['uri']} if profile.provider == 'xai' else refs[0]['uri']
    elif profile.api_field == 'reference_images':
        payload['reference_images'] = [{'url': ref['uri']} if profile.provider == 'xai' else ref['uri'] for ref in refs]
    elif profile.operation == 'temporal_anchors':
        payload.update(image=refs[0]['uri'], last_frame_image=refs[1]['uri'])
    else:
        raise VideoProfileError('No verified compiler for selected API field')
    request = {'format': 'ms.compiled-video/3.0.0' if renderer_projection is not None else 'ms.compiled-video/2.0.0', 'route_id': profile.route_id,
        'request_profile_id': profile.request_profile_id, 'endpoint': profile.endpoint,
        'profile': asdict(profile), 'payload': {'input': payload} if profile.provider == 'replicate' else payload, 'references': refs,
        'selected_frame_ids': list(selected_frame_ids), 'branch_revision': dict(branch_revision),
        'visual_input_mode': visual_input_mode,
        'timing': {'target_duration_ms': target_duration_ms, 'source_duration_ms': source_duration_ms,
            'generated_duration_ms': target_duration_ms, 'returned_duration_ms': target_duration_ms,
            'delivered_start_ms': delivered_start_ms, 'delivered_end_ms': end_ms},
        **({'schema_sha256': _SEEDANCE_SCHEMA_SHA256} if profile.provider == 'replicate' else {})}
    if renderer_projection is not None:
        request['renderer_projection'] = renderer_projection
        if renderer_projection.get('format') == 'ms.director_renderer_bindings/v1':
            request['format'] = 'ms.compiled-video/4.0.0'
    quality_profile = profile.request_profile_id in _QUALITY_PROFILES
    adaptive_profile = profile.request_profile_id == SEEDANCE_ADAPTIVE_PROFILE
    if adaptive_profile:
        if not include_output_timing_policy or not include_output_geometry_policy:
            raise VideoProfileError('Adaptive profile requires its complete timing, geometry and billing contract')
        request['output_timing_policy'] = {'policy_id': 'seedance_24fps_aac_operator_bound_v1',
            'minimum_returned_duration_ms': target_duration_ms,
            'maximum_returned_duration_ms': target_duration_ms+64,
            'minimum_motion_duration_ms': target_duration_ms,
            'maximum_motion_duration_ms': target_duration_ms+42,
            'delivery': 'entire_measured_output',
            'evidence': 'explicit_operator_acceptance_bound_not_provider_guarantee_20260906'}
        request['output_quality_policy'] = {'minimum_short_edge_pixels': 480,
            'frame_rate': '24/1', 'requires_audio_stream': True, 'requires_track_timing': True,
            'on_mismatch': 'retain_settle_and_require_operator_review'}
        request['output_geometry_policy'] = _seedance_geometry(refs)
        request['billing_quantity_policy'] = {'policy_id': 'replicate_seedance_named_output_seconds_v1',
            'metric_path': 'metrics.video_output_duration_seconds',
            'model_variant': 'non_video_in', 'resolution_target': '480p',
            'meter': 'generated_ms', 'metric_to_meter_multiplier': 1000,
            'maximum_metric_quantity': target_duration_ms // 1000,
            'reservation_uses_full_media_upper_bound': True,
            'basis': 'replicate_public_billingConfig_current_tiers_20260906',
            'billing_config_sha256': '4d0df17803a6ba52ab467569b6c63ace20282c7baf1e7aa119ec8dac5e19d869',
            'media_duration_is_billing_quantity': False}
    if quality_profile and not include_output_timing_policy:
        raise VideoProfileError('Quality profiles require their explicit measured output timing bound')
    if include_output_timing_policy and (quality_profile or profile.request_profile_id in {'xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2'}):
        request['output_timing_policy'] = {'policy_id': 'xai_24fps_full_output_v1',
            'minimum_returned_duration_ms': target_duration_ms,
            'maximum_returned_duration_ms': target_duration_ms+42,
            'delivery': 'entire_measured_output',
            'evidence': 'operator_quality_canary_bound_20260905' if quality_profile else 'ms_real_wallet_canary_20260905'}
    if quality_profile:
        # These are explicit acceptance requirements for a new finite profile,
        # not claims that every provider response is guaranteed to meet them.
        request['output_quality_policy'] = {'minimum_short_edge_pixels': int(profile.resolution[:-1]),
            'frame_rate': '24/1', 'requires_audio_stream': True,
            'on_mismatch': 'retain_settle_and_require_operator_review'}
        if include_output_geometry_policy:
            request['output_geometry_policy'] = _output_geometry(profile, refs)
    if duration_execution is not None:
        from pipeline.directing.duration import validate_duration_execution
        validate_duration_execution(duration_execution, profile)
        if target_duration_ms != duration_execution['provider_execution_duration_ms']:
            raise VideoProfileError('Provider request duration differs from normalized authority')
        request['format'] = 'ms.compiled-video/5.0.0'
        request['duration_execution'] = duration_execution
    request = json.loads(_canonical(request))
    request['request_digest'] = hashlib.sha256(_canonical(request).encode('utf-8')).hexdigest()
    return request


def validate_compiled_video_request(request: Mapping[str, Any], *, for_submission=False) -> dict:
    """Recompile at dispatch, rejecting modified profile, payload and provenance."""
    try:
        timing = request['timing']
        compiled = compile_video_request(request_profile_id=request['request_profile_id'],
            prompt=video_payload_input(request)['prompt'], references=request['references'],
            selected_frame_ids=request['selected_frame_ids'], target_duration_ms=timing['target_duration_ms'],
            expected_artifact_ids=[ref['artifact_id'] for ref in request['references']],
            branch_revision=request['branch_revision'], visual_input_mode=request['visual_input_mode'],
            source_duration_ms=timing['source_duration_ms'], delivered_start_ms=timing['delivered_start_ms'],
            delivered_end_ms=timing['delivered_end_ms'], include_output_timing_policy='output_timing_policy' in request,
            include_output_geometry_policy='output_geometry_policy' in request,
            renderer_projection=request.get('renderer_projection'),
            duration_execution=request.get('duration_execution'))
    except (KeyError, TypeError) as exc:
        raise VideoProfileError('Malformed compiled renderer request') from exc
    if _canonical(compiled) != _canonical(request):
        raise VideoProfileError('Compiled renderer request or digest was modified')
    if for_submission and request['request_profile_id'] in _RETIRED_PROFILES:
        raise VideoProfileError('Retired renderer profile is recovery-only: ' + _RETIRED_PROFILES[request['request_profile_id']])
    if for_submission and request['request_profile_id'] in _QUALITY_PROFILES and 'output_geometry_policy' not in request:
        raise VideoProfileError('Quality submissions require the source-bound geometry and full-decode contract; old requests are recovery-only')
    return compiled


def _seedance_geometry(refs: list[dict]) -> dict:
    from pipeline.directing.media import _dimensions

    ref = refs[0]
    if not ref['uri'].startswith('data:'):
        raise VideoProfileError('Adaptive geometry requires exact hydrated opening-image bytes')
    width, height = _dimensions(base64.b64decode(ref['uri'].split(',', 1)[1], validate=True), ref['media_type'], 40_000_000)
    # This finite candidate is a local requirement for the authorized wide
    # canary. The upstream 2.5 docs do not publish an exact output raster map.
    if not 1.7 <= width / height <= 1.85:
        raise VideoProfileError('Adaptive 480p candidate currently requires a wide 16:9 source')
    return {'policy_id': 'seedance_adaptive_wide_operator_candidate_v1',
        'source_artifact_id': ref['artifact_id'], 'source_sha256': ref['sha256'],
        'source_width': width, 'source_height': height,
        'expected_width': 864, 'expected_height': 480,
        'max_axis_error_pixels': 0, 'alignment_pixels': 1,
        'basis': 'provisional_operator_raster_requirement_not_provider_guarantee',
        'full_stream_decode_required': True}


def _output_geometry(profile: VideoRouteProfile, refs: list[dict]) -> dict:
    if profile.operation == 'reference_to_video':
        return {'policy_id': 'xai_fixed_720p_16x9_v1', 'expected_width': 1280,
            'expected_height': 720, 'max_axis_error_pixels': 0, 'alignment_pixels': 1,
            'full_stream_decode_required': True}
    from pipeline.directing.media import _dimensions

    ref = refs[0]
    if not ref['uri'].startswith('data:'):
        raise VideoProfileError('Source-bound quality geometry requires exact hydrated image bytes')
    width, height = _dimensions(base64.b64decode(ref['uri'].split(',', 1)[1], validate=True), ref['media_type'], 40_000_000)
    # An explicit local acceptance bound, not a provider-wide rounding promise.
    # The real 1376x768 source returned 1920x1088 (ideal 1935x1080).
    return {'policy_id': 'xai_inherited_1080p_operator_bound_v1',
        'source_artifact_id': ref['artifact_id'], 'source_sha256': ref['sha256'],
        'source_width': width, 'source_height': height,
        'expected_width': round(width * 1080 / min(width, height)),
        'expected_height': round(height * 1080 / min(width, height)),
        'max_axis_error_pixels': 16, 'alignment_pixels': 16,
        'allowed_unaligned_axis_pixels': [1080],
        'basis': 'operator_acceptance_bound_20260905_not_provider_guarantee',
        'full_stream_decode_required': True}


def measured_video_timing(request: Mapping[str, Any], duration_ms: int) -> dict:
    """Bind delivery to the entire measured clip within its declared bounds."""
    timing = dict(request['timing'])
    policy = request.get('output_timing_policy')
    low = policy['minimum_returned_duration_ms'] if policy else timing['returned_duration_ms']
    high = policy['maximum_returned_duration_ms'] if policy else timing['returned_duration_ms']
    if type(duration_ms) is not int or not low <= duration_ms <= high:
        raise VideoProfileError('Measured video duration exceeds the explicit output timing policy')
    if policy:
        timing.update(returned_duration_ms=duration_ms, generated_duration_ms=duration_ms,
            delivered_end_ms=duration_ms)
    return timing


def video_quality_warnings(request: Mapping[str, Any], measured: Mapping[str, Any]) -> list[dict]:
    """A paid high-resolution result cannot silently become a lower-quality take."""
    policy = request.get('output_quality_policy')
    if not policy:
        return []
    warnings = []
    if min(measured.get('width', 0), measured.get('height', 0)) < policy['minimum_short_edge_pixels']:
        warnings.append({'code': 'provider_output_resolution_below_profile',
            'width': measured.get('width'), 'height': measured.get('height'), 'policy': dict(policy)})
    if measured.get('frame_rate') != policy['frame_rate']:
        warnings.append({'code': 'provider_output_frame_rate_outside_profile',
            'actual_frame_rate': measured.get('frame_rate'), 'required_frame_rate': policy['frame_rate']})
    if policy['requires_audio_stream'] and measured.get('has_audio_stream') is not True:
        warnings.append({'code': 'provider_output_audio_stream_missing'})
    if policy.get('requires_track_timing'):
        timing = request['output_timing_policy']
        motion, audio = measured.get('motion_duration_ms'), measured.get('audio_duration_ms')
        if (type(motion) is not int or not timing['minimum_motion_duration_ms'] <= motion <= timing['maximum_motion_duration_ms']
                or type(audio) is not int or not timing['minimum_returned_duration_ms'] <= audio <= timing['maximum_returned_duration_ms']
                or measured.get('audio_stream_count') != 1):
            warnings.append({'code': 'provider_output_track_timing_outside_profile',
                'motion_duration_ms': motion, 'audio_duration_ms': audio,
                'audio_stream_count': measured.get('audio_stream_count'), 'policy': dict(timing)})
    geometry = request.get('output_geometry_policy')
    if geometry:
        width, height = measured.get('width', 0), measured.get('height', 0)
        if (abs(width-geometry['expected_width']) > geometry['max_axis_error_pixels']
                or abs(height-geometry['expected_height']) > geometry['max_axis_error_pixels']
                or any(axis % geometry['alignment_pixels'] and axis not in geometry.get('allowed_unaligned_axis_pixels', [])
                    for axis in (width, height))):
            warnings.append({'code': 'provider_output_geometry_outside_profile',
                'width': width, 'height': height, 'policy': dict(geometry)})
        if measured.get('full_stream_decode_passed') is not True:
            warnings.append({'code': 'provider_output_full_stream_decode_failed'})
    return warnings
