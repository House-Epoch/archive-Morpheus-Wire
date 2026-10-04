"""Finite operator-only audiovisual audit profiles; no acceptance authority."""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from urllib.parse import urlsplit

from pipeline.directing.cloud_images import _token
from pipeline.production.board import digest
from pipeline.production.tariffs import Meter, TariffSnapshot

EVIDENCE_PATH = Path(__file__).resolve().parent/'data/ms-full-av-primary-evidence.json'
EVIDENCE = json.loads(EVIDENCE_PATH.read_text(encoding='utf-8'))
EVIDENCE_SHA = digest(EVIDENCE)
AV = 'gemini31_av_24fps_v1'
AUDIO = 'whisper_diarization_120s_v1'
MAXIMUM_AV_IMAGE_REFERENCES = 10
PROFILES = {
    AV: {'model': 'google/gemini-3.1-pro', 'operation': 'av_observation', 'suffix': ':av_audit',
         'endpoint': '/models/google/gemini-3.1-pro/predictions', 'cancel_after_seconds': 600,
         'maximum_quantities': {'input_tokens': 1_048_576, 'output_tokens': 65_536},
         'meters': (Meter('input_tokens', 4), Meter('output_tokens', 18)),
         'additional_max_micro_usd': 426_048, 'maximum_micro_usd': 5_800_000},
    AUDIO: {'model': 'thomasmol/whisper-diarization', 'operation': 'audio_observation', 'suffix': ':audio_audit',
            'endpoint': '/predictions', 'cancel_after_seconds': 120,
            'maximum_quantities': {'compute_ms': 120_000},
            'meters': (Meter('compute_ms', 975, 1000),),
            'additional_max_micro_usd': 83_000, 'maximum_micro_usd': 200_000},
}


class AVAuditError(ValueError):
    pass


def profile(identity: str) -> dict:
    if identity not in PROFILES:
        raise AVAuditError('Unregistered audiovisual audit profile')
    result = PROFILES[identity]
    evidence = EVIDENCE['models'][result['model']]
    # Schema evidence is executable only through these exact finite adapters.
    if hashlib.sha256(json.dumps(evidence['schema'], sort_keys=True, separators=(',', ':')).encode()).hexdigest() != evidence['schema_sha256']:
        raise AVAuditError('Installed audiovisual schema evidence changed')
    return {**result, 'request_profile_id': identity, 'model_version': evidence['model_version'],
            'schema_sha256': evidence['schema_sha256'], 'evidence_sha256': EVIDENCE_SHA}


def tariff(identity: str, *, revision: str, recorded_at: str) -> TariffSnapshot:
    value = profile(identity)
    return TariffSnapshot(revision, 'replicate', value['model'], value['operation'], recorded_at,
        value['meters'], additional_max_micro_usd=value['additional_max_micro_usd'])


def validate_approval(value: dict, *, project_id: str, user_id: str, run_id: str,
                      source_reference: dict, for_submission: bool) -> None:
    if (value.get('format') != 'ms.operator_av_approval/v1' or value.get('project_id') != project_id
            or value.get('owner_user_id') != user_id or value.get('run_id') != run_id
            or value.get('source_reference') != source_reference
            or value.get('request_profile_ids') != [AV, AUDIO]
            or type(value.get('maximum_micro_usd')) is not int or value.get('maximum_micro_usd') != 6_000_000
            or value.get('evidence_sha256') != EVIDENCE_SHA
            or value.get('automatic_acceptance') is not False
            or value.get('operator_authorized') is not True
            or not isinstance(value.get('reason'), str) or not value['reason'].strip()):
        raise AVAuditError('Exact operator audiovisual approval required')
    try:
        recorded, expiry = [datetime.fromisoformat(value[key].replace('Z', '+00:00')) for key in ('recorded_at', 'expires_at')]
        if not recorded.tzinfo or not expiry.tzinfo or not 0 < (expiry-recorded).total_seconds() <= 86400:
            raise ValueError
        if for_submission and not recorded <= datetime.now(timezone.utc) < expiry:
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise AVAuditError('Operator audiovisual approval expired or lacks bounded validity') from exc


def observed_cost(request: dict, response: dict) -> tuple[int, dict]:
    """Named provider quantities at the exact published tier, never max/estimate."""
    value = profile(request['request_profile_id'])
    if response.get('model') != value['model'] or response.get('status') not in {'succeeded', 'canceled', 'aborted', 'failed'}:
        raise AVAuditError('Exact terminal model receipt required for accounting')
    official_hidden = (request.get('format') == 'ms.paid_av_observation/v2'
        and request['request_profile_id'] == AV and response.get('version') == 'hidden'
        and value['endpoint'] == '/models/google/gemini-3.1-pro/predictions')
    if response.get('version') != value['model_version'] and not official_hidden:
        raise AVAuditError('Observation model version differs from its authorized billing contract')
    metrics = response.get('metrics')
    if not isinstance(metrics, dict):
        raise AVAuditError('Actual provider billing metrics are unavailable; retain hold')
    # Only the researched named tariff metrics have supported semantics. A new
    # invoice/cost/usage object cannot be ignored or guessed into that tariff.
    for owner in (response, metrics):
        if any(re.search(r'cost|bill|invoice|price|usage', key, re.IGNORECASE)
               and value is not None for key, value in owner.items()):
            raise AVAuditError('Independent or unsupported billing evidence requires reconciliation')
    if response.get('status') != 'succeeded':
        # Failed/canceled/no-output policies can differ and omit billable units.
        # Preserve known evidence, require separate reconciliation, never infer0.
        raise AVAuditError('Non-successful audit requires explicit cost reconciliation')
    usage = {'basis': 'provider_metrics_at_authorized_tariff', 'metrics': metrics,
             'request_profile_id': request['request_profile_id'], 'evidence_sha256': EVIDENCE_SHA}
    if request['request_profile_id'] == AV:
        inputs, outputs = (metrics.get(name) for name in ('token_input_count', 'token_output_count'))
        if (type(inputs) is not int or not 0 <= inputs <= 1_048_576
                or type(outputs) is not int or not 0 <= outputs <= 65_536):
            raise AVAuditError('Complete inclusive token billing metrics exceed the approved bound or are absent')
        input_rate, output_rate = (2, 12) if inputs <= 200_000 else (4, 18)
        cost = inputs*input_rate + outputs*output_rate
        usage.update(input_tokens=inputs, output_tokens=outputs, input_micro_usd_per_token=input_rate,
            output_micro_usd_per_token=output_rate)
    else:
        seconds = metrics.get('predict_time')
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
            raise AVAuditError('Actual billed compute time required')
        seconds = Decimal(str(seconds))
        if not seconds.is_finite() or not 0 < seconds <= 120:
            raise AVAuditError('Compute time contradicts the approved provider deadline; retain hold')
        cost = int((seconds*975).to_integral_value(rounding=ROUND_CEILING))
        usage.update(compute_seconds=str(seconds), hardware='gpu-l40s', micro_usd_per_second=975)
    usage['actual_micro_usd'] = cost
    return cost, usage


def validate_request(request: dict, *, for_submission: bool = False) -> dict:
    if (request.get('format') not in {'ms.paid_av_observation/v1', 'ms.paid_av_observation/v2'}
            or digest({k: v for k, v in request.items() if k != 'request_digest'}) != request.get('request_digest')):
        raise AVAuditError('Immutable audiovisual request digest changed')
    value = profile(request['request_profile_id'])
    if (request.get('profile') != {k: v for k, v in value.items() if k not in {'meters', 'maximum_quantities'}}
            or request.get('automatic_acceptance') is not False):
        raise AVAuditError('Paid audiovisual profile differs from installed contract')
    sent = request.get('payload', {}).get('input', {})
    urls = request.get('media_urls', [])
    evidence = request['source_evidence']
    expected_refs = ([request['source_reference'], *evidence['image_references']]
                     if request['request_profile_id'] == AV else [evidence['audio_reference']])
    if (not isinstance(urls, list) or not 1 <= len(urls) <= (1 + MAXIMUM_AV_IMAGE_REFERENCES if request['request_profile_id'] == AV else 1)
            or [item.get('reference') for item in urls] != expected_refs
            or evidence['source_reference'] != request['source_reference']):
        raise AVAuditError('Audit provider input requires the exact full source and all original references')
    for item in urls:
        original = urlsplit(item['reference']['durable_uri'])
        if original.scheme != 'supabase' or not original.netloc or not original.path:
            raise AVAuditError('Original cloud media reference required')
        from pipeline.directing.av_file_transport import object_key, SUFFIXES
        if request['format'] == 'ms.paid_av_observation/v1' and 'transport' in item:
            raise AVAuditError('Historical audit transport cannot change')
        if (request['format'] == 'ms.paid_av_observation/v2' and item['reference']['media_type'] in SUFFIXES
                and not isinstance(item.get('transport'), dict)):
            raise AVAuditError('Named video/audio transport required')
        claims = _token(item['url'], origin=request['origin'], bucket=original.netloc, object_key=object_key(item))
        if (claims['iat'] != item.get('issued_at') or claims['exp'] != item.get('expires_at')
                or claims['exp']-claims['iat'] != 86400):
            raise AVAuditError('Exact signed original media lifetime required')
        if for_submission and (claims['iat'] > time.time()+60
                or claims['exp']-time.time() < value['cancel_after_seconds']+300):
            raise AVAuditError('Audit media URLs lack the full provider deadline and recovery margin')
    if request['request_profile_id'] == AV:
        expected = {'videos': [urls[0]['url']], 'images': [row['url'] for row in urls[1:]],
            'video_fps': 24, 'max_output_tokens': 4096, 'thinking_level': 'high',
            'temperature': 1, 'top_p': 0.95, 'prompt': request['prompt'],
            'system_instruction': request['system_instruction']}
        payload = {'input': expected}
    else:
        expected = {'file_url': urls[0]['url'], 'translate': False}
        payload = {'version': value['model_version'], 'input': expected}
    if request.get('payload') != payload or sent != expected:
        raise AVAuditError('Audiovisual provider fields differ from the finite request')
    return request
