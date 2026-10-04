# Reliability Contract

Recovered historical contract for how the Studio pipeline terminates, recovers
and reports. Code cites these rules by number (`# Reliability Contract rule 3`);
the numbers are stable. Rules 1–8 came from the 2026-09-01 live audit and are
unchanged; rules 9–12 were added with the 2026-09-03 redesign.

Applicability checked against main `b3806ad5` on 2026-10-04. Rule numbers and
original wording are retained to resolve existing code citations. This page
does not override current implementation, owner instructions or reviewed
operation-specific admission contracts:

- Rule 2 describes legacy advisory continuity/Whisper checks. It does not
  authorize bypassing generated-media machine acceptance. The observed-media
  repair in PR 865 is under review; main `b3806ad5` has not installed that path.
  Paid delivery is preserved under rule 1 even when acceptance is refused.
- Rule 3's historical stderr-excerpt requirement is bounded by the current
  structured Director result/error vocabulary. Arbitrary child output is
  recorded by hash; do not publish raw provider/source output to satisfy it.
- Rule 5 requires current revision, exact configured scope and canonical
  producer evidence; optional entity kinds may legitimately have zero items.
- Rule 7 describes the production Python version. It does not require
  recreating workflows that the owner removed.
- Rule 9 describes cross-pod persistence. Story Atom `store.db` remains the
  authoring authority inside its durable Storage snapshot; `project_graph.json`
  is its projection. Supabase rows own queues, claims and approvals.
- Rule 10 is a status projection contract, not permission for readers to mint
  work or overwrite canonical approvals. Runtime routing uses semantic
  operation identity; legacy numeric ladder metadata remains for old rows.

1. **Paid work is durable and is never discarded.** A provider response that
   produced an artifact is recorded delivered before any verifier runs.
   Settlement, verification and packaging problems annotate the artifact; they
   never delete it or mark it failed.

2. **Verifiers are advisory.** Whisper, Story Atom problem reports and
   continuity validators produce warnings plus a per-item re-roll action.
   Bounded repairs run inline once per attempt budget; after that the unit is
   delivered with `complete_with_*_warning` and the job completes. A verifier
   can never hold a project at `generating_*`. Director agents
   (ADR-009) are the same class: they may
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

9. **Supabase is the only durable state.** (ADR-002)
   Anything a second request, pod or process must see lives in Postgres or
   Storage. Pod disk is a per-request cache that must be rebuildable. Gate
   approvals, spend authorizations, production state, checkpoints and write
   leases are durable rows or objects, never only files.

10. **Project status is derived, never cached as truth.** The `user_projects.status`
    column is a projection of job rows, production state and approvals
    (project status derivation). Any reader that disagrees with the
    derivation is wrong, and the derivation must be cheap enough to run on
    every list and workspace read.

11. **The Studio never shows a retry it cannot explain.** A retry affordance is
    offered only with a classified cause and the action that clears it. Auth
    blips, runtime restarts and proxy timeouts are handled behind the edge, not
    surfaced as "try again".

12. **Story Atom is the only story model.** No reader, writer, gate fact or
    spend plan consults a second graph. (ADR-001)

## Failure classes on 2026-09-03 (census) and their rule

| Class | Count | Rule that retires it |
|---|---|---|
| video verifier failures (`dialogue_*`) | 5 | 2 |
| unclassified / blank | 14 | 3 |
| `xai_api`, `provider_transient` | 5 | 3 (`retry_transient`) |
| `waiting_for_story_atom`, `storyatom_package_incomplete` | 3 | 4, 6 |
| `pipeline_fail`, `provider_output_invalid`, `media_partial_failure` | 4 | 1, 5 |
