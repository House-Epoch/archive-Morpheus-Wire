---
aliases: [sidecar retirement, no sidecar, runtime backend removal]
tags: [type/plan, area/web, project/morpheus-wire, status/planned]
updated: 2026-09-03
implements: "[[ADR-003 Gateway reads, worker writes, no sidecar]]"
---
# Sidecar Retirement

## Why

`web/sidecar_app.py` (6.6k lines plus ~40 `sidecar_*` modules) runs in two
shapes: a per-project child process the gateway spawns for `/runtime/*` and
`/api/projects/*`, and one shared instance inside the worker container that
serves `/internal/*` generation calls. The per-project shape is the largest
single source of user-visible failure:

- cold spawn + folder hydration on first chat or mutation (seconds), then
  `503 Runtime is starting`;
- process churn under the 8-per-pod cap → `504 Project runtime is busy`;
- restarts mid-request → `502 …stopped responding and was restarted`;
- pod-local state (approval caches, dirty markers, snapshot TTLs) that other
  pods cannot see → worker and web disagree about the graph;
- `/runtime/*` needs sticky routing to the pod that owns the child; Railway
  provides none, so a second web replica is unsafe today.

## Target

```text
browser ─▶ gateway (N replicas)
             ├─ /bridge/projects/{id}/workspace      Postgres + Storage read (exists)
             ├─ /bridge/projects/{id}/gates/{gate}   approval row + authorization + enqueue
             ├─ /bridge/projects/{id}/chat           bounded Morpheus turn (≤ 60 s), tools = project_tools
             ├─ /bridge/projects/{id}/entities/…     Story Atom graph edits + reference uploads
             ├─ /bridge/projects/{id}/frames/…       media tools → enqueue media_tool job
             └─ WS /bridge/projects/{id}/events      fed by Postgres changes on jobs + assets
worker ─▶ everything that renders, including media-tool jobs
```

No process is started to open, read, edit or chat about a project. Anything
that takes longer than a request budget is a job row.

## Work, in order

1. **Inventory the sidecar routes** (done in the 2026-09-03 audit): workspace,
   workers (events/retry/cancel/clear-failure), timeline (12), entities (7),
   concept (6), frame_review (11 incl. exports), skeleton (6), chat (8), graph,
   media_spend, observability, output, reports, schema, r2v, images, agents,
   internal (15), project_files (4), project_ws, transactional_runs, health.
2. **Move read routes to the gateway** as ordinary routers taking
   `(owner_user_id, project_id)` from `resolve_authorized_project_dir`. Reads
   come from `StoryAtomGraph` (production state object + package) and job rows.
   Delete the folder hydration from the read path; cache the production state
   object per project for 20 s.
3. **Move approval and enqueue** (`sidecar_pipeline_gates/jobs`,
   `_continue_workflow_gate`, `_spawn_pipeline_phase_job`, catch-up) into
   `web/routes/gateway_gates.py`. Approvals become rows
   (`morpheuswire_approval_events` already exists) and the spend authorization
   for the next stage is written in the same request.
4. **Chat** — `web/routes/chat.py` becomes a gateway route that runs one
   `MorpheusAgent` turn with a request budget, on a thread pool, with the
   project's production state hydrated to a temp dir only if a tool needs
   files. Tool executions that render enqueue a `media_tool` job and return the
   job id; the Studio already polls `get_operation_status`.
5. **Media tools** — `web/routes/media_tools.py` handlers enqueue jobs with
   `job_key = media_tool:<kind>:<id>` and return 202 + job id. The worker
   executes them through `pipeline/agent/skills/media_tools/*` and stamps
   production state. Frame revisions move from `.revisions/` folders to
   Storage objects + `morpheuswire_media_revisions` rows.
6. **Uploads** (entity plates, covers, frames) — gateway receives the bytes,
   uploads to Storage, stamps production state, writes the operator-upload lock
   as a production-state field instead of a sidecar file.
7. **Exports** — `.zip` / `.pdf` / `.mp4` assembly moves to an `export` job;
   the download route redirects to the signed export object.
8. **Realtime** — replace the poll-and-push WebSocket with a
   Postgres-change-fed feed (Supabase Realtime on `morpheuswire_pipeline_jobs`
   and `morpheuswire_project_assets`, filtered by `project_id`), pushed to the
   browser over the existing WS URL so the Studio code stays the same. Polling
   falls back to the idle cadence.
9. **Worker-internal generation** — the co-located sidecar in the worker
   container becomes an in-process module (`pipeline/internal_generation.py`)
   called directly by the renderer; the `/internal/*` HTTP hop and the shared
   secret disappear from the worker.
10. **Delete** `web/sidecar*.py`, `web/proxy.py`, `web/ws.py` (proxy part),
    `RuntimeManager`, `resolve_project_dir(project_id)` without owner,
    `MORPHEUSWIRE_RUNTIME_*` variables, `SW_PORT`, `core/service_ports.py`
    sidecar entries, and the Vite proxy prefixes `/runtime`.

## Acceptance

- Opening, approving, chatting and editing never spawn a process (assert in
  `bin/start-service.sh` that the web role runs one process).
- Two web replicas serve the same project concurrently in a live test with no
  502/503/504 and identical workspace payloads.
- p95 open-project < 800 ms cold; chat turn returns a receipt or a job id within budget.
- Zero occurrences of `backend_spawned`, `backend_capacity_reap`,
  `proxy_runtime_http_*` in web logs after cutover.

Related: [[Gateway]] · [[Durable State Migration]] · [[Execution Plan]]
