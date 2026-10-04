"""Load the approval migration with the real installed fenced terminal contract.

Only targets the dedicated mw-human-8bbf Docker container. Set
MW_HUMAN_ISOLATED=1 explicitly because this resets its public schema.
"""
from pathlib import Path
import json
import os
import re
import subprocess


if os.getenv("MW_HUMAN_ISOLATED") != "1":
    raise SystemExit("MW_HUMAN_ISOLATED=1 required")

ROOT = Path(__file__).resolve().parents[2]
CONTAINER = "mw-human-8bbf"
ports = json.loads(subprocess.check_output(
    ["docker", "inspect", CONTAINER, "--format", "{{json .NetworkSettings.Ports}}"], text=True,
))
if ports.get("5432/tcp") != [{"HostIp": "127.0.0.1", "HostPort": "59432"}]:
    raise SystemExit("Refusing schema reset outside the dedicated localhost:59432 fixture")


def psql(sql: str):
    subprocess.run(
        ["docker", "exec", "-i", CONTAINER, "psql", "-q", "-U", "postgres", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, check=True,
    )


def extract_function(source: str, name: str) -> str:
    match = re.search(
        rf"CREATE OR REPLACE FUNCTION public\.{name}\([\s\S]*?\n\$\$;",
        source,
    )
    if not match:
        raise RuntimeError(f"canonical function {name} missing")
    return match.group(0)


psql("drop schema public cascade; create schema public; grant usage on schema public to service_role;")
psql((ROOT / "tests/postgres/approval-authority-schema.sql").read_text())
canonical = (ROOT / "supabase/migrations/20260817123000_storyatom_project_execution_fence.sql").read_text()
psql(extract_function(canonical, "guard_morpheuswire_project_execution_fence"))
trigger = re.search(
    r"DROP TRIGGER IF EXISTS guard_morpheuswire_project_execution_fence[\s\S]*?"
    r"EXECUTE FUNCTION public\.guard_morpheuswire_project_execution_fence\(\);",
    canonical,
)
if not trigger:
    raise RuntimeError("canonical fence trigger missing")
psql(trigger.group(0))
psql(extract_function(canonical, "transition_morpheuswire_pipeline_job"))
psql((ROOT / "supabase/migrations/20261004040209_bounded_checkpoint_approval_authority.sql").read_text())
psql("""alter table public.morpheuswire_project_assets
  alter column id set default gen_random_uuid(),
  add column file_name text not null default 'fixture.json',
  add column content_type text, add column metadata jsonb not null default '{}'::jsonb,
  add column updated_at timestamptz not null default clock_timestamp();""")
subprocess.run(["docker", "exec", "-i", "-e", "PGPASSWORD=postgres", CONTAINER,
    "psql", "-q", "-U", "supabase_admin", "-d", "postgres", "-v", "ON_ERROR_STOP=1"],
    input="""drop schema if exists storage cascade; create schema storage;
    create table storage.objects(id uuid not null default gen_random_uuid(),bucket_id text,name text,metadata jsonb,primary key(bucket_id,name));
    grant usage on schema storage to postgres;
    grant select,insert,update,delete,trigger on storage.objects to postgres;""", text=True, check=True)
psql((ROOT / "supabase/migrations/20261004045636_atomic_reviewed_asset_publication.sql").read_text())
# Synthetic test registrations exercise mechanics only. The shipped migration
# intentionally leaves this registry empty until authentic producer checkers
# and complete path sets are reviewed and registered.
psql("""insert into public.morpheuswire_checkpoint_publication_policy
  (gate,checker_kind,reviewed_paths) values
  ('skeleton','storyatom_graph',array['story_atom/graph/project_graph.json']),
  ('pre_assets','reference_park',array['story_atom/graph/project_graph.json']);""")
psql("""insert into public.morpheuswire_human_edit_policy(path_pattern,asset_kind,storage_bucket,gate)
  values('^story_atom/graph/project_graph[.]json$','graph','assets','skeleton');""")
print("Isolated approval schema loaded with the canonical fenced terminal function.")

# Separate native dispatch fixture extension. No production registrations.
psql((ROOT / "tests/postgres/native-dispatch-schema.sql").read_text())
native_predecessor=(ROOT / "supabase/migrations/20260905170000_ms_production_runs.sql").read_text()
close_function=re.search(r"create function public\.morpheuswire_close_production_run\([\s\S]*?end; \$\$;",
    native_predecessor,re.IGNORECASE)
if not close_function:
    raise RuntimeError("canonical native close RPC missing")
psql(close_function.group(0))
output_predecessor=(ROOT / "supabase/migrations/20260922163000_ms_generated_output_cutover.sql").read_text()
output_function=re.search(r"create or replace function public\.morpheuswire_production_output_snapshot\([\s\S]*?end; \$\$;",
    output_predecessor,re.IGNORECASE)
if not output_function:
    raise RuntimeError("canonical native output snapshot RPC missing")
psql(output_function.group(0))
psql((ROOT / "supabase/migrations/20261004050009_atomic_native_production_dispatch.sql").read_text())
psql((ROOT / "supabase/migrations/20261004050120_approval_admission_owner_revision_guard.sql").read_text())
psql((ROOT / "supabase/migrations/20261004051839_approval_paused_admission_identity_guard.sql").read_text())
psql("""insert into public.morpheuswire_checkpoint_publication_policy(gate,checker_kind,reviewed_paths)
  values('references','isolated_native_checker',array['story_atom/graph/project_graph.json']),
    ('script','isolated_native_checker',array['story_atom/graph/project_graph.json']),
    ('timeline','isolated_native_checker',array['story_atom/graph/project_graph.json']);""")
