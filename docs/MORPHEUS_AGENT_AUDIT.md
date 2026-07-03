# Morpheus Agent Audit — Design & Application

**Date:** 2026-05-29
**Scope:** The Morpheus per-project chat agent as a *direct user interface* for
(1) editing project assets, (2) editing the story, (3) regenerating media
assets, and (4) assisted quality assurance.
**Verdict:** The conversational + tool architecture is sound and broadly capable.
The gaps are concentrated in **transaction safety**, **failure visibility**,
and **QA enforcement** — the things that matter most when a non-engineer is
driving destructive edits by chat. Findings below are prioritized P0→P2 with
file references; the ones already fixed in this branch are marked ✅.

---

## 1. Architecture at a glance

**Invocation path**
- `POST /api/projects/{project_id}/chat` — `web/routes/chat.py:67` (`send_project_chat`).
  Appends the user turn to conversation history, captures a coordination-file
  signature, calls `run_morpheus_chat(...)`, and on completion appends the agent
  turn and persists history. Agent exceptions are caught and returned as a `503`
  recovery payload (`web/routes/chat.py:101`); a `finally` block flushes changed
  `graph/narrative_graph.json` / `project_manifest.json` / `logs/ui_workspace_state.json`
  to Supabase (`web/sidecar_chat_coordination.py:42`).
- Runtime adapter `web/sidecar_chat_runtime.py:run_morpheus_chat` composes the
  system prompt (mode hint + focus summary + stage context) and constructs a
  fresh `MorpheusAgent` bound to the active project sandbox.

**Agent tiers** (`pipeline/llm/morpheus_agent.py`, all on xAI `grok-latest`)
1. **Intent** — deterministic heuristics + an LLM classifier decide `chat` vs `execute`.
2. **Permission/plan** — for an unconfirmed execute, a read-only research pass
   produces a conversational preview + an `approval_plan` card.
3. **Execute** — after approval, the tool loop runs with mutations enabled.
4. **Stitch** — a final LLM call rewrites the execute result in Morpheus's voice.

**Tool surface** (`pipeline/llm/project_tools.py` + `pipeline/llm/media_tools_agent.py`)
- *Read/locate:* `query_graph_database`, `query_graph_relations`, `get_graph_node`,
  `get_frame_context`, `get_full_graph_snapshot`, `read_timeline_state`,
  `read_creative_brief`, `grep_project_research`, **`find_frames_with_cast`**,
  **`search_frames`** (new in this branch).
- *Assets/story:* `update_manifest_frame_blocks`, `update_graph_node(s)`,
  `create_graph_node`, `delete_graph_node`, `refresh_manifest_projection`,
  legacy text wrappers (`edit_skeleton_section`, `edit_scene_draft`,
  `reassemble_creative_output`, `mark_text_dirty`), versioning
  (`list_stash_versions`, `restore_previous_version`).
- *Media:* `edit_frame`, `regenerate_frame`, `extend_clip`, `revert_frame`,
  `restore_frame_revision`, `transition_clips`, `add_frame`, `transform_media`,
  `run_mass_edit`, plus legacy `regenerate_*` and nanobanana/grok generators.
- *QA:* `audit_storyboard_continuity` (+ `apply_rep_fix`), and `run_mass_edit`'s
  vision-evaluator pass.

The sandbox is enforced (`_resolve_read_path` rejects paths escaping the project
root) and there is **no raw file-write / shell / git** tool — a good guardrail.

---

## 2. Capability assessment

### 2a. Editing project assets (cast / location / prop)
**Works.** The agent can read entity nodes and patch them via `update_graph_node`,
create/delete entities, and refresh the manifest projection. A character-appearance
change can now be scoped mechanically with `find_frames_with_cast` and swept across
frames. Reference portraits refresh via `regenerate_cast_composite` /
`regenerate_location_reference` / `regenerate_prop_reference`.

**Gaps**
- **State-variant editing is uneven.** Cast/prop state variants live in node
  metadata maps; locations model variants as child nodes. The agent has to know
  which shape applies per type — easy to get wrong without explicit guidance.
- **No "rename/merge entity everywhere" primitive.** Renaming a cast id or merging
  two entities requires manual multi-node edits with no integrity check.

### 2b. Editing the story (manifest / graph / legacy text)
**Works.** `update_manifest_frame_blocks` is the canonical write path; the manifest
is the source the graph rehydrates from. Legacy text projects are handled through
auto-stashing skill wrappers with restore support.

**Gaps**
- **Dual code paths (canonical manifest vs legacy outline/scenes).** The personality
  prompt carries both; on a given project the agent can pick the wrong lane. This
  is a clarity/maintenance risk that grows as legacy projects age out.
- **Scene vs beat nomenclature.** Scenes are modeled as `beat` nodes; a user asking
  about "scene_01" can get "scene node not found" because the lookup keys differ
  from user/manifest vocabulary. (Observed live.) Worth a small alias/resolver.

### 2c. Regenerating media assets
**Works.** Single-frame `edit_frame` / `regenerate_frame`, clip `extend_clip`,
`transition_clips`, `add_frame`, `transform_media`, and the chunked `run_mass_edit`
sweep are all wired into the agent. Edits are **additive** with a 3-deep revision
stack and one-step `revert_frame`, and per-chunk commits use a snapshot/restore
pattern that is atomic per chunk (`pipeline/agent/operations/mass_edit/commit.py`).

**Gaps (most important for a user-facing interface)**
- **`add_frame` is not atomic.** Image generate → manifest splice → graph splice run
  in sequence with **no rollback**; a downstream failure leaves an orphaned image
  or a manifest/graph that disagree (reported `pipeline/agent/skills/media_tools/add_frame.py`
  around the splice steps).
- **`run_mass_edit` halts on first chunk failure** but leaves already-committed
  chunks in place — the user sees a partial sweep with no summary of what to redo
  (`pipeline/agent/operations/mass_edit/operation.py`).
- **Long operations block the request.** `run_mass_edit` runs inline (the agent
  waits) and `transition_clips` can take up to ~900s; a large sweep can exceed HTTP
  timeouts. There is a background runner (`mass_edit/runner.py`) but the chat tool
  invokes the operation synchronously. **No streaming / progress** to the user.
- **Swallowed post-commit errors.** Graph-projection refresh and workspace-cache
  invalidation failures after a commit are logged but not surfaced, so the UI can
  show stale media until a manual refresh.

### 2d. Assisted quality assurance
**Partial.** The agent has two real QA paths it can invoke conversationally:
`audit_storyboard_continuity` (image presence, shot description, location validity,
cast drift/existence/state, adjacent cast-continuity jumps, location changes without
transition cues) and `run_mass_edit`'s vision evaluator.

**Gaps**
- **Pipeline quality gates are disabled.** `pipeline/quality_gates.py:run_quality_gate`
  returns `True` unconditionally (the legacy gates flag false positives against the
  new graph) — so there is **no automated phase-completion QA** behind the agent.
- **No read-only, whole-project QA report.** `audit_storyboard_continuity` works on
  ≤8-frame windows; `run_mass_edit` is an *edit* operation, not a report. There is
  no "scan the whole project and tell me what's wrong" that a user can run safely
  before deciding to fix anything.
- **Evaluator silently skips frames whose media is missing locally** — they are
  emitted as `needs_edit=false`, so genuinely-broken frames can pass QA unflagged
  (`pipeline/agent/evaluators/visual_consistency_chunk.py`).

---

## 3. Prioritized findings

### P0 — correctness / blocks the interface
- ✅ **Chat route crashed on every successful turn.** `web/routes/chat.py:117` called
  `len(response_text or "")` on a `MorpheusResult` (no `__len__`) → `TypeError`
  *after* the agent ran and files were synced, surfacing as a 500 despite success.
  **Fixed** to `len(response_text.text or "")`.

### P1 — usability / safety for non-engineers
- ✅ **Questions were force-routed into the approval flow.** The pre-LLM execute
  heuristics matched bare words (`set`, `move`, `off`, `changes`), so "what does the
  set look like?" returned a *"Review the execution plan"* card instead of an answer
  (4/6 sampled questions misrouted). **Fixed** with an interrogative guard
  (`_looks_like_question`) so questions defer to the LLM classifier while genuine
  imperatives still short-circuit to execute. Verified live.
- ✅ **`add_frame` non-atomic; partial-failure left inconsistent state.** Now
  all-or-nothing: the manifest is snapshotted before the splice, and a graph-splice
  failure rolls the manifest back and deletes the orphaned image (result carries
  `rolled_back`/`error`). `_splice_into_graph` distinguishes "no graph store"
  (manifest-only project, fine) from a real failure (propagates → rollback).
- ✅ **No whole-project QA report.** Added read-only **`audit_project`** — a
  deterministic, no-LLM, no-mutation scan across the full timeline that returns a
  ranked report (counts by severity/type/scene, affected frame ids, repair hints):
  missing frame images, missing video clips (only once the project has clips),
  dangling cast/location refs, unknown cast states, prompt cast drift, and adjacent
  cast/location continuity jumps. The "assisted QA" entry point.
- ◐ **Mass edit halts silently / blocks + doesn't stream.** Improved: `run_mass_edit`
  now returns `completed`, `remaining_frame_ids`, and a `summary`, so a halted sweep
  is explicit and **re-runnable** on the remaining set (prompt instructs the agent to
  report what landed and resume). **Still open:** the chat agent runs the operation
  *inline* on a transient loop; true background dispatch with progress from chat would
  need a sidecar dispatch route + status tool (the gateway already exposes
  `POST /bridge/.../operations/mass_edit` → 202 + status poll for the UI). Deferred —
  it needs live-infra testing and shouldn't be half-built.

### P2 — polish / hygiene
- **Vestigial `mode`.** The UI hardcodes `mode='suggest'`; the agent never branches
  on it (approval gating handles safety). Either remove it or surface a real
  read-only-vs-act control so the toggle is honest.
- **Unused `intent`/`action` on the wire.** `MorpheusResult.intent`/`action` are
  returned but the UI ignores them; surface an "Executing…/Changed" badge or drop
  them.
- **Surface swallowed post-commit errors** (graph refresh, cache invalidation, cloud
  sync) to the user instead of logging only.
- **Stitch tier is arguably redundant** — it re-summarizes an already-natural execute
  result and can drop exact ids/counts; consider skipping it when the execute result
  is already short and clean.
- **Legacy vs canonical story-edit duality** and **scene↔beat vocabulary** both add
  avoidable failure modes; consider a thin resolver and trimming legacy guidance once
  legacy projects are migrated.

---

## 4. Changes made in this branch (Morpheus interface work)
- **`find_frames_with_cast`** — mechanically resolve every frame a character appears
  in (via `cast_visible`), ordered by timeline, for appearance sweeps / presence-driven
  re-renders.
- **`search_frames`** — keyword-locate the frames where an action/event/line happens,
  for unfocused "where does X happen?" questions, ranked and timeline-ordered.
- **Master-editing prompt rework** — Morpheus framed as a conversational editing
  assistant with an explicit stage 5/6 workflow and QA entry points.
- **Idea tab redesign** — document file list (no text dump), prompt, up-to-14
  inspiration images, visual cleanup.
- **Route crash fix** (P0) and **intent interrogative guard** (P1), both above.
- **`audit_project`** — read-only whole-project QA report (the assisted-QA entry point).
- **`add_frame` transaction safety** — rollback + orphan-image cleanup on splice failure.
- **`run_mass_edit` partial-failure reporting** — `completed` / `remaining_frame_ids`
  / `summary` so a halted sweep is explicit and re-runnable.

## 4a. Mechanical-reliability surface (this batch)
Deterministic, non-LLM scaffolding that makes the agent reliable at finding/pulling
data and doing jobs (the audit's §A/§B recommendations, implemented):

- **`resolve_reference(text, kind?)`** — prose → canonical id(s): scene↔beat aliasing,
  entity name→id, frame-range expansion (`#8-#10`), fuzzy "did you mean". Fixes the
  scene/beat vocabulary-mismatch class of misses.
- **`find_frames_with_entity(kind, id)`** — generalized timeline-ordered presence locator
  (cast/location/prop/dialogue_speaker/state_tag); `find_frames_with_cast` is now a thin
  alias.
- **`get_project_index`** — cheap table-of-contents (counts, id→name maps, scene→frame
  ranges, cast frame-count rollup) to orient before acting.
- **`search_frames` inverted index** — persisted corpus at `logs/search_index.json` keyed
  by a graph+manifest signature; rebuilds on change, falls back to a live scan.
- **`plan_edit(request, target_refs)`** — read-only preflight resolving the exact target
  frame set + flagging unresolved refs, so the approval plan shows a verified list.
- **`verify_edit(frame_ids, expect?)`** — read-only post-condition check that an edit
  actually landed.
- **Edit ledger + opt-in idempotency** — `logs/edit_ledger.jsonl`; every mutating media/
  graph tool records an entry; `read_edit_ledger` reads it; a repeat call with the same
  `idempotency_key` returns the prior result without re-running.
- **`edited_project(...)` transaction context** — reusable snapshot/rollback used by
  `add_frame`; multi-step edits become all-or-nothing.
- **`get_operation_status(job_id)`** — poll/report a background mass-edit job from the
  job store (reports on jobs the UI bridge already creates); degrades gracefully when
  job persistence is unavailable.

---

## 5. Remaining follow-ups
- **Chat-initiated background mass-edit *dispatch*.** `get_operation_status` (poll/report)
  ships now; the missing piece is a sidecar `/internal/operations/mass-edit` route on the
  persistent loop so a sweep can be *started* from chat and return a job id (the gateway
  bridge route already does this for the UI). Deferred only because it needs a running
  sidecar + `pipeline_jobs` (Supabase) persistence to verify end-to-end — the inline
  `run_mass_edit` path is safe and re-runnable in the meantime.
- **Surface swallowed post-commit errors** (graph refresh / cache invalidation / cloud
  sync) to the user instead of logging only.
- **Re-enable lightweight QA** — now that `audit_project` exists, wire a post-edit
  coverage check — and trim the **legacy vs canonical** story-edit duality.
