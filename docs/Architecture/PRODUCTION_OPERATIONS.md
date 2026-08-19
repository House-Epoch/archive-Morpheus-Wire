# Production Operations Contract

## Purpose

This is the deployment and staff-operations contract for the current Morpheus
Wire architecture. Development and production may share the same Supabase
backend for now; therefore migrations, consent state, queues, costs, and staff
actions are one control plane. Environment labels remain useful for tracing,
but they are not separate data authorities.

The operating invariants are:

1. `morpheuswire_pipeline_jobs` alone claims and owns jobs.
2. A stage is successful only after its declared outputs and authoritative
   commit exist; a process exit code is insufficient.
3. Stage 2 is fenced and transactional before Stage 3 can consume it.
4. Authored schema-v4 facts and derived projections are separate.
5. Operational telemetry contains identifiers, counts, hashes, status, timing,
   and costs, but not provider prompt/input/output bodies.
6. Exact improvement samples require a current active-beta opt-in and expire in
   seven days.
7. Staff may inspect eligible samples, suppress capture, and purge data; staff
   cannot opt a user in.
8. No billable media provider is constructed until an exact immutable spend
   plan has an auditable authorization for its current authored hash.
9. Staff pipeline push uses a private, role-gated Supabase Broadcast channel;
   polling remains the safe availability fallback.

## Runtime and data flow

```text
Studio
  -> authenticated gateway
     -> Supabase Auth / access grants / user consent
     -> pipeline job queue (claim authority)
        -> worker claim + heartbeat + cancellation ownership checks
           -> internal sidecar (shared-secret authenticated)
           -> ensemble_v0_2_1: direct graph-v5 named-agent phases
              -> pre-release compatibility renderer for current Studio media surfaces
           -> retained projects: pipeline/orchestrator.py Stage 0-7 registry
           -> local shadow ledger + content-addressed objects
           -> hosted Stage-2 fenced transaction where applicable
           -> Supabase Storage artifact sync
     -> Admin Console read/repair models
```

The web service enqueues; the worker service claims. The worker-side sidecar
handles billable provider calls over loopback, but `/internal/*` still requires
the deployment-scoped shared secret in hosted environments. The same secret
value must be configured on every service that calls or serves the internal
API. It is never a browser/Vite variable and must never be logged.

Projects marked `pipelineEngine: ensemble_v0_2_1` (or the migration alias
`ensemble_v3_1`) run the direct graph-v5 phase
before the retained renderer is invoked for the current Studio reference,
media, and export surfaces. This is disclosed as a pre-release compatibility
bridge; it is not a native-v5 paid-media cutover. Unmarked existing projects
continue through their historical Stage 0-7 path.

## Stage contract and transaction model

All Stage 0-7 I/O, dependencies, validators, retry limits, and concurrency
limits live in `pipeline/contracts/registry.py`. Inspect and mechanically check
them with:

```powershell
python -m pipeline.contracts list
python -m pipeline.contracts describe --stage 2
python -m pipeline.contracts template --stage 2
python -m pipeline.contracts validate --stage 2 --project <project-dir> --role inputs
python -m pipeline.contracts validate --stage 2 --project <project-dir> --role outputs
```

Stage 2 uses this state transition:

```text
queued job
  -> claimed job
  -> atomic begin: run + stage + work item + attempt + fence
  -> heartbeat while compiler runs
  -> quality gate and strict Stage2Bundle
  -> content-addressed objects and immutable commit manifest
  -> atomic commit: artifacts + stage/item/attempt/run + lease + outbox
  -> job success and Stage-3 eligibility
```

The `input_hash` includes the declared input paths and bytes. An in-place source
rewrite creates a new work item instead of reusing stale success. Every lease
acquisition increments a monotonic fence; a worker holding an older token or
fence cannot heartbeat or commit. An uncommitted release creates terminal
failure evidence instead of leaving a false-running stage.

`creative_output/stage2_bundle.json` is the only Stage-2-to-Stage-3 handoff. It
contains SHA-256 verified authored and projection references. Stage 3 fails
closed when the bundle or authoritative commit is absent, changed, or for a
different contract version.

## Schema-v4 data ownership

Stage 3 writes:

- `graph/narrative_graph.v4.json`: authored nodes plus explicit projection
  references;
- `graph/schema_v4_overlap_audit.json`: fields merged, projected, or retired;
- `graph/narrative_graph.json`: temporary v3 compatibility read model.

Authored node bodies own narrative identity, spatial facts, dialogue, and
visible entity bindings. Prompt text, image/video paths, render metadata, and
other regenerated values belong to projections. The v4 adapter merges legacy
`cast_ids`/`prop_ids` aliases into structured bindings and removes media/prompt
fields from authored entity bodies. New code writes no new duplicated alias.

The v3 projection may be retired only after all readers use v4 and overlap
audits remain empty for the retired field classes across production canaries.

## Improvement-data consent

The Studio preference is named “Share project data.” It is optional,
unchecked at beta onboarding, visible in Profile, and available only to an
active `beta_user` grant. Mandatory legal consent is a separate contract.

Consent is append-only and versioned (`improvement-v1`). The database serializes
preference changes and sample insertion on the owning user row:

```text
worker resolves latest event + beta grant
  -> trusted consent IDs cross the subprocess/internal-API boundary
  -> provider operation always writes content-free operational metadata
  -> opted-in exact content calls record_improvement_sample RPC
     -> database locks user
     -> rechecks latest event + policy + beta grant
     -> inserts seven-day service-only sample
```

Opt-out uses the same lock, appends a disabled event, and marks all current user
samples deleted in one transaction. If a sample holds the lock first, opt-out
waits and then marks it deleted; if opt-out holds it first, the sample check
fails. An hourly worker purge physically deletes expired/marked samples and
expired 30-day operational API rows.

Environment flags, job payload flags, legacy project debug flags, and profile
compatibility fields are not capture authority. Signed-URL credential query
values and provider credentials are removed even from opted-in samples.

## Operational telemetry

Every provider attempt records content-free fields sufficient for correlation:

- project, user/team, job, run, stage, attempt, and correlation identifiers;
- provider/API/model, status, latency, request ID, and generic error type;
- input/message/reference counts and byte/character counts;
- non-reversible content hashes;
- output logical path, token usage, and attributed cost.

For v0.2.1 calls the usage record also distinguishes an exact provider-reported
charge from a rate-card estimate or an unpriced call. Reasoning and cached-input
tokens are disclosed as subsets and are not double-counted in total tokens.
`reports/ensemble_artifacts.json` independently hashes and measures all output
artifacts. Exact model I/O is added only to a current consent-backed improvement
sample; content-free artifact metrics remain available when sharing is off.

Provider response bodies and pipeline subprocess lines are not written to
operational logs. Failed bodies/lines emit byte counts and SHA-256 fingerprints
so repeated failures can still be correlated. Failure classification,
heartbeats, fence state, commit state, and anomaly codes provide the staff
debug path.

## Paid media authorization and export

References, 2x4 frame grids, and clips each derive a deterministic spend plan
before provider construction. The plan binds the project, stage-specific
authored hash, provider/model, exact item count, unit ceiling, and worst-case
USD. Approval records are immutable and idempotent; stale hashes, underfunded
amounts, missing audit persistence, and authoring changes all fail closed.

The Studio gate displays the exact plan and maximum before the authenticated
authorization API records it. Automated live media checks use
`scripts/live_media_canary.py` with an explicitly selected project directory
and actor UUID. `MORPHEUSWIRE_CANARY_MAX_USD` defaults to and may never exceed
USD 10. A canary must not guess either target and must not run without the
provider keys required for the selected stages.

Final graph-v5 export is deterministic and strict: ffmpeg/ffprobe normalize
ordered clips to 1280x720, 24 fps, H.264/yuv420p with AAC 48 kHz stereo,
validate the produced streams and duration, and content-address the result.
Missing tools, partial clip generation, or failed validation are terminal
instead of a false-complete export.

## Staff pipeline streaming

Stage commits continue to write the durable outbox. A gateway publisher claims
pending rows through a service-role RPC, sends only minimal job/event
invalidation identifiers to the private `staff:pipeline` topic, and marks the
row published only after broadcast succeeds. Raw queue rows, prompt bodies,
provider payloads, credentials, and user content are never broadcast.

`realtime.messages` RLS allows that topic only when `current_app_role()` is
`promoter`, `admin`, or `super_admin`. Studio refreshes the Realtime JWT before
subscribing to the private channel, debounces invalidations into the existing
authoritative fetches, and visibly reports `Live stream` or `Polling fallback`.
The existing adaptive poller remains enabled, so Broadcast loss affects
freshness rather than correctness or staff access control.

Gateway/sidecar health responses expose additive readiness state and dropped
event-buffer counts. Pipeline event persistence redacts PII before either
database writes or buffered retry, and tracing helpers propagate W3C trace and
span identifiers for browser-to-worker correlation.

## Admin Console staff hubs

| Hub | Authoritative inputs | Primary operator questions |
|---|---|---|
| Overview | queue, workflow, health, spend summaries | Is the service healthy and what needs attention? |
| Pipeline | jobs, runs, stages, items, attempts, commits, anomalies | Where is work blocked, retried, stale, or uncommitted? |
| Health & IT | gateway/worker health, internal auth, heartbeats, events | Are dependencies, workers, and internal controls ready? |
| Costs & Finance | token usage, media calls, usage jobs, infra sessions | What did each project/stage/provider cost? |
| Users & Access | Auth, grants, memberships, consent status | Who can access what, and is improvement capture eligible? |
| Analytics | content-free aggregates and lifecycle timing | How do throughput, quality, failures, and cost trend? |
| Administration | staff-only configuration and audit actions | Who changed access, suppression, or operational settings? |

Project Debug joins operational attempts to unexpired consent-backed improvement
samples through the attempt ID. It shows exact I/O only when such a sample
exists. Its privacy actions are “Suppress capture” and “Purge samples”; there is
no staff enable or indefinite-retention action.

## Deployment configuration

Safe code defaults are:

```text
MORPHEUSWIRE_WORKFLOW_LEDGER=shadow
MORPHEUSWIRE_STAGE_CONTRACTS_REQUIRED=1
MORPHEUSWIRE_GRAPH_SCHEMA=5
MORPHEUSWIRE_NATIVE3D_REQUIRED=1
MORPHEUSWIRE_PRIOR_FRAME_REF=0
MORPHEUSWIRE_IMPROVEMENT_CAPTURE=0
MORPHEUSWIRE_FULL_PIPELINE_OBSERVABILITY=0
MORPHEUSWIRE_FULL_PIPELINE_OUTPUTS_REPORTS=0
MORPHEUSWIRE_REQUIRE_INTERNAL_SHARED_SECRET=1
```

`MORPHEUSWIRE_INTERNAL_SHARED_SECRET` has no repository default. Configure its
value in the deployment secret store for web and worker services. The worker
sets `MORPHEUSWIRE_IMPROVEMENT_CAPTURE=1` only inside a job subprocess after a
database consent decision; operators must not use it as a global enable switch.

## Alpha go-live checklist (env per service)

Both services (identical values):

```text
SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY / SUPABASE_ANON_KEY
MORPHEUSWIRE_INTERNAL_SHARED_SECRET   # same value on web AND worker
REPLICATE_API_TOKEN                   # image/video generation (both roles)
XAI_API_KEY                           # Grok text/vision
MORPHEUSWIRE_ECONOMY_ENABLED=true     # default true — charging is on unless
MORPHEUSWIRE_ECONOMY_AUDIT_MODE=false # explicitly disabled; audit=true logs
                                      # would-be blocks without enforcing
                                      # (see docs/Architecture/CREDIT_ECONOMY.md)
MORPHEUSWIRE_LOG_JSON=1
MORPHEUSWIRE_LOG_LEVEL=INFO
```

Web service only:

```text
SUPER_ADMIN_EMAILS=<bootstrap admins>  # empty = nobody can grant first access
MORPHEUSWIRE_ALLOWED_ORIGINS=<prod origins>   # RAILWAY_PUBLIC_DOMAIN is auto-appended
MORPHEUSWIRE_ALERTS_WEBHOOK_URL=<slack/discord webhook>  # unset = no alerting
```

Worker service only:

```text
MORPHEUSWIRE_SERVICE_ROLE=worker
PORT=8080          # REQUIRED — image default 8000 collides with the loopback
                   # sidecar and the platform healthcheck probes the wrong
                   # process (start-service.sh logs worker_health_port_collision)
```

Build-time (both): `GITHUB_TOKEN` (story_atom vendor restore fails the build
without it). Live purchases require `STRIPE_SECRET_KEY`,
`STRIPE_PUBLISHABLE_KEY`, and `STRIPE_WEBHOOK_SECRET` on the production web
service. The webhook must subscribe the public
`POST /api/economy/webhooks/stripe` endpoint to
`checkout.session.completed`; browser polling remains a recovery path, not
the sole fulfillment mechanism. The Billing UI detects missing or mismatched
test/live keys via `GET /api/economy/config` and disables purchase buttons.

The Railway healthcheck path is `/ready` (deep probe: Supabase reachable).
Deploy web and worker from the same git SHA — `MORPHEUSWIRE_BUILD_REVISION`
pinning strands queued jobs if the two services diverge.

Post-paid billing requires
`20260819190000_postpaid_pipeline_meters.sql` before the matching code. New
jobs open a non-financial meter; the service-role settlement RPC makes the sole
wallet debit after completed work is measured. Legacy prepaid holds continue
through their existing settlement path until drained.

## Migration and release sequence

1. Back up and inspect migration state on the shared backend.
2. Apply migrations in repository timestamp order. The list below is not
   exhaustive — always apply everything in `supabase/migrations/` newer than
   the shared backend's last applied timestamp. Notable recent sets:
   `20260710090000_workflow_ledger_baseline.sql`,
   `20260710193000_workflow_observability_extensions.sql`,
   `20260711120000_improvement_consent_and_capture.sql`,
   `20260711130000_fenced_transactional_stage_commits.sql`,
   `20260717120000_media_spend_authorizations.sql`,
   `20260717123000_staff_private_pipeline_broadcast.sql`, and the economy
   alignment set (`20260724090000_credit_ratio_alignment.sql`,
   `20260724090500_media_spend_pages_stage.sql`,
   `20260724091000_transcription_and_llm_pricing_gap_fill.sql`).
3. Verify RLS and that consent, sample, stage-control, claim, and requeue RPCs
   are executable only by the service role where specified.
4. Configure the internal shared secret on both service roles.
5. Deploy web and worker from the same revision.
6. Check `/health`: Supabase must be ready and `internalApiAuthentication`
   must report required/configured.
7. Run a beta account preference off/on/off check; confirm no sample when off
   and immediate `deleted_at` when opting out.
8. Run a Stage-2 canary and verify the local manifest plus hosted run, stage,
   item, attempt, lease, commit, artifact, and outbox records.
9. Force one aborted canary and one stale-fence commit attempt; both must fail
   closed and appear in Pipeline/Health views.
10. Continue to Stage 3 and verify v4 graph plus overlap audit before broad
    traffic.
11. Run `supabase test db`; the staff stream/spend pgTAP suite must pass before
    enabling Broadcast or paid graph-v5 media in the shared backend.

Because dev and production currently share the backend, run database canaries
with clearly labeled test projects and never use destructive global cleanup as
a rollback. Application rollback may use the prior image, but migrations are
additive; disable new traffic paths through configuration while preserving
evidence for diagnosis.

## Incident triage

For a Stage-2 failure, inspect in order:

1. job ownership and heartbeat;
2. stage lease token/fence/expiry and terminal state;
3. declared input validation and input hash;
4. work-item attempt count and failure class;
5. Stage2Bundle validation and contract hash;
6. immutable commit/object hashes;
7. hosted commit/outbox presence;
8. storage sync and subsequent Stage-3 verification.

For provider failures, correlate `correlation_id`, request ID, status, model,
body fingerprint, retry count, and cost row. Inspect exact I/O only through a
current improvement sample. For privacy incidents, suppress capture, mark
samples for purge, run the purge RPC, and preserve content-free audit/event
evidence.
