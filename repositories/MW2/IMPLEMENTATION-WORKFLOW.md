# MW2 implementation and verification workflow

Governing sources: supplied full-platform handoff, DECISIONS.md, AUDIO-AND-BILLING.md, and the user's real-data-only instruction in AGENTS.md. No work package is complete merely because a screen exists. Stripe is the sole authorized isolated stub; Suno is out of scope.

| Order | Deliverable | Acceptance evidence |
|---|---|---|
| 1 | Complete operation lifecycle, durable worker, private artifacts, provider configuration | Database constraints, lease/cancellation fences, restart recovery, credentials stay server-side |
| 2 | Real source ingestion and Bible workflow | Actual sources, extraction/notes/emit checkpoints, provenance, entity/event identity before dialogue, visible conflict resolution |
| 3 | Reference and model pipeline | Approved plans, exact provider models, actual jobs/artifacts/cost evidence, isolated age/state lineage, model/texture/rig readiness |
| 4 | Shared spatial runtime and authoring | Persisted geometry, hollow rooms/openings, transforms, anchors/pose constraints, cameras, deterministic restore |
| 5 | Storyboard and production timeline | Occurrences/moments, clean capture, Save/Save As, reorder/retime, cues and revision-bound approvals |
| 6 | Comic and storyboard exports | Static branch, editable text overlays, actual exports with canonical dialogue and artifact manifest |
| 7 | Motion, video, audio and final composition | Animatic, provider continuation/coverage evidence, user-imported audio tracks, non-destructive editing, preview/export agreement |
| 8 | Account/business/admin/MCP/governance | Real profile/library/privacy operations, authorization, scoped external tools, diagnostics/consent, Stripe stub isolated from money |
| 9 | Deployment and release | Native-browser real-content walkthrough, responsive checks, correlated DB/audit evidence, backup restoration and release gate report |

Each delivery: schema/contract first; authorized backend mutation second; UI against the same contract; local checks; real service checks; native-browser evidence; deployment; update BUILD-STATE.json. Preserve unrelated existing data and modifications. Do not use test accounts, seeded stories, canned provider outputs, or fake assets to bridge missing work.

The user authorizes reasonable, small paid-provider runs to prove functionality; no hard total limit was specified. Minimize run size and repetition, record actual usage/cost, and do not interpret this as unlimited spending. The user also explicitly authorizes agent-authored random story sources for variability verification. Use the isolated, labeled documents in verification/sources; do not reinterpret the development handoff as a story or fabricate provider outputs. Source availability is no longer a blocker.

2026-09-19 checkpoint: deployed foundation responds ready; application persistence and basic UI exist. Remaining work is substantive implementation, not only credentials. Provider connectivity/read-only checks may run without paid generation. Some older BUILD-STATE entries describe historical checkpoints and must be replaced as evidence is collected.
