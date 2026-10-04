"""Server-owned renderer evidence; browser financial approval cannot mint it."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from pipeline.directing.cloud_images import CloudImageURLPolicy
from pipeline.directing.image_compile import MODEL, PROFILE_ID, SCHEMA_SHA256
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.paid import DirectorModelRoute
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_routes import video_operation_options
from pipeline.directing.video_routes import (
    HIGGSFIELD_SEEDANCE_IMAGE_PROFILE,
    HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE,
)
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.tariffs import Meter, TariffSnapshot

TABLE = 'morpheuswire_director_executor_configs'
ENV = 'MORPHEUSWIRE_MS_EXECUTOR_REVISION'


def tariff(value: dict) -> TariffSnapshot:
    return TariffSnapshot(**{**value, 'meters': tuple(Meter(**item) for item in value['meters'])})


def media_limits(config: dict) -> VideoEvidenceLimits:
    settings = config['limits']
    result = VideoEvidenceLimits(images=DirectorMediaLimits(**settings['images']),
        **{key: value for key, value in settings.items() if key != 'images'})
    result.validate()
    return result


# New frame, video, observer and owner calls. Historical attempts keep the
# model stored on their reservation; execute restores that record.
DIRECTOR_MODEL = 'grok-4.7'
_LEGACY_DIRECTOR_MODELS = frozenset({'grok-4.6', 'grok-4.3'})
_NEW_RUN_HIGGSFIELD_PROFILES = frozenset({
    HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE})


def require_higgsfield_new_run_config(config: dict) -> dict:
    """Require an evidenced Higgsfield-only 480p video set for new runs.

    This deliberately does not participate in validating historical run
    references. Those keep the exact profile identities already reserved.
    """
    videos = config.get('videos') if isinstance(config, dict) else None
    if (not isinstance(videos, list) or not videos
            or HIGGSFIELD_SEEDANCE_IMAGE_PROFILE not in {
                row.get('request_profile_id') for row in videos if isinstance(row, dict)}
            or any(not isinstance(row, dict)
                or row.get('request_profile_id') not in _NEW_RUN_HIGGSFIELD_PROFILES for row in videos)):
        raise DirectorInputError(
            'Higgsfield default video evidence is unavailable; new runs require the 480p Higgsfield I2V profile and no fallback providers')
    return config


def director_route(config: dict) -> DirectorModelRoute:
    settings = config['director']
    result = DirectorModelRoute(model=settings['model'], context_window_tokens=settings['context_window_tokens'],
        max_output_tokens=settings['max_output_tokens'], tariff=tariff(settings['tariff']), stream=True,
        image_transport=CloudImageURLPolicy(**settings['image_transport']) if 'image_transport' in settings else None,
        reasoning_effort='medium' if settings['model'] == DIRECTOR_MODEL else None)
    result.validate()
    return result


def agent_route(config: dict) -> DirectorModelRoute:
    """Route a new agent call to grok-4.7 at reasoning effort medium.

    grok-4.7 publishes the same <200k token card as grok-4.6, so the reserved
    meters stay the operator snapshot. The model id and effort are request
    parameters; they do not rewrite a stored executor row.
    """
    from dataclasses import replace

    route = director_route(config)
    if route.model == DIRECTOR_MODEL:
        return route
    if route.model not in _LEGACY_DIRECTOR_MODELS:
        raise DirectorInputError('Director model is outside the installed reasoning adapters')
    result = replace(route, model=DIRECTOR_MODEL, tariff=replace(route.tariff, model=DIRECTOR_MODEL),
        reasoning_effort='medium')
    result.validate()
    return result


def validate_config(config: dict) -> dict:
    required = {'format', 'revision', 'capability_revision', 'tariff_revision', 'recorded_at', 'expires_at',
                'director', 'image', 'videos', 'limits', 'evidence_references'}
    if set(config) != required or config['format'] != 'ms.executor_config/v1':
        raise DirectorInputError('Complete server executor configuration required')
    for field in ('revision', 'capability_revision', 'tariff_revision'):
        if not isinstance(config[field], str) or not config[field].strip():
            raise DirectorInputError('Exact executor revisions required')
    now = datetime.now(timezone.utc)
    try:
        recorded, expires = (datetime.fromisoformat(config[key].replace('Z', '+00:00'))
                             for key in ('recorded_at', 'expires_at'))
        if not recorded.tzinfo or not expires.tzinfo or not recorded <= now < expires:
            raise ValueError
    except (ValueError, AttributeError, TypeError):
        raise DirectorInputError('Executor capability and tariff evidence expired or lacks bounded validity') from None
    if not config['evidence_references'] or not isinstance(config['evidence_references'], list):
        raise DirectorInputError('Executor requires durable provider schema, tariff and transport evidence')
    media_limits(config)
    route = director_route(config)
    if route.model not in {DIRECTOR_MODEL, *_LEGACY_DIRECTOR_MODELS}:
        raise DirectorInputError('Director model is outside the installed reasoning adapters')
    entries = [config['director'], config['image'], *config['videos']]
    for entry in entries:
        priced = tariff(entry['tariff'])
        if priced.revision != config['tariff_revision']:
            raise DirectorInputError('Every selected model must bind the same authorized tariff release')
        if any(entry.get(key) is not True for key in ('account_access', 'capability_verified', 'transport_canary_passed')):
            raise DirectorInputError('Unverified provider account, schema or transport disables this executor')
    image = config['image']
    if image.get('schema_sha256') != SCHEMA_SHA256:
        raise DirectorInputError('Image executor schema differs from the installed finite profile')
    image_tariff = tariff(image['tariff'])
    if (image['request_profile_id'] != PROFILE_ID or image_tariff.provider != 'replicate' or image_tariff.model != MODEL
            or image_tariff.operation != 'image' or {meter.name for meter in image_tariff.meters} != {'output_images'}):
        raise DirectorInputError('Image tariff differs from the installed exact profile')
    image_tariff.maximum_charge({'output_images': 1})
    evidence = {}
    for entry in config['videos']:
        identity = entry['request_profile_id']
        if identity in evidence:
            raise DirectorInputError('Duplicate video executor profile')
        fact = {'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
            'schema_sha256': entry.get('schema_sha256'),
            'capability_revision': config['capability_revision'], 'tariff_revision': config['tariff_revision']}
        evidence[identity] = fact
    options = video_operation_options(evidence=evidence)
    eligible = {item['request_profile_id'] for item in options if item['eligibility'] == 'eligible'}
    incompatible = sorted(set(evidence) - eligible)
    if incompatible:
        by_option = {item['request_profile_id']: item for item in options}
        reasons = ', '.join(f"{identity} ({','.join(by_option[identity]['exclusion_reasons'])})"
                            if identity in by_option else f'{identity} (profile_not_installed)'
                            for identity in incompatible)
        raise DirectorInputError(f'Executor video profiles are unavailable: {reasons}')
    by_id = {option['request_profile_id']: option for option in options}
    for entry in config['videos']:
        capability = by_id[entry['request_profile_id']]['capability']
        priced = tariff(entry['tariff'])
        if (priced.provider, priced.model, priced.operation) != (
                capability['provider_id'], capability['model_id'], capability['operation']):
            raise DirectorInputError('Video tariff differs from its enabled provider profile')
        priced.maximum_charge({'generated_ms': capability['max_output_duration_ms'],
                               'input_images': capability['max_input_images']})
    return config


async def server_config(persistence) -> dict | None:
    revision = os.getenv(ENV, '').strip()
    if not revision:
        return None
    rows = await persistence.select_rows(TABLE, filters={'revision': 'eq.' + revision, 'active': 'eq.true', 'limit': '1'})
    if not rows:
        raise DirectorInputError('Configured executor revision is not active in Supabase')
    value = rows[0]['config']
    if rows[0]['sha256'] != digest(value) or value['revision'] != revision:
        raise DirectorInputError('Server executor registry identity differs from its stored configuration')
    return validate_config(value)


async def executor_bootstrap(persistence, *, project_id: str, user_id: str) -> dict:
    cloud = CloudArtifacts(persistence, namespace='production')
    await cloud.authorize(project_id, user_id)
    try:
        config = await server_config(persistence)
        if config is None:
            return {'available': False, 'prerequisites': [
                'server_executor_configuration', 'higgsfield_default_video_evidence_unavailable']}
        require_higgsfield_new_run_config(config)
        return {'available': True, 'prerequisites': [], 'executor_revision': config['revision'],
            'capability_revision': config['capability_revision'], 'tariff_revision': config['tariff_revision'],
            'director_maximum_micro_usd': director_route(config).tariff.maximum_charge(director_route(config).maximum_quantities())}
    except DirectorInputError as exc:
        return {'available': False, 'prerequisites': [
            'higgsfield_default_video_evidence_unavailable', str(exc)]}


async def persist_server_config(persistence, *, project_id: str, user_id: str) -> dict:
    config = await server_config(persistence)
    if config is None:
        raise DirectorInputError('Higgsfield default video evidence is unavailable; server configuration is not verified')
    require_higgsfield_new_run_config(config)
    artifact = await CloudArtifacts(persistence, namespace='production').put(project_id=project_id, user_id=user_id,
        content=canonical(config), media_type='application/json', role='manifest')
    return artifact.reference()


async def load_executor_config(persistence, *, project_id: str, user_id: str, reference: dict,
                               revision_stamp: dict, plan: dict) -> dict:
    cloud = CloudArtifacts(persistence, namespace='production')
    artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=reference['artifact_id'], maximum_bytes=1_000_000)
    if artifact.reference() != reference or artifact.role != 'manifest':
        raise DirectorInputError('Executor differs from its exact cloud reference')
    config = validate_config(json.loads(raw))
    current = await server_config(persistence)
    if current != config:
        raise DirectorInputError('Run executor is no longer enabled by the server registry')
    if config['capability_revision'] != revision_stamp['capability_revision'] or config['tariff_revision'] != plan['tariff_revision']:
        raise DirectorInputError('Executor capability or prices changed; run reapproval is required')
    return config
