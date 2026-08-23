# Agent Workflow Rules

## Source of truth

- Start at `docs/AGENT_READ_HERE_FIRST/README.md`.
- Product and pipeline contract: `docs/morpheus_wire_v0.2.1.md`.
- Architecture workflow: `docs/Architecture/README.md`.

Do not generate or commit a concatenated repo snapshot. There is no
`docs/Architectural_Report.md` and no required architecture-report refresh.

## Cursor Cloud

Cloud agent environment is defined in `.cursor/environment.json` (Dockerfile
base + `scripts/cloud-install.sh` install). Builds prepare dependencies ahead
of agent runs; `start`/`terminals` are only needed when you want live services
during a session.

### Secrets (configure in Cloud Agents dashboard)

Required for live Supabase-backed work:

- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `VITE_SUPABASE_ANON_KEY`
- `TEST_ACCOUNT_USER` / `TEST_USER_PASSWORD` (or `MORPHEUSWIRE_DEV_USER_EMAIL` /
  `MORPHEUSWIRE_DEV_USER_PASSWORD`)

Optional depending on task:

- `XAI_API_KEY` / `GROK_API_KEY`, `REPLICATE_API_TOKEN` (paid media phases)
- `GITHUB_TOKEN` or `GH_TOKEN` with `repo` scope (private `vendors/story_atom`
  clone when submodules are not pre-populated in the build)

### Local parity harness on cloud VMs

Override writable paths before starting services (`/data` is often root-owned):

```bash
export MORPHEUSWIRE_LOG_DIR=$HOME/.morpheuswire-local-data/logs
export MORPHEUSWIRE_PROJECTS_ROOT=$HOME/.morpheuswire-local-data/projects
export TMPDIR=$HOME/.morpheuswire-local-data/tmp
export MORPHEUSWIRE_LOCAL_DEV=1
export MORPHEUSWIRE_WORKER_ORIGIN=local-dev
```

Run tests (default suite, no live/network):

```bash
source .venv/bin/activate   # or: .venv/bin/python3 -m pytest ...
export MORPHEUSWIRE_PROJECTS_ROOT=/tmp/projects MORPHEUSWIRE_LOG_DIR=/tmp/logs
.venv/bin/python3 -m pytest tests/ -m "not live and not network and not e2e" -q
```

See `.agents/skills/local-dev-bringup/SKILL.md` for full gateway/sidecar/worker
bring-up against prod Supabase.
