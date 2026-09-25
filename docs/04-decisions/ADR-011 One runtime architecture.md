---
aliases: [ADR-011, one runtime architecture, local parity]
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-10
---
# ADR-011 One runtime architecture

> [!note] Transition scope
> This describes the existing hosted pipeline and its local development
> placement. [[ADR-015 Desktop Studio owns project execution]] defines a new
> desktop product with local project authority; do not use this ADR to force
> desktop project state into Supabase or add a disk fallback to the hosted path.

## Decision

There is one Morpheus Wire execution architecture. Local, staging, and
production are **placements** of that architecture, not alternate products.

A local Generate Frames click must mean the same thing as production:

Studio → gateway → authenticated route → Supabase → queue → worker → pinned
Story Atom → production_target_context → Director → provider → cloud artifact
→ observer → accept → durable state.

The only differences allowed between placements:

- hostnames and bind addresses (localhost vs Railway)
- credentials (staging/test Supabase vs production Supabase)
- worker origin stamp (`local-dev` vs `railway-prod`) so one database cannot
  be claimed by the other fleet
- HSTS omitted on non-hosted HTTP loopback

Local filesystem is scratch only. It is never durable authority.

## Forbidden

- `if local_dev:` changing generation, queue claiming, catch-up, Director
  path, billing, or maintenance
- local-path fallbacks that become truth because a file exists on the laptop
- fake manifests, special Story Atom shortcuts, or a second renderer entry
- `MORPHEUSWIRE_LOCAL_DEV_AUTH` as the normal login path (loopback fake auth
  remains an explicit emergency switch, default off)

## Credentials

`.env.local` must point at a **staging or dedicated test** Supabase project
with the same migrations, RLS, and storage policies as production. Do not use
the live production project for ordinary local work: the local gateway now
runs the same global maintenance as production, and the local worker claims
jobs for `local-dev` origin with real providers.

## Consequences

`MORPHEUSWIRE_LOCAL_DEV` is not a workflow switch. Launchers stop setting it.
Queue isolation is origin, not a second "claims disabled" mode. Generation is
not locally gated. See [[Local Development]] and `AGENTS.md`.

Related: [[ADR-002 Supabase is the only durable state]] · [[Topology and Deployment]]
