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
visible instead of being misrepresented as an up-to-date trace.

The diagnostic is a read model. Refreshing it may update only observability
records; it cannot authorize replacement or mutate a job, run, recovery or
financial row. The current execution job is an active production job, with
deterministic stage/creation ordering for terminal fallback. Maintenance jobs
and historical heartbeat updates cannot displace it.

Do not infer authoritative history from stdout or invent historical span
durations. Projected spans expose `time_accuracy = observed`, `observed_at`
and `historical_projection` when backfilled. Awaited SDK spans may expose
`time_accuracy = exact`; outbox transition timestamps are captured at the
source transaction. An unknown duration stays null.

Provider recovery and replacement authorization are first-class projection
inputs. Original provider spans retain their request identity and uncertain
liability after supersession. Replacement attempts get separate spans and
explicit original-attempt lineage. Root and job lifecycle projections finish
terminal spans. Open spans expose `wait_kind`, `wait_target`, `next_action_at`
and `timeout_at` when their authority provides those facts.

## Provider and repair state

Provider recovery retains the attempt and exact provider request, first and
last unavailable checks, next eligible check, expiry and check count. Scheduling
honors the durable next check and has a terminal outcome. Expiry requires an
explicit replacement authorization; the original liability remains unresolved.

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
