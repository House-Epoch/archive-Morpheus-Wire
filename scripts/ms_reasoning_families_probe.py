"""Hosted SQL regression in a disposable schema; no provider or wallet calls.

Optionally read an exact existing paid-owner manifest to exercise its captured
request identity. Every reservation, receipt, usage row and price in the probe
is synthetic and confined to the generated schema. Public project state is
read-only. This does not retry the captured production request.
"""
from __future__ import annotations

import argparse
import asyncio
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
from pipeline.production.artifacts import CloudArtifacts
from scripts.ms_director_probe_schema import create_schema
from scripts.ms_frame_acceptance_probe import connect

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT/'supabase/migrations/20260905200000_ms_reasoning_request_families.sql'


async def captured_request(args):
    client = get_persistence_client()
    if client is None:
        raise ValueError('Configured Supabase is required')
    try:
        cloud = CloudArtifacts(client, namespace='production')
        artifact, raw = await cloud.read(project_id=args.project_id, user_id=args.owner_id,
            artifact_id=args.manifest_id, maximum_bytes=5_000_000)
        value = json.loads(raw)
        if value.get('format') != 'morpheus.paid_story_owner/v1' or not value.get('target_id', '').endswith(':owner'):
            raise ValueError('Exact captured owner request required')
        return {'artifact_id': artifact.artifact_id, 'artifact_sha256': artifact.sha256,
            'format': value['format'], 'target_id': value['target_id'],
            'request_digest': value['request_digest'], 'model': value['parameters']['model']}
    finally:
        await client.aclose()


def probe(captured):
    namespace = 'ms_frame_probe_'+uuid4().hex
    project, owner, job, fence, usage = 'test-project', *[str(uuid4()) for _ in range(4)]
    report = {'at': datetime.now(UTC).isoformat(), 'schema': namespace, 'captured_owner_identity': captured,
        'scope': 'Hosted PostgreSQL; all writes and synthetic prices/receipts isolated in a disposable schema',
        'provider_calls': 0, 'public_state_writes': 0, 'checks': []}
    created = False

    def rpc(conn, name, args):
        statement = sql.SQL('select {}.{}({})').format(sql.Identifier(namespace), sql.Identifier('morpheuswire_'+name),
            sql.SQL(',').join(sql.Placeholder() for _ in args))
        return conn.execute(statement, [Jsonb(arg) if isinstance(arg, dict) else arg for arg in args]).fetchone()[0]

    def rejected(conn, name, args, expected):
        try:
            rpc(conn, name, args)
        except psycopg.Error as exc:
            if expected not in exc.diag.message_primary:
                raise AssertionError('Unexpected SQL guard: '+exc.diag.message_primary) from exc
        else:
            raise AssertionError('Expected SQL guard was bypassed: '+expected)

    try:
        report['migration_sha256'] = create_schema(namespace, project, owner, job, fence, usage)
        created = True
        revision = {'budget_revision': 'budget-v1', 'story_revision': 'story-v1', 'branch_id': 'branch-v1'}
        plan = {'budget_revision': 'budget-v1', 'tariff_revision': 'tariff-v1', 'authorized_micro_usd': 1000,
            'repair_hold_micro_usd': 0, 'image_attempt_cap': 20, 'video_attempt_cap': 4, 'agent_call_cap': 60,
            'generated_video_ms_cap': 10000, 'delivered_video_ms_cap': 6000, 'per_image_attempt_cap': 3,
            'per_clip_attempt_cap': 2, 'contract_repair_call_cap': 2, 'semantic_replan_cap': 1, 'upper_frames': 6}
        tariff = {'revision': 'tariff-v1', 'provider': 'xai', 'model': captured['model'], 'operation': 'responses',
            'maximum_micro_usd': 5, 'meters': [{'name': 'request', 'maximum_quantity': 1, 'micro_usd_per_unit': 5, 'units_per_price': 1}]}
        with connect() as conn:
            conn.execute('set role service_role')
            run = str(uuid4())
            rpc(conn, 'create_production_budget', [run, project, owner, plan, revision])

            def asset(role):
                identity = str(uuid4())
                key = project+'/'+identity
                conn.execute(sql.SQL('''insert into {}.morpheuswire_project_assets
                    values(%s,%s,'ms_artifact',%s,10,'assets',%s,'application/json',%s)''').format(sql.Identifier(namespace)),
                    (identity, project, captured['request_digest'], key, Jsonb({'role': role})))
                return {'artifact_id': identity, 'sha256': captured['request_digest'],
                    'media_type': 'application/json', 'durable_uri': 'supabase://assets/'+key}

            input_ref, response = asset('manifest'), asset('observation')
            def reserve_args(target):
                return [run, owner, str(uuid4()), target, 'agent', False, captured['request_digest'],
                    tariff, revision, 5, 0, 'normal', input_ref, usage]
            rejected(conn, 'reserve_director_request', reserve_args(captured['target_id']), 'director_route_required')
            rejected(conn, 'reserve_director_request', reserve_args('frame-1:observer'), 'director_route_required')
            report['checks'].append('captured_owner_and_observer_reproduce_pre_migration_failure')

        raw = MIGRATION.read_bytes()
        report['migration_sha256'][MIGRATION.name] = hashlib.sha256(raw).hexdigest()
        body = raw.decode().replace('\nbegin;', '\n', 1).rstrip().removesuffix('commit;')
        body = body.replace('public.', namespace+'.')
        body = re.sub(r'search_path\s*=\s*public\s*,\s*pg_temp', f'search_path = {namespace}, pg_temp', body)
        with connect() as conn:
            conn.execute(body)
            conn.execute('set role service_role')
            for target in [captured['target_id'], 'frame-1:observer', 'frame-1:director']:
                args = reserve_args(target)
                rpc(conn, 'reserve_director_request', args)
                rpc(conn, 'reserve_director_request', args)
                bad_model = [*args]
                bad_model[7] = {**tariff, 'model': 'different-model'}
                rejected(conn, 'reserve_director_request', bad_model, 'identity_conflict')
                claim = [run, owner, args[2], job, fence, 1, captured['request_digest']]
                rejected(conn, 'begin_director_request', [*claim[:4], str(uuid4()), *claim[5:]], 'stale_fence')
                assert rpc(conn, 'begin_director_request', claim)['may_submit']
                assert not rpc(conn, 'begin_director_request', claim)['may_submit']
                request = 'synthetic-'+uuid4().hex
                rpc(conn, 'record_production_receipt', [run, owner, args[2], captured['request_digest'], request,
                    {'provider': 'xai', 'request_id': request, 'response_digest': response['sha256']}])
                rpc(conn, 'record_production_response', [run, owner, args[2], captured['request_digest'], request, response])
                terminal = {'request_id': request, 'status': 'succeeded', 'response_digest': response['sha256'],
                    'actual_micro_usd': 2, 'actual_generated_ms': 0}
                counts = {'cost_in_usd_ticks': 12345, 'input_tokens': 100, 'output_tokens': 40,
                    'input_tokens_details': {'cached_tokens': 25}, 'output_tokens_details': {'reasoning_tokens': 10}}
                settled = [run, owner, args[2], 2, 0, 'delivered', response['artifact_id'], terminal, counts]
                rejected(conn, 'settle_director_request', [*settled[:3], 1, *settled[4:]], 'actual_cost_conflict')
                rpc(conn, 'settle_director_request', settled)
                rpc(conn, 'settle_director_request', settled)
                row = conn.execute(sql.SQL('select count(*) from {}.morpheuswire_token_usage where id=%s').format(sql.Identifier(namespace)), (args[2],)).fetchone()
                assert row == (1,)
                report['checks'].append(target+': reservation, claim, receipt, exact usage settlement and replay passed')
            for target in ['', ':owner', 'owner', 'frame:unsupported', 'frame:observer_extra']:
                rejected(conn, 'reserve_director_request', reserve_args(target), 'director_route_required')
            for changes in [{'provider': 'other'}, {'operation': 'images'}]:
                args = reserve_args('frame-2:observer')
                args[7] = {**tariff, **changes}
                rejected(conn, 'reserve_director_request', args, 'director_route_required')
            args = reserve_args('frame-2:owner')
            rejected(conn, 'reserve_director_request', [run, str(uuid4()), *args[2:]], 'run_forbidden')
            rejected(conn, 'reserve_director_request', [*args[:13], str(uuid4())], 'usage_job_forbidden')
            report['checks'].append('unsupported_suffix_provider_operation_foreign_owner_and_usage_refused')
            budget = conn.execute(sql.SQL('select committed_micro_usd,held_micro_usd from {}.morpheuswire_production_budgets where id=%s').format(sql.Identifier(namespace)), (run,)).fetchone()
            assert budget == (6, 0)
            report['checks'].append('three_settlements_total_six_micro_usd_zero_holds_no_double_charge')
        report['passed'] = True
    finally:
        if created:
            with connect() as conn:
                conn.execute(sql.SQL('drop schema {} cascade').format(sql.Identifier(namespace)))
                report['schema_removed'] = conn.execute('select to_regnamespace(%s)', (namespace,)).fetchone()[0] is None
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['project-id', 'owner-id', 'manifest-id']:
        parser.add_argument('--'+name, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = probe(asyncio.run(captured_request(args)))
    args.output.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
