---
aliases: [reliability contract, pipeline reliability, failure rules]
tags: [type/contract, area/pipeline, project/morpheus-wire, status/active]
updated: 2026-09-03
supersedes: docs/Architecture/PIPELINE_RELIABILITY.md (rule numbers preserved)
---
# Reliability Contract

> [!note] Desktop migration scope
> Rule 9 remains mandatory for existing hosted projects and Railway workers.
> [[ADR-015 Desktop Studio owns project execution]] makes the per-project
> SQLite database and verified local directory durable authority for new
> Electron projects. Rules 1-8 and 10-12 keep their semantic intent; their
> cloud-specific storage and route details require versioned desktop contracts
> before a corresponding desktop stage can ship.

The runtime authority for how the Studio pipeline terminates, recovers and
reports. Code cites these rules by number (`# Reliability Contract rule 3`);
the numbers are stable. Rules 1–8 came from the 2026-09-01 live audit and are
unchanged; rules 9–12 were added with the 2026-09-03 redesign.

1. **Paid work is durable and is never discarded.** A provider response that
   produced an artifact is recorded delivered before any verifier runs.
   Settlement, verification and packaging problems annotate the artifact; they
   never delete it or mark it failed.

2. **Verifiers are advisory.** Whisper, Story Atom problem reports and
   continuity validators produce warnings plus a per-item re-roll action.
   Bounded repairs run inline once per attempt budget; after that the unit is
   delivered with `complete_with_*_warning` and the job completes. A verifier
   can never hold a project at `generating_*`. Director agents
   ([[ADR-009 Director agents steer prompts on the Morpheus side]]) are the same class: they may
   change the prompt before a render, never the outcome after it, and never
   cause a second render.

3. **Every terminal state is one of three classes.** `retry_transient`
   (auto-retry from checkpoint, bounded per cause), `needs_input` (stop with a
   message naming what the user or Morpheus must change, and the Studio offers
   that action), `delivered_with_warnings`. "unknown" is not a class; an
   unclassified failure must carry the redacted stderr excerpt on the job row.

4. **Vendor exit codes are a contract.** Story Atom exit 0 = success; 2 =
   authoring problem (`needs_input`, problem lines are the message); 75 =
   revision changed (replan once); 124 = watchdog (`retry_transient`). A vendor
   exit code is never filed as unknown.

5. **Stage completion is decided by durable facts, not exit codes.** A stage
   whose fact is true (`references_complete`, `frames_rendered`,
   `rendered_clip_count == expected`) is complete even if the last attempt
   errored, and vice versa. Recovery asks "what is the earliest genuinely
   incomplete operation for the current authoring revision".

6. **Non-renderable packages defer; they do not block.** `provider_ready:false`
   on a variant grades it `deferred` and lists it under `deferredItemIds`; the
   gate opens. A non-renderable base identity blocks with the vendor's reason.

7. **One interpreter everywhere.** Worker, gateway, Story Atom subprocess and
   the test suite run CPython 3.12. CI runs 3.12.

8. **Failures name the actor that can fix them.** Every `needs_input` message
   says whether the user, the operator or Story Atom owns the next move.

9. **Supabase is the only durable state.** ([[ADR-002 Supabase is the only durable state]])
   Anything a second request, pod or process must see lives in Postgres or
   Storage. Pod disk is a per-request cache that must be rebuildable. Gate
   approvals, spend authorizations, production state, checkpoints and write
   leases are durable rows or objects, never only files.

10. **Project status is derived, never cached as truth.** The `user_projects.status`
    column is a projection of job rows, production state and approvals
    ([[Project Status Derivation]]). Any reader that disagrees with the
    derivation is wrong, and the derivation must be cheap enough to run on
    every list and workspace read.

11. **The Studio never shows a retry it cannot explain.** A retry affordance is
    offered only with a classified cause and the action that clears it. Auth
    blips, runtime restarts and proxy timeouts are handled behind the edge, not
    surfaced as "try again".

12. **Story Atom is the only story model.** No reader, writer, gate fact or
    spend plan consults a second graph. ([[ADR-001 Story Atom is the only story model]])

## Failure classes on 2026-09-03 (census) and their rule

| Class | Count | Rule that retires it |
|---|---|---|
| video verifier failures (`dialogue_*`) | 5 | 2 |
| unclassified / blank | 14 | 3 |
| `xai_api`, `provider_transient` | 5 | 3 (`retry_transient`) |
| `waiting_for_story_atom`, `storyatom_package_incomplete` | 3 | 4, 6 |
| `pipeline_fail`, `provider_output_invalid`, `media_partial_failure` | 4 | 1, 5 |

Related: [[Worker and Job Lifecycle]] · [[Media Layer]] · [[Incident Playbook]]
