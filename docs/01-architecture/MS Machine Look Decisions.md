---
tags: [type/architecture, project/morpheus-wire]
updated: 2026-09-24
---
# MS Machine Look Decisions

Current `ms.director` runs advance valid visual preparation without a human
approval checkpoint. The run's authenticated spend authorization and worker
fence control the decision. The old `automatic_clear` policy field was removed
from current run contexts; historical policy rows remain readable.

The worker rehydrates the exact paid owner request and provider response from
Storage, runs Story Atom acceptance on the original assistant text, and saves
the draft and receipt. The automatic visual prompt is the only prompt for new
Morpheus production; an obsolete review-policy selector cannot activate the
human-review prompt. Story Atom validates source shape and semantics. The model
still returns `approval: draft`. Morpheus promotes a preflight-valid draft with
no unresolved decisions to `approval: approved` and records both immutable
versions plus the receipt in a `ms.visual_decision/v1` manifest. The run attaches
the approved Bible and decision reference in one fenced context transition.

Run reference validation rereads the draft, receipt, decision and approved
Bible from Storage, verifies their exact content hashes and requires that the
approved Bible differs only by its approval field. SQL validates the prepare
worker fence before attaching context. The older `ms.machine_look_verdict/v1`
journal belongs to historical review-policy runs and is not the current
`ms.director` authority.

The next preparation step promotes the exact source catalog draft into an
approved catalog. Only plates named by the approved Bible gain approved
asset status, and a variant becomes ready only when all its plates are
approved. The run validates the promoted catalog against the saved source
draft and Bible before attachment. If a worker stops after Bible attachment,
the replacement finishes this deterministic catalog step from Storage without
reopening the paid visual owner attempt.
For each scene in the authorized spend plan, Story Atom resolves an immutable
`LookSnapshot` from the approved Bible. The worker attaches those snapshots
with the catalog, and run validation rereads and resolves them again before
accepting the context.

A draft with unresolved decisions or failed preflight gets one distinct,
bounded paid resolution attempt under the existing wallet envelope. The old
paid result stays immutable. The repair prompt receives that exact draft and
canonical source, and it must resolve compatible choices without inventing
human authority. A second unresolved result returns `needs_input` with saved
evidence. SQL reservation remains authoritative for remaining spend and retry
limits. A historical failed attach may resume only when the saved owner
attempt and its input manifest prove the same visual phase; no paid request is
silently replaced.

If a worker disappears between Storage publication and context attachment, a
replacement restores the same paid response and content-addressed artifacts.
After attachment, frame preparation continues from the durable run. Missing
immutable owner identity remains a diagnostic, never a guessed approval.

Tests use cloud and paid-response doubles for interruption/identity boundaries;
they do not certify live generated quality. See [[MS Machine Frame Decisions]],
[[MS Observer Affordability]], and [[MS Rolling Scene Context]].
