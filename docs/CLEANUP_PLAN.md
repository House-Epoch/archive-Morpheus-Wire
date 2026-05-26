# Morpheus Wire – Legacy Cleanup Plan (Post-Redesign Stabilization)

**Date:** 2026-05-26
**Status:** Planning / Ready to Execute
**Owner:** Repo Maintainer
**Goal:** Remove every trace of legacy names, monolith remnants, retired concepts, and old artifacts so agents, docs, code, and future work stay 100% current. No more "screenwire", "team_console", "morpheuse", or pre-Phase-5 paths surfacing in agent context.

**Canonical Names (confirmed 2026-05-26):**
- Code / env / tables / modules: `morpheuswire` (concatenated, matching existing `MORPHEUSWIRE_*` pattern)
- Human-facing UI / docs: **Admin Console** (code paths use `adminconsole` for consistency)

This plan builds directly on the completed phases in `MORPHEUS_REDESIGN_CHECKLIST.md` (Phases 0–7 largely done; Phase 8 naming is the final blocker).

---

## 1. Current State Snapshot (from 2026-05-26 repo scan)

- **Completed:** Schema collapse (Phase 3), coordinator merge (Phase 4), monolith splits (Phase 5 partial), boundary tests (Phase 6), doc consolidation (Phase 7).
- **Remaining Legacy Surfaces:**
  - `screenwire_*` env vars, worker names, table references, payload keys, log events (hundreds of occurrences across Python, scripts, docs, frontend).
  - `team_console*` / `TeamConsole*` (API files, routes, frontend TS, Supabase policies).
  - Typo `morpheuse-wire` / `morpheuse` in README, docs, diagrams.
  - Retired prompt files still on disk (`creative_coordinator.md`, old manifest prompts).
  - Compatibility shims in `persistence/`, `pipeline/legacy_runner.py` remnants, old schema support modules.
  - Outdated paths in `.github/workflows/`, `Dockerfile`, `bin/`, agent skills, `AGENTS.md`.
- **Risk if not cleaned:** Agents will keep pulling old class names, env var names, and planning docs → repeated confusion and incorrect suggestions.

---

## 2. Execution Principles (Non-Negotiable)

1. **Staged & Reversible** — Every rename happens in its own commit/PR. Dual-read support during transition.
2. **Verification Gate After Every Step** — `pytest -q`, smoke mp4, `git grep` clean for target term, local-dev health check.
3. **No Breaking Changes to Running Services** — Railway deploys stay green; Supabase renames behind maintenance window.
4. **Agent Hygiene First** — Update `AGENTS.md`, all `SKILL.md`, `agent_prompts/README.md`, and architecture snapshot **before** final commit.
5. **History is Sacred** — Keep one `docs/archive/legacy-names.md` with old→new mapping and one-line justification. Never delete git history.

---

## 3. Detailed Cleanup Phases

### Phase A: Full Audit & Inventory (30–60 min)

```bash
# Run from repo root
git grep -riE 'screenwire|team_console|morpheuse|Screenwire|TeamConsole|screen_wire' \
  -- '*.py' '*.md' '*.ts' '*.tsx' '*.yaml' '*.yml' '*.sh' '*.toml' '*.json' \
  | tee /tmp/legacy_audit.txt

# Categorize
grep -E '\.py:' /tmp/legacy_audit.txt | wc -l   # Python
grep -E '\.md:' /tmp/legacy_audit.txt | wc -l   # Docs
# ... repeat for ts, sh, etc.
```

**Deliverable:** `docs/CLEANUP_AUDIT_2026-05-26.md` (auto-generated from above + manual notes on DB tables, Railway envs, Supabase policies).

**Action:** Mark every file that still contains legacy terms.

---

### Phase B: Finish Structural Tails (from Checklist Phase 5/7)

1. Complete any remaining `[~]` items in `MORPHEUS_REDESIGN_CHECKLIST.md` Phase 5 (gateway route distribution, access/alpha subsystem extract, cost_tracking consolidation).
2. Delete empty stub files identified in Phase 7.1.
3. Remove `morpheus_redesign.md` (or move to `docs/archive/`).
4. **Verification Gate:**
   - `pytest tests/test_module_boundaries.py tests/test_event_name_registry.py -q`
   - Smoke run produces clean mp4
   - `git status` clean

#### Phase B scope split (executed 2026-05-26)

A Phase A→B audit pass found that the bullet 1 items are not tails — each is hours-to-days of careful refactor with real boundary-test risk. To keep PRs reviewable and rollback-safe, Phase B was split:

- **Phase B (this PR — housekeeping only)**
  - Reconcile checklist `[ ]/[~]` boxes with on-disk reality (5.11 `access/tiers.py` and 5.12 `alpha_gating/routes/*` are partially extracted; flipped to `[~]` with notes describing what's still embedded where).
  - Verify Phase 7.1: only `pipeline/agent/skills/__init__.py` matches a size-0 search and it's a package init — intentional, not a stub.
  - `docs/morpheus_redesign.md` is already gone — no action needed.
  - Move `demo_overrides_dir()` from `web/routes/gateway_public.py` to `core/project_paths.py` so `web/admin_console/projects.py` no longer imports a peer route module (closes one of the 3 boundary-test violations caused by PR #110).
  - Mark the two remaining boundary violations (`web.admin_console.projects → web` and `web.routes.media_tools → persistence`) as `KNOWN_TRANSITIONAL_EDGES` with notes pointing at the follow-up phases that remove them.
  - Verification gate: `pytest tests/test_module_boundaries.py tests/test_event_name_registry.py -q` → **9 passed**. Broader `pytest -q` → 1,103 passed, 1 pre-existing failure (`tests/test_scene_beat_compatibility_allowlist.py`, from `pipeline/agent/skills/media_tools/add_frame.py:240` — not caused by Phase B, flagged here for future work).

- **Phase B.1 — Close the `media_tools → persistence` boundary** *(executed 2026-05-26)*
  - Original framing ("distribute gateway routes") turned out to be stale: `web/gateway_app.py` has **zero** inline route handlers. All 15 route groups are already extracted under `web/routes/`; the 2,532 lines are app bootstrap + 50 helper functions + 15 dependency factories + 15 `register_*_routes` invocations. The checklist 5.8 `[ ]` item is effectively closed at the route-distribution level — only specific BL-coupling fixes remain.
  - ✅ The remaining transitional edge (`web.routes.media_tools → persistence`) closed by creating a new BL service module `web/media_tools_service.py` that re-exports `get_assets_persistence`, `record_revision_event`, `list_revision_events`. `web/routes/media_tools.py` now imports from the service (BL→route allowed). Same pattern as B.4's `featured_demo_service.py`.
  - ✅ Dropped the transitional edge from `tests/test_module_boundaries.py`.

- **Phase B.2 — Drain `pipeline/legacy_runner.py`**
  - Source: `pipeline/legacy_runner.py` (4,121 lines, the remaining home for CLI lifecycle, phase context construction, and a long tail of helper wrappers per checklist 5.6j/5.6k).
  - Exit: file deleted; `pipeline/orchestrator.py` owns everything.
  - High coordination risk — must be slice-by-slice, each slice verified with the smoke harness.

- **Phase B.3 — Cost-tracking consolidation (checklist 5.14–5.17, executed 2026-05-26)**
  - ✅ `core/cost_tracking.py` created with `CostTracker` class. Owns attribution resolution (ContextVar + canonical/legacy env-var fallback) and fire-and-forget scheduling. Singleton via `get_cost_tracker()`; testing hook via `set_cost_tracker_for_testing()`. 10 dedicated unit tests cover the contract.
  - ✅ `pipeline/handlers/base.py:_track_replicate_cost` now composes provider-specific metadata then delegates to `CostTracker.record_replicate`. ~100 lines of duplicated boilerplate removed.
  - ✅ `pipeline/llm/xai_client.py:_track_xai_usage` is now a thin shim around `CostTracker.record_xai`. Same removal.
  - ⏳ Whisper transcription (5.17) deferred — currently records **no cost at all**; wiring is net-new behavior, not consolidation. `CostTracker` is shaped so adding `record_whisper(...)` later is one method on the existing class.

- **Phase B.4 — Extract featured-demo service module** *(boundary-test follow-up, executed 2026-05-26)*
  - ✅ Moved `build_admin_demo_media_pool` from `web/routes/gateway_public.py` into a new BL module `web/featured_demo_service.py`. `web/admin_console/projects.py` now imports from the service module instead of peer-importing the gateway route module.
  - ✅ Dropped the `("web.admin_console.projects", "web")` transitional edge — that route-to-route violation is gone.
  - ⚠️ The service module *itself* still imports manifest-builder helpers from `web/routes/gateway_public.py` (a BL→route edge). Physically relocating those ~1000 lines of helpers is the larger follow-up and is now queued with B.1's gateway-route distribution. A new, **strictly weaker** transitional edge (`("web.featured_demo_service", "web")`) tracks this; the admin route no longer touches `gateway_public` at all, which is the boundary that mattered.

Phase C (naming standardization) does **not** depend on B.1–B.4 finishing first — it can run in parallel once Phase B housekeeping lands, since the renames don't change module shapes.

---

### Phase C: Naming Standardization (The Big One – Checklist Phase 8)

#### C.1 screenwire → morpheuswire (Python, Scripts, Env, Worker)

**Files to touch (~25 files):**
- `workers/supabase_pipeline_worker.py` (worker name, env, log events, payload keys)
- `persistence/*.py` (table constants, RPC calls)
- `web/*.py`, `pipeline/*.py`, `core/*.py`
- `bin/*.sh`, `Dockerfile`, `.env.example`
- All `agent_prompts/*.md` and `docs/*.md`

**Transition Strategy (Dual-Read with canonical-first lookup):**
```python
# In persistence/runtime.py and worker.
# Callers ALWAYS pass the new canonical (MORPHEUSWIRE_*) name. The alias
# map points each canonical name to its legacy fallback so the canonical
# value wins whenever Railway has it set, with the legacy value picked up
# only during the transition window when Railway still only has SCREENWIRE_*.
MORPHEUSWIRE_ENV_LEGACY_ALIASES = {
    "MORPHEUSWIRE_PROJECTS_ROOT": "SCREENWIRE_PROJECTS_ROOT",
    "MORPHEUSWIRE_LOG_DIR": "SCREENWIRE_LOG_DIR",
    # ... all ~107 vars
}

def get_env(canonical: str, default=None):
    value = os.getenv(canonical)
    if value is not None:
        return value
    legacy = MORPHEUSWIRE_ENV_LEGACY_ALIASES.get(canonical)
    if legacy:
        return os.getenv(legacy, default)
    return default
```
- New canonical env prefix is `MORPHEUSWIRE_*` (already used in many places — we are simply making it the only supported form).

- Keep reading old names for 1–2 deploys.
- Write **only** new names going forward (with one exception below).
- After Railway envs updated and one successful deploy → remove alias layer.

> ⚠️ **`SCREENWIRE_CURRENT_*` dual-WRITE exception.** The correlation/context
> vars (`SCREENWIRE_CURRENT_PROJECT_ID`, `_RUN_ID`, `_USER_ID`, `_TEAM_ID`,
> `_PHASE`, `_CORRELATION_ID`) cross subprocess boundaries — the parent
> worker writes them, the spawned phase reads them. During the transition,
> the parent must export **both** `SCREENWIRE_CURRENT_*` and
> `MORPHEUSWIRE_CURRENT_*` so children on either version can read what they
> expect. Drop the dual-write only after every spawned process is on the
> new code. See `docs/CLEANUP_AUDIT_2026-05-26.md` §10a/§11 for the full
> rationale.

**Table / Column Rename (Supabase – Maintenance Window Required):**
```sql
-- Run in Supabase SQL editor (staging first!)
ALTER TABLE screenwire_pipeline_jobs RENAME TO morpheuswire_pipeline_jobs;
ALTER TABLE screenwire_project_assets RENAME TO morpheuswire_project_assets;
-- Repeat for all screenwire_* tables
-- Update RLS policies, views, and any direct SQL in code
```

**Railway Env Update Order:**
1. Add `MORPHEUSWIRE_*` vars (copy values from `SCREENWIRE_*`).
2. Deploy.
3. Update code to prefer new names.
4. Remove old `SCREENWIRE_*` from Railway dashboard.
5. Final deploy.

##### Execution status

Railway has far fewer `SCREENWIRE_*` vars set than the codebase reads — only
17 distinct keys across the two services (web: 8, worker: 9, dev/prod values
identical). The other ~96 `SCREENWIRE_*` references the audit found rely on
code defaults and never need a Railway entry.

| Step | Env | Date | Result |
|------|-----|------|--------|
| 1. Add `MORPHEUSWIRE_*` siblings to all 17 Railway keys | **dev** | 2026-05-26 | ✅ All 17 sets verified; every pair value-identical to its `SCREENWIRE_*` sibling. |
| 2. Redeploy dev to pick up new vars | **dev** | 2026-05-26 | ✅ `web` + `worker` redeployed on commit `11aa6457` (PR #114 merge). Both `SUCCESS`. |
| 3. Validate dev (`/health`, `/api/demo/featured`, error scan) | **dev** | 2026-05-26 | ✅ `/health` 200 with all services configured; `/api/demo/featured` 200 returning 19 cast / 11 frames / saved walkthrough config; zero `Traceback` or `ImportError` in fresh logs. |
| 1. Add `MORPHEUSWIRE_*` siblings | **production** | — | ⏳ Pending explicit go-ahead. |
| 2. Redeploy production | **production** | — | ⏳ Pending. |
| 3. Migrate Python callsites file-by-file (Phase C.1.x) | both | — | ⏳ Pending — independent PR(s). |
| 4. Remove legacy `SCREENWIRE_*` from Railway | both | — | ⏳ Final, only after callsite migration done. |
| 5. Drop alias layer (`core/env_compat.py`) | both | — | ⏳ Final, after step 4. |

#### C.2 team_console → adminconsole (Admin Console)

**Parallel to C.1 but smaller surface:**
- `web/routes/` and `persistence/teams.py` (already partially done)
- Frontend: `apps/morpheus-studio/src/lib/teamConsoleApi.ts` → `adminconsoleApi.ts`
- All `/team-console/*` routes → `/adminconsole/*`
- Supabase policies: `*_team_console_crud_policies` → `*_adminconsole_crud_policies`
- Human-facing label everywhere: **Admin Console**

#### C.3 Typo Fixes (morpheuse → morpheus)

**Not a global replace.** The Phase A audit found 15 `morpheuse` occurrences, but per the locked decisions in `docs/CLEANUP_AUDIT_2026-05-26.md` §10a, most are deliberate external coupling that must stay:

| Category | Occurrences | Decision |
|---|---:|---|
| `~/.morpheuse-local-data` data-dir paths (`bin/local-dev.sh`, `.agents/skills/local-dev-bringup/SKILL.md`, historical reports) | 9 | **Keep** — audit decision #2 says renaming the dir orphans every existing dev's project tree; needs an explicit transition strategy, not a sweep. |
| Devin VM clone path `/home/ubuntu/repos/morpheuse-wire` | 1 | **Keep** — that's the literal on-disk path on Devin VMs. |
| `supabase/config.toml` `project_id = "morpheuse-wire"` | 1 | **Keep** — audit decision #3 says Supabase project_id stays as-is; only schema identifiers get renamed. |
| `MORPHEUS_REDESIGN_CHECKLIST.md` Phase 8.11 line documenting the *future* repo folder rename | 1 | **Keep** — that line *is* the rename intent. |
| Team slug comment `# morpheuse-dev` in `local-dev-bringup` skill | 1 | **Keep unless verified** — if the actual Supabase team slug is literally `morpheuse-dev`, changing the comment to `morpheus-dev` makes it inaccurate. Verify before touching. |
| HTTP `User-Agent: morpheuse-wire-tooling/1.0` in `scripts/backfill_world_lock_2026_05_02.py` | 1 | **Fix** — cosmetic outbound identifier; no coupling. |

**This PR fixes:** the one safe occurrence (User-Agent string).

**Remains:** the data-dir rename + repo folder rename are their own deliberate workstreams (Phase 8.11 of the checklist), not a sweep — they require migration helpers and coordination with everyone who has local clones.

#### C.4 Verification After C.1–C.3
```bash
# Exclude the legacy-name archive explicitly so the count actually reaches 0
# when the repo is in its intended clean-except-archive state.
git grep -riE 'screenwire|team_console|morpheuse' -- ':!docs/archive/' | wc -l   # Must be 0
pytest -q
scripts/test_harness.py --smoke   # must produce playable mp4
curl -s http://localhost:8000/api/health
```

#### C.5: Code Comment & Inline Guidance Hygiene (Critical for Agent Sanity)

**Problem**: Many comments still describe the old monolith (`run_pipeline.py`, `supabase_persistence.py`, `graph/frame_enricher.py`, `CastBible`, `SceneNode`, `DialogueNode`, Phase 1–2 prose REP, etc.). Agents treat these comments as current truth and give bad advice.

**Search Commands (run these now):**
```bash
# Comments referencing old monolith files or classes
git grep -nE '#.*(run_pipeline|supabase_persistence|frame_enricher|CastBible|SceneNode|DialogueNode|prose_rep|legacy_runner)' -- '*.py'

# Comments with "old", "previously", "used to", "before refactor", "monolith"
git grep -nE '#.*(old |previously |used to |before refactor|monolith|retired|deprecated|legacy)' -- '*.py' | head -30

# Comments mentioning old env vars or table names
git grep -nE '#.*SCREENWIRE_|#.*screenwire_' -- '*.py'
```

**Decision Rules for Every Comment**:
1. **If it describes current behavior** → Update to use new names (`morpheuswire`, `adminconsole`, current module paths).
2. **If it says "this used to..." or "before the refactor..."** → Keep **only** if prefixed with `# LEGACY / HISTORICAL (pre-2026-05): ` and move the detail to `docs/archive/legacy-comments.md`.
3. **If it's purely outdated guidance** (e.g. "Call X from run_pipeline.py") → Delete or replace with "See `pipeline/phases/phase_X_*.py`".
4. **Never leave floating references** to deleted files/classes.

**Execution Approach**:
- Do this **after** the mechanical renames (C.1–C.3) so you can do global search-replace safely.
- Use a two-pass strategy:
  1. Mechanical: `sed` / VS Code find-replace for obvious name updates in comments.
  2. Manual review: Open the top 20–30 files with the most comment hits and clean them one by one.
- Add a new file `docs/archive/legacy-comments.md` that captures the most important historical notes (one section per major retired concept).

**Verification After C.5**:
```bash
# Should return very few (ideally zero) outdated guidance comments
git grep -cE '#.*(run_pipeline|supabase_persistence|frame_enricher|CastBible|SceneNode|prose_rep|legacy_runner|old monolith)' -- '*.py'
```

---

### Phase D: Remove Deprecated Code & Prompts

**Safe Deletion List (after grep confirms zero references):**
- `agent_prompts/creative_coordinator.md` (retired Phase 1 prompt)
- Any `legacy_runner.py` remnants or `run_pipeline.py` shims (Phase 5.6k)
- Empty `persistence/alpha/` or `access/` subdirs if fully extracted
- Old schema support files (`graph/schema_support.py`, `graph/schema_migrations.py` if now empty)
- `docs/morpheus_redesign.md` (archive instead)

**Command:**
```bash
git rm -r <file_or_dir>
git commit -m "chore: remove retired <name> (Phase 8 cleanup)"
```

---

### Phase E: Documentation & Agent Hygiene Refresh

1. Update `README.md`, `AGENTS.md`, all `SKILL.md` files with canonical paths/names.
2. Run architecture snapshot refresh:
   ```bash
   bash docs/Architecture/run_architecture_reports.sh
   ```
3. Create `docs/archive/legacy-names-mapping.md` with table:
   | Old | New | Reason | Date Removed |
   |-----|-----|--------|--------------|
   | screenwire_pipeline_jobs | morpheuswire_pipeline_jobs | Naming standardization (morpheuswire) | 2026-05-27 |
   | team_console_* | adminconsole_* | Naming standardization (Admin Console) | 2026-05-27 |

4. Update `agent_prompts/README.md` load paths if any changed.

---

### Phase F: Final Global Verification & Freeze

**Checklist (must all pass before merge to main):**
- [ ] `git grep -riE 'screenwire|team_console|TeamConsole|Screenwire' -- ':!docs/archive/'` returns **zero** results. (Note: `morpheuse` is intentionally NOT in this grep — per §C.3, most occurrences are deliberate external coupling that the audit decisions keep. The verification grep for `morpheuse` is a separate count tracked against the §C.3 keep-list.)
- [ ] `git grep -cE '#.*(run_pipeline|supabase_persistence|frame_enricher|CastBible|SceneNode|prose_rep|legacy_runner|old monolith)' -- '*.py'` is near zero (only clearly marked historical notes remain)
- [ ] `pytest -q` → 288+ passed, 0 failed
- [ ] Smoke harness produces valid mp4 (check `tests/projects/*/video/clips/f_*.mp4`)
- [ ] Local-dev stack (`bin/local-dev.sh`) starts cleanly, studio loads, test user can create project
- [ ] Railway deploy (staging) succeeds with new env vars only
- [ ] Supabase queries via service role succeed on new table names
- [ ] Architecture snapshot refreshed and committed
- [ ] `MORPHEUS_REDESIGN_CHECKLIST.md` updated with final `[x]` on Phase 8 + link to this plan

---

## 4. Rollback Plan (If Anything Breaks)

- Keep old table names + views for 48h: `CREATE VIEW screenwire_pipeline_jobs AS SELECT * FROM morpheuswire_pipeline_jobs;`
- Railway: Re-add old env vars from backup.
- Git revert the naming commit (safe because dual-read layer was in place).
- Notify team via Slack + pinned issue.

---

## 5. Suggested Commit/PR Strategy

1. `feat(cleanup): audit legacy references (Phase A)`
2. `chore(cleanup): finish Phase 5/7 tails (Phase B)`
3. `feat(naming): introduce/lock MORPHEUSWIRE_* as sole env prefix (C.1)`
4. `feat(naming): rename team_console → adminconsole (Admin Console) (C.2)`
5. `chore(naming): global typo fix morpheuse → morpheus`
6. `chore(cleanup): delete retired prompts & shims (Phase D)`
7. `docs(cleanup): refresh architecture snapshot + agent docs (Phase E)`
8. `chore(cleanup): final verification & legacy archive (Phase F)`

Each PR must include the verification gate output in the description.

---

## 6. Next Action

Phase A audit is the first deliverable. Output lands at `docs/CLEANUP_AUDIT_2026-05-26.md`. Once committed, the renames can be executed safely with concrete file lists.
