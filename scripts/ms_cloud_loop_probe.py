"""Opt-in hosted SQL/Storage loop proof using explicitly synthetic records.

Every new migration runs in an owned disposable schema. Existing public wallet
column definitions are copied, but no public wallet rows/functions are invoked.
No provider request, monetary debit, model inspection or human acceptance is
claimed. A new process reconstructs accepted output from cloud-only authority.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import traceback
from copy import deepcopy
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

import httpx
import psycopg
from PIL import Image
from psycopg import sql
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.production.board import canonical, digest
from pipeline.production.output import ProductionOutput, ProductionOutputError
from scripts.ms_director_probe_schema import create_schema
from scripts.ms_frame_acceptance_probe import connect
from scripts.ms_paid_director_probe import Client

NAMESPACE = 'ms-cloud-loop-20260905'


class LoopClient(Client):
    def query(self, statement, values=()):
        with connect() as conn:
            conn.execute(sql.SQL('set search_path to {}').format(sql.Identifier(self.namespace)))
            conn.execute('set role service_role')
            cursor = conn.execute(statement, [Jsonb(value) if isinstance(value, (dict, list)) else value for value in values])
            return cursor.fetchall() if cursor.description else []

    async def call(self, name, values):
        if not re.fullmatch('[a-z_]+', name):
            raise ValueError('Explicit isolated RPC name required')
        statement = sql.SQL('select {}.{}({})').format(sql.Identifier(self.namespace),
            sql.Identifier('morpheuswire_' + name), sql.SQL(',').join(sql.Placeholder() for _ in values))
        return (await asyncio.to_thread(self.query, statement, values))[0][0]


async def expect_error(client, name, args, code):
    try:
        await client.call(name, args)
    except psycopg.Error as exc:
        if code not in (exc.diag.message_primary or ''):
            raise AssertionError('Unexpected SQL error class') from exc
    else:
        raise AssertionError('Expected SQL guard did not reject')


async def recover(request):
    storage = get_persistence_client()
    try:
        service = ProductionOutput(LoopClient(storage, request['namespace']), namespace=NAMESPACE)
        identity = {'project_id': request['project_id'], 'user_id': request['user_id']}
        _, raw = await service.cloud.read(**identity, artifact_id=request['checkpoint']['artifact_id'])
        checkpoint = json.loads(raw)
        assert digest(checkpoint) == request['checkpoint']['sha256']
        assert not Path(checkpoint['discarded_scratch']).exists()
        current = await service.current(**identity, previews=False)
        assert current['frames_complete'] and current['clips_complete']
        assert [row['id'] for row in current['frames']] == checkpoint['frame_ids']
        assert [row['id'] for row in current['clips']] == checkpoint['clip_ids']
        assert current['fingerprint'] == checkpoint['fingerprint']
        exports = {}
        with TemporaryDirectory(prefix='ms-cloud-loop-recovered-') as directory:
            for kind in ('images', 'clips'):
                result = await service.export(**identity, projection=current, kind=kind, destination=Path(directory))
                with ZipFile(result['path']) as archive:
                    suffix = '.png' if kind == 'images' else '.mp4'
                    assert len([name for name in archive.namelist() if name.endswith(suffix)]) == 2
                exports[kind] = {'artifact': result['artifact'], 'manifest': result['manifest']}
        assert not Path(directory).exists()
        for result in exports.values():
            artifact, content = await service.cloud.read(**identity, artifact_id=result['artifact']['artifact_id'])
            assert artifact.reference() == result['artifact'] and content[:2] == b'PK'
        return {'process_id': os.getpid(), 'fingerprint': current['fingerprint'],
            'exports': exports, 'scratch_deleted': True, 'cloud_export_rehydrated': True}
    finally:
        await storage.aclose()


async def probe(*, stop_only=False):
    storage = get_persistence_client()
    namespace = 'ms_frame_probe_' + uuid4().hex
    created = False
    report = {'at': datetime.now(timezone.utc).isoformat(), 'namespace': namespace, 'checks': {},
        'scope': 'Hosted isolated SQL with current migrations and baseline wallet column definitions; real Supabase Storage; fresh-process accepted output recovery',
        'limitations': ['All provider receipts, pricing, review records and clip bytes are synthetic fixtures',
            'No provider HTTP, wallet debit, model/video/audio inspection or human quality approval',
            'No installed shared-SDK, paid worker, Studio UI or deployment proof',
            'Clip ZIP preserves synthetic bytes; this probe does not exercise MP4 decoding or final-film assembly']}
    if stop_only:
        report['scope'] = 'Focused hosted isolated SQL and real Storage evidence for owner Stop on a parked job; no provider or worker runtime'
    try:
        # Fail before any mutation if the configured hosted DB is unavailable.
        with connect() as conn:
            assert conn.execute('select 1').fetchone() == (1,)
        report['checks']['hosted_database_ready'] = True
        email = os.environ.get('TEST_ACCOUNT_USER') or os.environ['TEST_USER_EMAIL']
        anon = os.environ.get('SUPABASE_ANON_KEY') or os.environ['VITE_SUPABASE_ANON_KEY']
        async with httpx.AsyncClient(timeout=30) as http:
            response = await http.post(storage.settings.url + '/auth/v1/token?grant_type=password',
                headers={'apikey': anon}, json={'email': email, 'password': os.environ['TEST_USER_PASSWORD']})
            if response.status_code != 200:
                raise RuntimeError('Test account sign-in failed')
            user = response.json()['user']['id']
        project, run, job, fence, usage = 'ms-test-' + uuid4().hex[:16], *[str(uuid4()) for _ in range(4)]
        report.update(project_id=project, run_id=run, usage_job_id=usage)
        await storage.upsert_rows('user_projects', {'id': project, 'owner_user_id': user, 'owner_email': email,
            'name': 'Synthetic MS cloud loop validation', 'concept': {'test_namespace': NAMESPACE}}, on_conflict='id')
        await storage.upsert_rows('morpheuswire_projects', {'id': project, 'slug': project, 'owner_user_id': user,
            'name': 'Synthetic MS cloud loop validation', 'storage_prefix': project,
            'metadata': {'test_namespace': NAMESPACE}}, on_conflict='id')
        report['migration_sha256'] = create_schema(namespace, project, user, job, fence, usage, include_loop=True)
        created = True
        report['checks']['all_current_ms_migrations_compiled_in_owned_schema'] = True
        client = LoopClient(storage, namespace)
        service = ProductionOutput(client, namespace=NAMESPACE)
        cloud = service.cloud
        identity = {'project_id': project, 'user_id': user}

        async def put(value, role, mime='application/json'):
            content = value if isinstance(value, bytes) else canonical(value)
            return (await cloud.put(**identity, content=content, media_type=mime, role=role)).reference()

        revision = {'story_revision': 'story-v1', 'coverage_revision': 'coverage-v1', 'look_revision': 'look-v1',
            'catalog_revision': 'catalog-v1', 'board_revision': 'board-v1', 'capability_revision': 'cap-v1',
            'budget_revision': 'budget-v1', 'branch_id': 'main'}
        plan = {'budget_revision': 'budget-v1', 'tariff_revision': 'tariff-v1', 'authorized_micro_usd': 1000,
            'repair_hold_micro_usd': 0, 'image_attempt_cap': 20, 'video_attempt_cap': 4, 'agent_call_cap': 60,
            'generated_video_ms_cap': 10000, 'delivered_video_ms_cap': 6000, 'per_image_attempt_cap': 3,
            'per_clip_attempt_cap': 2, 'contract_repair_call_cap': 2, 'semantic_replan_cap': 1, 'upper_frames': 6}
        if stop_only:
            await client.call('create_production_budget', [run, project, user, plan, revision])
            await stop_probe(client, put, report, project, user, run, job, fence, usage, revision, parked=True)
        else:
            frame_intents = [{'frame_id': f'frame-{n}', 'scene_id': 'scene-1', 'ordinal': n,
                'narrative_purpose': 'Synthetic cloud persistence fixture'} for n in (1, 2)]
            clip_intents = [{'clip_id': f'clip-{n}', 'scene_id': 'scene-1', 'ordinal': n,
                'required_frame_ids': [f'frame-{n}']} for n in (1, 2)]
            coverage = await put({'coverage_revision': revision['coverage_revision'], 'frame_intents': frame_intents}, 'intent')
            lane = await put({'format': 'morpheus.clip_lane/v1', 'clip_intents': clip_intents}, 'intent')
            context = {'format': 'ms.director_runtime/v1', 'mode': 'ms.director', 'run_id': run, 'project_id': project,
                'authoring_revision': 'synthetic-authoring-v1', 'revision_stamp': revision, 'review_policy': 'human_every_frame',
                'refs': {'coverage': coverage, 'clip_lane': lane}, 'prerequisites': []}
            context_ref = await put(context, 'manifest')
            assert await client.call('production_output_snapshot', [project, user]) is None
            await client.call('create_production_run', [run, project, user, plan, context, context_ref])
            for name in ('production_board_snapshot', 'production_clip_snapshot'):
                empty = await client.call(name, [run, user])
                assert empty['lane'] is None and empty['slots'] == []
            report['checks']['new_run_has_registerable_empty_lanes'] = True
            frame_slots = [{key: item[key] for key in ('frame_id', 'scene_id')} | {'intent_sha256': digest(item)} for item in frame_intents]
            await client.call('register_frame_lane', [run, user, revision, coverage, frame_slots, 'human_every_frame', job, fence, 1])

            async def snapshot(stage='board'):
                return await client.call('production_' + stage + '_snapshot', [run, user])

            async def settled(target, category, output, stamp, input_ref, generated=0):
                attempt, request = str(uuid4()), 'synthetic-' + uuid4().hex
                sha = input_ref['sha256']
                tariff = {'revision': 'tariff-v1', 'provider': 'synthetic', 'model': 'synthetic', 'operation': 'synthetic',
                    'maximum_micro_usd': 1, 'meters': [{'name': 'request', 'maximum_quantity': 1, 'micro_usd_per_unit': 1, 'units_per_price': 1}]}
                await client.call('reserve_production_request', [run, user, attempt, target, category, False, sha, tariff, stamp, 1, generated, 'normal', input_ref])
                await client.call('begin_production_submission', [run, user, attempt, job, fence, 1, sha])
                await client.call('record_production_receipt', [run, user, attempt, sha, request, {'request_id': request, 'provider': 'synthetic', 'response_digest': sha}])
                await client.call('settle_production_attempt', [run, user, attempt, 1, generated, 'delivered', output['artifact_id'],
                    {'request_id': request, 'status': 'succeeded', 'response_digest': sha, 'actual_micro_usd': 1, 'actual_generated_ms': generated}])
                return attempt

            for index, item in enumerate(frame_intents):
                state = await snapshot()
                image = BytesIO()
                Image.new('RGB', (32, 24), ('red', 'blue')[index]).save(image, format='PNG')
                record = {'format': 'morpheus.frame_acceptance/v1', 'intent_sha256': digest(item), 'operation': 'generate',
                    'input': await put({'synthetic': 'frame-input', 'frame': item['frame_id']}, 'manifest'),
                    'direction': await put({'result': {'synthetic': True}}, 'observation'),
                    'observation': await put({'synthetic': 'No image was inspected'}, 'observation'),
                    'artifact': await put(image.getvalue(), 'frame', 'image/png'),
                    'review': {'mode': 'human', 'reason': 'Synthetic SQL fixture, no actual human quality review', 'reviewer_user_id': user}}
                request_ref = await put({'payload': {'input': {'prompt': 'Synthetic fixture prompt ' + item['frame_id']}}}, 'manifest')
                for key, suffix, category, output, source in (
                        ('director_attempt_id', ':director', 'agent', record['direction'], record['input']),
                        ('observer_attempt_id', ':observer', 'agent', record['observation'], record['input']),
                        ('image_attempt_id', '', 'image', record['artifact'], request_ref)):
                    record[key] = await settled(item['frame_id'] + suffix, category, output, state['revision_stamp'], source)
                await client.call('commit_frame_acceptance', [run, user, str(uuid4()), item['frame_id'], state['revision_stamp'],
                    'board-' + uuid4().hex, state['slots'][index - 1]['accepted_take_id'] if index else None, record, job, fence, 1])
            current = await service.current(**identity, previews=False)
            assert current['frames_complete'] and not current['clips_complete']
            with TemporaryDirectory(prefix='ms-cloud-loop-missing-') as directory:
                try:
                    await service.export(**identity, projection=current, kind='film', destination=Path(directory))
                except ProductionOutputError:
                    pass
                else:
                    raise AssertionError('Incomplete accepted clips must block film export')
            report['checks']['real_cloud_frames_project_in_order_and_incomplete_film_is_blocked'] = True

            state = await snapshot()
            clip_slots = [{key: item[key] for key in ('clip_id', 'scene_id', 'required_frame_ids')} |
                {'intent_sha256': digest(item)} for item in clip_intents]
            await client.call('register_clip_lane', [run, user, state['revision_stamp'], lane, clip_slots, 'human_every_clip', job, fence, 1])
            acceptances = []
            for index, item in enumerate(clip_intents):
                state, frames = await snapshot('clip'), await snapshot()
                frame = frames['slots'][index]
                record = {'format': 'morpheus.clip_acceptance/v1', 'intent_sha256': digest(item), 'operation': 'image_to_video',
                    'delivery': {'start_ms': 0, 'end_ms': 3000}, 'timing': {'generated_duration_ms': 3000, 'returned_duration_ms': 3000,
                        'delivered_start_ms': 0, 'delivered_end_ms': 3000, 'source_duration_ms': None}, 'measured_media': {'duration_ms': 3000},
                    'frame_takes': [{'frame_id': frame['frame_id'], 'acceptance_id': frame['accepted_take_id'], 'artifact': frame['acceptance']['record']['artifact']}],
                    'review': {'mode': 'human', 'reason': 'Synthetic SQL fixture, no actual human quality review', 'reviewer_user_id': user}}
                for key in ('input', 'request', 'observation_evidence', 'director_request', 'observer_request'):
                    record[key] = await put({'synthetic': key, 'clip': item['clip_id'], 'profile': {'provider': 'xai'},
                        'payload': {'prompt': 'Synthetic fixture prompt'}}, 'manifest')
                record['request_digest'] = record['request']['sha256']
                record['direction'] = await put({'result': {'synthetic': True}}, 'observation')
                record['observation'] = await put({'synthetic': 'No video or audio was inspected'}, 'observation')
                record['artifact'] = await put(b'SYNTHETIC NON-VIDEO FIXTURE ' + item['clip_id'].encode(), 'clip', 'video/mp4')
                for key, suffix, category, output, source, generated in (
                        ('director_attempt_id', ':director', 'agent', record['direction'], record['director_request'], 0),
                        ('observer_attempt_id', ':observer', 'agent', record['observation'], record['observer_request'], 0),
                        ('video_attempt_id', '', 'video', record['artifact'], record['request'], 3000)):
                    record[key] = await settled(item['clip_id'] + suffix, category, output, state['revision_stamp'], source, generated)
                args = [run, user, str(uuid4()), item['clip_id'], state['revision_stamp'], 'board-' + uuid4().hex,
                    state['slots'][index - 1]['accepted_take_id'] if index else None, record, job, fence, 1]
                stale = deepcopy(args)
                stale[-1] = 2
                await expect_error(client, 'commit_clip_acceptance', stale, 'stale_fence')
                automatic = deepcopy(args)
                automatic[7]['review']['mode'] = 'automatic'
                await expect_error(client, 'commit_clip_acceptance', automatic, 'human_review_required')
                if index == 0:
                    extension = deepcopy(args)
                    extension[7]['operation'] = 'extend'
                    extension[7]['timing'].update(source_duration_ms=2000, returned_duration_ms=5000)
                    extension[7]['measured_media']['duration_ms'] = 5000
                    await expect_error(client, 'commit_clip_acceptance', extension, 'extension_source_duplicated')
                assert not (await client.call('commit_clip_acceptance', args))['replayed']
                assert (await client.call('commit_clip_acceptance', args))['replayed']
                acceptances.append(args)
            current = await service.current(**identity, previews=False)
            assert current['frames_complete'] and current['clips_complete']
            report['checks']['clip_order_replay_fence_review_and_extension_accounting_guards'] = True

            # Exercise the new wallet binding and atomic usage settlement entirely
            # inside the isolated schema. This deliberately does not debit money.
            await wallet_probe(client, put, report, project, user, run, job, fence, usage, (await snapshot())['revision_stamp'])
            claim = [run, user, job, fence, 1]
            assert (await client.call('validate_paid_recovery_claim', claim))['valid']
            await expect_error(client, 'validate_paid_recovery_claim', [run, user, job, fence, 2], 'stale_fence')
            await expect_error(client, 'validate_paid_recovery_claim', [run, str(uuid4()), job, fence, 1], 'run_forbidden')
            report['checks']['paid_recovery_requires_current_owned_claim'] = True
            # Wallet settlement changes budget totals, therefore capture a fresh
            # snapshot fingerprint before the restart checkpoint.
            current = await service.current(**identity, previews=False)
            with TemporaryDirectory(prefix='ms-cloud-loop-discarded-') as directory:
                scratch = Path(directory).resolve()
                (scratch / 'worker-checkpoint.json').write_bytes(canonical(current))
            assert not scratch.exists()
            checkpoint = await put({'fingerprint': current['fingerprint'], 'frame_ids': ['frame-1', 'frame-2'],
                'clip_ids': ['clip-1', 'clip-2'], 'discarded_scratch': str(scratch)}, 'manifest')
            process = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).resolve()), '--recover',
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            try:
                output, _ = await asyncio.wait_for(process.communicate(canonical({'namespace': namespace, **identity, 'checkpoint': checkpoint})), 60)
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            if process.returncode:
                raise RuntimeError('Cloud-only output recovery process failed')
            restored = json.loads(output)
            assert restored['process_id'] != os.getpid() and restored['cloud_export_rehydrated']
            report['recovery'] = restored
            report['checks']['fresh_process_rehydrates_output_and_exports_after_scratch_deletion'] = True
            client.query('update morpheuswire_production_frame_slots set accepted_take_id=null where run_id=%s and frame_id=%s', [run, 'frame-1'])
            stale = await service.current(**identity, previews=False)
            assert not any(row['accepted'] for row in stale['frames'] + stale['clips'])
            assert client.query('select count(*) from morpheuswire_production_clip_acceptances where run_id=%s', [run])[0][0] == 2
            assert client.query('select counters from morpheuswire_production_budgets where id=%s', [run])[0][0]['delivered_video_ms_cap'] == 0
            report['checks']['source_frame_invalidation_hides_clips_but_preserves_paid_history'] = True
            await stop_probe(client, put, report, project, user, run, job, fence, usage, (await snapshot())['revision_stamp'])
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: redacted evidence, never provider/connection secret values
        report['error_type'] = type(exc).__name__
        report['error_location'] = [{'file': Path(frame.filename).name, 'line': frame.lineno}
            for frame in traceback.extract_tb(exc.__traceback__)[-5:]]
        if isinstance(exc, psycopg.Error) and re.fullmatch('[a-z_]+', exc.diag.message_primary or ''):
            report['error_code'] = exc.diag.message_primary
    finally:
        if created:
            try:
                with connect() as conn:
                    assert re.fullmatch(r'ms_frame_probe_[a-f0-9]{32}', namespace)
                    assert conn.execute('select nspowner=(select oid from pg_roles where rolname=current_user) from pg_namespace where nspname=%s', (namespace,)).fetchone() == (True,)
                    conn.execute(sql.SQL('drop schema {} cascade').format(sql.Identifier(namespace)))
                    assert conn.execute('select count(*) from pg_namespace where nspname=%s', (namespace,)).fetchone()[0] == 0
                report['checks']['owned_isolated_schema_removed_and_absence_verified'] = True
            except Exception as exc:  # noqa: BLE001 -- bare-except-ok: cleanup failure prevents success
                report['cleanup_error_type'] = type(exc).__name__
        await storage.aclose()
    report['storage_cleanup'] = 'Synthetic project and immutable artifacts retained for audit; no paid or production project rows'
    report['ok'] = len(report['checks']) == (4 if stop_only else 12) and 'error_type' not in report and 'cleanup_error_type' not in report
    return report


async def wallet_probe(client, put, report, project, user, run, job, fence, usage, stamp):
    attempt, wallet, token, authorization = [str(uuid4()) for _ in range(4)]
    request = 'synthetic-' + uuid4().hex
    input_ref = await put({'synthetic': 'wallet request'}, 'manifest')
    sha = input_ref['sha256']
    tariff = {'revision': 'tariff-v1', 'provider': 'replicate', 'model': 'synthetic-image', 'operation': 'image',
        'maximum_micro_usd': 11, 'meters': [{'name': 'output_images', 'maximum_quantity': 1, 'micro_usd_per_unit': 11, 'units_per_price': 1}]}
    await client.call('reserve_production_request', [run, user, attempt, 'wallet-fixture', 'image', False, sha, tariff, stamp, 11, 0, 'normal', input_ref])
    metadata = {'mode': 'ms.director', 'production_run_id': run, 'budget_revision': stamp['budget_revision']}
    client.query('''insert into morpheuswire_media_execution_authorizations(id,actor_id,project_id,stage,status,authoring_revision,idempotency_key,metadata)
        values(%s,%s,%s,'frames','authorized',%s,'synthetic-wallet-probe',%s)''', [authorization, user, project, stamp['story_revision'], metadata])
    client.query('''insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,item_id,input_hash,provider,model,
        stage,status,lease_token,max_cost_usd,metadata,usage_job_id,pipeline_job_id) values(%s,%s,%s,%s,'wallet-fixture',%s,'replicate','synthetic-image',
        'frames','reserved',%s,0.000011,%s,%s,%s)''', [wallet, authorization, user, project, sha, token,
            {'production_attempt_id': attempt, 'authoring_revision': stamp['story_revision'], **metadata}, usage, job])
    begin = [run, user, attempt, job, fence, 1, sha]
    await expect_error(client, 'begin_media_request', begin, 'wallet_required')
    await client.call('bind_production_media_wallet', [run, user, attempt, wallet, token])
    client.query('update morpheuswire_media_execution_authorizations set metadata=%s where id=%s',
        [{**metadata, 'production_run_id': str(uuid4())}, authorization])
    await expect_error(client, 'begin_media_request', begin, 'authorization_expired')
    client.query('update morpheuswire_media_execution_authorizations set metadata=%s where id=%s',
        [{**metadata, 'budget_revision': 'old-budget'}, authorization])
    await expect_error(client, 'begin_media_request', begin, 'authorization_expired')
    client.query('update morpheuswire_media_execution_authorizations set metadata=%s where id=%s', [metadata, authorization])
    client.query("update morpheuswire_media_execution_authorizations set status='revoked' where id=%s", [authorization])
    await expect_error(client, 'begin_media_request', begin, 'authorization_expired')
    client.query("update morpheuswire_media_execution_authorizations set status='authorized' where id=%s", [authorization])
    assert (await client.call('begin_media_request', begin))['may_submit']
    assert not (await client.call('begin_media_request', begin))['may_submit']
    await client.call('record_production_receipt', [run, user, attempt, sha, request, {'request_id': request, 'provider': 'replicate', 'response_digest': sha}])
    response = await put({'id': request, 'status': 'succeeded', 'synthetic': True}, 'observation')
    image = BytesIO()
    Image.new('RGB', (8, 8), 'green').save(image, format='PNG')
    artifact = await put(image.getvalue(), 'frame', 'image/png')
    await client.call('record_production_response', [run, user, attempt, sha, request, response])
    # Changing authoring eligibility after POST cannot discard its known ID.
    client.query("update morpheuswire_media_execution_authorizations set status='revoked' where id=%s", [authorization])
    recovered = await client.call('recover_production_attempt', [run, user, attempt])
    assert recovered['action'] == 'recover_same_request' and recovered['attempt']['provider_request_id'] == request
    assert recovered['attempt']['response_manifest'] == response
    report['checks']['wallet_binding_and_revocation_block_new_submission_but_preserve_known_receipt'] = True
    terminal = {'request_id': request, 'status': 'succeeded', 'response_digest': sha, 'actual_micro_usd': 11, 'actual_generated_ms': 0}
    args = [run, user, attempt, 11, 0, artifact['artifact_id'], terminal, 'observed_units_at_authorized_fee_inclusive_tariff', None]
    await expect_error(client, 'settle_media_request', args, 'wallet_unsettled')
    client.query("update morpheuswire_media_item_charges set status='settled',actual_cost_usd=0.000011,provider_request_id=%s,artifact_content_hash=%s,lease_token=null where id=%s",
        [request, artifact['sha256'], wallet])
    assert (await client.call('settle_media_request', args))['status'] == 'complete'
    await client.call('settle_media_request', args)
    rows = client.query('select usage_job_id,billing_item_id,estimated_cost_usd,provider_reported_cost_usd from morpheuswire_token_usage where id=%s', [attempt])
    assert len(rows) == 1 and str(rows[0][0]) == usage and str(rows[0][1]) == wallet
    assert float(rows[0][2]) == 0.000011 and rows[0][3] is None
    report['checks']['wallet_settlement_commits_one_usage_row_and_budget_atomically'] = True


async def stop_probe(client, put, report, project, user, run, job, fence, usage, stamp, *, parked=False):
    pending, uncertain, wallet, lease, authorization = [str(uuid4()) for _ in range(5)]
    source = await put({'synthetic': 'owner stop fixture'}, 'manifest')
    sha = source['sha256']
    tariff = {'revision': 'tariff-v1', 'provider': 'replicate', 'model': 'synthetic-image', 'operation': 'image',
        'maximum_micro_usd': 1, 'meters': [{'name': 'request', 'maximum_quantity': 1, 'micro_usd_per_unit': 1, 'units_per_price': 1}]}
    for attempt in (pending, uncertain):
        await client.call('reserve_production_request', [run, user, attempt, 'stop-' + attempt, 'image', False,
            sha, tariff, stamp, 1, 0, 'normal', source])
        client.query('update morpheuswire_production_attempts set usage_job_id=%s where id=%s', [usage, attempt])
    metadata = {'mode': 'ms.director', 'production_run_id': run, 'budget_revision': stamp['budget_revision'],
        'authoring_revision': stamp['story_revision'], 'production_attempt_id': pending}
    client.query('''insert into morpheuswire_media_execution_authorizations(id,actor_id,project_id,stage,status,authoring_revision,idempotency_key,metadata)
        values(%s,%s,%s,'frames','authorized',%s,%s,%s)''', [authorization, user, project, stamp['story_revision'], authorization, metadata])
    client.query('''insert into morpheuswire_media_item_charges(id,authorization_id,user_id,project_id,item_id,input_hash,provider,model,
        stage,status,lease_token,max_cost_usd,metadata,usage_job_id,pipeline_job_id) values(%s,%s,%s,%s,%s,%s,'replicate','synthetic-image',
        'frames','reserved',%s,0.000001,%s,%s,%s)''', [wallet, authorization, user, project, 'stop-' + pending, sha, lease, metadata, usage, job])
    await client.call('bind_production_media_wallet', [run, user, pending, wallet, lease])
    # Synthetic boundary crossed, deliberately no provider ID: never refund or
    # retry an unknown submission merely because the owner presses Stop.
    await client.call('begin_production_submission', [run, user, uncertain, job, fence, 1, sha])
    if parked:
        client.query("update morpheuswire_pipeline_jobs set status='error',cancel_requested=false,payload=%s where id=%s",
            [{'ms_director': {'mode': 'ms.director', 'run_id': run}, 'ms_director_usage_job_id': usage}, job])
        client.query("update morpheuswire_project_execution_fences set status='released',lease_token=null,owner_job_id=null where project_id=%s", [project])
        await expect_error(client, 'request_production_stop', [run, str(uuid4()), job], 'run_forbidden')
        queued = await client.call('request_production_stop', [run, user, job])
        assert queued['status'] == 'queued' and queued['cleanup_job_id'] != job
        assert (await client.call('request_production_stop', [run, user, job]))['cleanup_job_id'] == queued['cleanup_job_id']
        cleanup = queued['cleanup_job_id']
        assert client.query('select target_phase,active_phase,cancel_requested from morpheuswire_pipeline_jobs where id=%s', [cleanup])[0] == (0, 0, False)
        await expect_error(client, 'stop_unsubmitted_production', [run, user, cleanup, fence, 1], 'owner_stop_required')
        new_fence = str(uuid4())
        # Synthetic claim transition inside the owned schema. The actual Stop
        # transaction must now validate this distinct live worker fence.
        client.query("update morpheuswire_pipeline_jobs set status='running' where id=%s", [cleanup])
        client.query("update morpheuswire_project_execution_fences set status='held',lease_token=%s,owner_job_id=%s,fence_version=2,expires_at=now()+interval '1 hour' where project_id=%s",
            [new_fence, cleanup, project])
        await expect_error(client, 'stop_unsubmitted_production', [run, user, job, fence, 1], 'stale_fence')
        args = [run, user, cleanup, new_fence, 2]
    else:
        client.query('update morpheuswire_pipeline_jobs set cancel_requested=true where id=%s', [job])
        args = [run, user, job, fence, 1]
        await expect_error(client, 'stop_unsubmitted_production', [run, user, job, fence, 2], 'stale_fence')
    stopped = await client.call('stop_unsubmitted_production', args)
    assert stopped['canceled_attempt_ids'] == [pending] and stopped['unresolved_attempts'] == 1
    assert (await client.call('stop_unsubmitted_production', args))['canceled_attempt_ids'] == []
    assert client.query('select status from morpheuswire_media_item_charges where id=%s', [wallet])[0][0] == 'cancelled'
    assert client.query('select status from morpheuswire_production_attempts where id=%s', [uncertain])[0][0] == 'submitting'
    assert client.query('select held_micro_usd from morpheuswire_production_budgets where id=%s', [run])[0][0] == 1
    assert client.query('select count(*) from morpheuswire_credit_transactions')[0][0] == 0
    assert (await client.call('finish_production_usage', [*args, usage, 'canceled']))['reason'] == 'unresolved_attempts'
    report['checks']['parked_owner_stop_queues_distinct_fenced_cleanup_and_preserves_unknown_hold' if parked else
        'owner_stop_cancels_only_never_submitted_wallet_and_preserves_unknown_hold'] = True


if __name__ == '__main__':
    try:
        result = asyncio.run(recover(json.load(sys.stdin)) if '--recover' in sys.argv else probe(stop_only='--stop-only' in sys.argv))
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: connection/auth failures must remain redacted
        result = {'ok': False, 'error_type': type(exc).__name__}
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result.get('ok', True) else 1)
