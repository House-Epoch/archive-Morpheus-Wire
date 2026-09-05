"""Crash-injection proof: actual paid-director service, hosted SQL and Storage.

Only the xAI HTTP endpoint is intercepted with deterministic synthetic replies;
no real model or monetary charge occurs. New production migrations run solely
in an owned disposable schema. A fresh process recovers using durable IDs only.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import traceback
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
from PIL import Image
from psycopg import sql
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.directing.media import ImageSelection, prepare_image_director
from pipeline.directing.paid import (
    DirectorModelRoute,
    PaidDirectorError,
    PaidImageDirector,
    XaiResponsesTransport,
)
from pipeline.directing.prompts import COMMON_SECTIONS, RELEASE, ROOT
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.tariffs import Meter, TariffSnapshot
from scripts.ms_frame_acceptance_probe import LIMITS, ProbeClient, connect, fixture

MIGRATIONS = ['20260905120000_ms_production_budget.sql', '20260905140000_ms_frame_acceptance.sql',
              '20260905150000_ms_attempt_manifests.sql', '20260905151000_ms_director_usage.sql']
NAMESPACE = 'ms-paid-director-20260905'


class InjectedCrash(RuntimeError):
    pass


class Client(ProbeClient):
    async def select_rows(self, table, *, filters, columns=None):
        if table not in {'morpheuswire_production_budgets', 'morpheuswire_production_attempts'}:
            return await super().select_rows(table, filters=filters, columns=columns)
        terms = {key: value[3:] for key, value in filters.items() if key != 'limit' and value.startswith('eq.')}
        if len(terms) != len(filters)-(1 if 'limit' in filters else 0):
            raise ValueError('Only exact probe row filters are supported')
        with connect() as conn:
            conn.execute('set role service_role')
            query = sql.SQL('select to_jsonb(a) from {}.{} a where {} limit 1').format(sql.Identifier(self.namespace),
                sql.Identifier(table), sql.SQL(' and ').join(sql.SQL('{}=%s').format(sql.Identifier(key)) for key in terms))
            return [row[0] for row in conn.execute(query, list(terms.values())).fetchall()]

    async def _request(self, method, path, **kwargs):
        result = await self.storage._request(method, path, **kwargs)
        if method == 'POST' and path == '/rest/v1/morpheuswire_project_assets':
            row = kwargs['json']
            keys = ['id', 'project_id', 'asset_kind', 'checksum_sha256', 'byte_size', 'storage_bucket', 'storage_object_path', 'content_type', 'metadata']
            with connect() as conn:
                conn.execute(sql.SQL('insert into {}.morpheuswire_project_assets ({}) values ({}) on conflict do nothing').format(
                    sql.Identifier(self.namespace), sql.SQL(',').join(map(sql.Identifier, keys)), sql.SQL(',').join(sql.Placeholder() for _ in keys)),
                    [Jsonb(row[k]) if k == 'metadata' else row[k] for k in keys])
        return result


def no_http(request):
    raise AssertionError('Recovery from durable response must not call a provider')


def transport(handler):
    return XaiResponsesTransport(api_key='synthetic-not-a-real-key', timeout_seconds=30,
        maximum_response_bytes=4_000_000, _transport=httpx.MockTransport(handler))


async def recover(request):
    storage = get_persistence_client()
    http = transport(no_http)
    try:
        service = PaidImageDirector(Client(storage, request['namespace']), transport=http, limits=LIMITS, namespace=NAMESPACE)
        result = await service.execute(**request['execute'])
        return {'status': result['status'], 'attempt_status': result['attempt']['status'],
                'actual_micro_usd': result['attempt']['actual_micro_usd'], 'output_reference': result['output_reference'],
                'response_reference': result['attempt']['response_manifest'], 'process_id': os.getpid()}
    finally:
        await http.aclose()
        await storage.aclose()


async def probe():
    storage = get_persistence_client()
    namespace = 'ms_frame_probe_'+uuid4().hex
    created = False
    clients = []
    report = {'at': datetime.now(timezone.utc).isoformat(), 'namespace': namespace, 'checks': {},
        'scope': 'Actual PaidImageDirector, real Supabase Storage and hosted isolated SQL, intercepted synthetic xAI HTTP',
        'limitations': ['No real model call, charge, wallet debit or media-quality approval',
                       'No production migration, worker/Studio wiring or main merge']}
    try:
        email = os.environ.get('TEST_ACCOUNT_USER') or os.environ.get('TEST_USER_EMAIL')
        anon = os.environ.get('SUPABASE_ANON_KEY') or os.environ.get('VITE_SUPABASE_ANON_KEY')
        async with httpx.AsyncClient(timeout=30) as auth:
            response = await auth.post(storage.settings.url+'/auth/v1/token?grant_type=password', headers={'apikey': anon},
                json={'email': email, 'password': os.environ['TEST_USER_PASSWORD']})
            if response.status_code != 200:
                raise RuntimeError('Test account sign-in failed')
            user = response.json()['user']['id']
        project, job, fence, usage_job = 'ms-test-'+uuid4().hex[:16], str(uuid4()), str(uuid4()), str(uuid4())
        report['project_id'] = project
        await storage.upsert_rows('user_projects', {'id': project, 'owner_user_id': user, 'owner_email': email,
            'name': 'MS synthetic paid-director recovery', 'concept': {'test_namespace': NAMESPACE}}, on_conflict='id')
        await storage.upsert_rows('morpheuswire_projects', {'id': project, 'slug': project, 'owner_user_id': user,
            'name': 'MS synthetic paid-director recovery', 'storage_prefix': project, 'metadata': {'test_namespace': NAMESPACE}}, on_conflict='id')
        with connect() as conn:
            conn.execute(sql.SQL('create schema {}').format(sql.Identifier(namespace)))
            created = True
            conn.execute(sql.SQL('revoke all on schema {} from public,anon,authenticated').format(sql.Identifier(namespace)))
            conn.execute(sql.SQL('grant usage on schema {} to service_role').format(sql.Identifier(namespace)))
            conn.execute(sql.SQL('set search_path to {}').format(sql.Identifier(namespace)))
            conn.execute('''create table users(id uuid primary key); create table user_projects(id text primary key,owner_user_id uuid);
                create table morpheuswire_pipeline_jobs(id uuid primary key);
                create table morpheuswire_usage_jobs (like public.morpheuswire_usage_jobs including defaults including generated including constraints);
                alter table morpheuswire_usage_jobs add primary key(id);
                create table morpheuswire_token_usage (like public.morpheuswire_token_usage including defaults including generated including constraints);
                alter table morpheuswire_token_usage add primary key(id);
                create table morpheuswire_project_assets(id uuid primary key,project_id text,asset_kind text,checksum_sha256 text,
                  byte_size bigint,storage_bucket text,storage_object_path text,content_type text,metadata jsonb);
                create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
                create table morpheuswire_project_execution_fences(project_id text primary key,status text,lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);''')
            conn.execute('insert into users values (%s)', (user,))
            conn.execute('insert into user_projects values (%s,%s)', (project, user))
            conn.execute('insert into morpheuswire_pipeline_jobs values (%s)', (job,))
            conn.execute("insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,job_type,status) values (%s,%s,%s,%s,'frame_generation','running')",
                (usage_job, project, user, job))
            conn.execute("insert into morpheuswire_project_execution_fences values (%s,'held',%s,1,%s,now()+interval '1 hour')", (project, fence, job))
            conn.execute(sql.SQL('grant select,insert,update on all tables in schema {} to service_role').format(sql.Identifier(namespace)))
            report['migration_sha256'] = {}
            for filename in MIGRATIONS:
                source = (ROOT / 'supabase/migrations' / filename).read_text()
                report['migration_sha256'][filename] = sha256(source.encode()).hexdigest()
                body = source.replace('\nbegin;', '\n', 1).rstrip().removesuffix('commit;')
                assert not re.search(r'^\s*(begin|commit|rollback)\s*;', body, re.MULTILINE | re.IGNORECASE)
                conn.execute(body.replace('public.', namespace+'.').replace('auth.users', namespace+'.users').replace(
                    'search_path = public, pg_temp', f'search_path = {namespace}, pg_temp'))
        client = Client(storage, namespace)
        cloud = CloudArtifacts(client, namespace=NAMESPACE)

        async def put(value, role):
            return (await cloud.put(project_id=project, user_id=user, content=canonical(value),
                media_type='application/json', role=role)).reference()

        image = BytesIO()
        Image.new('RGB', (16, 12), 'red').save(image, format='PNG')
        prior = await cloud.put(project_id=project, user_id=user, content=image.getvalue(), media_type='image/png', role='frame')
        observation = fixture('observation')
        observation.update(artifact_id=prior.artifact_id, recommendation='review', uncertainties=['Synthetic fixture; no model observed it'])
        observation['evidence'][0]['artifact_id'] = prior.artifact_id
        observation_ref = await put(observation, 'observation')
        context = fixture('context')
        for key in ('required_ids', 'loaded_ids', 'prior_accepted_artifact_ids'):
            context[key] = [prior.artifact_id if v == 'asset_frame_0001' else v for v in context[key]]
        task = {section: {} for section in COMMON_SECTIONS}
        task['PROJECT'] = {'project_id': project}
        task['CALL'] = {'prompt_release': RELEASE, 'agent_role': 'image_director', 'decision_id': 'synthetic_decision',
            'reference_binding_ids': ['ref_previous'], 'context_manifest': context, 'execution_mode': 'production'}
        task['TARGET_FRAME'] = {'intent': fixture('frame-intent'), 'intent_sha256': digest(fixture('frame-intent')), 'pinned_references': None}
        task['EXECUTION'] = {'operation_options': []}
        prepared = await prepare_image_director(cloud=cloud, project_id=project, user_id=user, task=task,
            selections=[ImageSelection(prior.reference(), ('frame_0001',), ('previous_frame',))],
            observation_references=[observation_ref], required_visual_artifact_ids=[prior.artifact_id], limits=LIMITS)
        input_reference = await put(prepared.record(), 'manifest')
        envelope = fixture('agent-envelope')
        envelope['result'].update(decision_id=task['CALL']['decision_id'], observed_artifact_ids=[prior.artifact_id],
            intent_sha256=task['TARGET_FRAME']['intent_sha256'], references=[{'binding_id': 'ref_previous',
                'artifact_id': prior.artifact_id, 'variant_id': None, 'role': 'previous_frame', 'reason': 'Synthetic prior-frame binding'}])
        envelope['decision_summary'] = envelope['result']['decision_summary']
        model_route = DirectorModelRoute('synthetic-model', 100_000, 1000, TariffSnapshot('synthetic-tariff', 'xai',
            'synthetic-model', 'responses', report['at'], (Meter('input_tokens', 1), Meter('output_tokens', 2)), fees_and_taxes_included=True))
        plan = {'budget_revision': context['revision']['budget_revision'], 'tariff_revision': 'synthetic-tariff',
            'authorized_micro_usd': 1_000_000, 'repair_hold_micro_usd': 0, 'image_attempt_cap': 20, 'video_attempt_cap': 4,
            'agent_call_cap': 60, 'generated_video_ms_cap': 10000, 'delivered_video_ms_cap': 6000,
            'per_image_attempt_cap': 3, 'per_clip_attempt_cap': 2, 'contract_repair_call_cap': 2, 'semantic_replan_cap': 1, 'upper_frames': 3}

        async def make_run(handler):
            run, attempt = str(uuid4()), str(uuid4())
            await client.rpc('morpheuswire_create_production_budget', {'p_run_id': run, 'p_owner_user_id': user,
                'p_project_id': project, 'p_plan': plan, 'p_revision_stamp': context['revision']})
            http = transport(handler)
            clients.append(http)
            service = PaidImageDirector(client, transport=http, limits=LIMITS, namespace=NAMESPACE)
            await service.reserve(project_id=project, user_id=user, run_id=run, attempt_id=attempt,
                input_reference=input_reference, route=model_route, usage_job_id=usage_job)
            return service, {'project_id': project, 'user_id': user, 'run_id': run, 'attempt_id': attempt,
                'job_id': job, 'fence_token': fence, 'fence_version': 1}

        body = {'id': 'synthetic-'+uuid4().hex, 'status': 'completed', 'model': 'synthetic-model',
            'usage': {'cost_in_usd_ticks': 1234567, 'input_tokens': 100, 'output_tokens': 40,
                'input_tokens_details': {'cached_tokens': 25}, 'output_tokens_details': {'reasoning_tokens': 10}},
            'output': [{'type': 'message', 'role': 'assistant',
                'content': [{'type': 'output_text', 'text': json.dumps(envelope)}]}]}
        methods = []

        async def provider(request):
            methods.append(request.method)
            if request.method == 'POST':
                sent = json.loads(request.content)
                assert sent['input'][0]['content'] == prepared.assembled.instruction
                assert sent['input'][1]['content'][2]['type'] == 'input_image'
            else:
                assert request.url.path == '/v1/responses/'+body['id']
            return httpx.Response(200, json=body)

        service, execute_args = await make_run(provider)
        original_receipt = service.budget.record_receipt

        async def crash_after_receipt(**kwargs):
            await original_receipt(**kwargs)
            raise InjectedCrash('after durable receipt')

        service.budget.record_receipt = crash_after_receipt
        try:
            await service.execute(**execute_args)
            raise AssertionError('Crash was not injected')
        except InjectedCrash:
            pass
        http = transport(provider)
        clients.append(http)
        service = PaidImageDirector(Client(storage, namespace), transport=http, limits=LIMITS, namespace=NAMESPACE)

        async def crash_before_settlement(**kwargs):
            raise InjectedCrash('after cloud response and output, before settlement')

        service.budget.settle_attempt = crash_before_settlement
        try:
            await service.execute(**execute_args)
            raise AssertionError('Crash was not injected')
        except InjectedCrash:
            pass
        assert methods == ['POST', 'GET']
        report['checks']['receipt_recovery_retrieves_same_response_without_second_post'] = True
        process = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).resolve()), '--recover',
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            output, _ = await asyncio.wait_for(process.communicate(canonical({'namespace': namespace, 'execute': execute_args})), timeout=60)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode:
            raise RuntimeError('Fresh paid director process failed')
        recovered = json.loads(output)
        assert recovered['status'] == 'direction_ready' and recovered['actual_micro_usd'] == 124
        assert recovered['process_id'] != os.getpid()
        report['checks']['fresh_process_settles_cloud_response_without_provider_or_scratch'] = True
        replay_http = transport(no_http)
        clients.append(replay_http)
        replay_service = PaidImageDirector(Client(storage, namespace), transport=replay_http, limits=LIMITS, namespace=NAMESPACE)
        replay = await replay_service.execute(**execute_args)
        assert replay['status'] == 'direction_ready' and replay['output_reference'] == recovered['output_reference']
        budget = await service.budget.snapshot(project_id=project, user_id=user, run_id=execute_args['run_id'])
        assert budget['committed_micro_usd'] == 124 and budget['held_micro_usd'] == 0 and budget['counters']['agent_call_cap'] == 1
        report['checks']['settled_replay_keeps_one_charge_and_one_attempt'] = True
        with connect() as conn:
            rows = conn.execute(sql.SQL('select id,usage_job_id,provider_cost_ticks,canonical_cost_usd,input_tokens,output_tokens,cached_input_tokens,reasoning_tokens from {}.morpheuswire_token_usage where id=%s').format(
                sql.Identifier(namespace)), (execute_args['attempt_id'],)).fetchall()
        assert len(rows) == 1 and str(rows[0][1]) == usage_job and rows[0][2] == 1234567
        assert str(rows[0][3]) == '0.0001234567' and rows[0][4:] == (75, 30, 25, 10)
        report['checks']['fresh_process_commits_exact_usage_once_with_budget_settlement'] = True
        report['usage_job_id'] = usage_job
        unknown_calls = []

        async def unknown(request):
            unknown_calls.append(request.method)
            raise httpx.ReadTimeout('Synthetic unknown outcome', request=request)

        uncertain, uncertain_args = await make_run(unknown)
        try:
            await uncertain.execute(**uncertain_args)
            raise AssertionError('Expected unknown submission')
        except PaidDirectorError:
            pass
        result = await uncertain.execute(**uncertain_args)
        assert result['status'] == 'operator_reconciliation' and unknown_calls == ['POST']
        assert result['attempt']['maximum_micro_usd'] == 102000 and result['attempt']['actual_micro_usd'] is None
        report['checks']['unknown_submission_keeps_hold_without_repurchase'] = True
        empty_body = {'id': 'synthetic-'+uuid4().hex, 'status': 'completed', 'model': 'synthetic-model',
            'usage': {'cost_in_usd_ticks': 10001}, 'output': []}
        empty, empty_args = await make_run(lambda request: httpx.Response(200, json=empty_body))
        result = await empty.execute(**empty_args)
        assert result['status'] == 'needs_input' and result['attempt']['actual_micro_usd'] == 2
        assert result['attempt']['response_manifest'] and result['attempt']['artifact_id']
        report['checks']['empty_paid_response_is_persisted_and_charged_without_hidden_retry'] = True
        missing_body = {'id': 'synthetic-'+uuid4().hex, 'status': 'completed', 'model': 'synthetic-model', 'output': []}
        missing, missing_args = await make_run(lambda request: httpx.Response(200, json=missing_body))
        result = await missing.execute(**missing_args)
        assert result['status'] == 'awaiting_actual_cost' and result['attempt']['actual_micro_usd'] is None
        assert result['attempt']['response_manifest'] and result['attempt']['status'] == 'submitted'
        report['checks']['missing_actual_cost_remains_held_with_cloud_response'] = True
        report.update(primary_run_id=execute_args['run_id'], primary_attempt_id=execute_args['attempt_id'], recovery=recovered,
            synthetic_provider_methods=methods, unknown_run_id=uncertain_args['run_id'], missing_cost_run_id=missing_args['run_id'])
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: redacted evidence and nonzero result
        report['error_type'] = type(exc).__name__
        report['error_location'] = [{'file': Path(frame.filename).name, 'line': frame.lineno}
                                    for frame in traceback.extract_tb(exc.__traceback__)[-5:]]
    finally:
        if created:
            try:
                with connect() as conn:
                    assert re.fullmatch(r'ms_frame_probe_[a-f0-9]{32}', namespace)
                    assert conn.execute('select nspowner=(select oid from pg_roles where rolname=current_user) from pg_namespace where nspname=%s', (namespace,)).fetchone() == (True,)
                    conn.execute(sql.SQL('drop schema {} cascade').format(sql.Identifier(namespace)))
                report['checks']['owned_isolated_schema_removed'] = True
            except Exception as exc:  # noqa: BLE001 -- bare-except-ok: cleanup failure prevents a pass
                report['cleanup_error_type'] = type(exc).__name__
        for http in clients:
            await http.aclose()
        await storage.aclose()
    report['ok'] = len(report['checks']) == 8 and 'error_type' not in report and 'cleanup_error_type' not in report
    report['storage_cleanup'] = 'Isolated synthetic project and immutable artifacts retained for audit'
    return report


if __name__ == '__main__':
    try:
        result = asyncio.run(recover(json.load(sys.stdin)) if '--recover' in sys.argv else probe())
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: redact private configuration failures
        result = {'ok': False, 'error_type': type(exc).__name__}
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result.get('ok', True) else 1)
