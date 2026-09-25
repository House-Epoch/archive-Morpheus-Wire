---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-03
---
# ADR-002 Supabase is the only durable state

> [!note] Transition scope
> This remains the authority rule for existing hosted projects and Railway
> workers. [[ADR-015 Desktop Studio owns project execution]] makes the local
> project database and directory authoritative for new Electron projects.

## Decision

Anything a second request, pod or process must see lives in Supabase
(Postgres rows or Storage objects). Pod disk is a per-attempt cache that is
deleted with the attempt and rebuildable from Supabase. No persistent volume is
ever mounted.

## Context

The Dockerfile already declared a "volumeless architecture", yet gate approvals,
spend vouchers, checkpoint receipts, write leases, media revisions and the
Story Atom store lived on pod disk with best-effort sync. The live audits of
July–September traced the wedged gates, vanished media and worker/web
disagreements to exactly those files.

## Consequences

- [[Durable State Migration]] lists every fact and its durable home.
- Read paths never hydrate a folder to answer.
- Both Railway services may scale horizontally; sticky routing is never required.
- The per-project SQLite workflow ledger stays a local diagnostic; its unwired
  Supabase mirrors are dropped.

Related: [[Data Model]] · [[Worker and Job Lifecycle]]
