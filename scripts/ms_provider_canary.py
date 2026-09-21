"""Execute one durable, explicitly budgeted provider canary on the real wallet.

An operator supplies an existing owned public run, actual worker claim, running
usage job and current stage grants. This script cannot create a wallet, claim a
different job, enable the Studio executor registry or accept a story take. Each
invocation executes one case and then exits; re-invocation recovers that exact
attempt. Cloud controls and inputs are authoritative, never a prior scratch.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.economy_settlement import settle_postpaid_usage_job
from core.usage_tracking import activate_usage_context
from persistence import get_persistence_client
from pipeline.directing.executor_config import tariff
from pipeline.directing.image_compile import PROFILE_ID, compile_image_request
from pipeline.directing.image_transport import ReplicateImageTransport
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.paid import (
    DirectorModelRoute,
    PaidImageDirector,
    XaiResponsesTransport,
)
from pipeline.directing.video_routes import compile_video_request, get_video_profile
from pipeline.directing.video_transport import VideoTransportSuite
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from pipeline.production.budget import ProductionBudget
from pipeline.production.media_execution import PaidMediaExecution

CEILING = 30_000_000
MEDIA_CASES = ('image_opening', 'image_closing', 'xai_opening', 'xai_references',
    'seedance_opening', 'seedance_anchors', 'seedance_references')
JPEG_CASES = ('image_opening', 'image_opening_jpeg', *MEDIA_CASES[1:])
QUALITY_CASES = ('xai_1080p_opening', 'xai_720p_references')
NEUTRAL_CASES = ('seedance_neutral_opening',)
ADAPTIVE_CASES = ('seedance_adaptive_opening',)
PROFILES = {'xai_opening': 'xai_i2v_480p_native_v2', 'xai_references': 'xai_r2v_480p_native_v2',
    'xai_1080p_opening': 'xai_i2v_1080p_native_v3', 'xai_720p_references': 'xai_r2v_720p_native_v3',
    'seedance_opening': 'seedance_i2v_v2', 'seedance_anchors': 'seedance_anchors_v2',
    'seedance_references': 'seedance_references_v2'}
PROFILES['seedance_neutral_opening'] = 'seedance_i2v_v2'
PROFILES['seedance_adaptive_opening'] = 'seedance_i2v_adaptive_480p_v3'
LIMITS = DirectorMediaLimits(14, 20_000_000, 100_000_000, 40_000_000)
OPENING = ('Cinematic still, 16:9. A fictional adult woman archivist, about forty, short dark curly hair, '
    'ochre work jacket, stands at a walnut desk in a quiet archive. Her right hand rests beside one large '
    'antique brass key on the desk. Three blue folders on the left, warm desk lamp on the right, tall '
    'rain-streaked window behind. Medium shot at eye level, restrained natural colors, realistic hands '
    'and materials, coherent single warm light with cool window fill. No text, collage or watermark.')
CLOSING = ('Edit the provided opening still. Preserve the same fictional adult archivist, face, short '
    'dark curls, ochre jacket, desk, lamp, folders, window, lens, camera position and lighting. Her right '
    'hand now holds the same brass key just above the desk and she looks down at it. Only change that '
    'hand pose and gaze. One key, anatomically plausible fingers. No text, collage or watermark.')
MOTION = ('One continuous four-second medium shot with a locked camera. The adult archivist slowly '
    'picks up the single brass key from the desk with her right hand and looks down at it. Keep face, '
    'ochre jacket, three blue folders, lamp and archive room consistent. Small natural breathing and '
    'hand movement. Quiet room tone and one gentle key click. No music, speech, subtitles, cuts or zoom.')
NEUTRAL_MOTION = ('One continuous four-second product shot of the brass key and round blue tag from the opening image '
    'resting on the wooden surface. Keep the key, tag, surface and lighting consistent. The camera slowly moves '
    'closer by a small amount. Quiet room ambience. No people, hands, speech, music, text overlays or cuts.')
ADAPTIVE_MOTION = ('One continuous four-second shot of the empty harbor counter interior from the opening image. '
    'Preserve the counter, windows, lamps, furnishings and lighting. The camera moves slowly closer by a small amount. '
    'Quiet interior room ambience. No people, hands, speech, music, text overlays or cuts.')


def case_id(run_id: str, case: str) -> str:
    return str(uuid5(UUID(run_id), 'ms.provider_canary/v1:' + case))


def validate_spec(value: dict) -> dict:
    required = {'format', 'project_id', 'user_id', 'run_id', 'authorized_micro_usd',
        'new_calls_expires_at', 'evidence_references', 'tariffs', 'cases', 'reasoning_input_reference'}
    quality = value.get('cases') == list(QUALITY_CASES)
    neutral = value.get('cases') in (list(NEUTRAL_CASES), list(ADAPTIVE_CASES))
    shapes = (required | {'image_request_profile_id', 'source_image_references'},) if quality or neutral else (required, required | {'image_request_profile_id'})
    if set(value) not in shapes or value['format'] != 'ms.provider_canary/v1':
        raise ValueError('Exact immutable operator canary control required')
    UUID(value['user_id'])
    UUID(value['run_id'])
    if (type(value['authorized_micro_usd']) is not int or not 0 < value['authorized_micro_usd'] <= CEILING
            or not value['evidence_references'] or value['cases'] not in [list(suite) + (
                ['reasoning'] if value['reasoning_input_reference'] else []) for suite in (MEDIA_CASES, JPEG_CASES, QUALITY_CASES, NEUTRAL_CASES, ADAPTIVE_CASES, ())]):
        raise ValueError('Canary requires the exact finite suite, durable evidence and at most thirty dollars')
    if set(value['tariffs']) != {'image', 'xai', 'seedance', 'reasoning'} | ({'xai_1080p', 'xai_720p'} if quality else set()):
        raise ValueError('Every canary provider requires an explicit current tariff')
    if quality and (value['authorized_micro_usd'] > 3_000_000 or value['reasoning_input_reference'] is not None
            or len(value['source_image_references']) != 2
            or len({ref['artifact_id'] for ref in value['source_image_references']}) != 2):
        raise ValueError('Quality canary requires exactly two owned source images and at most three dollars')
    if neutral and (value['authorized_micro_usd'] > 750_000 or value['reasoning_input_reference'] is not None
            or len(value['source_image_references']) != 1):
        raise ValueError('Neutral canary permits one existing product image and at most seventy-five cents')
    expiry = datetime.fromisoformat(value['new_calls_expires_at'].replace('Z', '+00:00'))
    if expiry.tzinfo is None:
        raise ValueError('Canary expiry requires a timezone')
    for entry in value['tariffs'].values():
        tariff(entry)  # constructor, never implicit live/default provider prices
    return value


def compile_case(case: str, *, references: list[dict], revision: dict) -> tuple[str, dict]:
    if case not in (*JPEG_CASES, *QUALITY_CASES, *NEUTRAL_CASES, *ADAPTIVE_CASES):
        raise ValueError('Unknown canary case')
    if case.startswith('image_'):
        edit = case == 'image_closing'
        if len(references) != int(edit):
            raise ValueError('Image canary references differ from the exact ordered case')
        return 'image', compile_image_request(prompt=CLOSING if edit else OPENING,
            references=references, operation='edit' if edit else 'generate',
            base_artifact_id=references[0]['artifact_id'] if edit else None, revision=revision)
    expected = 1 if case.endswith('opening') else 2
    if len(references) != expected:
        raise ValueError('Video canary requires every declared full-pixel reference in order')
    roles = (['opening_anchor'] if expected == 1 else ['opening_anchor', 'closing_anchor']
        if case == 'seedance_anchors' else ['action_beat', 'action_beat'])
    refs = [{**ref, 'role': role} for ref, role in zip(references, roles, strict=True)]
    prompt = ADAPTIVE_MOTION if case in ADAPTIVE_CASES else NEUTRAL_MOTION if case in NEUTRAL_CASES else MOTION
    if case == 'seedance_anchors':
        prompt += ' Start exactly at the opening image; finish at the last-frame image.'
    elif case == 'seedance_references':
        prompt += ' [Image1] establishes the opening pose and identity. [Image2] guides the final key-holding pose.'
    elif case in {'xai_references', 'xai_720p_references'}:
        prompt += ' The first reference establishes the opening pose and identity; the second guides the final key-holding pose.'
    return 'video', compile_video_request(request_profile_id=PROFILES[case], prompt=prompt,
        references=refs, selected_frame_ids=['canary_opening'] + (['canary_closing'] if expected == 2 else []),
        expected_artifact_ids=[ref['artifact_id'] for ref in refs], branch_revision=revision,
        target_duration_ms=4000, visual_input_mode='single_frame' if expected == 1 else 'reference_set')


async def read_json(cloud, identity, reference):
    artifact, raw = await cloud.read(project_id=identity['project_id'], user_id=identity['user_id'],
        artifact_id=reference['artifact_id'], maximum_bytes=100_000_000)
    if artifact.reference() != reference or artifact.role != 'manifest':
        raise ValueError('Canary manifest differs from its exact owned cloud reference')
    return json.loads(raw)


async def validate_claim(client, identity, binding):
    fields = {'job_id', 'fence_token', 'fence_version', 'usage_job_id'}
    if set(binding) != fields:
        raise ValueError('Actual job, fence and usage binding required')
    for key in ('job_id', 'fence_token', 'usage_job_id'):
        UUID(binding[key])
    response = await client.rpc('morpheuswire_validate_paid_recovery_claim', {
        'p_run_id': identity['run_id'], 'p_owner_user_id': identity['user_id'],
        **{'p_'+key: binding[key] for key in ('job_id', 'fence_token', 'fence_version')}})
    if response.get('valid') is not True:
        raise ValueError('Current owned canary claim unavailable')
    rows = await client.select_rows('morpheuswire_usage_jobs', filters={
        'id': 'eq.'+binding['usage_job_id'], 'project_id': 'eq.'+identity['project_id'],
        'user_id': 'eq.'+identity['user_id'], 'pipeline_job_id': 'eq.'+binding['job_id'],
        'status': 'eq.running', 'limit': '1'})
    jobs = await client.select_rows('morpheuswire_pipeline_jobs', filters={
        'id': 'eq.'+binding['job_id'], 'limit': '1'})
    if len(rows) != 1 or len(jobs) != 1:
        raise ValueError('Canary requires an actual persisted running usage job bound to this claim')
    return jobs[0]


async def execute_case(client, *, spec: dict, case: str, binding: dict) -> dict:
    spec = validate_spec(spec)
    if case not in spec['cases']:
        raise ValueError('Case absent from immutable operator control')
    identity = {key: spec[key] for key in ('project_id', 'user_id', 'run_id')}
    job = await validate_claim(client, identity, binding)
    cloud = CloudArtifacts(client, namespace='production')
    budget = ProductionBudget(client)
    current = await budget.snapshot(**identity)
    if (current['plan']['authorized_micro_usd'] != spec['authorized_micro_usd']
            or current['held_micro_usd'] + current['committed_micro_usd'] > spec['authorized_micro_usd']):
        raise ValueError('Actual public production budget differs from the canary aggregate ceiling')
    wallet_before = await client.get_wallet(identity['user_id'])
    if wallet_before is None:
        raise ValueError('Real test-account wallet is required; this runner cannot create credit balances')
    attempt_id = case_id(identity['run_id'], case)
    existing = await client.select_rows('morpheuswire_production_attempts', filters={
        'id': 'eq.'+attempt_id, 'run_id': 'eq.'+identity['run_id'], 'limit': '1'})
    known = bool(existing and existing[0].get('provider_request_id'))
    if not known:
        if spec.get('image_request_profile_id') != PROFILE_ID:
            raise ValueError('Old canary control is recovery-only after its image profile changed')
        if datetime.now(timezone.utc) >= datetime.fromisoformat(spec['new_calls_expires_at'].replace('Z', '+00:00')):
            raise ValueError('Canary authorization expired for new provider requests')
        for reference in spec['evidence_references']:
            await read_json(cloud, identity, reference)
    report = {'format': 'ms.provider_canary_result/v1', **identity, 'case': case,
        'attempt_id': attempt_id, 'usage_job_id': binding['usage_job_id'],
        'recorded_at': datetime.now(timezone.utc).isoformat(), 'scope': 'transport_fixture_not_story_acceptance',
        'authorized_micro_usd': spec['authorized_micro_usd'], 'checks': {}, 'human_accepted': False,
        'phase': 'restore_or_reserve',
        'transport_canary_passed': False}
    transport = (XaiResponsesTransport(api_key=os.environ.get('XAI_API_KEY', ''), timeout_seconds=300,
        maximum_response_bytes=8_000_000) if case == 'reasoning' else
        ReplicateImageTransport(api_key=os.environ.get('REPLICATE_API_TOKEN', '')) if case.startswith('image_') else
        VideoTransportSuite(xai_api_key=os.environ.get('XAI_API_KEY', ''),
            replicate_api_key=os.environ.get('REPLICATE_API_TOKEN', '')))
    try:
        with TemporaryDirectory(prefix='morpheus-provider-canary-') as directory:
            scratch = Path(directory) / identity['project_id']
            if case == 'reasoning':
                service = PaidImageDirector(client, transport=transport, limits=LIMITS)
            else:
                service = PaidMediaExecution(client, transport=transport,
                    category='image' if case.startswith('image_') else 'video')
            if not existing:
                if case == 'reasoning':
                    route = DirectorModelRoute('grok-4.7', 500_000, 8192, tariff(spec['tariffs']['reasoning']), reasoning_effort='medium')
                    await service.reserve(**identity, attempt_id=attempt_id,
                        input_reference=spec['reasoning_input_reference'], route=route, usage_job_id=binding['usage_job_id'])
                else:
                    refs = []
                    opening_case = 'image_opening_jpeg' if 'image_opening_jpeg' in spec['cases'] else 'image_opening'
                    needed = [] if case in {'image_opening', 'image_opening_jpeg'} else [opening_case]
                    if not case.startswith('image_') and not case.endswith('opening'):
                        needed.append('image_closing')
                    quality_refs = spec.get('source_image_references')
                    for index, predecessor in enumerate(needed):
                        if quality_refs:
                            source_reference = quality_refs[index]
                        else:
                            previous = (await budget.recover_attempt(run_id=identity['run_id'], user_id=identity['user_id'],
                                attempt_id=case_id(identity['run_id'], predecessor)))['attempt']
                            if previous['status'] != 'complete' or previous['outcome'] != 'delivered':
                                raise ValueError('Previous canary image must be delivered and actually settled')
                            source_reference = {'artifact_id': previous['artifact_id']}
                        artifact, pixels = await cloud.read(project_id=identity['project_id'], user_id=identity['user_id'],
                            artifact_id=source_reference['artifact_id'], maximum_bytes=LIMITS.max_image_bytes)
                        if quality_refs and artifact.reference() != source_reference:
                            raise ValueError('Quality canary source pixels differ from their owned cloud identities')
                        refs.append({**artifact.reference(), 'role': 'opening_anchor',
                            'uri': 'data:'+artifact.media_type+';base64,'+base64.b64encode(pixels).decode()})
                    category, compiled = compile_case(case, references=refs, revision=current['revision_stamp'])
                    tariff_key = ('xai_1080p' if case == QUALITY_CASES[0] else 'xai_720p' if case == QUALITY_CASES[1]
                        else 'image' if category == 'image' else 'xai' if case.startswith('xai_') else 'seedance')
                    price = spec['tariffs'][tariff_key]
                    # Seedance's three operations share one priced output unit;
                    # the persisted snapshot still binds the exact operation.
                    price = {**price, 'operation': 'image' if category == 'image' else get_video_profile(PROFILES[case]).operation}
                    await service.reserve(**identity, attempt_id=attempt_id, target_id='canary_'+case,
                        compiled=compiled, tariff=tariff(price),
                        **{key:binding[key] for key in ('usage_job_id','job_id','fence_token','fence_version')})
            if not known and case != 'reasoning':
                report['phase'] = 'hydrate_current_cloud_authoring'
                scratch = await client.hydrate_project_tree(identity['project_id'], Path(directory), scaffold_only=True,
                    force_refresh=True)
            execute = {**identity, 'attempt_id': attempt_id,
                **{key: binding[key] for key in ('job_id', 'fence_token', 'fence_version')}}
            previous_fence = os.environ.get('MORPHEUSWIRE_PROJECT_FENCE_TOKEN')
            os.environ['MORPHEUSWIRE_PROJECT_FENCE_TOKEN'] = binding['fence_token']
            try:
                report['phase'] = 'execute_same_durable_attempt'
                with activate_usage_context(project_id=identity['project_id'], user_id=identity['user_id'],
                        run_id=job['job_key'], usage_job_id=binding['usage_job_id']):
                    result = await service.execute(**execute, **({} if case == 'reasoning' else {
                        'project_dir': scratch, 'stage': 'frames' if case.startswith('image_') else 'clips'}))
            finally:
                if previous_fence is None:
                    os.environ.pop('MORPHEUSWIRE_PROJECT_FENCE_TOKEN', None)
                else:
                    os.environ['MORPHEUSWIRE_PROJECT_FENCE_TOKEN'] = previous_fence
        report.update(status=result['status'], attempt_status=result['attempt']['status'],
            reason=result.get('reason'),
            contract_warnings=result.get('contract_warnings', []),
            diagnostic_manifests=result['attempt'].get('diagnostic_manifests', []),
            provider_request_id=result['attempt'].get('provider_request_id'),
            output_reference=result.get('output_reference'), response_reference=result['attempt'].get('response_manifest'),
            actual_micro_usd=result['attempt'].get('actual_micro_usd'),
            cost_basis='provider_invoice' if case == 'reasoning' and result['attempt'].get('actual_micro_usd') is not None else result.get('cost_basis'),
            measured_media=result.get('measured_media'))
        if result['attempt']['status'] == 'complete':
            report['phase'] = 'audit_actual_cost_and_wallet'
            if case == 'reasoning':
                settled = await settle_postpaid_usage_job(identity['user_id'], identity['project_id']+':'+job['job_key'],
                    usage_job_id=binding['usage_job_id'])
                if settled is None:
                    raise ValueError('Reasoning wallet settlement is unavailable; retain paid response')
                report['reasoning_wallet_settlement'] = settled
            rows = await client.select_rows('morpheuswire_token_usage', filters={'id': 'eq.'+attempt_id, 'limit': '2'})
            if len(rows) != 1 or rows[0]['usage_job_id'] != binding['usage_job_id']:
                raise ValueError('Exactly one persisted usage row required for the paid attempt')
            report['checks']['one_attributed_usage_row'] = True
            if case != 'reasoning':
                items = await client.select_rows('morpheuswire_media_item_charges', filters={
                    'id': 'eq.'+rows[0]['billing_item_id'], 'user_id': 'eq.'+identity['user_id'], 'limit': '1'})
                if (len(items) != 1 or items[0]['status'] != 'settled'
                        or items[0]['provider_request_id'] != report['provider_request_id']):
                    raise ValueError('Provider receipt must match the real settled wallet item')
                report['wallet_item_id'] = items[0]['id']
                report['settled_credits'] = items[0]['settled_credits']
                ledger = await client.select_rows('morpheuswire_credit_transactions', filters={
                    'user_id': 'eq.'+identity['user_id'], 'reference_id': 'eq.'+items[0]['id'],
                    'reference_kind': 'eq.media_item', 'limit': '100'})
                if not ledger or sum(row['credits'] for row in ledger) != -items[0]['settled_credits']:
                    raise ValueError('Actual wallet ledger must equal the exact settled media item once')
                report['wallet_transactions'] = [{key: row[key] for key in ('id', 'kind', 'credits', 'reference_id')}
                    for row in ledger]
            report['checks']['real_wallet_settled'] = True
            report['checks']['raw_response_persisted_before_validation'] = bool(report['response_reference'])
            if report['output_reference']:
                artifact, raw = await cloud.read(project_id=identity['project_id'], user_id=identity['user_id'],
                    artifact_id=report['output_reference']['artifact_id'], maximum_bytes=100_000_000)
                report['checks']['rehydrated_output_after_scratch_discard'] = artifact.reference() == report['output_reference'] and bool(raw)
                if case in (*QUALITY_CASES, *ADAPTIVE_CASES):
                    from pipeline.directing.video_routes import (
                        measured_video_timing,
                        video_quality_warnings,
                    )
                    # Re-decode cloud bytes in fresh disposable scratch after
                    # settlement; no quality verdict relies on a retained file.
                    observed = await service.inspect_output(raw, include_frame_rate=True, include_track_timing=case in ADAPTIVE_CASES)
                    request = await read_json(cloud, identity, result['attempt']['input_manifest'])
                    measured_video_timing(request, observed['generated_ms'])
                    if video_quality_warnings(request, observed['measured_media']):
                        raise ValueError('Quality canary decoded output differs from its exact profile')
                    report['measured_media'] = observed['measured_media']
            report['transport_canary_passed'] = (all(report['checks'].values()) and len(report['checks']) == 4
                and result['attempt']['outcome'] == 'delivered'
                and result['status'] in {'delivered', 'direction_ready'})
        report['wallet_balance_after'] = (await client.get_wallet(identity['user_id']))['balance_credits']
    except Exception as exc:  # noqa: BLE001 - bare-except-ok: cloud paid state is retained; operator receives a redacted report
        report.update(error_type=type(exc).__name__, transport_canary_passed=False)
    finally:
        await transport.aclose()
    report['wallet_balance_before'] = wallet_before['balance_credits']
    final_budget = await budget.snapshot(**identity)
    report['aggregate_committed_micro_usd'] = final_budget['committed_micro_usd']
    report['aggregate_held_micro_usd'] = final_budget['held_micro_usd']
    report['budget_state'] = final_budget['state']
    if final_budget['state'] == 'billing_discrepancy':
        report['transport_canary_passed'] = False
    archived = await cloud.put(project_id=identity['project_id'], user_id=identity['user_id'],
        role='manifest', media_type='application/json', content=canonical(report))
    return {**report, 'report_reference': archived.reference()}


async def main(args):
    client = get_persistence_client()
    try:
        cloud = CloudArtifacts(client, namespace='production')
        if args.prepare_spec:
            spec = validate_spec(json.loads(args.prepare_spec.read_text(encoding='utf-8')))
            identity = {key: spec[key] for key in ('project_id', 'user_id', 'run_id')}
            current = await ProductionBudget(client).snapshot(**identity)
            if current['plan']['authorized_micro_usd'] != spec['authorized_micro_usd']:
                raise ValueError('Create the real public run budget before preparing its control')
            for reference in spec['evidence_references']:
                await read_json(cloud, identity, reference)
            artifact = await cloud.put(project_id=identity['project_id'], user_id=identity['user_id'],
                role='manifest', media_type='application/json', content=canonical(spec))
            return {'status': 'prepared_no_provider_call', 'control_reference': artifact.reference()}
        if not all((args.project_id, args.user_id, args.control_artifact_id, args.case, args.claim)):
            raise ValueError('Execution requires exact owned cloud control, case and live claim')
        artifact, raw = await cloud.read(project_id=args.project_id, user_id=args.user_id,
            artifact_id=args.control_artifact_id, maximum_bytes=1_000_000)
        spec = validate_spec(json.loads(raw))
        if spec['project_id'] != args.project_id or spec['user_id'] != args.user_id or artifact.role != 'manifest':
            raise ValueError('Canary control ownership differs from the invocation')
        return await execute_case(client, spec=spec, case=args.case,
            binding=json.loads(args.claim.read_text(encoding='utf-8')))
    finally:
        await client.aclose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare-spec', type=Path)
    parser.add_argument('--project-id')
    parser.add_argument('--user-id')
    parser.add_argument('--control-artifact-id')
    parser.add_argument('--case', choices=(*JPEG_CASES, *QUALITY_CASES, *NEUTRAL_CASES, *ADAPTIVE_CASES, 'reasoning'))
    parser.add_argument('--claim', type=Path)
    args = parser.parse_args()
    try:
        answer = asyncio.run(main(args))
    except Exception as exc:  # noqa: BLE001 - bare-except-ok: startup error details may contain private configuration
        answer = {'status': 'prerequisite_failed', 'error_type': type(exc).__name__, 'transport_canary_passed': False}
    print(json.dumps(answer, sort_keys=True, indent=2))
    raise SystemExit(0 if answer.get('transport_canary_passed') or answer.get('status') == 'prepared_no_provider_call' else 75)
