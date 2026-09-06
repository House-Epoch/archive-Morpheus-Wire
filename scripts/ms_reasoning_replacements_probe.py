"""Hosted isolated-schema replacement proof; no provider or public money writes."""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from persistence import get_persistence_client
from pipeline.directing.paid import _provider_storage_limit
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from scripts.ms_director_probe_schema import create_schema
from scripts.ms_frame_acceptance_probe import connect

MIGRATION = Path(__file__).resolve().parents[1]/'supabase/migrations/20260906220000_ms_reasoning_replacements.sql'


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
        migration = MIGRATION.read_bytes()
        report['migration_hashes'][MIGRATION.name] = hashlib.sha256(migration).hexdigest()
        body = migration.decode().replace('\nbegin;', '\n', 1).rstrip().removesuffix('commit;')
        body = body.replace('public.', namespace+'.').replace('auth.users', namespace+'.users')
        body = re.sub(r'search_path\s*=\s*public\s*,\s*pg_temp', f'search_path={namespace},pg_temp', body)
        with connect() as conn:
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
