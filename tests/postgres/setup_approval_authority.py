"""Load the approval migration with the real installed fenced terminal contract.

Only targets the dedicated mw-approval-c0b2 Docker container. Set
MW_APPROVAL_ISOLATED=1 explicitly because this resets its public schema.
"""
from pathlib import Path
import json
import os
import re
import subprocess


if os.getenv("MW_APPROVAL_ISOLATED") != "1":
    raise SystemExit("MW_APPROVAL_ISOLATED=1 required")

ROOT = Path(__file__).resolve().parents[2]
CONTAINER = "mw-approval-c0b2"
ports = json.loads(subprocess.check_output(
    ["docker", "inspect", CONTAINER, "--format", "{{json .NetworkSettings.Ports}}"], text=True,
))
if ports.get("5432/tcp") != [{"HostIp": "127.0.0.1", "HostPort": "58432"}]:
    raise SystemExit("Refusing schema reset outside the dedicated localhost:58432 fixture")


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
psql((ROOT / "supabase/migrations/20261004050120_approval_admission_owner_revision_guard.sql").read_text())
psql((ROOT / "supabase/migrations/20261004051839_approval_paused_admission_identity_guard.sql").read_text())
# Synthetic test registrations exercise mechanics only. The shipped migration
# intentionally leaves this registry empty until authentic producer checkers
# and complete path sets are reviewed and registered.
psql("""insert into public.morpheuswire_checkpoint_publication_policy
  (gate,checker_kind,reviewed_paths) values
  ('skeleton','storyatom_graph',array['story_atom/graph/project_graph.json']),
  ('pre_assets','reference_park',array['story_atom/graph/project_graph.json']);""")
print("Isolated approval schema loaded with the canonical fenced terminal function.")
