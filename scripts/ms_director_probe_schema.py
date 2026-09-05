"""Disposable SQL isolation for synthetic and explicitly funded director probes."""
import re
from hashlib import sha256

from psycopg import sql

from pipeline.directing.prompts import ROOT
from scripts.ms_frame_acceptance_probe import connect

MIGRATIONS = ['20260905120000_ms_production_budget.sql', '20260905140000_ms_frame_acceptance.sql',
              '20260905150000_ms_attempt_manifests.sql', '20260905151000_ms_director_usage.sql',
              '20260905151500_ms_attempt_diagnostics.sql']


def create_schema(namespace, project, user, job, fence, usage_job):
    if not re.fullmatch(r'ms_frame_probe_[a-f0-9]{32}', namespace):
        raise ValueError('Isolated schema identity required')
    hashes = {}
    with connect() as conn, conn.transaction():
        conn.execute(sql.SQL('create schema {}').format(sql.Identifier(namespace)))
        conn.execute(sql.SQL('revoke all on schema {} from public,anon,authenticated').format(sql.Identifier(namespace)))
        conn.execute(sql.SQL('grant usage on schema {} to service_role').format(sql.Identifier(namespace)))
        conn.execute(sql.SQL('set local search_path to {}').format(sql.Identifier(namespace)))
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
        for filename in MIGRATIONS:
            source = (ROOT / 'supabase/migrations' / filename).read_text()
            hashes[filename] = sha256(source.encode()).hexdigest()
            body = source.replace('\nbegin;', '\n', 1).rstrip().removesuffix('commit;')
            assert not re.search(r'^\s*(begin|commit|rollback)\s*;', body, re.MULTILINE | re.IGNORECASE)
            conn.execute(body.replace('public.', namespace+'.').replace('auth.users', namespace+'.users').replace(
                'search_path = public, pg_temp', f'search_path = {namespace}, pg_temp'))
    return hashes
