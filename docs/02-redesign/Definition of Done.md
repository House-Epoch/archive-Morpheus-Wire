---
aliases: [definition of done, DoD, how to judge a job, done criteria]
tags: [type/process, project/morpheus-wire, status/active]
updated: 2026-09-03
---
# Definition of Done

How to judge that a piece of work on Morpheus Wire is complete. "Done" is a
set of facts anyone can re-check, never a feeling or a green PR badge alone.
The [[Developer Checklist]] applies these criteria to each work package.

## The five gates every change passes

1. **It is proven locally.**
   - `python -m compileall -q pipeline web workers core persistence observability media` is clean.
   - Every live module imports (`import_all` over the nine packages, 0 failures).
   - `pytest tests -q` shows **no new failure** against `tests/baseline_failures.txt`;
     a failure you could not fix is added to that file with a one-line reason in
     the same PR, never silently.
   - Frontend, when touched: `npx tsc -b`, `npx eslint .` (0 errors), `npm test`,
     `npm run build`, all clean.
   - `tests/conftest.py` exists and `tests/test_conftest_guard.py` passes
     (the suite never talked to production).

2. **It is proven in CI.** `backend`, `frontend`, `e2e` and (after WP-2)
   `database` are green on the PR. A red job is not "unrelated" until the
   failing node-id set is diffed against `main` and the difference is empty.

3. **It is proven live, on a canary, with recorded evidence.** For every
   deploy, first: `python scripts/post_deploy_probe.py` passes (gateway p95
   under budget, zero `web-gateway` event-loop stalls, Playwright live smoke
   signed in and opened a workspace with the test account) and its
   `output/post_deploy_probe.json` is quoted in the PR or deploy note. Both
   Railway services `SUCCESS` and `/ready` 200 are not evidence of a usable
   site ([[Deploy]] § Post-deploy probe). Then, for anything that touches the
   pipeline, gates, spend, storage or the worker:
   - a labelled test project on the owner's account runs the stages the change
     touches; the run is watched with the read-only queries in
     [[Supabase Read-only Queries]];
   - the PR description records: project id, job ids, attempt counts (all 1
     unless the change is about retries), credits before/after, ledger control
     totals equal, and the specific acceptance facts from the work-package note;
   - for a migration: the exact `supabase db push` output and the timestamp of
     the applied file.

4. **The vault is true afterwards.** Every note that describes the changed
   behaviour is updated in the same PR (`updated:` date bumped), any
   `> [!todo]` it closes is removed, the [[Developer Checklist]] boxes are
   ticked, and a decision that changed gets a new ADR rather than an edit to
   an old one. A code comment that cites a note cites the right note.

5. **It respects the boundaries.**
   - One concern per PR: never a money or schema change together with a
     cleanup or a refactor ([[Execution Plan]] sequencing rule).
   - No new reader or writer for `narrative_graph*.json`, `GraphStore`,
     `NarrativeGraphV5` ([[ADR-001 Story Atom is the only story model]]).
   - No new fact that lives only on pod disk ([[ADR-002 Supabase is the only durable state]]).
   - No visual change to the Studio without a new ADR ([[ADR-005 Studio design is frozen]]).
   - No provider call without an authorized spend plan ([[Media Layer]]).
   - Every terminal job state is one of the three classes ([[Reliability Contract]] rule 3).

## Evidence, by kind of change

| Change | Minimum evidence in the PR |
|---|---|
| Worker / pipeline behaviour | canary job ids with `payload.terminal_class`, `stderr_excerpt` absent on success, production-state cid counts equal to the package's expected counts |
| Gate or Studio state | screen recording or Playwright trace of the gate flipping without reload; `PipelineState` JSON before and after approve; zero 409s |
| Spend / billing | ledger rows for the canary; `sum(debits) = sum(credits)`; wallet before/after; `morpheuswire_media_item_charges` rows match rendered items |
| Migration | `supabase db reset` green in CI; `pg_policies`/`information_schema` queries from the WP note; point-in-time restore id noted before a drop |
| Storage / delivery | signed URL resolves from a cold browser; asset index row per uploaded object; `Cache-Control` headers as specified |
| Frontend behaviour | vitest for the changed logic; pixel-identical Playwright screenshots at desktop, tablet and mobile presets when styling is touched |
| Configuration | `railway variables --json` names diffed before/after; boot log of both services shows no deprecation warning |
| Documentation only | link check passes (every double-bracket link resolves); `updated:` bumped |

## What is not done

- "Works on my machine" without the canary.
- Tests deleted or skipped to make CI green (a pruned test is listed in the PR
  with the reason it pinned removed behaviour).
- A migration merged before it is applied to production, or applied without
  the CI database job.
- A note left saying the old behaviour.
- A `> [!todo]` added to the vault instead of finishing the step — a todo is a
  scoped follow-up with an owner and a work package, not a deferral.

## How to judge a *pipeline* job complete (for operators)

Not by its exit code. A stage is complete when its durable facts are true:
expected ids from the Story Atom package equal the rendered ids in production
state, the assets are indexed and in Storage, and the gate derivation reports
`review` for the next gate ([[Reliability Contract]] rule 5, [[Gate Flow Contract]]).
A job row that says `complete` with facts short is a bug to file, not a done
stage; a row that says `error` with facts complete is noise to classify.

Related: [[Developer Checklist]] · [[Execution Plan]] · [[Deploy]]
