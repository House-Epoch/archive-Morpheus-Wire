"""Opt-in hosted board/restart proof with synthetic media and no provider calls.

Actual migrations run in a uniquely owned disposable Postgres schema. Actual
Supabase Storage holds a test project's inputs/images/observations. Application
production tables are untouched except that explicitly named test project and
its immutable asset index. This is not human review or cinematic-quality proof.
MS_POSTGRES_TEST_DSN and the normal Supabase/test-account settings stay private.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import httpx
import psycopg
from PIL import Image
from psycopg import sql
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.directing.media import (
    DirectorMediaLimits,
    ImageSelection,
    prepare_image_director,
)
from pipeline.directing.prompts import COMMON_SECTIONS, RELEASE, ROOT
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import ProductionBoard, canonical, digest

NAMESPACE = 'ms-frame-acceptance-20260905'
LIMITS = DirectorMediaLimits(8, 1_000_000, 4_000_000, 1_000_000)
MIGRATIONS = ['20260905120000_ms_production_budget.sql', '20260905140000_ms_frame_acceptance.sql']


def connect():
    conn = psycopg.connect(os.environ['MS_POSTGRES_TEST_DSN'], autocommit=True, connect_timeout=15)
    conn.execute("set lock_timeout='15s'; set statement_timeout='30s'")
    return conn


class ProbeClient:
    """Storage is real; only the new board/budget RPCs are schema-isolated."""
    def __init__(self, storage, namespace):
        if not re.fullmatch(r'ms_frame_probe_[a-f0-9]{32}', namespace):
            raise ValueError('Isolated probe namespace required')
        self.storage, self.namespace = storage, namespace
        self.enabled, self.settings = storage.enabled, storage.settings
        self.capture_commit = False

    def __getattr__(self, name):
        return getattr(self.storage, name)

    def invoke(self, name, params):
        with connect() as conn:
            conn.execute('set role service_role')
            query = sql.SQL('select {}.{}({})').format(sql.Identifier(self.namespace), sql.Identifier(name),
                sql.SQL(',').join(sql.SQL('{} => %s').format(sql.Identifier(key)) for key in params))
            return conn.execute(query, [Jsonb(v) if isinstance(v, (dict, list)) else v for v in params.values()]).fetchone()[0]

    async def rpc(self, name, params):
        if self.capture_commit and name == 'morpheuswire_commit_frame_acceptance':
            return params
        return await asyncio.to_thread(self.invoke, name, params)

    async def select_rows(self, table, *, filters, columns=None):
        if table != 'morpheuswire_production_frame_acceptances':
            return await self.storage.select_rows(table, filters=filters, columns=columns)

        def read():
            with connect() as conn:
                conn.execute('set role service_role')
                row = conn.execute(sql.SQL('select to_jsonb(a) from {}.morpheuswire_production_frame_acceptances a where id=%s and run_id=%s').format(
                    sql.Identifier(self.namespace)), (filters['id'][3:], filters['run_id'][3:])).fetchone()
                return [row[0]] if row else []
        return await asyncio.to_thread(read)


def fixture(name):
    return json.loads((ROOT / f'vendors/story_atom/tests/fixtures/ms_handoff/valid-{name}.json').read_text())


async def recover(request):
    storage = get_persistence_client()
    if storage is None:
        raise RuntimeError('Supabase configuration required')
    try:
        cloud = CloudArtifacts(storage, namespace=NAMESPACE)
        artifact, raw = await cloud.read(project_id=request['project_id'], user_id=request['user_id'],
            artifact_id=request['request_reference']['artifact_id'], maximum_bytes=LIMITS.max_total_bytes)
        if artifact.reference() != request['request_reference']:
            raise ValueError('Recovery manifest changed')
        options = json.loads(raw)
        board = ProductionBoard(ProbeClient(storage, request['namespace']), namespace=NAMESPACE, limits=LIMITS)
        result = await board.commit(**options)
        state = await board.snapshot(project_id=request['project_id'], user_id=request['user_id'], run_id=options['run_id'])
        return {'replayed': result['replayed'], 'acceptance_id': result['acceptance']['id'],
                'current_revision_stamp': result['current_revision_stamp'], 'next_frame_id': state['next_frame_id'],
                'record_digest': digest(result['acceptance']['record']), 'process_id': os.getpid()}
    finally:
        await storage.aclose()


async def probe():
    storage = get_persistence_client()
    if storage is None:
        raise RuntimeError('Supabase configuration required')
    namespace = 'ms_frame_probe_' + uuid4().hex
    report = {'at': datetime.now(timezone.utc).isoformat(), 'namespace': namespace, 'checks': {},
        'scope': 'Hosted Postgres transactions, real Supabase Storage, fresh Python recovery; synthetic media and paid-operation receipts',
        'limitations': ['No provider calls or real charges', 'No human/LLM media inspection or cinematic-quality claim',
                       'No production schema migration, worker wiring, Studio generation or live deployment proof']}
    created = False
    try:
        email = os.environ.get('TEST_ACCOUNT_USER') or os.environ.get('TEST_USER_EMAIL')
        anon = os.environ.get('SUPABASE_ANON_KEY') or os.environ.get('VITE_SUPABASE_ANON_KEY')
        async with httpx.AsyncClient(timeout=30) as http:
            response = await http.post(storage.settings.url+'/auth/v1/token?grant_type=password',
                headers={'apikey': anon}, json={'email': email, 'password': os.environ['TEST_USER_PASSWORD']})
            if response.status_code != 200:
                raise RuntimeError('Test account sign-in failed')
            user = response.json()['user']['id']
        project = 'ms-test-'+uuid4().hex[:16]
        report['project_id'] = project
        await storage.upsert_rows('user_projects', {'id': project, 'owner_user_id': user, 'owner_email': email,
            'name': 'MS synthetic frame acceptance proof', 'concept': {'test_namespace': NAMESPACE}}, on_conflict='id')
        await storage.upsert_rows('morpheuswire_projects', {'id': project, 'slug': project, 'owner_user_id': user,
            'name': 'MS synthetic frame acceptance proof', 'storage_prefix': project,
            'metadata': {'test_namespace': NAMESPACE}}, on_conflict='id')
        run, job, fence = (str(uuid4()) for _ in range(3))
        with connect() as conn:
            conn.execute(sql.SQL('create schema {}').format(sql.Identifier(namespace)))
            created = True
            conn.execute(sql.SQL('revoke all on schema {} from public,anon,authenticated').format(sql.Identifier(namespace)))
            conn.execute(sql.SQL('grant usage on schema {} to service_role').format(sql.Identifier(namespace)))
            conn.execute(sql.SQL('set search_path to {}').format(sql.Identifier(namespace)))
            conn.execute('''create table users(id uuid primary key);
                create table user_projects(id text primary key,owner_user_id uuid);
                create table morpheuswire_pipeline_jobs(id uuid primary key);
                create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,
                  checksum_sha256 text,byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
                create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
                create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);''')
            conn.execute('insert into users values (%s)', (user,))
            conn.execute('insert into user_projects values (%s,%s)', (project, user))
            conn.execute('insert into morpheuswire_pipeline_jobs values (%s)', (job,))
            conn.execute("insert into morpheuswire_project_execution_fences values (%s,'held',%s,1,%s,now()+interval '1 hour')", (project, fence, job))
            conn.execute(sql.SQL('grant select,insert,update on all tables in schema {} to service_role').format(sql.Identifier(namespace)))
            report['migration_sha256'] = {}
            for filename in MIGRATIONS:
                source = (ROOT / 'supabase/migrations' / filename).read_text()
                report['migration_sha256'][filename] = sha256(source.encode()).hexdigest()
                body = source.replace('\nbegin;', '\n', 1).rstrip().removesuffix('commit;')
                assert not re.search(r'^\s*(begin|commit|rollback)\s*;', body, re.MULTILINE | re.IGNORECASE)
                body = body.replace('public.', namespace+'.').replace('auth.users', namespace+'.users')
                body = body.replace('search_path = public, pg_temp', f'search_path = {namespace}, pg_temp')
                conn.execute(body)
        client = ProbeClient(storage, namespace)
        board = ProductionBoard(client, namespace=NAMESPACE, limits=LIMITS)
        cloud = board.cloud
        revision = fixture('context')['revision']
        plan = {'budget_revision': revision['budget_revision'], 'tariff_revision': 'synthetic-tariff',
            'authorized_micro_usd': 1000, 'repair_hold_micro_usd': 0, 'image_attempt_cap': 20, 'video_attempt_cap': 4,
            'agent_call_cap': 60, 'generated_video_ms_cap': 10000, 'delivered_video_ms_cap': 6000,
            'per_image_attempt_cap': 3, 'per_clip_attempt_cap': 2, 'contract_repair_call_cap': 2, 'semantic_replan_cap': 1, 'upper_frames': 3}
        ids = {'p_run_id': run, 'p_owner_user_id': user}
        await client.rpc('morpheuswire_create_production_budget', {**ids, 'p_project_id': project, 'p_plan': plan, 'p_revision_stamp': revision})

        async def put(value, role, *, pixels=False):
            artifact = await cloud.put(project_id=project, user_id=user, content=value if pixels else canonical(value),
                media_type='image/png' if pixels else 'application/json', role=role)
            rows = await storage.select_rows('morpheuswire_project_assets', filters={'id': 'eq.'+artifact.artifact_id, 'project_id': 'eq.'+project})
            keys = ['id', 'project_id', 'asset_kind', 'checksum_sha256', 'byte_size', 'storage_bucket', 'storage_object_path', 'content_type', 'metadata']
            with connect() as conn:
                conn.execute(sql.SQL('insert into {}.morpheuswire_project_assets ({}) values ({}) on conflict do nothing').format(
                    sql.Identifier(namespace), sql.SQL(',').join(map(sql.Identifier, keys)), sql.SQL(',').join(sql.Placeholder() for _ in keys)),
                    [Jsonb(rows[0][k]) if k == 'metadata' else rows[0][k] for k in keys])
            return artifact.reference()

        def pixels(color):
            buffer = BytesIO()
            Image.new('RGB', (16, 12), color).save(buffer, format='PNG')
            return buffer.getvalue()

        coverage = fixture('coverage-plan')
        intents = []
        for n in range(1, 4):
            intent = fixture('frame-intent')
            intent.update(frame_id=f'frame_{n:04d}', ordinal=n)
            intents.append(intent)
        coverage.update(frame_intents=intents, budget_revision=revision['budget_revision'],
            scene_allocations=[{'scene_id': 'scene_01', 'minimum': 3, 'target': 3, 'maximum': 3}])
        coverage_reference = await put(coverage, 'intent')
        fence_args = {'job_id': job, 'fence_token': fence, 'fence_version': 1}
        await board.register(project_id=project, user_id=user, run_id=run, revision_stamp=revision,
            coverage_reference=coverage_reference, review_policy='human_every_frame', **fence_args)
        anchor = await put(pixels('red'), 'identity', pixels=True)

        async def paid(target, category, artifact, stamp):
            attempt, request = str(uuid4()), str(uuid4())
            tariff = {'revision': 'synthetic-tariff', 'provider': 'synthetic-no-provider', 'model': 'synthetic', 'operation': 'synthetic',
                'maximum_micro_usd': 1, 'meters': [{'name': 'request', 'maximum_quantity': 1, 'micro_usd_per_unit': 1, 'units_per_price': 1}]}
            attempt_ids = {**ids, 'p_attempt_id': attempt}
            await client.rpc('morpheuswire_reserve_production_attempt', {**attempt_ids, 'p_target_id': target, 'p_category': category,
                'p_repair': False, 'p_request_digest': 'a'*64, 'p_tariff_snapshot': tariff, 'p_revision_stamp': stamp,
                'p_maximum_micro_usd': 1, 'p_generated_ms': 0, 'p_purpose': 'normal'})
            await client.rpc('morpheuswire_begin_production_submission', {**attempt_ids, 'p_job_id': job,
                'p_fence_token': fence, 'p_fence_version': 1, 'p_request_digest': 'a'*64})
            await client.rpc('morpheuswire_record_production_receipt', {**attempt_ids, 'p_request_digest': 'a'*64,
                'p_provider_request_id': request, 'p_receipt': {'provider': 'synthetic-no-provider', 'request_id': request, 'response_digest': 'a'*64}})
            await client.rpc('morpheuswire_settle_production_attempt', {**attempt_ids, 'p_actual_micro_usd': 1,
                'p_actual_generated_ms': 0, 'p_outcome': 'delivered', 'p_artifact_id': artifact['artifact_id'],
                'p_terminal_receipt': {'request_id': request, 'status': 'succeeded', 'response_digest': 'a'*64,
                    'actual_micro_usd': 1, 'actual_generated_ms': 0}})
            return attempt

        async def candidate(index, color):
            state = await board.snapshot(project_id=project, user_id=user, run_id=run)
            intent = intents[index]
            context = fixture('context')
            context.update(context_manifest_id='context_'+uuid4().hex, target_id=intent['frame_id'], revision=state['revision_stamp'],
                prior_accepted_artifact_ids=[], observation_ids=[], required_ids=[intent['frame_id']], loaded_ids=[intent['frame_id']])
            selections = [ImageSelection(anchor, ('variant_mara_coat',), ('identity',))]
            observations = []
            predecessor = state['slots'][index-1]['acceptance'] if index else None
            if predecessor:
                record = predecessor['record']
                selections.append(ImageSelection(record['artifact'], (predecessor['frame_id'],), ('previous_frame',)))
                observations.append(record['observation'])
                _, content = await cloud.read(project_id=project, user_id=user, artifact_id=record['observation']['artifact_id'])
                context['prior_accepted_artifact_ids'] = [record['artifact']['artifact_id']]
                context['observation_ids'] = [json.loads(content)['observation_id']]
                context['required_ids'] += context['prior_accepted_artifact_ids'] + context['observation_ids']
                context['loaded_ids'] = list(context['required_ids'])
            task = {section: {} for section in COMMON_SECTIONS}
            task['PROJECT'] = {'project_id': project}
            task['CALL'] = {'prompt_release': RELEASE, 'agent_role': 'image_director', 'decision_id': 'decision_'+uuid4().hex,
                'reference_binding_ids': ['ref_identity', 'ref_previous'], 'context_manifest': context, 'execution_mode': 'evaluation'}
            task['TARGET_FRAME'] = {'intent': intent, 'intent_sha256': digest(intent), 'pinned_references': None}
            task['EXECUTION'] = {'operation_options': []}
            prepared = await prepare_image_director(cloud=cloud, project_id=project, user_id=user, task=task,
                selections=selections, observation_references=observations, required_visual_artifact_ids=[anchor['artifact_id']], limits=LIMITS)
            input_reference = await put(prepared.record(), 'manifest')
            direction = fixture('agent-envelope')
            result = direction['result']
            result.update(frame_id=intent['frame_id'], intent_sha256=digest(intent), revision=state['revision_stamp'],
                context_manifest_id=context['context_manifest_id'], decision_id=task['CALL']['decision_id'],
                observed_artifact_ids=context['prior_accepted_artifact_ids'], change=[])
            result['references'] = [{'binding_id': 'ref_identity', 'artifact_id': anchor['artifact_id'],
                'variant_id': 'variant_mara_coat', 'role': 'identity', 'reason': 'Synthetic identity transport fixture'}]
            direction.update(context_id=context['context_manifest_id'], decision_summary=result['decision_summary'])
            direction_reference = await put(direction, 'observation')
            image = await put(pixels(color), 'frame', pixels=True)
            observation = fixture('observation')
            observation.update(observation_id='observation_'+uuid4().hex, artifact_id=image['artifact_id'], intent_id=intent['frame_id'],
                context_manifest_id=context['context_manifest_id'], recommendation='review', facts=['Synthetic solid-color image'],
                uncertainties=['No model inspected this fixture'], summary='Synthetic persistence test; no visual acceptance claim')
            observation['evidence'][0].update(artifact_id=image['artifact_id'], description='Synthetic pixels')
            observation_reference = await put(observation, 'observation')
            return {'project_id': project, 'user_id': user, 'run_id': run, 'acceptance_id': str(uuid4()), 'frame_id': intent['frame_id'],
                'expected_revision_stamp': state['revision_stamp'], 'board_revision': 'board_'+uuid4().hex,
                'predecessor_take_id': predecessor['id'] if predecessor else None, 'input_reference': input_reference,
                'direction_reference': direction_reference, 'artifact_reference': image, 'observation_reference': observation_reference,
                'director_attempt_id': await paid(intent['frame_id']+':director', 'agent', direction_reference, state['revision_stamp']),
                'observer_attempt_id': await paid(intent['frame_id']+':observer', 'agent', observation_reference, state['revision_stamp']),
                'image_attempt_id': await paid(intent['frame_id'], 'image', image, state['revision_stamp']),
                'review_mode': 'human', 'review_reason': 'Synthetic isolated transaction fixture; not a human media-quality approval', **fence_args}

        first = await candidate(0, 'blue')
        result = await board.commit(**first)
        request_reference = await put(first, 'manifest')
        expected = digest(result['acceptance']['record'])
        del first, result
        process = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).resolve()), '--recover',
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            output, _ = await asyncio.wait_for(process.communicate(canonical({'project_id': project, 'user_id': user,
                'namespace': namespace, 'request_reference': request_reference})), timeout=60)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode:
            raise RuntimeError('Fresh process acceptance recovery failed')
        recovered = json.loads(output)
        assert recovered['replayed'] and recovered['record_digest'] == expected and recovered['next_frame_id'] == 'frame_0002'
        assert recovered['process_id'] != os.getpid()
        report['checks']['fresh_process_rehydrates_exact_evidence_and_replays_once'] = True
        second = await candidate(1, 'green')
        await board.commit(**second)
        third = await candidate(2, 'yellow')
        await board.commit(**third)
        assert (await board.snapshot(project_id=project, user_id=user, run_id=run))['next_frame_id'] is None
        report['checks']['each_frame_commits_with_actual_prior_image_and_observation'] = True
        replacement = await candidate(0, 'purple')
        client.capture_commit = True
        payload = await board.commit(**replacement)
        client.capture_commit = False
        alternate = {**deepcopy(payload), 'p_acceptance_id': str(uuid4()), 'p_board_revision': 'board_'+uuid4().hex}
        barrier = Barrier(2, timeout=20)

        def race_call(params):
            with connect() as conn:
                conn.execute('set role service_role')
                pid = conn.execute('select pg_backend_pid()').fetchone()[0]
                barrier.wait()
                query = sql.SQL('select {}.morpheuswire_commit_frame_acceptance({})').format(sql.Identifier(namespace),
                    sql.SQL(',').join(sql.SQL('{} => %s').format(sql.Identifier(k)) for k in params))
                try:
                    value = conn.execute(query, [Jsonb(v) if isinstance(v, dict) else v for v in params.values()]).fetchone()[0]
                    return {'pid': pid, 'ok': True, 'invalidated': value['acceptance']['invalidated_frame_ids']}
                except psycopg.Error as exc:
                    return {'pid': pid, 'ok': False, 'code': exc.diag.message_primary}

        with ThreadPoolExecutor(max_workers=2) as pool:
            races = list(pool.map(race_call, [payload, alternate]))
        assert races[0]['pid'] != races[1]['pid'] and sum(r['ok'] for r in races) == 1
        assert next(r['code'] for r in races if not r['ok']) == 'production_revision_or_state_conflict'
        assert next(r['invalidated'] for r in races if r['ok']) == ['frame_0002', 'frame_0003']
        report['races'] = races
        report['checks']['independent_sessions_commit_one_board_revision'] = True
        with connect() as conn:
            count, delivered = conn.execute(sql.SQL('select (select count(*) from {}.morpheuswire_production_frame_acceptances where run_id=%s),'
                '(select count(*) from {}.morpheuswire_production_attempts where run_id=%s and outcome=\'delivered\')').format(
                    sql.Identifier(namespace), sql.Identifier(namespace)), (run, run)).fetchone()
        assert (count, delivered) == (4, 12)
        final_state = await board.snapshot(project_id=project, user_id=user, run_id=run)
        assert final_state['next_frame_id'] == 'frame_0002' and final_state['slots'][1]['acceptance'] is None
        report['checks']['replacement_invalidates_dependents_and_retains_paid_history'] = True
        report.update(run_id=run, final_revision_stamp=final_state['revision_stamp'], recovery=recovered)
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: durable redacted failure and nonzero exit
        report['error_type'] = type(exc).__name__
        report['error_location'] = [{'file': Path(frame.filename).name, 'line': frame.lineno}
                                    for frame in traceback.extract_tb(exc.__traceback__)[-4:]]
        if isinstance(exc, psycopg.Error) and (exc.diag.message_primary or '').startswith('production_'):
            report['error_code'] = exc.diag.message_primary
    finally:
        if created:
            try:
                with connect() as conn:
                    assert re.fullmatch(r'ms_frame_probe_[a-f0-9]{32}', namespace)
                    assert conn.execute('select nspowner=(select oid from pg_roles where rolname=current_user) from pg_namespace where nspname=%s', (namespace,)).fetchone() == (True,)
                    conn.execute(sql.SQL('drop schema {} cascade').format(sql.Identifier(namespace)))
                    assert conn.execute('select count(*) from pg_namespace where nspname=%s', (namespace,)).fetchone()[0] == 0
                report['checks']['owned_isolated_schema_removed'] = True
            except Exception as exc:  # noqa: BLE001 -- bare-except-ok: cleanup failure prevents a pass
                report['cleanup_error_type'] = type(exc).__name__
        report['ok'] = len(report['checks']) == 5 and 'error_type' not in report and 'cleanup_error_type' not in report
        report['storage_cleanup'] = 'Isolated synthetic project and immutable artifacts retained for audit'
        await storage.aclose()
    return report


if __name__ == '__main__':
    try:
        result = asyncio.run(recover(json.load(sys.stdin)) if '--recover' in sys.argv else probe())
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: redact connection/configuration failures
        result = {'ok': False, 'error_type': type(exc).__name__}
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result.get('ok', True) else 1)
