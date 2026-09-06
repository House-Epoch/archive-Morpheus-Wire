"""Hosted isolated-schema replacement proof; no provider or public money writes."""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4, uuid5

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from persistence import get_persistence_client
from pipeline.directing.paid import _provider_storage_limit
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from scripts.ms_director_probe_schema import create_schema
from scripts.ms_frame_acceptance_probe import connect

MIGRATION_DIR = Path(__file__).resolve().parents[1]/'supabase/migrations'
MIGRATIONS = ['20260906220000_ms_reasoning_replacements.sql', '20260906221000_ms_reasoning_replacement_reservation.sql']


async def capture(args):
    client = get_persistence_client()
    if client is None:
        raise ValueError('Configured Supabase required')
    try:
        cloud = CloudArtifacts(client, namespace='production')
        artifact, raw = await cloud.read(project_id=args.project_id, user_id=args.owner_id,
            artifact_id=args.diagnostic_id, maximum_bytes=16_000_000)
        diagnostic = json.loads(raw)
        if not _provider_storage_limit(diagnostic, request_digest=diagnostic['request_digest'],
                                       provider_request_id=diagnostic['provider_request_id']):
            raise ValueError('Exact stored storage-limit evidence required')
        return {'artifact_id': artifact.artifact_id, 'sha256': artifact.sha256,
                'provider_request_id': diagnostic['provider_request_id'], 'request_digest': diagnostic['request_digest']}
    finally:
        await client.aclose()


def probe(captured):
    namespace = 'ms_frame_probe_'+uuid4().hex
    project, owner, job, fence, usage = 'test-project', *[str(uuid4()) for _ in range(4)]
    report = {'at': datetime.now(UTC).isoformat(), 'schema': namespace, 'captured_read_only_diagnostic': captured,
              'provider_calls': 0, 'public_state_writes': 0, 'checks': []}
    created = False
    try:
        report['migration_hashes'] = create_schema(namespace, project, owner, job, fence, usage, include_loop=True)
        created = True
        with connect() as conn:
            for filename in MIGRATIONS:
                migration = (MIGRATION_DIR/filename).read_bytes()
                report['migration_hashes'][filename] = hashlib.sha256(migration).hexdigest()
                body = migration.decode().replace('\nbegin;', '\n', 1).rstrip().removesuffix('commit;')
                body = body.replace('public.', namespace+'.').replace('auth.users', namespace+'.users')
                body = re.sub(r'search_path\s*=\s*public\s*,\s*pg_temp', f'search_path={namespace},pg_temp', body)
                conn.execute(body)
            conn.execute(sql.SQL('set search_path to {}').format(sql.Identifier(namespace)))
            conn.execute("update morpheuswire_pipeline_jobs set status='error'; update morpheuswire_project_execution_fences set status='released'")

            def asset(value, role):
                raw = canonical(value)
                identity, checksum = str(uuid4()), hashlib.sha256(raw).hexdigest()
                key = project+'/'+identity
                conn.execute('''insert into morpheuswire_project_assets values(%s,%s,'ms_artifact',%s,%s,'assets',%s,'application/json',%s)''',
                    (identity, project, checksum, len(raw), key, Jsonb({'role': role})))
                return {'artifact_id': identity, 'sha256': checksum, 'media_type': 'application/json', 'durable_uri': 'supabase://assets/'+key}

            run, attempt, replacement = (str(uuid4()) for _ in range(3))
            revision = {'story_revision': 'story-v1', 'board_revision': 'board-v1', 'budget_revision': 'budget-v1', 'branch_id': 'main'}
            plan = {'budget_revision': 'budget-v1', 'tariff_revision': 'tariff-v1', 'authorized_micro_usd': 40000000,
                'repair_hold_micro_usd': 10000000, 'image_attempt_cap': 18, 'video_attempt_cap': 18, 'agent_call_cap': 100,
                'generated_video_ms_cap': 240000, 'delivered_video_ms_cap': 60000, 'per_image_attempt_cap': 3,
                'per_clip_attempt_cap': 3, 'contract_repair_call_cap': 3, 'semantic_replan_cap': 2, 'upper_frames': 6}
            context = {'format': 'ms.director_runtime/v1', 'mode': 'ms.director', 'run_id': run, 'project_id': project,
                'authoring_revision': 'authoring-v1', 'revision_stamp': revision, 'review_policy': 'human_every_frame', 'refs': {}, 'prerequisites': ['looks']}
            conn.execute('select morpheuswire_create_production_run(%s,%s,%s,%s,%s,%s)',
                (run, project, owner, Jsonb(plan), Jsonb(context), Jsonb(asset(context, 'manifest'))))
            # Keep actual provider evidence private. A synthetic SSE uses its
            # verified exact failure class and ID, with no source/output text.
            wire = b''.join(b'data: '+canonical(event)+b'\r\n\r\n' for event in [
                {'type': 'response.created', 'response': {'id': captured['provider_request_id'], 'status': 'in_progress'}},
                {'type': 'error', 'message': 'Response is too large to store. You can avoid this error by setting `store` to false in your request.'}])
            diagnostic = {'format': 'morpheus.provider_http_failure/v1', 'status_code': 200, 'body_truncated': False,
                'body_sha256': hashlib.sha256(wire).hexdigest(), 'body_base64': base64.b64encode(wire).decode(),
                'request_digest': captured['request_digest'], 'provider_request_id': captured['provider_request_id']}
            diagnostic_ref = asset(diagnostic, 'observation')
            conn.execute('''insert into morpheuswire_production_attempts(id,run_id,target_id,category,repair,purpose,request_digest,
                tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms,status,job_id,provider_request_id,receipt,usage_job_id,diagnostic_manifests)
                values(%s,%s,'visual-owner:owner','agent',false,'normal',%s,%s,%s,2598304,0,'submitted',%s,%s,%s,%s,%s)''',
                (attempt, run, captured['request_digest'], Jsonb({'provider': 'xai', 'operation': 'responses', 'model': 'synthetic-model'}),
                 Jsonb(revision), job, captured['provider_request_id'], Jsonb({'provider': 'xai', 'operation': 'responses',
                 'model': 'synthetic-model', 'request_id': captured['provider_request_id']}), usage, Jsonb([diagnostic_ref])))
            conn.execute("update morpheuswire_production_budgets set held_micro_usd=2598304,normal_held_micro_usd=2598304,counters=jsonb_set(counters,'{agent_call_cap}','1') where id=%s", (run,))
            proof = {'format': 'ms.reasoning_replacement_authorization/v1', 'authorization_id': str(uuid4()),
                'original_attempt_id': attempt, 'replacement_attempt_id': replacement, 'run_id': run, 'project_id': project,
                'owner_user_id': owner, 'context_version': 1, 'revision_stamp': revision, 'reason': 'Synthetic explicit owner permission; preserve original liability.',
                'diagnostic_reference': diagnostic_ref, 'original_request_digest': captured['request_digest'],
                'original_provider_request_id': captured['provider_request_id'], 'original_usage_job_id': usage,
                'original_maximum_micro_usd': 2598304, 'target_id': 'visual-owner:owner'}
            args = [project, owner, run, 1, attempt, canonical(proof).decode(), Jsonb(asset(proof, 'manifest')), canonical(diagnostic).decode()]

            def invoke(values):
                return conn.execute(sql.SQL('select {}.morpheuswire_authorize_reasoning_replacement(%s,%s,%s,%s,%s,%s,%s,%s)').format(
                    sql.Identifier(namespace)), values).fetchone()[0]

            def rejects(values, expected):
                try:
                    invoke(values)
                except psycopg.Error as exc:
                    if expected not in exc.diag.message_primary:
                        raise AssertionError('Unexpected SQL rejection class') from exc
                else:
                    raise AssertionError('SQL guard bypassed: '+expected)

            conn.execute('set role service_role')
            rejects([project, str(uuid4()), *args[2:]], 'forbidden')
            changed = [*args]; changed[5] = canonical({**proof, 'replacement_attempt_id': str(uuid4())}).decode()
            rejects(changed, 'proof_invalid')
            conn.execute("update morpheuswire_pipeline_jobs set status='queued' where id=%s", (job,))
            rejects(args, 'active_work')
            conn.execute("update morpheuswire_pipeline_jobs set status='error' where id=%s", (job,))
            report['checks'].append('foreign_owner_changed_proof_and_active_queue_rejected')
            with connect() as other, other.transaction():
                other.execute(sql.SQL('select id from {}.morpheuswire_pipeline_jobs where id=%s for update').format(sql.Identifier(namespace)), (job,))
                rejects(args, 'could not obtain lock')
            report['checks'].append('concurrent_queue_row_lock_prevents_idle_authorization')
            before = conn.execute('''select to_jsonb(a),to_jsonb(b),to_jsonb(u) from morpheuswire_production_attempts a
                join morpheuswire_production_budgets b on b.id=a.run_id join morpheuswire_usage_jobs u on u.id=a.usage_job_id where a.id=%s''', (attempt,)).fetchone()
            result = invoke(args)
            assert invoke(args) == result
            after = conn.execute('''select to_jsonb(a),to_jsonb(b),to_jsonb(u) from morpheuswire_production_attempts a
                join morpheuswire_production_budgets b on b.id=a.run_id join morpheuswire_usage_jobs u on u.id=a.usage_job_id where a.id=%s''', (attempt,)).fetchone()
            assert before == after and result['replacement_attempt_id'] == replacement
            assert conn.execute('select count(*) from morpheuswire_production_attempts where run_id=%s', (run,)).fetchone()[0] == 1
            report['checks'].append('one_mapping_replay_preserves_original_attempt_budget_usage_and_hold_exactly')

            new_usage = str(uuid4())
            conn.execute("insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,job_type,status) values(%s,%s,%s,%s,'production_prepare','running')",
                (new_usage, project, owner, job))
            request_digest = 'e'*64
            request_ref = asset({'format': 'synthetic-replacement-request/v1', 'request_digest': request_digest}, 'manifest')
            tariff = {'provider': 'xai', 'model': 'synthetic-model', 'operation': 'responses', 'revision': 'tariff-v1',
                'maximum_micro_usd': 2598304, 'additional_max_micro_usd': 500000, 'meters': [
                    {'name': 'input_tokens', 'maximum_quantity': 500000, 'micro_usd_per_unit': 4, 'units_per_price': 1},
                    {'name': 'output_tokens', 'maximum_quantity': 8192, 'micro_usd_per_unit': 12, 'units_per_price': 1}]}
            reserve_args = [run, owner, replacement, 'visual-owner:owner', 'agent', True, request_digest,
                Jsonb(tariff), Jsonb(revision), 2598304, 0, 'contract_repair', Jsonb(request_ref), new_usage]

            def call(connection, name, values):
                return connection.execute(sql.SQL('select {}.{}({})').format(sql.Identifier(namespace),
                    sql.Identifier('morpheuswire_'+name), sql.SQL(',').join(sql.Placeholder() for _ in values)), values).fetchone()[0]

            def reject_call(name, values, code):
                try:
                    call(conn, name, values)
                except psycopg.Error as exc:
                    if code not in exc.diag.message_primary:
                        raise AssertionError('Unexpected SQL rejection class') from exc
                else:
                    raise AssertionError('SQL guard bypassed: '+code)

            reject_call('reserve_director_request', [*reserve_args[:2], str(uuid4()), *reserve_args[3:]], 'target_attempt_unresolved')
            reject_call('reserve_director_request', [*reserve_args[:3], 'other:owner', *reserve_args[4:]], 'reservation_conflict')
            report['checks'].append('only_exact_mapped_repair_can_reserve_with_original_hold')

            def cold_reserve(_):
                with connect() as fresh:
                    fresh.execute('set role service_role')
                    return call(fresh, 'reserve_director_request', reserve_args)

            # Independent hosted sessions contend on the real budget lock.
            with ThreadPoolExecutor(max_workers=2) as pool:
                simultaneous = list(pool.map(cold_reserve, range(2)))
            assert simultaneous[0] == simultaneous[1]
            reserved = simultaneous[0]
            assert reserved['id'] == replacement and reserved['repair'] and reserved['purpose'] == 'contract_repair'
            assert reserved['usage_job_id'] == new_usage
            reserved_budget = conn.execute('select held_micro_usd,normal_held_micro_usd,counters from morpheuswire_production_budgets where id=%s', (run,)).fetchone()
            assert reserved_budget == (5196608, 2598304, {'agent_call_cap': 2, 'image_attempt_cap': 0, 'video_attempt_cap': 0, 'generated_video_ms_cap': 0})
            report['checks'].append('concurrent_reservation_replay_adds_one_distinct_repair_and_one_hold')
            conn.execute("update morpheuswire_pipeline_jobs set status='running',cancel_requested=true where id=%s", (job,))
            conn.execute("update morpheuswire_project_execution_fences set status='held',expires_at=now()+interval '5 minutes' where project_id=%s", (project,))
            stopped = call(conn, 'stop_unsubmitted_production', [run,owner,job,fence,1])
            assert stopped['canceled_attempt_ids'] == [replacement]
            stopped_attempt = conn.execute('select to_jsonb(a) from morpheuswire_production_attempts a where id=%s', (replacement,)).fetchone()[0]
            assert stopped_attempt['status'] == 'canceled' and stopped_attempt['stopped_before_submission']['reason'] == 'owner_stop'
            assert conn.execute('select held_micro_usd from morpheuswire_production_budgets where id=%s', (run,)).fetchone()[0] == 2598304
            wrong_namespace = str(uuid5(UUID(replacement), 'resume-after-owner-stop:'+replacement))
            reject_call('reserve_director_request', [*reserve_args[:2], wrong_namespace, *reserve_args[3:]], 'target_attempt_unresolved')
            resumed = str(uuid5(UUID(attempt), 'resume-after-owner-stop:'+replacement))
            sql_resumed = conn.execute("select extensions.uuid_generate_v5(%s,'resume-after-owner-stop:'||%s::text)", (attempt,replacement)).fetchone()[0]
            assert str(sql_resumed) == resumed
            replacement = resumed
            new_usage = str(uuid4())
            conn.execute("insert into morpheuswire_usage_jobs(id,project_id,user_id,pipeline_job_id,job_type,status) values(%s,%s,%s,%s,'production_prepare','running')",
                (new_usage, project, owner, job))
            reserve_args[2], reserve_args[13] = replacement, new_usage
            with ThreadPoolExecutor(max_workers=2) as pool:
                simultaneous = list(pool.map(cold_reserve, range(2)))
            assert simultaneous[0] == simultaneous[1] and simultaneous[0]['id'] == replacement
            assert conn.execute('select to_jsonb(a) from morpheuswire_production_attempts a where id=%s', (stopped_attempt['id'],)).fetchone()[0] == stopped_attempt
            report['checks'].append('actual_owner_stop_then_cold_deterministic_resume_preserves_canceled_attempt_and_original_hold')
            conn.execute("update morpheuswire_pipeline_jobs set cancel_requested=false where id=%s", (job,))
            conn.execute("update morpheuswire_pipeline_jobs set status='running' where id=%s", (job,))
            conn.execute("update morpheuswire_project_execution_fences set status='held',expires_at=now()+interval '5 minutes' where project_id=%s", (project,))
            begin_args = [run, owner, replacement, job, fence, 1, request_digest]
            reject_call('begin_director_request', [*begin_args[:4], str(uuid4()), *begin_args[5:]], 'stale_fence')
            assert call(conn, 'begin_director_request', begin_args)['may_submit']
            assert not call(conn, 'begin_director_request', begin_args)['may_submit']
            report['checks'].append('fresh_fenced_usage_grant_gives_exactly_one_submission_permit')
            # Synthetic provider evidence exercises SQL accounting without a
            # provider POST, a real invoice claim, or any public wallet write.
            response_id = 'synthetic-replacement-'+str(uuid4())
            call(conn, 'record_production_receipt', [run, owner, replacement, request_digest, response_id,
                Jsonb({'provider': 'xai', 'model': 'synthetic-model', 'operation': 'responses', 'request_id': response_id,
                       'response_digest': 'a'*64})])
            response_ref = asset({'id': response_id, 'status': 'completed', 'usage': {'cost_in_usd_ticks': 3607600000}}, 'observation')
            call(conn, 'record_production_response', [run, owner, replacement, request_digest, response_id, Jsonb(response_ref)])
            output_ref = asset({'format': 'synthetic-owner-result/v1'}, 'manifest')
            terminal = {'request_id': response_id, 'status': 'succeeded', 'response_digest': response_ref['sha256'],
                        'actual_micro_usd': 360760, 'actual_generated_ms': 0}
            settle_args = [run, owner, replacement, 360760, 0, 'delivered', output_ref['artifact_id'], Jsonb(terminal),
                Jsonb({'input_tokens': 1000, 'output_tokens': 200, 'cost_in_usd_ticks': 3607600000})]
            with connect() as cold:
                cold.execute('set role service_role')
                completed = call(cold, 'settle_director_request', settle_args)
                assert call(cold, 'settle_director_request', settle_args) == completed
            assert completed['status'] == 'complete'
            assert conn.execute('select to_jsonb(a),to_jsonb(u) from morpheuswire_production_attempts a join morpheuswire_usage_jobs u on u.id=a.usage_job_id where a.id=%s', (attempt,)).fetchone() == (before[0], before[2])
            final_budget = conn.execute('select held_micro_usd,normal_held_micro_usd,committed_micro_usd,normal_committed_micro_usd from morpheuswire_production_budgets where id=%s', (run,)).fetchone()
            assert final_budget == (2598304, 2598304, 360760, 0)
            assert conn.execute('select count(*) from morpheuswire_token_usage where id=%s and usage_job_id=%s', (replacement,new_usage)).fetchone()[0] == 1
            assert conn.execute("select count(*) from morpheuswire_outbox_events where run_id=%s and event_type='ms_production_attempt_reserved'", (run,)).fetchone()[0] == 2
            report['checks'].append('cold_settlement_replay_keeps_original_unknown_hold_and_usage_unchanged')
            report['synthetic_accounting'] = {'held_micro_usd': final_budget[0], 'committed_micro_usd': final_budget[2],
                'original_attempt_unchanged': True, 'original_usage_unchanged': True, 'replacement_usage_rows': 1}
            conn.execute('reset role;set role authenticated')
            rejects(args, 'permission denied')
            report['checks'].append('browser_role_cannot_authorize')
        report['passed'] = True
    finally:
        if created:
            with connect() as conn:
                conn.execute(sql.SQL('drop schema {} cascade').format(sql.Identifier(namespace)))
                report['schema_removed'] = conn.execute('select to_regnamespace(%s)', (namespace,)).fetchone()[0] is None
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('project-id','owner-id','diagnostic-id'):
        parser.add_argument('--'+name, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = probe(asyncio.run(capture(args)))
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
