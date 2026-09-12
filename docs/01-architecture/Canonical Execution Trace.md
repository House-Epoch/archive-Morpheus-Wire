---
tags: [type/contract, area/observability, project/morpheus-wire]
updated: 2026-09-11
---
# Canonical Execution Trace

Implementation in progress. This is the target approved on 2026-09-11, not a
claim that the full trace system is deployed. Existing recovery release work
is tracked in [[MS Missing Response Recovery]].

## Authority and identity

Supabase owns execution spans, state transitions, current run diagnostics,
provider recovery scheduling and anomalies. CloudArtifacts owns large input,
prompt, response and diagnostic objects. Railway logs and optional OpenTelemetry
exports supplement these records; they are not the execution authority.

A production run has one durable trace. Jobs, stages, agents, provider attempts,
validators, database and Storage operations inherit it. Child spans preserve
their parent. Correlation IDs identify requests within that trace rather than
creating competing run identities. All records carry available project, source,
dispatch, worker and web build revisions.

`production_run_id` means exactly `morpheuswire_production_runs.run_id`.
The requested `pipeline_run_id` spelling was renamed before deployment to
avoid conflating this with a pipeline job or another pipeline-run model.
Internally `trace_id = production_run_id` is intentional. An optional OTel
export represents that UUID as its normalized 16 bytes (32 hexadecimal
characters without UUID separators); it does not invent another trace ID.

No agent call starts without durable trace evidence. Paid submissions retain
their existing financial attempt and deterministic provider-span identity;
the outbox carries the projection intent and the read model may lag. Trace failure
must not erase a saved provider response, settle an unknown invoice or authorize
a retry. Recovery restores identity and progress from Supabase and Storage.

## Durable records

- `morpheuswire_execution_spans`: canonical operation tree and outcome references.
- `morpheuswire_agent_runs`: linked agent identity, prompt/context hashes,
  provider receipt, usage, structured decision metadata and cloud references.
- `morpheuswire_state_transitions`: entity state changes with a reason and span.
- `morpheuswire_run_diagnostics`: one current explanation and allowed recovery
  action per run, consumed by Studio and the inspector.
- `morpheuswire_observability_anomalies`: explicit contradictions and missing
  evidence, including build mismatch and incomplete persistence.

Authoritative transactions enqueue small durable outbox facts. A separate,
bounded projector consumes them after commit. Outbox insertion itself fails
soft, reports a redacted SQLSTATE warning, and is repaired by reconciliation.
A broken projector must never roll back a reservation, response receipt,
settlement, recovery decision or replacement authorization. Observability may
be incomplete; financial state must remain correct. Outbox lag/failures are
visible instead of being misrepresented as an up-to-date trace. Five failed
projection attempts park an immutable event and emit `execution_projection_parked`.
Ordinary projection failures are warnings; submitted financial uncertainty,
replacement authorization and terminal recovery evidence are critical. Failed
anomaly persistence cannot abort the batch or an authoritative transaction.

Reconciliation compares runs, production jobs, attempts, provider recovery
`updated_at` and replacement `created_at` (the immutable authorization table has
no `updated_at`). It also detects absent replacement lineage. A pending or parked
event suppresses duplicate reconciliation work for that run.

The projector initially runs as an independent task in the worker service.
This is an implementation phase, not the final deployment topology. Its interface
accepts only a database client, stop event and timing configuration; it has no
worker globals, job claims or fences. It can run as a separate workload later.

The diagnostic is a read model. Refreshing it may update only observability
records; it cannot authorize replacement or mutate a job, run, recovery or
financial row. The current execution job is an active production job, with
deterministic stage/creation ordering for terminal fallback. Maintenance jobs
and historical heartbeat updates cannot displace it.

Do not infer authoritative history from stdout or invent historical span
durations. Backfills expose `time_accuracy = observed` and
`historical_projection = true`. Transitions preserve nullable source
`occurred_at` separately from projector `observed_at`; enqueue `created_at`
and immutable sequence retain capture/replay order. New provider attempt spans
use authoritative attempt creation and lifecycle timestamps. Jobs use their
recorded start/completion timestamps when available. A source without a usable
timestamp remains explicitly observed, with an unknown duration left null.

Provider recovery and replacement authorization are first-class projection
inputs. Original provider spans retain their request identity and uncertain
liability after supersession. Replacement attempts get separate spans and
explicit original-attempt lineage. Authorized replacements share one logical
agent span determined by the original attempt; each provider retains its own
span. A semantic rerun without replacement lineage gets a new agent span.
Replaying an original attempt refreshes the logical agent from its latest
replacement leaf, not from the superseded request. `agent_role` describes the
agent; `purpose` separately records normal, contract repair or semantic replan,
and `target_id` identifies the frame or other work target.

The attempt projector delegates identity/context loading, root/job creation,
logical agent projection, provider projection and logical-agent refresh to
internal helpers. None of these helpers mutate authority. Root and job lifecycle projections finish
terminal spans. Open spans expose `wait_kind`, `wait_target`, `next_action_at`
and `timeout_at` when their authority provides those facts.

## Provider and repair state

Provider recovery retains the attempt and exact provider request, first and
last unavailable checks, next eligible check, expiry and check count. Scheduling
honors the durable next check and has a terminal outcome. Expiry requires an
explicit recovery classification; the original liability remains unresolved.
`provider_response_unavailable` requires supported evidence for the exact
original request and exposes `replacement_required`, subject to existing explicit
authorization checks. `provider_recovery_window_exhausted` means the bounded
window expired with ambiguous evidence and exposes `operator_reconciliation`.
Expiry alone does not constitute evidence that replacement is safe.

Current spending repair policy does not read legacy repair holds. Existing
`repair_policy.py`, append validation and machine-look classification are reused
and verified. A replacement worker reconstructs rejected candidate, verdict,
repair purpose, revision and attempt from cloud state. Repaired output passes
source acceptance, schema, preflight, capacity, unresolved-decision and machine
review checks before promotion.

## Inspection and privacy

The owner-scoped run debug endpoint and diagnostic bundle assemble the same
canonical records. A Studio developer view shows the trace, artifacts, spend
state and permitted recovery. Normal Studio design remains unchanged.

Central redaction removes secrets, authentication material and credentialed
URLs before telemetry persistence or export. Relational rows hold references
and hashes instead of prompt or context bodies. Structured decisions describe
goals, inputs, constraints and selected actions; hidden reasoning is excluded.

OpenTelemetry mapping is optional and uses the canonical identity. No external
collector or account is required to execute or inspect a run.

## Implementation and acceptance

Broad Story Atom/validator/Storage instrumentation and Inspector work are held
until existing paid reasoning, recovery, worker and Director suites pass and one
real canary proves prepare, frame, unavailable provider, authorized replacement
and completion in a consistent trace. Bounded recovery and Studio authorization
visibility have separate live proof; they do not establish replacement completion.

### Separate compatibility and native evidence

Build attribution is execution evidence, not a join to the latest deployment.
The claim RPC writes `worker_build_revision` and `worker_build_claimed_at` in
the same transaction as ownership/fence acquisition. `dispatch_revision` remains
the original dispatch target. Recovery releases scheduling affinity separately
with `dispatch_revision_pin_released`; it does not erase dispatch evidence.
Heartbeats preserve the worker build, including when a generic payload contains
a null or empty build. The existing reclaim-backoff timestamp is unchanged.

At submission, the fail-soft outbox captures the three build facts. Provider and
logical-agent spans use the first execution snapshot, even if a replacement
worker claims the job before projection. `metadata.execution_build_revision`
and its outbox evidence ID become immutable at first execution; pending
reservations do not freeze premature attribution. Replacement providers retain
their own build under the original logical agent. Job/root attribution describes
their first execution; subsequent claim snapshots retain later executions.
Missing evidence remains unknown, including pre-migration native attempts.
`native_execution_build_missing` reports native missing attribution; historical
projections are exempt. Diagnostics expose current `builds` separately and
classify known worker/dispatch disagreement as `execution_revision_mismatch`.
Web approval writes its own revision into the durable run context; it is never
inferred from a worker revision. These projections never mutate authority.

The fresh production canary `91eaae1f-da6a-400c-8fed-1be6206111ea` completed
two preparation provider calls and stopped at `authoring_coverage` with
`needs_input`. It has no native unavailable-response recovery and has not
accepted a frame. The controlled staging replacement settled, but its synthetic
response failed renderer-prompt validation. Neither result unlocks broader
instrumentation or establishes downstream continuation after replacement.

The existing pre-trace canary is a **historical recovery import** test only. It
cannot satisfy native recovery acceptance. No legacy import has been executed.
Before importing, provide a controlled `scripts/import_legacy_provider_recovery.py`
utility with default dry run, explicit run/attempt identity and `--execute`.
Imported authority and projected evidence must retain `historical_projection=true`,
`time_accuracy=observed`, `recovery_origin=imported_legacy_evidence` and
`check_count_accuracy=lower_bound`. The current recovery table does not yet carry
all these import fields, so importing remains deferred. Unknown historical builds
remain unknown. Never fill them from the deployment performing the import.

The primary acceptance canary starts after migrations and code deployment and
emits its own outbox, recovery and replacement lineage. Do not induce a provider
failure in production. A naturally occurring unavailable response may exercise
that branch; deterministic failures belong to controlled integration/staging
transport tests using the same database and Storage interfaces. Keep normal live
regression evidence, controlled failure evidence and historical compatibility
evidence explicitly separate. None alone establishes the full production trace.

Outbox evidence contains immutable from/to states, reason/reference, facts,
sequence and source occurrence time. Two recovery mutations in one transaction
must project both ordered transitions after commit even though the authority row
then holds only the final state. Historical observation counts are lower bounds,
never exact provider-check metrics.

1. Deploy and live-prove bounded unavailable-response recovery and preserved
   financial/artifact state, including worker replacement.
2. Verify existing repair policy and complete missing restart/revalidation cases.
3. Add schema, trace SDK, propagation and agent/provider/validator instrumentation.
4. Add transactional transitions, canonical diagnostics, anomalies and revision
   evidence; complete durable provider polling state.
5. Add owner-scoped debug API, Studio inspector and JSON bundle export.
6. Connect optional OpenTelemetry export without making it a dependency.

Tests must prove trace parentage, receipt/attempt/agent linkage, durable recovery
with discarded scratch, bounded polling, explicit replacement, repair limits,
append rejection, full revalidation, secret redaction and build anomalies.
Each deployed revision must pass [[Deploy]] before being called operational.
One project/run ID must explain what ran, where and why it stopped, output and
financial persistence, exact revisions, and allowed recovery without manual
joins across logs and tables.
