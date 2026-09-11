---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-03
---
# ADR-005 Studio design is frozen

## Decision

The Studio's visual design, layout, component structure and copy are kept as
they are. Changes to `apps/morpheus-studio` are limited to behaviour: data
flow, error handling, dead-code removal, dependency pruning, bundle and cache
performance, and accessibility fixes that do not alter appearance.

A later bounded owner-directed exception exists for the project workspace
journey only: [[ADR-014 Progressive Studio project journey]]. It does not reopen
the rest of the Studio to redesign.

## Context

The product owner likes the current front end and asked for very limited
changes; the reliability problems live behind the API, not in the UI.

## Consequences

- Removed on 2026-09-03: 16 dead components/hooks/libs, 42 unused shadcn
  primitives, 31 unused npm dependencies (52 packages), one lint error fixed
  without behaviour change. Rendered output is byte-identical.
- Permitted next: split `App.css` by surface (identical styles, faster first
  paint), move `public/` demo media to Storage, feed the socket from Postgres
  changes, drop polling to idle cadence when the socket is healthy.
- Not permitted without a new decision: new screens, re-styled components,
  changed copy, changed navigation.
- Ratified exception: [[ADR-014 Progressive Studio project journey]] permits
  the Project / World / Frames / Video / Pages client journey and its bounded
  supporting presentation changes.

Related: [[Studio Frontend]] · [[Storage and CDN]] · [[ADR-014 Progressive Studio project journey]]