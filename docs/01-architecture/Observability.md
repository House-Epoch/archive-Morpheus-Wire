---
aliases: [observability, logging, tracing, alerts, events]
tags: [type/concept, area/ops, project/morpheus-wire]
updated: 2026-09-04
source: core/logging.py · core/correlation.py · core/alerts.py · observability/* · persistence/pipeline_events.py
---
# Observability

Three signals, one id. Every request and job carries a correlation id from the
gateway through `morpheuswire_pipeline_events`, the job payload and the worker
logs, so an operator can grep Railway stdout for one id and see the whole
story.

## Signals

| Signal | Where | Retention |
|---|---|---|
| Structured JSON logs (`MORPHEUSWIRE_LOG_JSON=1`) | Railway stdout for `web` and `worker` | Railway log retention |
| Pipeline events | `morpheuswire_pipeline_events` (level, event, job_key, phase, details, dedup, repeat_count) | trimmed by `trim_screenwire_pipeline_events()` |
| Traces | OpenTelemetry spans from the gateway (`observability/otel_setup.py`); OTLP exporter when `OTEL_EXPORTER_OTLP_ENDPOINT` is set | exporter-dependent |
| Health | `worker_health_signals` (heartbeat, breaker state, version, host, queue depth) and `GET /ready` per service | live table |
| Alerts | `core/alerts.py` webhook (`MORPHEUSWIRE_ALERTS_WEBHOOK_URL`): stalled projects, circuit-breaker quarantine, repeated failures | dedup TTL |
| Client errors | `POST /api/client-errors` → `morpheuswire_client_errors` | table |

## Correlation

`core/correlation.py` (moved out of the retired graph package on 2026-09-03):
`new_correlation_id`, `bind_correlation_id`, `current_correlation_id`,
`trace_fields`, `CorrelationLogFilter`, `install_correlation_log_filter`. The
gateway owns trace context; a client `X-Correlation-ID` is never trusted.
Every HTTP error body and every job row carries the id.

## What to look at first

1. `GET /version` — build sha, Story Atom pin match, service role.
2. `worker_health_signals` — is a worker of the current deploy heartbeating?
3. `morpheuswire_pipeline_jobs` for the project — status, attempt, `payload.failure_cause`, `payload.stderr_excerpt`.
4. `morpheuswire_pipeline_events` filtered by `project_id` and level `error`.
5. Railway logs filtered by the correlation id from step 3 or 4.

Read-only queries are in [[Supabase Read-only Queries]]; the incident flow is in
[[Incident Playbook]].

## Removed on 2026-09-03

The per-project SQLite "workflow ledger" (`observability/workflow_ledger.sqlite3`)
stays in shadow mode as a local diagnostic only; its thirteen unwired Supabase
mirror tables are dropped in WP-5. The mechanical-directional PDF debrief and
the spatial audit reports went with the spatial lane.

## Planned with WP-10

[[WP-10 Director Agents and Callsheet]] registers `frame_director_applied`,
`_rejected`, `_skipped`, `_failed` and `clip_director_applied`, `_rejected`,
`_skipped`, `_failed` in `core/event_registry.py`, stamps authored and
submitted prompts per unit in production state, and registers the callsheet
PDF as `report_kind="callsheet"` next to the `test_report` row. Director LLM
calls are ordinary `morpheuswire_api_call_logs` rows with
`handler in ("frame_director", "clip_director")`.

## Gaps measured on 2026-09-04

[[2026-09-04 Production Audit]] § Observability lists nine production
failure modes against what detects them; only the stalled-project sweep
notifies anyone, and only through the optional webhook. The floor
[[WP-12 Production Readiness]] Parts A, F and J add, in leverage order:

1. A `gateway_request` line per request (O-1); today uvicorn's access log is
   off and nothing else records method, path, status or duration.
2. One alert sink wired to loop stalls, worker breaker open, quarantine,
   dead-letter, `/ready` flips and client-error rate (O-3); the worker never
   calls `core.alerts` today.
3. Truthful readiness: GoTrue probe on the gateway, loop-tick age and
   breaker state on the worker.
4. The post-deploy probe as a required CI job (O-6); the live Playwright
   smoke has zero CI coverage.
5. Build sha and user id on client-error rows, hidden sourcemaps, the
   correlation id shown in error toasts and sent as `X-Request-Id` (O-4).
6. `media_signed_url_db_pending` demoted from INFO (432 lines in three
   minutes on 2026-09-04; 3,000 Railway lines cover six minutes) and
   retention jobs for client errors and pipeline events (O-2).

Metrics on `/metrics` are process-local sliding-window gauges that reset on
deploy; Prometheus `rate()` over them is wrong (O-5).

Related: [[Reliability Contract]] · [[Incident Playbook]] · [[Data Model]]
