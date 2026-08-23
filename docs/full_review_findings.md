# Story Atom — Full Architecture & Quality Review

**Date:** 2026-08-21  
**Branch:** `main`  
**HEAD:** `fa7d5b8` — *Merge pull request #77 from houseepoch/agent/lock-effective-dialogue-order*  
**Previous baseline:** `ceb7030` (6 commits fast-forwarded during sync)  
**Local-only:** untracked `Story Atom Graph.md` (manual catalogue; partially stale vs live roster)

---

## Executive summary

Story Atom v1.5 is a **seriously architected** local agent pipeline with unusually strong design discipline: coordinate-normalized source, namespace ownership, immutable agent artifacts, scope-aware SQLite identity, and a fail-visible philosophy over silent repair. The codebase is **mid-migration** — Video v2, thematic merge, body-roster split, and prompt-tree relocation all landed on main while documentation, tests, and dead code lag behind.

**Operational verdict:** Not production-ready by the project's own contract. **1407 tests, 498 failures, 29 errors** (37% red). Dominant failure mode is **prompt emit-table ↔ worked-example drift** (371 mandate failures), not core runtime logic — but that drift is exactly what caused historical silent store rejects (`vw_id` vs `cid`).

**Highest-risk silent bugs** (documented in code comments and `docs/codex_review.md`, partially mitigated):
1. Parallel fan-out + global ordinal cids → store treats collision as **version supersession**
2. Nested `evt_` inside `beat.events[]` → **zero peer nodes** written (runner reads top-level `nodes[]` only)
3. `MintLedger` refuses same-wave duplicate cids but **allows supersession across calls** when `_may_supersede` applies — and global ordinals still collide across blind parallel calls

---

## 1. Git sync

| Step | Result |
|---|---|
| `git status` | On `main`, clean except untracked `Story Atom Graph.md` |
| `git pull origin main` | Fast-forward `ceb7030..fa7d5b8` |
| Material changes | PR #77: effective dialogue order locking — `agents/runner.py` (+239 lines), comic page package, video contract, prompt emit updates |

**Impact on review:** Test count rose 1402 → 1407; failures 492 → 498. Video/comic paths improved but mandate alignment still dominates failures.

---

## 2. Test suite baseline

### Summary

```
Ran 1407 tests in ~66s
FAILED (failures=498, errors=29)
Pass rate: ~62.5%
```

Full output saved: `review_test_output.txt`

### Failure clusters (by test method)

| Count | Test | Category |
|---:|---|---|
| 311 | `test_node_field_names_appear_in_the_emit_section` | Prompt emit ↔ example drift |
| 32 | `test_patch_value_keys_appear_in_the_emit_section` | Wave 7/9 patch field docs |
| 28 | `test_every_node_agent_emit_section_names_cid` | Residual `<prefix>_id` in emit tables |
| 7 | `test_every_patch_agent_emit_section_names_its_own_field` | Patch agent docs |
| 7 | `test_the_mandate_names_cid_and_the_consequence_of_omitting_it` | Mandate alignment |
| 7 | `test_form_owner_and_wave_match_the_document` | Note frontmatter vs roster |
| 6 | `test_every_block_hashes_to_what_it_did_before` | Context assembly cache |
| 6 | `test_a_sequence_declares_its_order_and_a_name_does_not` | Example shape |
| 6 | `test_every_key_the_example_uses_is_named_in_the_emit_table` | Example ↔ emit |
| 4 | `test_every_tag_namespace_is_in_the_vocabulary` | Tag vocabulary |
| ~15 | Integration (`test_wave_runner`, `test_end_to_end`, scoped artifacts, wave 7 slice) | Behavioral regressions |
| 29 | ERROR (mostly `test_mandates`, `test_choreography_movement_contract`, `test_arc_progression`) | Broken examples / setup exceptions |

**Interpretation:** ~75% of failures are **documentation contract tests** — the system that prevents silent agent-output rejection. The remaining ~25% are integration/context regressions from recent merges (scoped artifacts, wave 7 patching, hash stability).

### Sandboxes

No `sandboxes/` directory in repo — `scripts/doctor.py` and `check_scope_collisions.py` not run against live project data.

---

## 3. Namespace ownership diff

**Sources:** `waves/spec.py`, `canon.py` (raw + post-`protocol_alignment.apply()`)

### After alignment: 42/42 prefixes MATCH spec

| Prefix | Spec owner @ wave | Raw canon mismatch | Fixed by alignment? |
|---|---|---|---|
| `xtr_`, `crd_` | `body_roster_agent` @ 2.2 | `presence_agent` @ 3.5 | Yes |
| `arc_` | `arc_agent` @ 3.4 | `arc_agent` @ 3.5 (wave only) | Yes |

### Three-source-of-truth problem

| Source | Role | Issue |
|---|---|---|
| `waves/spec.py` | Scheduling truth (35 agents, 17 waves) | Authoritative for execution |
| `canon.py` | ID grammar, namespace metadata | **3 rows wrong until import-time patch** |
| `protocol_alignment.py` | Runtime shim | Masks canon staleness; called from `storyatom/__init__.py` on every import |
| `agent_prompts/agents/*/1_role.md` + notes | Semantic contract | 311+ emit-table failures vs examples |

### Agent ↔ prompt folder gaps

| Agent | In spec? | Has prompt folder? |
|---|---|---|
| All 35 spec agents | Yes | Yes |
| `assistant_agent` | No (by design) | Yes |
| `video_prompt_agent` | **No — retired** | Yes (orphan) |

### Patch-only agents (empty namespaces in spec)

`presence_agent`, `blocking_agent`, `atmosphere_agent`, `sfx_agent`, `clip_planner_agent`, `video_acting_agent`, `video_motion_agent` — patch or read context; do not mint namespace prefixes.

---

## 4. Silent bug audit

### 4.1 Store write path — collision as supersession

```334:388:storyatom/store/db.py
    def write_node(...):
        ...
        previous = self._identity_row(cur, cid, scope)
        ...
        if previous is None:
            # INSERT new node
        ...
        version = int(previous["version"]) + 1
        # archives previous row, inserts new version
```

When two parallel calls mint the same global ordinal (`frame_0001`, `mov_0001`), the store **does not error** — it creates version 2, 3, … and only the last write survives. Module docstring explicitly documents this as a past production failure (comic superseding feature scope).

### 4.2 MintLedger — partial same-call guard

```70:86:storyatom/agents/runner.py
class MintLedger:
    def claim(self, cid: str, call: str) -> str | None:
        holder = self._by_cid.get(cid)
        if holder is None:
            self._by_cid[cid] = call
            return None
        return None if holder == call else holder

def _may_supersede(cid: str, subject: str | None) -> bool:
    return bool(subject and ... (cid == subject or canon.is_owned_by(cid, subject)))
```

In `_write_nodes`:
- Same call, duplicate cid → **refused** (problem recorded)
- Different calls, same cid → **refused** unless `_may_supersede` (roster/detail pattern)
- Different calls, same global ordinal, not owned → **still writes** via `write_node` versioning if ledger allows first claim per call

**Gap:** Ledger is per-wave-run, not cross-call for global ordinals. `diagnose/checks.py::check_instance_collision` detects this **post-hoc** from artifacts — not at write time during live runs.

### 4.3 Nested nodes never stored

```735:804:storyatom/agents/runner.py
def _write_nodes(...):
    nodes = raw.get(NODES_KEY)
    ...
    for index, item in enumerate(nodes):
        ...
        store.write_node(cid=cid, fields=item, ...)
```

Only **top-level** `nodes[]` entries are written. If `beat_agent` nests `evt_` objects inside `beat.events[]` (291 objects in live run per codex_review), **zero `evt_` peer nodes** reach the store. Wave 6 frame resolution then fails silently.

Test `test_ids_referenced_in_a_collection_have_peer_nodes` exists to catch this in **examples** — but runtime has no equivalent enforcement.

### 4.4 Problems array vs wave completion

- Invalid cid (`vw_id` instead of `cid`) → node skipped, problem appended, wave still completes
- Video v2 agents: `parsed=not problems` only for `VIDEO_AGENT_NAMES`; other agents report success with partial writes
- Usage JSON can show `problems: []` while diagnose later finds 142 frame collisions

### 4.5 protocol_alignment masks canon bugs

Import-time patch fixes 3 namespace rows. Tests and wiki see aligned canon; **canon.py on disk remains wrong**. Any tool that reads canon without importing `storyatom` package gets stale ownership.

### 4.6 find_cids ambiguity

`canon.py` documents that wrong cid resolution is "silent and total" — used in video context assembly for movement id collection.

---

## 5. Dead code & orphan triage

| Path | Imports | Verdict | Recommendation |
|---|---|---|---|
| `storyatom/graph/cut.py` (839 lines) | **0** | Dead | Safe delete + update docs |
| `storyatom/package/video_prompt.py` | 4 (mixed) | Partially live | Keep `frames_for_container`; retire legacy clip-plan path after v2-only confirmation |
| `agent_prompts/agents/video_prompt_agent/` | N/A | Orphan | Delete after removing runner branches |
| `schemas/*.json` (9 files) | **0 in storyatom/** | Dead in prod | Archive; 3 tests still read some |
| Retired agent refs in `storyatom/` | Comments/branches only | Doc residue | Cleanup `narrative_agent`, `state_tracker_agent`, `contradiction_agent`, `video_prompt_agent` branches |

### video_prompt_agent unreachable branches

Still present in:
- `storyatom/agents/runner.py` (5 refs)
- `storyatom/agents/roles.py` (3 refs)
- `storyatom/waves/runner.py` (3 refs)

Agent is **not** in `waves/spec.py` — branches are dead code.

---

## 6. End-to-end path trace

```mermaid
flowchart TD
    subgraph wave0 [Wave 0 - Intake]
        Files[prose PDF DOCX images] --> Normalize[intake/normalize.py]
        Normalize --> Grid[source/grid.txt + grid.json]
    end

    subgraph waves1to7 [Waves 1-7 - LLM agents]
        Grid --> Policy[policy.py scope freedom budget]
        Policy --> WaveRunner[waves/runner.py]
        WaveRunner --> CtxAsm[context/assembly.py segments 1-10]
        CtxAsm --> AgentRun[agents/runner.py]
        AgentRun --> LLM[llm/client.py xAI DeepSeek]
        AgentRun --> Store[(store.db SQLite)]
    end

    subgraph gate [Gate optional]
        Store --> GateWave[gate wave.json]
        GateWave --> GateReport[assistant/gate_report.py]
    end

    subgraph wave8 [Wave 8 - Mechanical]
        Store --> PackageRender[package/render.py]
        PackageRender --> Graph[graph/project_graph.json]
        PackageRender --> Map[map/]
        PackageRender --> Wiki[wiki/project_wiki.pdf]
        PackageRender --> Report[REPORT.md]
        PackageRender --> MediaPkg[package/media assemble]
    end

    subgraph waves9to11 [Waves 9-11 - Video v2]
        Store --> ClipPlanner[clip_planner_agent W9]
        ClipPlanner --> VideoActing[video_acting_agent W10]
        VideoActing --> VideoMotion[video_motion_agent W11]
        VideoMotion --> VideoV2[package/video_v2.py compile]
        VideoV2 --> Handoff[package/handoff.py Morpheus manifest]
    end
```

### CLI entry points

| Command | Module | Function |
|---|---|---|
| `python -m storyatom intake` | `cli.py` | `cmd_intake` → `intake/normalize.py` |
| `python -m storyatom run` | `cli.py` | `cmd_run` → `waves/runner.run_waves` (async) |
| `python -m storyatom gate` | `cli.py` | `cmd_gate` → release/resume at gate wave |
| `python -m storyatom package` | `cli.py` | `cmd_package` → `package/render.py` writers |
| `python -m storyatom check` | `cli.py` | `diagnose/checks.py` structural audit |
| `python -m storyatom serve` | `serve.py` | FastAPI read-only browser |

### Scope branching (wave 4–6)

| Scope | W4 container | W5 unit | W6 picture |
|---|---|---|---|
| film | `scene_` | `beat_` + `evt_` | `frame_` |
| comic | `page_` | `panel_` | *skipped — panel IS picture* |
| trailer | `cut_` | *skipped* | `frame_` |

### Video v2 authority boundary (post-PR #77)

- Planner (W9) → Acting (W10, graph-only) → Motion (W11)
- `package/video_v2.py`: validate + dereference + serialize only; **never repair**
- `agents/runner.py`: effective dialogue order projection for acting/motion layers
- Rendered Morpheus pixels routed only to Planner and Motion via dedicated manifest path

---

## 7. Architecture strengths

1. **Explicit non-goals** — README and contract forbid content judgment in mechanical layer
2. **Wave roster as code** — `spec.py` is single scheduling truth with fan-out, gates, scope branches
3. **Artifact immutability** — every LLM call leaves prompt + output + usage on disk
4. **Scope-aware identity** — `(project, cid, scope, version)` prevents cross-medium clobbering *when scopes differ*
5. **Diagnose layer** — `check_instance_collision`, dangling refs, gated namespace counts
6. **Video v2 fail-closed compiler** — strong authority boundary vs Morpheus
7. **Test intent** — 1400+ tests, mandate tests explicitly document silent-failure history

---

## 8. Architecture weaknesses

### God modules

| File | Lines | Concern |
|---|---:|---|
| `waves/runner.py` | 2,475 | Orchestration, priming, gates, concurrency, scoped artifacts |
| `diagnose/checks.py` | 2,339 | Rules + migration-era assumptions |
| `policy.py` | 1,661 | Scope × freedom × budget |
| `agents/runner.py` | 1,086 | LLM + parse + store + video context + patches |

### Documentation drift

- README: ~29 agents; code has **35**
- Missing waves 2.2, 2.7, 3.4, 9–11 in README diagram
- `Story Atom Graph.md`: lists retired `video_prompt_agent`, old wave map
- `schemas/README.md` vs code: `species_enum.json` claimed live but **zero Python readers**

### Incomplete migrations

| Migration | Status |
|---|---|
| `narrative_agent` → `thematic_agent` | Code migrated; comments/docs stale |
| `video_prompt_agent` → Video v2 trio | Roster migrated; runner/tests/prompts orphaned |
| `xtr_`/`crd_` → `body_roster_agent` | Spec migrated; canon patched at import |
| `state_trigger_` namespace | In roster; **no field contract** |
| Wave 8 package namespaces | Mechanical assembly works; **no field-level schemas in notes** |

### "No repair" aspiration vs reality

- No runtime peer-node closure for nested `evt_`
- No write-time collision block for global ordinals across parallel calls
- `protocol_alignment.py` is a repair shim for canon metadata

---

## 9. Priority findings

### P0 — Blockers

| # | Issue | Impact | Evidence |
|---|---|---|---|
| P0-1 | **498 test failures** | Cannot claim contract compliance | `review_test_output.txt` |
| P0-2 | **311 emit-table ↔ example mismatches** | Same class as silent `vw_id` bug | `tests/test_mandates.py` |
| P0-3 | **Global ordinal cids under parallel fan-out** | Silent graph corruption | `store/db.py`, `diagnose/checks.py::check_instance_collision`, `docs/codex_review.md` |
| P0-4 | **Nested evt_ not stored** | Zero events → empty frame wave | `agents/runner.py::_write_nodes`, codex_review live run |

### P1 — High severity

| # | Issue | Impact |
|---|---|---|
| P1-1 | Scoped artifact path collisions | Multi-medium runs overwrite agent artifacts |
| P1-2 | `protocol_alignment.py` masks canon staleness | Tools reading raw canon get wrong ownership |
| P1-3 | Wave 7 integration test failures | Patch-target / chunk fan-out regressions |
| P1-4 | Context assembly hash failures (6 tests) | Prefix-cache stability broken for some agents |

### P2 — Cleanup / debt

| # | Issue | Impact |
|---|---|---|
| P2-1 | `graph/cut.py` dead (839 lines) | Confusion; docs cite v1 shape |
| P2-2 | `video_prompt_agent` orphan tree + dead branches | Maintenance burden |
| P2-3 | Retired schemas (9 JSON files) | Cognitive load |
| P2-4 | README / Story Atom Graph stale | Onboarding hazard |
| P2-5 | No `pyproject.toml`, pytest not in requirements | Informal tooling |
| P2-6 | Retired agent name comments | Noise in diagnose/gate paths |

---

## 10. Remediation epics (recommended order)

### Epic 1: Prompt contract alignment (~1–2 days)
- Sync every `agent_prompts/agents/*/2_emit.md` table with worked examples
- Rename residual `<prefix>_id` → `cid` in emit tables
- Target: green `tests/test_mandates.py` (371+ failures)

### Epic 2: Identity protocol hardening (~2–3 days)
- Enforce owner-scoped cids in canon for parallel namespaces (`frame_`, `mov_`, `beat_`, `evt_`)
- Add write-time collision detection: refuse + record when unentitled duplicate within same wave run
- Add runtime peer-node closure check for agent-owned namespaces referenced in collections

### Epic 3: Canon consolidation (~0.5 day)
- Fold `protocol_alignment.py` patches into `canon.py` directly
- Remove import-time shim (or reduce to tag vocabulary only)

### Epic 4: Dead code removal (~1 day)
- Delete `graph/cut.py`
- Remove `video_prompt_agent` branches from runners/roles
- Extract live helpers from `video_prompt.py`; retire legacy clip path
- Archive `schemas/*.json` (update 3 tests)

### Epic 5: Documentation refresh (~1 day)
- Update README agent count, wave diagram, Video v2
- Refresh or commit `Story Atom Graph.md` against `spec.py`
- Add wave 8 field contracts to package agent notes

### Epic 6: Module decomposition (optional, larger)
- Split `waves/runner.py` into orchestration / priming / gate / artifact modules
- Split `diagnose/checks.py` by check category

---

## 11. What works today

Despite test redness, these subsystems are **architecturally sound and partially validated**:

- Intake normalization (coordinate grid, no content judgment)
- Wave scheduling, freedom-gated dlgx skip, gate pause/resume
- SQLite store with versioning, locked fields, stale marking, scope identity
- Package render (graph, map, wiki, report) — mechanical, fail-visible
- Video v2 compiler authority boundary + dedicated tests (`test_video_v2*.py`)
- Assistant ask/apply with human-approved patches
- Diagnose post-run audit (when artifacts exist)

---

## 12. Out of scope (this review)

- Feature worktree comparison (`agent/video-directing-pipeline-v2` branch delta)
- Live LLM sandbox run (cost)
- `serve.py` security audit
- 150k-token payload performance profiling

---

*Generated by full review plan execution on main @ fa7d5b8.*
