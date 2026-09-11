---
tags: [type/architecture, project/morpheus-wire]
updated: 2026-09-11
---
# MS Machine Look Decisions

An `automatic_clear` production run advances valid visual preparation without a
human approval checkpoint. Its current context policy controls the decision;
the original BudgetPlan and paid owner input remain unchanged after an authorized
policy amendment. Human reviews remain separate historical facts.

The worker rehydrates the exact paid owner request and original provider response
from Storage, requires the settled attempt in this run, and runs Story Atom
acceptance again using the original assistant text. It checks the resulting SDK
receipt and draft against their immutable references. Semantic preflight,
renderer capacity, unresolved decisions, complete reference plates, dimensions,
roles and revisions are checked before promotion. A model still returns a draft;
the checked machine policy supplies acceptance authority.

The append-only `ms.machine_look_verdict/v1` records the candidate, paid owner,
receipt, decision, diagnostics and exact promoted bible/catalog/scene snapshots.
The database checks private artifact hashes, original response/request/input
bindings, current run policy, and the prepare worker's fence before recording it.
Automatic context attachment requires that accepted journal entry. It never
fabricates a human reviewer or overwrites the original draft or review.

A conflicting or unrenderable draft is classified (`visual_schema_invalid`,
`visual_preflight_invalid`, `renderer_capacity_exceeded`, `unresolved_decision`)
and either repaired automatically, returned as `needs_input`, or blocked as
a capability/spend/retry stop. Current `ms.spend_authorization/v1` has no
repair reserve: schema-invalid but machine-repairable drafts may use the
authorized wallet envelope, bounded by `max_attempts` and the runaway fuse.
SQL reservation is authoritative for remaining spend. Legacy BudgetPlan rows
still require a positive `repair_hold_micro_usd`. Locked facts and unresolved
decisions without owner authority remain human-required; a repaired draft
must pass the full Machine Look sequence before promotion.

Scene snapshot IDs derive from the immutable candidate and scene rather than
transient repair state. If a worker disappears after journaling but before context
attachment, a replacement worker restores the same promoted bytes and verdict.
After acceptance, coverage preparation continues automatically. Missing immutable
owner identity in a historical pending draft fails with a diagnostic; it cannot
be guessed from a reused job's current usage.

Tests use cloud and paid-response doubles for interruption/identity boundaries;
they do not certify live generated quality. See [[MS Machine Frame Decisions]],
[[MS Observer Affordability]], and [[MS Rolling Scene Context]].
