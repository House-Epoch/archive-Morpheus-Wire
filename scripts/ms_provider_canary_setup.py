"""Prepare an isolated operator canary with real public claims and wallet grants.

Only source intake and cloud/ledger prerequisites are created here. No provider
generation is invoked, no credit balance is minted and no production executor
registry is installed. One explicit run UUID keeps setup replay identifiable.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.usage_tracking import get_usage_tracker
from persistence import get_persistence_client
from pipeline.directing.image_compile import PROFILE_ID
from pipeline.media.billing import (
    create_media_execution_authorization,
    per_item_media_billing_enabled,
)
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from pipeline.production.runs import ProductionRuns
from pipeline.production.tariffs import Meter, TariffSnapshot
from pipeline.storyatom.adapter import (
    SubprocessStoryAtomEngine,
    current_authoring_revision,
)
from scripts.ms_provider_canary import (
    ADAPTIVE_CASES,
    ADAPTIVE_MOTION,
    CEILING,
    MEDIA_CASES,
    NEUTRAL_CASES,
    NEUTRAL_MOTION,
    OPENING,
    QUALITY_CASES,
    validate_spec,
)


async def prepare(args):
    if not args.reasoning_only and not per_item_media_billing_enabled():
        raise ValueError('Real per-item billing mode must be enabled before creating a media canary')
    quality = bool(getattr(args, 'quality_video_only', False))
    adaptive = bool(getattr(args, 'adaptive_seedance_only', False))
    neutral = bool(getattr(args, 'neutral_seedance_only', False)) or adaptive
    ceiling = 750_000 if neutral else 3_000_000 if args.reasoning_only or quality else CEILING
    run = str(UUID(args.run_id))
    project = 'ms-canary-' + UUID(run).hex[:16]
    origin, worker, job_key = 'ms-provider-canary-' + run, 'ms-canary-' + run, 'production_prepare'
    client = get_persistence_client()
    report = {'project_id': project, 'run_id': run, 'scope': 'real_wallet_operator_canary',
        'paid_posts': 0, 'operator_authorized_ceiling_micro_usd': ceiling}
    cloud = CloudArtifacts(client, namespace='production')
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as http:
            auth = await http.post(client.settings.url+'/auth/v1/token?grant_type=password',
                headers={'apikey': os.environ.get('SUPABASE_ANON_KEY') or os.environ['VITE_SUPABASE_ANON_KEY']},
                json={'email': os.environ['TEST_USER_EMAIL'], 'password': os.environ['TEST_USER_PASSWORD']})
            if auth.status_code != 200:
                raise ValueError('Existing test-account authentication required')
            user = auth.json()['user']['id']
        report['user_id'] = user
        wallet = await client.get_wallet(user)
        if wallet is None or wallet['balance_credits'] <= 0:
            raise ValueError('Existing funded real test wallet required')
        report['wallet_balance_before'] = wallet['balance_credits']
        projects = await client.select_rows('user_projects', filters={'id': 'eq.'+project, 'limit': '1'})
        if projects:
            if (projects[0]['owner_user_id'] != user
                    or (projects[0].get('concept') or {}).get('operator_canary_run_id') != run):
                raise ValueError('Existing project is outside this exact operator canary')
            budgets = await client.select_rows('morpheuswire_production_budgets', filters={'id': 'eq.'+run, 'limit': '1'})
            if budgets:
                raise ValueError('Canary budget already exists; recover its exact cloud control instead of creating another run')
        await client.upsert_rows('user_projects', {'id': project, 'owner_user_id': user,
            'owner_email': os.environ['TEST_USER_EMAIL'], 'name': 'MS provider canary - actual wallet',
            'concept': {'operator_canary_run_id': run, 'scope': 'transport fixtures, no story acceptance'}}, on_conflict='id')
        await client.upsert_rows('morpheuswire_projects', {'id': project, 'slug': project, 'owner_user_id': user,
            'name': 'MS provider canary - actual wallet', 'storage_prefix': project,
            'metadata': {'operator_canary_run_id': run}}, on_conflict='id')
        with TemporaryDirectory(prefix='morpheus-canary-intake-') as directory:
            scratch = Path(directory)/project
            source = scratch/'source_files'/'canary.txt'
            source.parent.mkdir(parents=True)
            source.write_text(ADAPTIVE_MOTION if adaptive else NEUTRAL_MOTION if neutral else OPENING + '\nThe archivist picks up the brass key and looks at it.\n', encoding='utf-8')
            (scratch/'onboarding_config.json').write_bytes(canonical({'projectId': project,
                'projectName': 'MS provider canary', 'scope': 'short-film', 'creativeFreedom': 'strict'}))
            engine = SubprocessStoryAtomEngine()
            result = await asyncio.to_thread(engine.intake, sandbox_root=scratch/'story_atom', project_id=project,
                name='MS provider canary', files=[source], freedom='strict', scope='short-film', frame_budget=2)
            if not result.ok:
                raise ValueError('Unpaid Story Atom source intake failed')
            revision = await asyncio.to_thread(current_authoring_revision, scratch)
            report['story_revision'] = revision
            report['sync'] = await client.sync_project_tree(scratch, include_story_atom_store=True, _skip_ensure_project=True)
        stamp = {key: 'canary-'+UUID(run).hex for key in ('coverage_revision', 'catalog_revision', 'look_revision',
            'board_revision', 'capability_revision', 'budget_revision')}
        stamp.update(branch_id='branch_canary', story_revision=revision)
        price_revision = 'provider-canary-20260905-'+UUID(run).hex
        plan = {'schema_version': '1.0.0', 'frame_mode': 'exact', 'requested_frames': 2, 'lower_frames': 2,
            'reserve_slots': 0, 'scene_allocations': [{'scene_id': 'scene_canary', 'minimum': 2, 'target': 2, 'maximum': 2}],
            'budget_revision': stamp['budget_revision'], 'tariff_revision': price_revision,
            'authorized_micro_usd': ceiling, 'repair_hold_micro_usd': 0, 'image_attempt_cap': 0 if args.reasoning_only or quality or neutral else 2,
            'video_attempt_cap': 0 if args.reasoning_only else 1 if neutral else 2 if quality else 5, 'agent_call_cap': 0 if quality or neutral else 1,
            'generated_video_ms_cap': 0 if args.reasoning_only else 4064 if adaptive else 4000 if neutral else 8084 if quality else 20_000,
            'delivered_video_ms_cap': 0 if args.reasoning_only else 4064 if adaptive else 4000 if neutral else 8084 if quality else 20_000, 'per_image_attempt_cap': 1, 'per_clip_attempt_cap': 1,
            'contract_repair_call_cap': 0, 'semantic_replan_cap': 0, 'upper_frames': 2}
        await ProductionRuns(client).create(project_id=project, user_id=user, run_id=run, authoring_revision=revision,
            plan=plan, revision_stamp=stamp, review_policy='human_every_frame', refs={})
        recorded = datetime.now(timezone.utc).isoformat()
        evidence = json.loads(args.evidence.read_text(encoding='utf-8'))
        if (evidence.get('generation_requests') != 0 or any(row.get('http_status') != 200
                for row in evidence['observations'].values())):
            raise ValueError('Exact successful authenticated read-only provider evidence required')
        evidence_ref = await cloud.put(project_id=project, user_id=user, content=canonical(evidence),
            media_type='application/json', role='manifest')
        pricing = {'format': 'ms.provider_tariff_evidence/v1', 'recorded_at': recorded,
            'scope': 'Provider generation API consumption; excludes purchasing credits or retail taxes on credit purchases',
            'sources': ['https://replicate.com/google/nano-banana-2-lite',
                'https://replicate.com/bytedance/seedance-2.5',
                'https://docs.x.ai/developers/models/grok-imagine-video-1.5',
                'https://docs.x.ai/developers/rest-api-reference/inference/models'],
            'image_micro_usd': 34000, 'xai_480p_micro_usd_per_second': 80000,
            **({'xai_1080p_micro_usd_per_second': 250000, 'xai_720p_micro_usd_per_second': 140000} if quality else {}),
            'xai_micro_usd_per_input_image': 10000, 'seedance_non_video_480p_micro_usd_per_second': 102800,
            'reasoning': evidence['observations']['reasoning_model']['model'], 'transport_canary_passed': False}
        price_ref = await cloud.put(project_id=project, user_id=user, content=canonical(pricing),
            media_type='application/json', role='manifest')
        def price(provider, model, operation, meters, **extra):
            return asdict(TariffSnapshot(price_revision, provider, model, operation, recorded,
                tuple(Meter(*meter) for meter in meters), **extra))
        tariffs = {
            'image': price('replicate', 'google/nano-banana-2-lite', 'image', [('output_images', 34000)], fees_and_taxes_included=True),
            'xai': price('xai', 'grok-imagine-video-1.5', 'image_to_video',
                [('generated_ms', 80000, 1000), ('input_images', 10000)], fees_and_taxes_included=True),
            'seedance': price('replicate', 'bytedance/seedance-2.5', 'image_to_video',
                [('generated_ms', 102800, 1000), ('input_images', 0)], fees_and_taxes_included=True),
            'reasoning': price('xai', 'grok-4.6', 'responses', [('input_tokens', 4), ('output_tokens', 12)],
                additional_max_micro_usd=500_000),
        }
        if quality:
            tariffs.update({name: price('xai', 'grok-imagine-video-1.5', operation,
                [('generated_ms', amount, 1000), ('input_images', 10000)], fees_and_taxes_included=True)
                for name, amount, operation in [('xai_1080p', 250000, 'image_to_video'), ('xai_720p', 140000, 'reference_to_video')]})
        source_refs = []
        if neutral:
            from types import SimpleNamespace

            from pipeline.directing.visual_preparation import _legacy_bytes

            rows = await client.select_rows('morpheuswire_project_assets', filters={
                'id': 'eq.'+args.opening_artifact, 'project_id': 'eq.'+args.opening_project,
                'asset_kind': 'eq.location_asset' if adaptive else 'eq.prop_asset', 'limit': '2'})
            if len(rows) != 1 or rows[0]['content_type'] not in {'image/png', 'image/jpeg'}:
                raise ValueError('One exact existing project-owned product plate required')
            runtime = SimpleNamespace(client=client, cloud=cloud, identity={'project_id': args.opening_project, 'user_id': user})
            pixels = await _legacy_bytes(runtime, rows[0], 20_000_000)
            if adaptive:
                from pipeline.directing.media import _dimensions

                width, height = _dimensions(pixels, rows[0]['content_type'], 40_000_000)
                if not 1.7 <= width / height <= 1.85 or '/primary/' not in rows[0]['logical_path']:
                    raise ValueError('Adaptive canary requires one clean wide primary location plate')
                state_rows = await client.select_rows('morpheuswire_project_assets', filters={
                    'project_id': 'eq.'+args.opening_project, 'logical_path': 'eq.graph/production_state.json', 'limit': '2'})
                if len(state_rows) != 1:
                    raise ValueError('Exact current location ledger required')
                state = json.loads(await _legacy_bytes(runtime, state_rows[0], 20_000_000))
                matches = [value for value in state.get('artifacts', {}).values()
                    if value.get('status') == 'complete' and value.get('image_artifact_id') == rows[0]['logical_path']
                    and value.get('artifact_content_hash') == rows[0]['checksum_sha256']]
                if not matches:
                    raise ValueError('Selected location plate is not current in its owned ledger')
            copied = await cloud.put(project_id=project, user_id=user, content=pixels, media_type=rows[0]['content_type'], role='frame')
            if copied.sha256 != rows[0]['checksum_sha256']:
                raise ValueError('Existing product plate pixels changed')
            source_refs.append(copied.reference())
            provenance = await cloud.put(project_id=project, user_id=user, content=canonical({
                'format': 'ms.canary_source_copy/v1', 'source_project_id': args.opening_project,
                'source_asset': rows[0], 'copied_reference': copied.reference(), 'human_accepted': False,
                'scope': 'Independent adaptive empty-room availability probe; no prior acceptance claim.' if adaptive else
                    'Independent neutral product availability probe; not a retry or evasion of earlier rejected human inputs.'}),
                media_type='application/json', role='manifest')
            report['source_copy_proofs'] = [provenance.reference()]
        if quality:
            from pipeline.production.media_contract import require_clean_media_contract
            for source_id in (args.opening_artifact, args.closing_artifact):
                previous, pixels = await cloud.read(project_id=args.opening_project, user_id=user,
                    artifact_id=source_id, maximum_bytes=20_000_000)
                if previous.media_type != 'image/jpeg' or previous.role != 'frame':
                    raise ValueError('Quality canary must reuse the verified original JPEG frames')
                proofs = await client.select_rows('morpheuswire_media_contract_checks', filters={
                    'output_reference->>artifact_id': 'eq.'+source_id, 'limit': '2'})
                if len(proofs) != 1:
                    raise ValueError('Exact existing clean paid frame proof required')
                paid = await client.select_rows('morpheuswire_production_attempts', filters={
                    'id': 'eq.'+proofs[0]['attempt_id'], 'run_id': 'eq.'+proofs[0]['run_id'],
                    'status': 'eq.complete', 'outcome': 'eq.delivered', 'artifact_id': 'eq.'+source_id, 'limit': '1'})
                if len(paid) != 1 or paid[0].get('actual_micro_usd') is None:
                    raise ValueError('Original image must be actually settled before canary reuse')
                await require_clean_media_contract(client, cloud, project_id=args.opening_project, user_id=user,
                    run_id=proofs[0]['run_id'], attempt_id=proofs[0]['attempt_id'], output_reference=previous.reference())
                copied = await cloud.put(project_id=project, user_id=user, content=pixels, media_type=previous.media_type, role='frame')
                if copied.sha256 != previous.sha256:
                    raise ValueError('Cross-project canary pixels changed')
                source_refs.append(copied.reference())
                provenance = await cloud.put(project_id=project, user_id=user, content=canonical({
                    'format': 'ms.canary_source_copy/v1', 'source_project_id': args.opening_project,
                    'source_reference': previous.reference(), 'copied_reference': copied.reference(),
                    'source_attempt_id': proofs[0]['attempt_id'], 'human_accepted': False}), media_type='application/json', role='manifest')
                report.setdefault('source_copy_proofs', []).append(provenance.reference())
        reasoning_input = None
        if args.reasoning_only:
            from scripts.ms_canary_reasoning_input import prepare as prepare_reasoning
            from scripts.ms_provider_canary import LIMITS
            previous, pixels = await cloud.read(project_id=args.opening_project, user_id=user,
                artifact_id=args.opening_artifact, maximum_bytes=20_000_000)
            opening = await cloud.put(project_id=project, user_id=user, content=pixels,
                media_type=previous.media_type, role='frame')
            if opening.sha256 != previous.sha256:
                raise ValueError('Cross-project canary pixels changed')
            reasoning_input = await prepare_reasoning(cloud=cloud, project_id=project, user_id=user, run_id=run,
                revision=stamp, plan=plan, opening_reference=opening.reference(), limits=LIMITS)
        spec = validate_spec({'format': 'ms.provider_canary/v1', 'project_id': project, 'user_id': user, 'run_id': run,
            'authorized_micro_usd': ceiling, 'new_calls_expires_at': (datetime.now(timezone.utc)+timedelta(hours=6)).isoformat(),
            'evidence_references': [evidence_ref.reference(), price_ref.reference(), *report.get('source_copy_proofs', [])], 'tariffs': tariffs,
            'cases': ['reasoning'] if args.reasoning_only else list(ADAPTIVE_CASES) if adaptive else list(NEUTRAL_CASES) if neutral else list(QUALITY_CASES) if quality else list(MEDIA_CASES),
            'reasoning_input_reference': reasoning_input, 'image_request_profile_id': PROFILE_ID,
            **({'source_image_references': source_refs} if quality or neutral else {})})
        control = await cloud.put(project_id=project, user_id=user, content=canonical(spec), media_type='application/json', role='manifest')
        report['control_reference'] = control.reference()
        for stage in (() if args.reasoning_only else ('clips',) if quality or neutral else ('frames', 'clips')):
            grant = await create_media_execution_authorization(project_dir=Path(project), stage=stage, actor_id=user,
                estimated_max_usd=ceiling/1_000_000, idempotency_key=run+':'+stage, authoring_revision=revision, persistence=client,
                metadata={'mode': 'ms.director', 'production_run_id': run, 'budget_revision': stamp['budget_revision'],
                    'operator_canary_control': control.reference()})
            if not grant or grant['status'] != 'authorized':
                raise ValueError('Exact real media wallet grant must exist before claiming the canary job')
        queued = await client.update_pipeline_job(project_id=project, job_key=job_key, status='queued', progress=0,
            message='Explicitly authorized provider canary; no story take acceptance', target_phase=0,
            owner_user_id=user, cancel_requested=False, payload={'worker_origin': origin, 'dispatch_revision': 'dev',
                'provider_canary_control': control.reference(), 'provider_canary_run_id': run})
        claimed = await client.claim_pipeline_job(worker, worker_origin=origin, worker_revision='dev')
        if not claimed or claimed['id'] != queued['id'] or claimed['project_id'] != project:
            raise ValueError('Exact uniquely routed real canary worker claim unavailable')
        tracker = get_usage_tracker()
        if tracker is None:
            raise ValueError('Durable usage tracker unavailable')
        usage = await tracker.start_job(project_id=project, job_type='provider_canary', user_id=user,
            pipeline_job_id=claimed['id'], run_id=run, metadata={'provider_canary_control': control.reference(),
                'operator_authorized_micro_usd': ceiling})
        await tracker.drain_pending()
        binding = {'job_id': claimed['id'], 'fence_token': claimed['project_fence_token'],
            'fence_version': claimed['project_fence_version'], 'usage_job_id': usage.id}
        report.update(binding=binding, worker_name=worker, worker_origin=origin, job_key=job_key,
            provider_posts=0, status='prepared_real_wallet_no_provider_post')
        saved = await cloud.put(project_id=project, user_id=user, content=canonical(report), media_type='application/json', role='manifest')
        await client.update_pipeline_job_if_owned(project_id=project, job_key=job_key, worker_name=worker,
            project_fence_token=binding['fence_token'], project_fence_version=binding['fence_version'],
            payload={'provider_canary_setup': saved.reference(), 'provider_canary_usage_job_id': usage.id})
        return {**report, 'setup_reference': saved.reference()}
    finally:
        await client.aclose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--reasoning-only', action='store_true')
    scope.add_argument('--quality-video-only', action='store_true')
    scope.add_argument('--neutral-seedance-only', action='store_true')
    scope.add_argument('--adaptive-seedance-only', action='store_true')
    parser.add_argument('--opening-project')
    parser.add_argument('--opening-artifact')
    parser.add_argument('--closing-artifact')
    args = parser.parse_args()
    try:
        result = asyncio.run(prepare(args))
    except Exception as exc:  # noqa: BLE001 - bare-except-ok: safe setup diagnostic; no provider call exists here
        import traceback
        result = {'status': 'setup_requires_attention', 'error_type': type(exc).__name__, 'provider_posts': 0,
            'locations': [{'file': Path(row.filename).name, 'line': row.lineno} for row in traceback.extract_tb(exc.__traceback__)[-4:]]}
    args.report.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))
