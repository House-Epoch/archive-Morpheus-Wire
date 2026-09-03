# Morpheus Wire

Morpheus Wire is a Railway-deployed web studio and generation pipeline for
turning source material into frame imagery, video clips, and final MP4 exports.
The product surface is Supabase-backed and access-gated; the generation stack
runs through a Python sidecar, gateway, and worker split.

## Stack

- React + Vite studio in `apps/morpheus-studio/` (design frozen; see `docs/04-decisions/ADR-005 Studio design is frozen.md`)
- FastAPI gateway exposed through `web.gateway` with the app in `web.gateway_app`
- FastAPI sidecar in `web.sidecar_app` for internal generation bridge routes (being retired; see `docs/02-redesign/Sidecar Retirement.md`)
- Supabase Auth, Postgres, Storage, job queue rows, and signed asset delivery
- Python worker in `workers/supabase_pipeline_worker.py`
- Docker/Railway deploy target for separate web and worker services

## Documentation

`docs/` is an Obsidian vault and the only documentation surface. Start at
`docs/README.md`. Architecture lives in `docs/01-architecture/`, the redesign
plan in `docs/02-redesign/`, runbooks in `docs/03-runbooks/`, decisions in
`docs/04-decisions/`, reports in `docs/05-reports/`.

## Vendored Story Atom

Story Atom is the default story engine. It lives in a **separate private
repository** vendored here as a git submodule at `vendors/story_atom`, and
Morpheus talks to it **only by spawning a subprocess** — `python -m storyatom`
with `cwd=vendors/story_atom`. Nothing in this repo imports it in-process, and
`from vendors...` is never a valid import. Everything crossing the boundary is
either an argv flag or a file in the project sandbox.

Because it is a second repo on a second release cadence, most breakage here is
a *coordination* failure rather than a code failure. The surfaces below are the
complete set of places the two repos touch. Change one without the others and
the vendor drifts silently — which has shipped a stale engine to production
more than once.

### Contact points

| Surface | Where | What it does |
| --- | --- | --- |
| **Pin (source of truth)** | `vendors/STORY_ATOM_REF` | One 40-char sha. The image build and the runtime both read *this file*. |
| **Pin (gitlink)** | `vendors/story_atom` submodule pointer | What this repo is written against. Tests require it to equal the pin file. |
| Pin override | Railway `STORY_ATOM_REF` service var | Escape hatch that beats the pin file at build time. Currently unset — keep it that way. |
| Image restore | `Dockerfile` (`ARG STORY_ATOM_REF=`) → `scripts/restore_story_atom.sh` | Railway does not populate submodules, so the build clones the pin. Needs `GITHUB_TOKEN`. |
| Boot preflight | `bin/start-service.sh` | Refuses to start if the installed stamp ≠ the pin. |
| Runtime spawn | `pipeline/storyatom/adapter.py` | `SubprocessStoryAtomEngine`; raises `StoryAtomUnavailableError` when absent. |
| Runtime pin reader | `core/vendor_pins.py` | `STORY_ATOM_PINNED_REF`, `story_atom_installed_ref()`, `vendor_lineage_summary()`. |
| Observability | `GET /version` | `storyAtomRef` (installed), `storyAtomPinnedRef` (expected), `storyAtomPinMatches`. |
| Doctor | `pipeline/testbed` | `vendor_story_atom` check plus phase-0 `vendor lineage`. |
| Guards | `tests/test_story_atom_vendor_pin.py` | Pin agreement, restore-script invariants, vendor compiles. |
| Dev init | `scripts/cloud-install.sh`, `bin/local-dev.ps1` | `git submodule update --init vendors/story_atom`. |
| Prose | `docs/01-architecture/Story Atom Runner.md` | The subprocess contract, waves, exit codes and pin discipline. |

### The Python version trap

**This is the one that keeps recurring, and it is invisible locally.**

Production runs **Python 3.11** (`Dockerfile` base, matched by CI). Story Atom
is developed on **3.12**. Python 3.12 accepts f-string syntax that 3.11 rejects
outright, so a vendor commit that is fully green in its own repo can still
`SyntaxError` the instant Morpheus imports it — which is how a pin once took
down *every* `atom_outline` job.

You cannot catch this from a 3.12 machine. Measured, not assumed:

| Check | Result on the offending source |
| --- | --- |
| `compile()` on 3.12 | passes |
| `ast.parse(..., feature_version=(3, 11))` on 3.12 | **passes** — 3.12 changed the f-string *tokenizer*, and `feature_version` only gates grammar |
| `compile()` on real 3.11 | `SyntaxError: f-string expression part cannot include a backslash` |

So the guarantee lives in the build: `scripts/restore_story_atom.sh` runs
`compileall` over the vendor with the image's own 3.11 on both exit paths. A
bad pin now fails the deploy instead of failing every job that touches it.

To check a candidate pin yourself before bumping:

```sh
docker run --rm -v "$PWD/vendors/story_atom:/v:ro" python:3.11-slim \
  python -m compileall -q /v/storyatom
```

### Bumping the pin

Land the change upstream on story-atom `main` first, then:

```sh
git -C vendors/story_atom fetch origin main
git -C vendors/story_atom checkout <sha>
python scripts/bump_story_atom.py          # writes the pin file AND stages the gitlink
python scripts/bump_story_atom.py --check  # verify agreement at any time
```

Doing only one of the two edits is the single most repeated mistake against
this vendor, because the working tree looks correct either way: the submodule
sits at the new commit and the code runs locally. Only the committed gitlink
disagrees, and only a test reads it.

### Before you are done

Bumping the pin or changing anything the vendor touches:

- [ ] Vendor change is **merged upstream on `main`** — never pin a branch tip or an unpushed sha.
- [ ] `python scripts/bump_story_atom.py --check` reports `agreed`.
- [ ] Vendor compiles on **3.12** (build gate covers this; run the Docker command above to know before you push).
- [ ] `pytest tests/test_story_atom_vendor_pin.py` passes.
- [ ] `pytest tests/test_storyatom_packages.py` passes.
- [ ] `pytest tests/test_storyatom_package_smoke.py` passes. A shifted trace
      hash is a real package-shape change — never paste in the new value.
      Diff the trace against the last blessed commit, confirm every leaf that
      moved was intended, and record what changed next to the new hash.
- [ ] `docs/03-runbooks/Vendor Pin Bump.md` checklist completed.
- [ ] Railway has **no** `STORY_ATOM_REF` service variable (it would silently beat your pin).
- [ ] After deploy, `GET /version` shows `storyAtomPinMatches: true` and the expected sha.

**How to re-bless the trace hash.** Build the trace on the last blessed commit
and on yours, then diff the two structurally — comparing whole traces, not
just hashes, is what tells you whether a shift is your fix or a regression:

```sh
git worktree add /tmp/blessed <last-blessed-sha>
# build the canonical trace in each tree, dump to JSON, diff the two
git worktree remove /tmp/blessed --force
```

This guard was red from 2026-08-19 to 2026-08-23 because the hash was never
updated after a fix moved it, and CI — which does run it — was billing-blocked,
so nothing raised it. The re-bless diff was 19 leaves, all of them one intended
fix; the note beside the hash in the test records exactly what moved and why.

## Environment

Copy `.env.example` to `.env` and fill in the required values:

- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`
- `SUPABASE_URL`
- `SUPABASE_ANON_KEY`
- `SUPABASE_SERVICE_ROLE_KEY`
- `TEST_ACCOUNT_USER` or `MORPHEUSWIRE_DEV_USER_EMAIL`
- `TEST_USER_PASSWORD` or `MORPHEUSWIRE_DEV_USER_PASSWORD`
- `SUPABASE_PROJECT_ASSET_BUCKET`
- `SUPER_ADMIN_EMAILS`
- `RESEND_API_KEY` when pushing Supabase SMTP config from `supabase/config.toml`

Recommended production values:

- `MORPHEUSWIRE_SERVICE_ROLE=web` on the web service
- `MORPHEUSWIRE_SERVICE_ROLE=worker` on the worker service
- `MORPHEUSWIRE_LOG_JSON=1`
- `MORPHEUSWIRE_LOG_LEVEL=INFO`
- `SUPABASE_SIGNED_URL_TTL_SECONDS=3600`
- `MORPHEUSWIRE_ECONOMY_ENABLED=true` + `MORPHEUSWIRE_ECONOMY_AUDIT_MODE=false` — credit charging (see docs/05-reports/Financial Reconciliation.md)
- `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, and
  `STRIPE_WEBHOOK_SECRET` on the production web service when live purchases
  are enabled

## Local Deployment-Parity Harness

Local usage is supported as a deployment-parity harness, not as a separate
product runtime. Use it to exercise the same gateway, sidecar, queue, and worker
behavior that Railway runs.

Local harness scripts load the repo root `.env` and then `.env.local`.
`TEST_ACCOUNT_USER` / `TEST_USER_PASSWORD` are the canonical Supabase Auth test
account variables; when unset, they default from
`MORPHEUSWIRE_DEV_USER_EMAIL` / `MORPHEUSWIRE_DEV_USER_PASSWORD`.

```bash
cd apps/morpheus-studio
npm install
cd ../..

pip install -r requirements.txt
bin/local-dev.sh
```

On Windows, run the ordered launcher from the repository root:

```bat
bin\local-dev.bat
```

In VS Code, `Ctrl+Shift+B` runs the default **Morpheus Wire: Open local
studio** task. It starts the sidecar, gateway, and Studio, waits for each
service to become ready, and then opens the Studio in your browser. This safe
UI loop does not start a queue worker. Use the full-stack task when you also
need the worker; live queue claims remain opt-in. The Windows launcher uses
sidecar port `8002` by default so REP-Web can keep its standard port `8000`;
override it with `-SidecarPort` or `SW_PORT` when needed.

The full-stack shell/batch launcher starts the Supabase-backed sidecar, live
queue worker, gateway, and Studio in order. Existing listeners are reused, and
process logs are mirrored to the Central-Docs project log directory.

`bin/local-dev.sh` starts:

- studio Vite dev server: `http://127.0.0.1:5173`
- gateway: `http://127.0.0.1:3000`
- sidecar API: `http://127.0.0.1:8000`
- worker health: `http://127.0.0.1:8001`

The studio must point at the gateway (`VITE_API_URL=http://localhost:3000`) so
local requests hit Supabase-backed authenticated routes instead of the sidecar.

Other modes:

- `bin/local-dev.sh web` - sidecar only
- `bin/local-dev.sh worker` - worker only
- `bin/local-dev.sh gateway` - gateway only
- `bin/local-dev.sh studio` - studio Vite server only
- `bin\local-dev.bat -Mode ui -OpenBrowser` - Windows UI stack, readiness checks, and browser open
- `MORPHEUSWIRE_LOCAL_SKIP_STUDIO=1 bin/local-dev.sh` - Python-only harness

Local workers do not claim Supabase queue jobs by default. Set
`MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1` only for intentional live queue-claim
testing.

## Supabase Setup

1. Create a Supabase project.
2. Enable email + password auth with email confirmations.
3. Configure SMTP or the send-email hook documented in
   `supabase/AUTH_EMAIL_ROLLOUT.md`.
4. Set the site URL to the Railway domain and add exact redirect URLs for
   `/auth/confirm` and `/update-password`.
5. Run the SQL in `supabase/schema.sql` and the pending migrations.
6. Create the `project-assets` storage bucket if a migration has not already
   done it.

## Railway Deploy

1. Create a `web` service from this repo with `MORPHEUSWIRE_SERVICE_ROLE=web`.
2. Create a `worker` service from this repo with
   `MORPHEUSWIRE_SERVICE_ROLE=worker` and `PORT=8080`.
3. Share Supabase and access-control variables across both services.
4. Point Supabase Auth redirects at the Railway web domain.
5. Run pending Supabase migrations before or during first deploy.

When debugging production incidents, temporarily raise
`MORPHEUSWIRE_LOG_LEVEL=DEBUG`, reproduce once, then inspect structured logs for
queue, Supabase, Replicate, xAI, worker, and local pipeline events.

## Access Model

- `super_admin`: can create or revoke admins, members, and trial users
- `admin`: can hold project, request, member, front-house, and trial permissions
- `beta_user`: gets one additional demo token with heavy rate limiting
- `basic`: has persistent directory access
- `premium`: has persistent directory access
- `trial`: access automatically expires after 24 hours

Users without an active grant see a locked directory screen and can submit an
access request to `info@houseepoch.com`.
