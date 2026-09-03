---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-03
---
# ADR-003 Gateway reads, worker writes, no sidecar

## Decision

The gateway is a stateless edge that reads Postgres and Storage, enqueues
jobs and hosts bounded requests (including one Morpheus chat turn). The worker
is the only process that renders, authors or writes project state. No process
is spawned to open, read, edit or chat about a project. The per-project
sidecar is retired; the worker's internal generation server becomes an
in-process module.

## Context

The per-project sidecar produced the 502/503/504 "runtime starting / busy /
restarted" responses, cold-start seconds, an 8-per-pod process cap, pod-local
state, and a hard dependency on sticky routing that Railway does not provide.
The workspace read had already moved to the gateway (2026-08-12) and proved
the pattern.

## Consequences

- [[Sidecar Retirement]] is the work plan (WP-3).
- Anything longer than a request budget is a job row, polled by id.
- Realtime is fed by Postgres changes, not by a process polling a folder.
- `web/proxy.py`, `RuntimeManager`, `/runtime/*` and `resolve_project_dir`
  without an owner are deleted at the end of WP-3.

Related: [[Gateway]] · [[Security and Multi-tenancy]]
