"""One explicitly capped real director call using an isolated cloud test input.

This checks paid transport, refusal, actual usage and repeated retrieval. It
does not render an image or approve cinematic quality. Its SQL state is retained
for review and archived to Storage, including when the invocation is unresolved.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.directing.media import restore_image_director
from pipeline.directing.paid import (
    DirectorModelRoute,
    PaidImageDirector,
    XaiResponsesTransport,
)
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.tariffs import Meter, TariffSnapshot
from pipeline.storyatom.contracts import contract_call
from scripts.ms_director_probe_schema import create_schema
from scripts.ms_frame_acceptance_probe import LIMITS, connect
from scripts.ms_paid_director_probe import NAMESPACE, Client


async def canary(args):
    if not re.fullmatch(r'ms-test-[a-f0-9]{16}', args.project_id) or not 1 <= args.max_micro_usd <= 3_000_000:
        raise ValueError('An isolated test project and explicit ceiling of at most three dollars are required')
    storage = get_persistence_client()
    http = XaiResponsesTransport(api_key=os.environ['XAI_API_KEY'], timeout_seconds=180, maximum_response_bytes=4_000_000)
    namespace = 'ms_frame_probe_'+uuid4().hex
    report = {'at': datetime.now(timezone.utc).isoformat(), 'project_id': args.project_id, 'schema': namespace,
        'scope': 'One real xAI director invocation on an intentionally incomplete synthetic context; cloud accounting and recovery',
        'authorized_max_micro_usd': args.max_micro_usd, 'checks': {},
        'limitations': ['No image render, full frame direction, quality acceptance, wallet debit, browser or worker deployment proof']}
    prior_controls = []
    created = False
    try:
        projects = await storage.select_rows('user_projects', filters={'id': 'eq.'+args.project_id, 'limit': '1'})
        if len(projects) != 1 or projects[0].get('concept', {}).get('test_namespace') != NAMESPACE:
            raise ValueError('Previously isolated paid-director fixture project required')
        user = projects[0]['owner_user_id']
        cloud = CloudArtifacts(storage, namespace=NAMESPACE)
        # Discover exactly one immutable input fixture; listing is never visual
        # evidence. restore_image_director verifies and attaches the real bytes.
        assets = []
        for offset in range(0, 100, 20):
            page = await storage.select_rows('morpheuswire_project_assets', filters={
                'project_id': 'eq.'+args.project_id, 'asset_kind': 'eq.ms_artifact', 'metadata->>role': 'eq.manifest',
                'order': 'created_at.asc,id.asc', 'limit': '20', 'offset': str(offset)})
            assets.extend(page)
            if len(page) < 20:
                break
        else:
            raise ValueError('Canary manifest inventory exceeds the explicit audit limit')
        inputs = []
        for row in assets:
            artifact, content = await cloud.read(project_id=args.project_id, user_id=user, artifact_id=row['id'])
            record = json.loads(content)
            if record.get('format') == 'morpheus.live_director_canary/v1':
                prior_controls.append(record)
            if record.get('format') == 'morpheus.director_input/v1':
                inputs.append(artifact.reference())
        if args.input_artifact_id:
            inputs = [value for value in inputs if value['artifact_id'] == args.input_artifact_id]
        if len(inputs) != 1:
            raise ValueError('Exactly one cloud director input required')
        if prior_controls and not args.additional_attempt:
            raise ValueError('Existing canary must be recovered; an additional attempt requires an explicit aggregate cap')
        if len(prior_controls) >= 3 or not args.max_micro_usd <= args.aggregate_max_micro_usd <= 9_000_000:
            raise ValueError('At most three explicitly bounded operator canary attempts are supported')
        prior_commitment = 0
        for control in prior_controls:
            identity = control['execute']
            if identity['project_id'] != args.project_id or identity['user_id'] != user:
                raise ValueError('Prior canary ownership changed')
            prior_service = PaidImageDirector(Client(storage, control['schema']), transport=http, limits=LIMITS, namespace=NAMESPACE)
            prior_budget = await prior_service.budget.snapshot(project_id=args.project_id, user_id=user, run_id=identity['run_id'])
            prior_commitment += prior_budget['held_micro_usd']+prior_budget['committed_micro_usd']
        report.update(prior_committed_or_held_micro_usd=prior_commitment, aggregate_max_micro_usd=args.aggregate_max_micro_usd)
        prepared = await restore_image_director(cloud=cloud, project_id=args.project_id, user_id=user,
            input_reference=inputs[0], limits=LIMITS)
        task = json.loads(prepared.assembled.task_json)
        if task['EXECUTION']['operation_options'] or task['CATALOG'] or task['LOOK']:
            raise ValueError('Canary specifically exercises missing-context refusal, never a renderer')
        report['input_reference'] = inputs[0]
        # Recheck the actual account's current model prices. The endpoint prices
        # are cents per 100 million tokens; 10,000 such units = one micro-USD/token.
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as metadata_http:
            response = await metadata_http.get('https://api.x.ai/v1/language-models/grok-4.7',
                headers={'Authorization': 'Bearer '+os.environ['XAI_API_KEY']})
            if response.status_code != 200:
                raise ValueError('Current provider model metadata unavailable')
            metadata = response.json()
        expected = {'id': 'grok-4.7', 'prompt_text_token_price_long_context': 40000,
                    'completion_text_token_price_long_context': 120000, 'prompt_image_token_price': 20000}
        if any(metadata.get(key) != value for key, value in expected.items()):
            raise ValueError('Provider tariff changed; reprice before any paid call')
        capability = {**expected, 'context_window_tokens': 500_000, 'max_output_tokens': 8192,
            'verified_at': report['at'], 'context_source': 'https://docs.x.ai/developers/pricing',
            'price_units_source': 'https://docs.x.ai/developers/rest-api-reference/inference/models'}
        capability_ref = await cloud.put(project_id=args.project_id, user_id=user, role='manifest', media_type='application/json',
            content=canonical(capability))
        report['priced_capability_reference'] = capability_ref.reference()
        tariff = TariffSnapshot('xai-grok47-canary-'+uuid4().hex, 'xai', 'grok-4.7', 'responses', report['at'],
            (Meter('input_tokens', 4), Meter('output_tokens', 12)), additional_max_micro_usd=500_000)
        route = DirectorModelRoute('grok-4.7', 500_000, 8192, tariff, reasoning_effort='medium')
        if route.tariff.maximum_charge(route.maximum_quantities()) > args.max_micro_usd:
            raise ValueError('Explicit canary cap is smaller than the conservative provider bound')
        if prior_commitment+route.tariff.maximum_charge(route.maximum_quantities()) > args.aggregate_max_micro_usd:
            raise ValueError('Prior unresolved holds leave insufficient aggregate canary capacity')
        run, attempt, job, fence, usage_job = (str(uuid4()) for _ in range(5))
        execute = {'project_id': args.project_id, 'user_id': user, 'run_id': run, 'attempt_id': attempt,
                   'job_id': job, 'fence_token': fence, 'fence_version': 1}
        report.update(run_id=run, attempt_id=attempt, usage_job_id=usage_job)
        report['migration_sha256'] = await asyncio.to_thread(create_schema, namespace, args.project_id, user, job, fence, usage_job)
        created = True
        client = Client(storage, namespace)
        service = PaidImageDirector(client, transport=http, limits=LIMITS, namespace=NAMESPACE)
        plan = {'schema_version': '1.0.0', 'frame_mode': 'exact', 'requested_frames': 3, 'lower_frames': 3,
            'reserve_slots': 0, 'scene_allocations': [{'scene_id': 'scene_01', 'minimum': 3, 'target': 3, 'maximum': 3}],
            'budget_revision': task['CALL']['context_manifest']['revision']['budget_revision'], 'tariff_revision': tariff.revision,
            'authorized_micro_usd': args.max_micro_usd, 'repair_hold_micro_usd': 0, 'image_attempt_cap': 0, 'video_attempt_cap': 0,
            'agent_call_cap': 1, 'generated_video_ms_cap': 0, 'delivered_video_ms_cap': 0, 'per_image_attempt_cap': 1,
            'per_clip_attempt_cap': 1, 'contract_repair_call_cap': 0, 'semantic_replan_cap': 0, 'upper_frames': 3}
        await service.budget.create(project_id=args.project_id, user_id=user, run_id=run, plan=plan,
            revision_stamp=task['CALL']['context_manifest']['revision'])
        await service.reserve(project_id=args.project_id, user_id=user, run_id=run, attempt_id=attempt,
            input_reference=inputs[0], route=route, usage_job_id=usage_job)
        control = await service.cloud.put(project_id=args.project_id, user_id=user, role='manifest', media_type='application/json',
            content=canonical({'format': 'morpheus.live_director_canary/v1', 'schema': namespace, 'execute': execute,
                'usage_job_id': usage_job, 'max_micro_usd': args.max_micro_usd}))
        report['recovery_control_reference'] = control.reference()
        result = await service.execute(**execute)
        report['director_status'] = result['status']
        report['attempt_status'] = result['attempt']['status']
        if 'diagnostic_reference' in result:
            report.update(http_status=result['http_status'], diagnostic_reference=result['diagnostic_reference'])
        if result['attempt']['status'] != 'complete':
            raise ValueError('Provider outcome or actual cost requires same-attempt reconciliation')
        report['actual_micro_usd'] = result['attempt']['actual_micro_usd']
        raw_ref = result['attempt']['response_manifest']
        raw_artifact, content = await service.cloud.read(project_id=args.project_id, user_id=user, artifact_id=raw_ref['artifact_id'])
        raw = json.loads(content)
        report.update(response_reference=raw_artifact.reference(), output_reference=result['output_reference'],
            provider_request_id=raw['id'], actual_cost_ticks=raw['usage']['cost_in_usd_ticks'], returned_model=raw.get('model'))
        report['checks']['paid_response_and_actual_usage_persisted'] = True
        for _ in range(2):
            retrieved = await http.retrieve(raw['id'])
            if retrieved['id'] != raw['id'] or digest(retrieved.get('output')) != digest(raw.get('output')):
                raise ValueError('Stored provider output changed during repeated retrieval')
        report['checks']['same_provider_output_retrieved_twice_without_new_post'] = True
        process = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).with_name('ms_paid_director_probe.py')), '--recover',
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            output, _ = await asyncio.wait_for(process.communicate(canonical({'namespace': namespace, 'execute': execute})), timeout=60)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode:
            raise ValueError('Fresh process recovery failed')
        recovered = json.loads(output)
        if recovered['output_reference'] != result['output_reference'] or recovered['actual_micro_usd'] != report['actual_micro_usd']:
            raise ValueError('Cloud recovery changed purchased output or cost')
        report['checks']['fresh_process_recovery_without_provider_http'] = True
        report['recovery_process_id'] = recovered['process_id']
        _, envelope_bytes = await service.cloud.read(project_id=args.project_id, user_id=user, artifact_id=result['output_reference']['artifact_id'])
        envelope = json.loads(envelope_bytes)
        await contract_call({'operation': 'validate', 'type': 'AgentEnvelope', 'value': envelope})
        if envelope['status'] == 'ready' or envelope['result'] is not None or not envelope['errors']:
            raise ValueError('Incomplete input must not become an executable direction')
        report['checks']['real_director_refuses_incomplete_context_in_valid_envelope'] = True
        report['refusal_status'] = envelope['status']
        report['refusal_codes'] = [item['code'] for item in envelope['errors']]
        with connect() as conn:
            usage_rows = conn.execute(sql.SQL('select provider_cost_ticks,canonical_cost_usd from {}.morpheuswire_token_usage where id=%s').format(
                sql.Identifier(namespace)), (attempt,)).fetchall()
        if len(usage_rows) != 1 or usage_rows[0][0] != report['actual_cost_ticks']:
            raise ValueError('Expected exactly one matching durable usage row')
        report['checks']['one_exact_usage_row_after_replay'] = True
        report['provider_reported_cost_usd'] = str(usage_rows[0][1])
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: preserve state, redact private configuration
        report['error_type'] = type(exc).__name__
        if getattr(exc, 'transport_failure_type', None):
            report['transport_failure_type'] = exc.transport_failure_type
        code = str(getattr(getattr(exc, 'diag', None), 'message_primary', ''))
        if re.fullmatch('[a-z_]+', code):
            report['error_code'] = code
        report['error_location'] = [{'file': Path(frame.filename).name, 'line': frame.lineno}
                                    for frame in traceback.extract_tb(exc.__traceback__)[-5:]]
    finally:
        # Retain even successful paid canary SQL until its archive has been
        # reviewed. No failure path drops a reservation or purchase receipt.
        report['sql_state'] = 'retained_for_audit_and_recovery' if created else 'not_created'
        if created:
            try:
                with connect() as conn:
                    snapshot = {}
                    for name in ('morpheuswire_production_budgets', 'morpheuswire_production_attempts', 'morpheuswire_token_usage'):
                        snapshot[name] = [row[0] for row in conn.execute(sql.SQL('select to_jsonb(t) from {}.{} t').format(
                            sql.Identifier(namespace), sql.Identifier(name))).fetchall()]
                archived = await cloud.put(project_id=args.project_id, user_id=user, role='manifest', media_type='application/json',
                    content=canonical({'report': report, 'sql_snapshot': snapshot}))
                report['cloud_archive_reference'] = archived.reference()
            except Exception as exc:  # noqa: BLE001 -- bare-except-ok: SQL state remains authoritative
                report['archive_error_type'] = type(exc).__name__
        await http.aclose()
        await storage.aclose()
    report['ok'] = len(report['checks']) == 5 and 'error_type' not in report and 'archive_error_type' not in report
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-id', required=True)
    parser.add_argument('--max-micro-usd', type=int, required=True)
    parser.add_argument('--aggregate-max-micro-usd', type=int, default=3_000_000)
    parser.add_argument('--additional-attempt', action='store_true')
    parser.add_argument('--input-artifact-id')
    args = parser.parse_args()
    try:
        result = asyncio.run(canary(args))
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: redact private startup errors
        result = {'ok': False, 'error_type': type(exc).__name__}
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result.get('ok') else 1)
