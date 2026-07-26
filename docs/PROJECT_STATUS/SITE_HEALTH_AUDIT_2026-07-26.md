# Site Health & Architecture Audit — 26 July 2026

**Scope:** why live jobs keep finishing incomplete or wedging, plus a standards
review of the codebase and the way work reaches production.

**How to read this:** Part 1 is the answer to "why is my site broken." Part 2 is
"why you didn't see it coming." Part 3 is the architecture assessment. Part 4 is
the ordered fix list. Every claim has the file and line it came from — nothing
here is a guess.

---

## Executive summary

The single most important finding is not a bug. It is this:

> **Not one of the last 30 CI workflow runs went green** — the whole window
> queried, across `main`, `dev` and feature branches. `main` auto-deploys to
> Railway.

Individual jobs inside those runs did pass — the E2E smoke job, and the frontend
job once its lint blocker is removed. The point is the *run* conclusion: that is
what a branch-protection rule gates on, and it has never been green. So every
deploy currently ships a commit whose CI never passed as a whole. That is the
reason incomplete jobs keep reaching the live site: there is nothing between a
broken change and your users.

Underneath that, three concrete classes of defect were confirmed:

| # | What | Effect you would see |
|---|---|---|
| 1 | The worker and the Studio disagree about what "the deliverable is finished" means | A job says `complete`; the Studio still says "generating video"; nothing retries. Permanent silent stall. |
| 2 | 40 backend tests fail, several describing real render-scope regressions | Jobs render fewer assets than planned and then report success |
| 3 | 24 undefined-name errors, several inside `except Exception:` blocks | Features that appear to work but never actually run, and never log why |

Four of those undefined names were confirmed as live defects and are fixed in
this branch. The rest are documented below with a recommended order.

---

## Part 1 — Why jobs come back incomplete

### 1.1 "Job complete" and "gate open" use different rules (highest impact)

The worker refuses to mark a media phase complete unless the gate fact it exists
to satisfy is actually true. That is good design, and the docstring says so
explicitly:

> "The criterion here is deliberately the SAME function the Studio gates on
> (`web.workspace_progress_v5._graph_facts`), so 'job complete' and 'gate open'
> can no longer disagree."
> — `workers/supabase_pipeline_worker.py:1808`

They do still disagree. The two checks are not the same expression:

```python
# workers/supabase_pipeline_worker.py:1855  — the worker
if target_phase == 6 and not (facts.get("clips_done") or facts.get("pages_done")):
    ...fail the job

# web/workspace_progress_v5.py:458  — the Studio
elif not (facts["clips_done"] if renders_video else facts["pages_done"]):
    status = "generating_video"
```

The worker asks **"did *either* lane finish?"** The Studio asks **"did *the lane
this project actually uses* finish?"** Those give different answers, and the
project scope decides which.

Scopes are a *list*, not one value (`pipeline/project_runtime_config.py:55`), and
a project can legitimately be both. Your own frontend already models that — it
has a test named *"shows both when a mix renders both deliverables"*
(`apps/morpheus-studio/src/lib/projectTabs.scope.test.ts:35`) that asserts a
`['comic','trailer']` project gets a Video tab **and** a Pages tab.

The backend never got that upgrade. For a mixed project:

- `renders_video` is `True` (trailer is in the set), so the Studio ladder checks
  **only** `clips_done`. The comic pages are never gated at all.
- The worker's `or` is even weaker: clips finishing is enough to pass.

So a mixed project can be declared finished with **zero comic pages rendered**,
and the Pages tab your users just gained sits empty forever.

### 1.2 …and when they disagree the other way, the project wedges permanently

This is the "knot." Follow one job through:

1. Worker finishes phase 6, `clips_done or pages_done` passes, row is written
   `status='complete'` (`workers/supabase_pipeline_worker.py:5308`).
2. Studio recomputes the ladder. Its stricter, scope-aware check fails, so the
   project reports `generating_video` (`web/workspace_progress_v5.py:458`).
3. The catch-up scheduler asks what to run next and is told `video_generation`
   again (`web/sidecar_pipeline_gates.py:101`).
4. Before spawning, catch-up checks whether a completed job already covers this
   target. One does — the row from step 1. So it **returns without scheduling
   anything** (`web/sidecar_app.py:2115`, logic in
   `web/sidecar_pipeline_jobs.py:207`).

Result: the project sits at "generating video" with no job running, no error, no
retry, and no failure anywhere for you to click. The guard at step 4 is correct
in isolation — it exists to stop an infinite respawn loop — but combined with the
mismatch in step 2 it converts a loop into a permanent stall. **A stall with no
error row is much harder to notice than a crash.**

**The fix is not to loosen either check. It is to make them one function.**
Completion should be an `AND` over the scopes that are actually active:

```text
every active deliverable lane closed
  = (not renders_video or clips_done) and (not renders_comic or pages_done)
```

`pipeline/ensemble/media_plan.py` already has both predicates — `video_render_scope_active`
(line 22) and `comic_render_scope_active` (line 39) — and their docstrings say
they are "the single shared definition." Neither the worker nor
`workspace_progress_v5` uses them. That is where the shared helper belongs, with
the worker and the Studio both calling it.

### 1.3 Render-scope regressions that produce genuinely partial output

These are failing tests, not theory. Each one describes fewer assets being
produced than the plan called for:

| Test | Assertion | Meaning |
|---|---|---|
| `test_media_runtime_dirty_scope.py:107` | `assert 1 == 6` | A dirty-scope re-render plans **1** item where 6 are expected |
| `test_media_runtime_dirty_scope.py:232` | `('clip','clip_beat_light_lantern') in set()` | Clip downstream work is not planned at all — the set is empty |
| `test_media_runtime_dirty_scope.py:269` | `EnsembleMediaRuntime has no attribute '_plan_beat_downstream'` | The planner method the test targets no longer exists |
| `test_media_runtime_dirty_scope.py:313` | `"closing save must not clobber the record"` | A concurrent save **overwrites** a dirty record — render bookkeeping is lost |
| `test_ensemble_spatial_slices.py:122` | `assert 6 == 9` | Spatial-failure fallback yields 6 slices where 9 are expected |
| `test_ensemble_spatial_slices.py:177` | `assert 1 == 6` | Same fallback, 1 of 6 |

"Plans 1 item instead of 6" and "job reports success" is exactly the shape of an
incomplete job. The last one — a closing save clobbering a record — is a race
condition, which is also why it would feel intermittent rather than reproducible.

I have **not** fixed these: each needs a decision about whether the test or the
code is right, and that is a product call, not a mechanical one. They are the
first thing to triage after CI is green.

### 1.4 Failures that can never surface

`tests/test_event_name_registry.py` fails on two checks: some observability
events are emitted from code but never registered
(`web/routes/…_grant_failed`, `hosted_stage…_stamp_failed`), and some registered
events are no longer emitted. Unregistered events may not reach the dashboards
that read the registry — so a class of failure can happen without appearing
anywhere you look. Worth fixing early precisely because it affects your ability
to diagnose everything else.

### 1.5 The job queue itself is in good shape

Worth saying plainly, because it is where you would naturally look first: the
queue is the **best-engineered part of this system.** I traced enqueue → claim →
run → complete/error end to end and found no wedge.

- `claim_morpheuswire_pipeline_job` uses `FOR UPDATE SKIP LOCKED`, so two workers
  cannot take the same row.
- Stale `running` rows are rescued after 30 minutes, and the most recent
  migration (`20260725020000_claim_rpc_exempt_stale_running_from_attempt_cap.sql`)
  specifically fixes a case where a row could pin itself in `running` forever.
- Requeues reset `attempt_count` (`persistence/pipeline_jobs.py:351`), so
  deploy interruptions do not burn a project's retry budget.
- SIGTERM during a Railway deploy proactively hands rows back to the queue
  (`workers/supabase_pipeline_worker.py:6522`), and clears the build-revision pin
  so the replacement worker can claim them.
- There is an attempt cap, exponential backoff, a dead-letter path, and a circuit
  breaker for repeated same-signature failures.

**So the stalls you are seeing are not queue bugs.** They are jobs that ran to
completion and produced less than the Studio requires. That distinction matters
for where to spend effort.

### 1.6 Confirmed defects hiding behind `except Exception:`

Four undefined names, each a guaranteed `NameError`, each fixed in this branch:

| Location | Name | Consequence before the fix |
|---|---|---|
| `web/gateway_app.py:2202` | `get_persistence_bundle` never imported | The staff outbox publisher **never started**, on any boot, ever. `NameError` was swallowed by the fail-open `except Exception` two lines down and logged only as `staff_outbox_publisher_scheduler_failed`. Transactional stage-commit evidence never reached the staff broadcast channel. |
| `pipeline/llm/project_tools.py:4891` | `_refresh_location_direction_cells` — **defined nowhere in the repo** | Every chat-agent edit of a *location* reference image crashed. The real function is `_refresh_location_view_cells` (defined line 4222, used correctly at line 4350); one call site was missed in a rename. |
| `web/admin_console_api.py:3562` | `now` never bound in `agent_query` | Admin Console cross-table search crashed on any `access_grant` with an `expires_at` — which is **every trial user**, a documented product feature. |
| `scripts/generate_phase_comparison_report.py:809` | `project_dir` not a parameter of `generate_pdf` | Every phase-translation audit PDF — generated after **every completed job** — shipped with "ERROR assembling prompts" in place of section 5. |

The pattern is the real lesson: **a fail-open `except Exception` turns a loud
crash into a silent missing feature.** Three of these four have been broken for
an unknown length of time and nothing told you.

---

## Part 2 — Why you did not see it coming

### 2.1 CI has been red for the entire visible history

Every run of `.github/workflows/ci.yml` in the last 30, across `main`, `dev` and
feature branches, ended in `failure` or `cancelled` — no run reached a `success`
conclusion. (Individual jobs within them did succeed; it is the overall run that
never went green.) The oldest in that window is 2026-07-25 21:43; the newest is
2026-07-26 05:08.

`main` auto-deploys to Railway. Red CI does not stop it. The workflow's own
comment states the intent —

> "dev auto-deploys, so it must clear the full CI (tests/typecheck/build) before
> anything ships"

— and that intent is currently unenforced. Commit `5d2ed91 "Fix the Pages tab
build break"` is the proof: a build break reached `main` and had to be fixed
forward.

When CI is *always* red, it stops being a signal. Nobody can tell the run that
caught a real regression from the run that failed for the same reason as
yesterday. **Getting to green is worth more than any single bug fix in this
document.**

### 2.2 Two of the failure causes are CI configuration, not your code

Roughly 6 of the 40 backend failures are `StoryAtomUnavailableError: vendors/story_atom is not initialized`.

`vendors/story_atom` is a git submodule (`.gitmodules`). All three CI jobs use a
plain `actions/checkout@v4` with no `submodules:` key, so the tree is never
populated and those tests **cannot** pass in CI. Notably your `Dockerfile` gets
this right — it runs `scripts/restore_story_atom.sh` with a token, and the
comment there explains that "Railway GitHub checkouts do not populate submodule
trees." CI just never got the same treatment.

I deliberately did **not** change this. `houseepoch/story-atom` is private, so
`submodules: recursive` needs a PAT secret whose existence I cannot verify from
here. Two options, both fine:

- **A (recommended):** add a repo secret with read access to `story-atom`, then
  `with: {submodules: recursive, token: ${{ secrets.<NAME> }}}` on all three
  checkout steps. Restores real coverage.
- **B (fallback):** make the adapter tests `pytest.skip` on
  `StoryAtomUnavailableError`. Cheaper, but it silently drops that coverage in
  CI — take it only as a stopgap.

### 2.3 One unused variable was blocking the entire frontend gate

The frontend job runs its steps in this order:

```text
Lint  →  Typecheck  →  Unit tests  →  Build
```

Lint failed on a single error:

```text
src/components/OnboardingWizard.tsx
  166:48  error  '_viewerRole' is defined but never used  @typescript-eslint/no-unused-vars
```

Because it is first, **typecheck, unit tests and build never ran at all** — for
weeks. That is why a build break could reach `main` unnoticed.

The binding was already written in the conventional "deliberately unused" style
(`{ viewerRole: _viewerRole }`, matching `(_, index)` in `ui/slider.tsx`), but
the ESLint config never configured the rule to honour that convention. Fixed in
this branch by adding the standard `^_` ignore patterns.

**With that one line in place, every step the frontend gate configures passes
locally:** lint clean, `tsc -b` clean, 49/49 unit tests, production build
succeeds. Nothing further was blocking the configured gate — which is a narrower
claim than the frontend being problem-free. Those were local runs of the four
steps the gate configures, not hosted CI results, and §3.6 covers how little of
the app the 49 tests actually reach. (Hosted CI has since confirmed the frontend
and E2E jobs green on this branch.)

### 2.4 The backend linter is documented as enforced, but is not

`.pre-commit-config.yaml` states:

> "CI still runs flake8 with the same plugin for a second line of defence"

It does not. The backend CI job runs `pytest` and `pip-audit`, nothing else.
`flake8` never runs in CI, so the 2,159 findings below have accumulated
unchallenged — including the 24 undefined names in §1.6.

The good news: the rule you care most about is genuinely clean. `MW001`
(bare `except Exception` with no logging) reports **zero** violations across
`web`, `pipeline`, `workers`, `core` and `persistence`. That discipline is real
and worth keeping.

### 2.5 `pip-audit` is non-blocking, and 11 npm vulns are unaddressed

The dependency audit is pinned `continue-on-error: true` with a `TODO` to make it
blocking. On the frontend, `npm ci` reports **11 high severity vulnerabilities**
on every run and nothing acts on it.

---

## Part 3 — Architecture and standards

### 3.1 The numbers

| Metric | Value |
|---|---|
| Python files | 942 |
| Python lines | ~327,000 |
| Frontend files / lines | 199 / ~63,500 |
| Backend test files | 375 |
| Frontend test files | **4** (49 tests) |
| Modules in `web/` root | 87 flat files |
| Modules in `pipeline/` root | 48 flat files |
| flake8 findings | 2,159 |

For a solo/small-team product this is a **large** codebase. That is not a
criticism — it is context for the rest of this section. At this size, the things
that keep you sane are boundaries and gates, and both need attention.

### 3.2 What is genuinely well done

Give yourself credit for these; they are not common:

- **Failure vocabulary.** `_classify_failure_cause` (`workers/supabase_pipeline_worker.py:2834`)
  maps every subprocess death into a closed set of named buckets. That is a
  mature design most teams never build.
- **Gates check facts, not exit codes.** `_gate_fact_success_contract_issues`
  re-reads the graph after the subprocess exits rather than trusting `returncode == 0`.
  The docstring even records the live incident that motivated it.
- **Comments explain *why*, with dates and incidents.** "Observed live on
  railway-dev 2026-07-24," "the 15-reclaims-in-60s hot loop seen on 2026-04-23."
  This is genuinely excellent institutional memory.
- **Fail-closed where it counts.** `repair_stale_running_jobs` skips a repair when
  its verification read errors, rather than risk requeuing a live job.
- **Migrations are explained.** The claim-RPC migration opens with 25 lines of
  reasoning before a line of SQL.

### 3.3 Standards issue #1 — `pipeline/` and `web/` import each other

`pipeline/` imports from `web/` in **19** places; `web/` imports `pipeline/` in
**29** files. There is no layer boundary — the two halves are mutually dependent.

The tell is that almost every `pipeline → web` import is written *inside a
function* rather than at the top of the file:

```python
# pipeline/graph/v5/invalidation.py:153
    from web.workspace_state import mark_pipeline_invalidation
# pipeline/phases/phase_6_video.py:537
        from web.workspace_api import dirty_pipeline_phases
```

Deferring an import to call time is how you dodge a circular-import crash. Doing
it 19 times means the cycle is structural, not incidental.

The sharpest example — the render pipeline reaching into a private function of
the FastAPI web app:

```python
# pipeline/llm/project_tools.py:3748
        from web.sidecar_app import _continue_workflow_gate
```

**Why this matters to you concretely:** it is the same root cause as §1.1. When
the same rule ("is the deliverable finished?") lives in both halves and there is
no shared layer to put it in, it gets written twice — and the two copies drift.
The bug is a symptom of the structure.

**Direction of travel** (not a weekend project — do it opportunistically): the
shared vocabulary — graph facts, gate ladder, scope predicates, invalidation —
belongs in a third module that both `web/` and `pipeline/` import, and neither
imports the other. You already have the natural home: `pipeline/ensemble/media_plan.py`
holds the scope predicates and calls itself "the single shared definition." Move
the gate ladder next to it and have both sides call it.

### 3.4 Standards issue #2 — functions that are too large to reason about

| Lines | Function |
|---|---|
| 3,670 | `pipeline/llm/project_tools.py::make_project_tool_executor` |
| 2,044 | `workers/supabase_pipeline_worker.py::_run_claimed_job_body` |
| 985 | `pipeline/llm/project_tools.py::build_project_tools` |
| 907 | `web/routes/media_tools.py::register_media_tools_routes` |
| 714 | `web/sidecar_app.py::_spawn_pipeline_phase_job` |
| 652 | `workers/supabase_pipeline_worker.py::main` |

A 3,670-line function is not a function; it is a module with one entry point.
This is not style pedantry — it has a measurable cost you are already paying:

- The `_refresh_location_direction_cells` bug (§1.6) sat at line 4,891 **inside**
  `make_project_tool_executor`. A rename missed one call site 500 lines from the
  others, and nothing caught it because nothing can test one branch of a
  3,670-line function in isolation.
- Long functions are why `F841` (assigned-but-never-used) shows up 52 times: in a
  2,000-line body, an orphaned variable is invisible.

**Beginner-friendly rule of thumb:** if a function does not fit on two screens,
it is doing more than one job. You do not need to fix these now. But when you
next touch one, extract the part you touched instead of adding to it.

### 3.5 Standards issue #3 — the "controlling document" does not exist

Five places name `docs/morpheus_wire_v0.2.1.md` as the source of truth:

- `docs/AGENT_READ_HERE_FIRST/README.md:8` — *"controlling product/pipeline truth"*
- `docs/Architecture/README.md:7` — *"product and pipeline contract"*
- `docs/Architecture/GRAPH_V5_ENSEMBLE_PIPELINE.md:4`
- `docs/PROJECT_STATUS/ACTIVE_OBJECTS.md:8`
- `tests/test_ensemble_prompt_spec.py:8` — reads it to verify render templates

**`docs/morpheus_wire_v0.2.1.md` was never committed.** Not moved, not deleted —
`git log --all -- docs/morpheus_wire_v0.2.1.md` returns nothing, so no version of
this file has ever existed in the repository's history. At audit time the top
level of `docs/` held exactly two Markdown files, `Architectural_Report.md` and
`VENDORS.md`. (This report now sits under `docs/PROJECT_STATUS/`, so that
top-level count is a snapshot, not a standing fact.)

The document the code actually implements is `Morpheuswire.io.md` at the repo
root, cited by filename from `pipeline/ensemble/media_runtime.py:1044`,
`pipeline/handlers/location_grid.py:172` and `pipeline/spatial/runtime_defaults.py:3`.
That changes the fix: there is nothing to restore. Either repoint the five
references at the document that is real, or write the contract that was only
ever assumed — but stop citing a file that never existed.

Two consequences. First, `test_ensemble_prompt_spec.py` fails with
`FileNotFoundError` and can never pass — 2 of the 40 baseline failures,
permanently. It
is a *contract test*: it verifies your render templates match the spec verbatim,
so right now nothing is checking that your prompts match their specification.

Second, and more important for you: your onboarding doc points every new
contributor — and every AI agent — at a file that is not there. That is a
compounding cost. Either restore the document from history, or update all five
references to whatever the real contract is now.

### 3.6 Standards issue #4 — the frontend has almost no tests

4 test files / 49 tests against 199 source files and 63,500 lines. Concentrated
in `lib/` and `hooks/`; the large components (`DetailPanel.tsx` 2,516 lines,
`TimelineBar.tsx` 2,500, `App.tsx` 1,632) have none.

The 49 that exist are good — `projectTabs.scope.test.ts` is exactly the right
kind of test, and its comments explain the incident behind each case. There are
just far too few. The backend's 375 test files show you already know how to do
this; the frontend never received the same investment.

### 3.7 flake8 breakdown

| Count | Code | What it means |
|---|---|---|
| 973 | E501 | Line over 120 chars — cosmetic |
| 518 | F401 | Imported but never used — clutter, slows startup |
| 243 | E402 | Import not at top of file — mostly the deliberate circular-import dodges from §3.3 |
| 86 | E221 | Alignment whitespace — cosmetic |
| **52** | **F841** | **Assigned but never used** — sometimes a dropped result |
| 50 | E702 | Two statements on one line |
| **24** | **F821** | **Undefined name — a guaranteed crash when reached** |
| 13 | W391 | Trailing blank line |
| **7** | **F811** | **Redefinition — the first definition is silently dead** |

Ignore the cosmetic 90%. **F821, F811 and F841 are the ones that bite**, and
they are only ~83 findings total — a very achievable cleanup.

---

## Part 4 — What to do, in order

### Applied in this branch — the audit's own findings

These are the fixes that came out of the audit above. The branch also carries
work that came out of *reviewing* the audit, which outranks all of it and is
listed separately below.

1. **`web/gateway_app.py`** — import `get_persistence_bundle`. The staff outbox
   publisher can now actually start.
2. **`pipeline/llm/project_tools.py`** — `_refresh_location_direction_cells` →
   `_refresh_location_view_cells`. Location reference edits no longer crash.
3. **`web/admin_console_api.py`** — bind `now_iso` before comparing `expires_at`.
   Admin search no longer crashes on trial grants.
4. **`scripts/generate_phase_comparison_report.py`** — thread `project_dir` into
   `generate_pdf`. Audit PDFs get real prompt samples instead of an error string.
5. **`apps/morpheus-studio/eslint.config.js`** — honour the `^_` unused-binding
   convention. **This unblocks the entire frontend CI gate.**

Verified locally: eslint clean, `tsc -b` clean, 49/49 unit tests, build
succeeds. The backend suite did not move for these five edits — expected, since
none of the four defects had a test covering it. At that point the branch still
stood at the 40-failure `main` baseline.

### Also applied in this branch — found by reviewing the audit

Independent review of the work above surfaced defects that outrank everything in
Parts 1–3. They are described in the pull request rather than repeated here:

- **Cross-tenant project deletion.** Any authenticated user could destroy any
  other user's project; the ownership 404 was being read as "safe to wipe".
  Now fails closed, with two regression tests.
- **`project-assets` readable across tenants.** A 2026-04-14 policy granted the
  whole bucket to every access role and was OR-ed with the scoped one added in
  May, so the scoped policy never took effect. Dropped in migration
  `20260726080000`.
- **Stranded credit holds.** `economy_hold_id` was not preserved across payload
  replacement, so every rolling deploy that interrupted a job left the hold
  `held` and the re-run's spend unsettled.
- **Re-runs re-billing prior runs.** Settlement resolved usage by
  `(project_id, run_id)` with no time bound, so settling run N summed runs
  1..N — "regenerate frames" overcharged, compounding. Now bounded to the
  settling hold's `created_at`, with regression tests on both sides of the
  cutoff.
- **The test suite could write to production.** The offline path already
  stripped credentials; the network opt-in did not, and validated a target that
  a later `load_dotenv(override=True)` could still change. A stray fixture
  project was found in live Supabase and removed.

**Current state: 25 backend failures, down from the 40-failure `main` baseline,
zero regressions** — verified by running the full suite against a pristine
`origin/main` worktree and diffing the failure lists, and since confirmed by
hosted CI. Frontend and E2E green.

### P0 — get to a green build (do this before anything else)

6. ~~**Fix the CI submodule checkout**~~ — **done**, and neither option in §2.2
   turned out to be needed. Those six tests stub `subprocess.run`, so they only
   ever needed the vendor *probe* to pass, not vendor code to run. A stand-in
   vendor tree restores the coverage in CI with no PAT secret. The one test that
   genuinely reads a vendor schema skips with a reason.
7. **Triage the backend failures.** 15 of the original 40 are resolved; the
   remaining 25 split as below. Note that roughly a third sit in
   spatial/location-grid code production bypasses entirely — `Dockerfile` ships
   `MORPHEUSWIRE_PREFERRED_SPATIAL=0` while `ci.yml` sets `'1'`, so CI is
   currently testing a configuration you do not deploy. Fix that env mismatch
   before sizing this backlog; it is smaller in practice than 25 suggests.
   - *Additive drift* (likely "update the test"): `test_workspace_frame_context`,
     `test_workspace_frame_dialogue`, `test_workspace_direct_read_model` — the
     code emits new fields (`dialogueId`, `sublocation_id`, `performanceDirection`)
     the assertions predate.
   - *Removed API* (likely "delete the test"):
     `test_supabase_pipeline_worker_ops` (`_begin_hosted_stage2_transaction`),
     `test_workspace_outline` (`_manifest_field_refs`).
   - *Real regressions* (§1.3 — **fix the code**): `test_media_runtime_dirty_scope`
     ×4, `test_ensemble_spatial_slices` ×2, `test_graph_v5_hash_stability`.
   - *User-visible*: `test_outline_sections` ×3 — dialogue lost its speaker
     prefix (`"Train's still late."` where `"Danny: Train's still late."` is
     expected). `test_reference_image_lane` ×2 — aspect ratio is `21:9` where
     `16:9` is expected.
   - *Missing document*: `test_ensemble_prompt_spec` ×2 — §3.5.
8. **Once green, add a branch protection rule on `main` requiring CI to pass.**
   Everything above is wasted if red can still ship. This is the single highest-value
   thing on the list.

### P1 — stop the silent stalls

9. ~~**Unify the deliverable-completion check**~~ (§1.1/§1.2) — **done**
   (`3942401`). `_deliverable_done` in `web/workspace_progress_v5.py` now `AND`s
   across active lanes, and `_clip_selection_beat_ids` mirrors
   `scoped_render_plan`'s narrowing so the gate and the render plan agree on what
   the deliverable is. The worker reads the same facts, so "job complete" and
   "gate open" can no longer disagree. Confirmed against the live wedge in §5.4.
10. **Add a stall detector.** A project in a `generating_*` status with no
    `queued`/`running` job row and no recent completion is wedged. You already
    have `report_unclaimable_queued_jobs` in the worker; this is the same idea
    for the opposite failure. **Alert on it** — a stall with no error row is the
    hardest thing in this system to notice by hand.
11. **Fix `test_event_name_registry`** (§1.4) so failures reliably reach your
    dashboards.
12. **Resolve `docs/morpheus_wire_v0.2.1.md`** (§3.5) — restore it or repoint the
    five references.

### P2 — pay down the standards debt

13. **Run flake8 in CI**, starting with `--select=F821,F811,F841` only (~83
    findings). Fix them, then make that selection blocking. Widen later. Also
    correct the `.pre-commit-config.yaml` claim that CI already does this.
14. **Make `pip-audit` blocking** and clear the 11 high-severity npm advisories.
15. **Add frontend tests** for the highest-traffic components — start with the
    ones that decide what the user sees as "done."
16. **Break the `pipeline` ↔ `web` cycle opportunistically** (§3.3). Do not
    schedule a big-bang refactor; move shared rules into a neutral module as you
    touch them. Item 9 is the first instalment.
17. **Stop growing the 3,670-line and 2,044-line functions** (§3.4). Extract when
    you edit; do not rewrite for its own sake.

---

## Part 5 — Production triage, second pass (26 July)

Part 1 reasoned from the code. This part queried the live database directly.

Read the two kinds of statement below differently. **Every count, status and
error message is a real row** — those are observations, and you can re-run the
queries to confirm them. **The groupings are my analysis**: which projects count
as "test fixtures", which failures are "stale" versus live, and the causes
attributed in §5.3 are judgements drawn from those rows, and a few of them turn
on knowing which projects you actually care about. Where a claim is a judgement
rather than a row, it is worth your own sanity check.

### 5.1 The stall population, exactly

`user_projects` — which is what the dashboard renders — holds **54** projects in
a `generating_*` status. **52 of them have no live job row.** Note that
`morpheuswire_projects.status` (the Admin Console mirror) never carries
`generating_*` at all; only the user-facing table does, which is why the two
tables disagree about the same project.

Of those 54:

| Group | Count | State |
|---|---|---|
| Carry a user stop ("Stopped by user") | 15 | 13 terminal `error`+`cancel_requested`; 2 wedged at non-terminal `cancel_requested` |
| Failed upstream, not a cancel | 23 error rows | 15 distinct causes — see §5.3 |
| Remainder | — | test fixtures and projects abandoned mid-onboarding |

### 5.2 The Stop button, precisely

Two separate problems wear the same symptom, and only one of them is a bug in
this branch's reach.

**The queue half is already fixed on `main`.** A cancel writes
`status='cancel_requested'`, and the owning worker is expected to observe the
flag and write the terminal shape. When the claiming worker dies first — which a
rolling Railway deploy causes by design — nothing finishes the transition: the
claim RPC filters `cancel_requested = false`, `repair_stale_running_jobs` selects
`status = 'running'` only *and* explicitly skips the flag
(`workers/supabase_pipeline_worker.py:687` and `:718`), and `/retry` and
`/cancel` both 409 on a non-terminal status. Because the primary key is
`(project_id, job_key)`, that job key can then never be re-enqueued for the
project. `repair_wedged_cancel_requested_jobs` (added in `da2ab67`, 24 July)
sweeps exactly this. Verified by replaying both real wedged rows —
`lighthouse_signal_e2e/video_generation` (stuck since 2 July) and
`test_30/frame_generation` (since 11 June) — through the sweeper against a fake
persistence: it finalizes both to `error` + `cancel_finalized_reason=
cancel_requested_without_worker_heartbeat`. They are still wedged in production,
so **check that `da2ab67` has actually deployed** before treating this as closed.

**The dashboard half is still open, and needs a read-model change.** For the 13
projects whose job row *is* terminal, the workspace does offer RETRY —
`Navigation.tsx:145` sets `hasFailed` from the error worker row. The dashboard
card does not, and cannot: it renders `status` + `progress` only, and that status
is *computed live* from graph facts (`gateway_project_summary.py:181` →
`ensemble_phase_status`). A stopped project's frames genuinely are unrendered, so
the ladder correctly and permanently answers `generating_frames`. Nothing in the
listing payload distinguishes "generating, work in flight" from "generating, work
stopped weeks ago", so the card shows a spinner forever.

This is why **a status rollback cannot fix it**: any value written to
`user_projects.status` is overwritten by the next computed read. The fix is to
carry the last job's terminal state into the project-listing payload and let the
card offer resume. That is a backend payload addition plus a card change, and it
is *not* done in this branch.

### 5.3 The upstream failures are 15 causes, not five

Grouping the 23 non-cancel error rows by message:

| When | Cause | Where | Status |
|---|---|---|---|
| 26 Jul | `UnicodeDecodeError: 0x89 in position 0` — a declared PNG source read as UTF-8 | phase 1 | **fixed** (`607cf78`) |
| 26 Jul | Phase 6 gate contract: "neither clips_done nor pages_done is true after video_generation" | phase 6 | **fixed** (`3942401`) |
| 24 Jul | `SpendAuthorizationError: frames media plan $87.00 exceeds the $80.25 maximum authorized` | phase 5 | open — the plan outgrew its hold |
| 12 Jul | `Native 3D prompt handoff failed: spatial_grounding=9/12; lineage_errors=6` | phase 3 | open |
| 11 Jul | `Reference Image Populate failed before phase 4 completed` | phase 4 | open |
| 10 Jul | "Phase 4 checkpointed as blocked: 28/31 references complete. Operator must heal" | phase 4 | **by design** — awaiting an operator, not a bug |
| 6 Jul | `Phase 3 prompt consistency validation failed` (contradictory subject counts) | phase 3 | open |
| 3 Jul | `Phase 5 final frame generation failed for 1 frame(s)` | phase 5 | open |
| 29–30 May | `ValueError: "FrameNode" object has no field "background_visual_description"` (×4) | phases 3–4 | stale schema drift |
| 29 May | "Hermetic Manifest output failed the manifest syntax gate" (×3) | phases 1, 3 | stale |
| 30 May | `Phase 3 simplified graph contract failed: non-carried prop(s)` (×2) | phases 3–4 | stale |
| 29 May, 20 May | "Phase 1 skeleton contract failed: manifest.md missing ///Prop(s) block" (×2) | phase 1 | stale |
| 4 May | "Phase 2 integrated creative/schema REP did not converge" (×2) | phases 3–4 | stale |
| 4 May | "Two frames in one scene are using the exact same camera pose" | phase 3 | stale |

The shape matters more than the list. Two of the three failures from the last
week are fixed here, one of them being the trailer gate this branch's §5.4 change
addresses. The May cluster is a single era of schema drift on abandoned test
projects — worth a bulk decision (delete or migrate), not fourteen
investigations. The genuinely open recent defects are four, all in phases 3–5,
each needing its own root-cause pass.

**The spend one deserves separate attention.** A media plan priced at $87.00
against an $80.25 authorization means the phase-5 plan grew after the hold was
taken. That is a preflight/estimate mismatch, not a render bug, and it fails the
job *after* the user has already committed.

### 5.4 The trailer gate, confirmed live

`verify_trailer_v2` (schema 5, scope `trailer`): 40 authored beats, 40 frames
with **0** missing images, and **37** beats without a complete clip. Its
comic sibling `verify_comic_v2` (64 frames, 0 missing; 36 pages, 0 unrendered)
completes fine, because comics close through `pages_done`.

That asymmetry is the whole bug. A trailer's render plan is a *selection* —
phase 5 writes the chosen beats to `reports/scope_authoring.json` and
`media_plan.scoped_render_plan` narrows `clips` to them — so the 37 unselected
beats keep `clip.status = "pending"` forever while `clips_done` demanded all 40.
Fixed in `3942401`, which also closes the comic+trailer case where
`renders_video` being true meant the page set was never checked at all.

---

## One thing, if you only do one thing

Fix CI and turn on branch protection (items 6–8).

Every other problem here reached production the same way: nothing was standing at
the door. The architecture issues are real and worth fixing, but they are slow
problems. Red CI on an auto-deploying branch is a fast one, and it will keep
manufacturing new incidents faster than you can investigate them.

---

*Evidence for every claim: local run of the CI test command (40 failed, 2569
passed), local `flake8`, local eslint/tsc/vitest/build, GitHub Actions run
history for `houseepoch/morpheuse-wire`, and direct reading of the queue, gate,
and catch-up code paths cited inline.*
