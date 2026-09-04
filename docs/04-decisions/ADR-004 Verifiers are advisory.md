---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-01
---
# ADR-004 Verifiers are advisory

## Decision

Whisper dialogue checks, Story Atom problem reports and continuity validators
annotate delivered items and offer a per-item re-roll. They never fail a job,
never delete or downgrade a paid artifact, and never hold a project at
`generating_*`.

## Context

The 2026-09-01 audit found video generation failing more than it completed;
every failure was a verifier rejecting clips the user had already paid for,
after which the circuit breaker quarantined the retries. The census two days
later still showed 50 % of video jobs in error for the same reason.

## Consequences

- Units carry `status = complete_with_<check>_warning` plus the warning text;
  the timeline shows a badge; the film exports with the warning visible.
- Bounded inline repairs (dialogue tail extension, wrap re-authoring) run once
  per attempt budget, then deliver.
- The circuit breaker fires only on repeated crashes.

Related: [[Reliability Contract]] rule 2 · [[Media Layer]] · [[ADR-009 Director agents steer prompts on the Morpheus side]]
