"""Exercise budget races on hosted PostgreSQL in an isolated disposable schema.

Set MS_POSTGRES_TEST_DSN privately, install tests/postgres/requirements.txt,
then run with --output <evidence.json>. No provider is called. Real production
tables are never modified: only the migration's schema references are remapped
to a newly created ms_budget_probe_<uuid> namespace with synthetic prerequisites.
This proves SQL contention/reconnect behavior, not provider or worker wiring.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Barrier
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    dsn = os.environ['MS_POSTGRES_TEST_DSN']
    namespace = 'ms_budget_probe_' + uuid4().hex
    migration = (Path(__file__).resolve().parents[1] /
                 'supabase/migrations/20260905120000_ms_production_budget.sql').read_text(encoding='utf-8')
    assert migration.count('\nbegin;') == 1 and migration.rstrip().endswith('commit;')
    body = migration.replace('\nbegin;', '\n', 1).rstrip().removesuffix('commit;')
    assert not re.search(r'^\s*(begin|commit|rollback)\s*;', body, re.M | re.I)
    body = body.replace('public.', namespace + '.').replace('auth.users', namespace + '.users')
    body = body.replace('search_path = public, pg_temp', f'search_path = {namespace}, pg_temp')
    owner, job, fence = (str(uuid4()) for _ in range(3))
    revision = {'budget_revision': 'budget-v1', 'story_revision': 'story-v1', 'branch_id': 'branch-v1'}
    plan = dict(budget_revision='budget-v1', tariff_revision='tariff-v1',
                authorized_micro_usd=100, repair_hold_micro_usd=15,
                image_attempt_cap=10, video_attempt_cap=4, agent_call_cap=20,
                generated_video_ms_cap=10000, delivered_video_ms_cap=6000,
                per_image_attempt_cap=2, per_clip_attempt_cap=2,
                contract_repair_call_cap=2, semantic_replan_cap=1, upper_frames=6)
    report = {'at': datetime.now(timezone.utc).isoformat(), 'schema': namespace,
              'migration_sha256': hashlib.sha256(migration.encode()).hexdigest(),
              'scope': 'Hosted PostgreSQL, synthetic isolated schema, independent connections; no provider calls',
              'checks': {}, 'races': []}

    def connect(*, service=False):
        conn = psycopg.connect(dsn, autocommit=True, connect_timeout=15)
        conn.execute("set lock_timeout='10s'; set statement_timeout='20s'")
        if service:
            conn.execute('set role service_role')
        return conn

    def rpc(conn, name, values):
        query = sql.SQL('select {}.{}({})').format(sql.Identifier(namespace),
            sql.Identifier('morpheuswire_' + name),
            sql.SQL(',').join(sql.Placeholder() for _ in values))
        adapted = [Jsonb(v) if isinstance(v, dict) else v for v in values]
        return conn.execute(query, adapted).fetchone()[0]

    def create_run():
        run_id = str(uuid4())
        with connect(service=True) as conn:
            rpc(conn, 'create_production_budget', [run_id, 'test-project', owner, plan, revision])
        return run_id

    def reservation(run_id, attempt, target, maximum=85):
        tariff = {'revision': 'tariff-v1', 'provider': 'test-provider', 'model': 'test-model',
                  'operation': 'generate', 'maximum_micro_usd': maximum,
                  'meters': [{'name': 'request', 'maximum_quantity': 1,
                              'micro_usd_per_unit': maximum, 'units_per_price': 1}]}
        return [run_id, owner, attempt, target, 'image', False, 'a'*64,
                tariff, revision, maximum, 0, 'normal']

    def race(label, calls):
        barrier = Barrier(2, timeout=20)

        def invoke(call):
            with connect(service=True) as conn:
                pid = conn.execute('select pg_backend_pid()').fetchone()[0]
                barrier.wait()
                try:
                    value = rpc(conn, *call)
                    return {'pid': pid, 'ok': True, 'value': value}
                except psycopg.Error as exc:
                    return {'pid': pid, 'ok': False, 'error': exc.diag.message_primary,
                            'sqlstate': exc.sqlstate}
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(invoke, calls))
        assert results[0]['pid'] != results[1]['pid'], 'Race must use independent database sessions'
        report['races'].append({'name': label, 'sessions': [
            {k: v for k, v in r.items() if k != 'value'} for r in results]})
        return results

    created = False
    try:
        with connect() as conn:
            conn.execute(sql.SQL('create schema {}').format(sql.Identifier(namespace)))
            created = True
            conn.execute(sql.SQL('revoke all on schema {} from public, anon, authenticated').format(sql.Identifier(namespace)))
            conn.execute(sql.SQL('grant usage on schema {} to service_role').format(sql.Identifier(namespace)))
            # This fixed test namespace is generated locally, never supplied by
            # a caller. Identifier quoting is still used for external values.
            conn.execute(sql.SQL('set search_path to {}').format(sql.Identifier(namespace)))
            conn.execute('''
                create table users(id uuid primary key);
                create table user_projects(id text primary key,owner_user_id uuid);
                create table morpheuswire_pipeline_jobs(id uuid primary key);
                create table morpheuswire_project_assets(id uuid primary key,project_id text,
                  asset_kind text,checksum_sha256 text,byte_size bigint,storage_bucket text,storage_object_path text);
                create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,
                  stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
                create table morpheuswire_project_execution_fences(project_id text primary key,status text,
                  lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
            ''')
            conn.execute('insert into users values (%s)', (owner,))
            conn.execute("insert into user_projects values ('test-project',%s)", (owner,))
            conn.execute('insert into morpheuswire_pipeline_jobs values (%s)', (job,))
            conn.execute("insert into morpheuswire_project_execution_fences values ('test-project','held',%s,1,%s,now()+interval '1 hour')", (fence, job))
            conn.execute(sql.SQL('grant select,insert,update on all tables in schema {} to service_role').format(sql.Identifier(namespace)))
            conn.execute(body)

        run_id = create_run()
        attempts = [str(uuid4()), str(uuid4())]
        results = race('last normal funds', [('reserve_production_attempt', reservation(run_id, a, 'frame-'+str(i)))
                                             for i, a in enumerate(attempts)])
        assert sum(r['ok'] for r in results) == 1
        assert next(r['error'] for r in results if not r['ok']) in {
            'production_repair_allowance_reserved', 'production_spending_limit'}
        accepted = next(r['value']['id'] for r in results if r['ok'])
        with connect(service=True) as conn:
            held, count = conn.execute(sql.SQL('select held_micro_usd,(select count(*) from {}.morpheuswire_outbox_events where run_id=%s) from {}.morpheuswire_production_budgets where id=%s').format(sql.Identifier(namespace), sql.Identifier(namespace)), (run_id, run_id)).fetchone()
            assert (held, count) == (85, 1)
        report['checks']['last_funds_reserved_once'] = True

        calls = [('begin_production_submission', [run_id, owner, accepted, job, fence, 1, 'a'*64])]*2
        results = race('same request submission', calls)
        assert all(r['ok'] for r in results) and sum(r['value']['may_submit'] for r in results) == 1
        report['checks']['submission_permission_once'] = True
        with connect(service=True) as conn:
            recovered = rpc(conn, 'recover_production_attempt', [run_id, owner, accepted])
            assert recovered['action'] == 'operator_reconciliation'
            assert recovered['attempt']['maximum_micro_usd'] == 85
        report['checks']['reconnect_retains_unknown_request'] = True

        run_id = create_run()
        expected = revision
        calls = [('revise_production_budget', [run_id, owner, expected,
                  {**plan, 'budget_revision': f'budget-{i}', 'authorized_micro_usd': 150+i},
                  {**revision, 'budget_revision': f'budget-{i}'}]) for i in (2, 3)]
        results = race('competing cap revisions', calls)
        assert sum(r['ok'] for r in results) == 1
        assert next(r['error'] for r in results if not r['ok']) == 'production_revision_or_state_conflict'
        report['checks']['budget_revision_compare_and_swap'] = True

        run_id = create_run()
        results = race('cap reduction versus reservation', [
            ('revise_production_budget', [run_id, owner, revision,
                {**plan, 'budget_revision': 'budget-v2', 'authorized_micro_usd': 50},
                {**revision, 'budget_revision': 'budget-v2'}]),
            ('reserve_production_attempt', reservation(run_id, str(uuid4()), 'frame-race'))])
        assert sum(r['ok'] for r in results) == 1
        assert next(r['error'] for r in results if not r['ok']) in {
            'production_revision_or_state_conflict', 'production_budget_below_committed_and_held'}
        report['checks']['cap_change_cannot_race_past_reservation'] = True
    except Exception as exc:  # noqa: bare-except-ok -- durable report and nonzero exit below
        report['error'] = {'type': type(exc).__name__,
                           'message': exc.diag.message_primary if isinstance(exc, psycopg.Error) else str(exc)}
    finally:
        if created:
            try:
                assert re.fullmatch(r'ms_budget_probe_[a-f0-9]{32}', namespace)
                with connect() as conn:
                    owner_matches = conn.execute('select nspowner=(select oid from pg_roles where rolname=current_user) from pg_namespace where nspname=%s', (namespace,)).fetchone()
                    assert owner_matches == (True,), 'Refuse cleanup of a schema not owned by this probe connection'
                    conn.execute(sql.SQL('drop schema {} cascade').format(sql.Identifier(namespace)))
                    assert conn.execute('select count(*) from pg_namespace where nspname=%s', (namespace,)).fetchone()[0] == 0
                report['checks']['isolated_schema_removed'] = True
            except Exception as exc:  # noqa: bare-except-ok -- report cleanup failure; never pass
                report['cleanup_error'] = type(exc).__name__
        report['ok'] = 'error' not in report and 'cleanup_error' not in report and len(report['checks']) == 6
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
