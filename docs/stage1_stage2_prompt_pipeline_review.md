# Stage 1 + Stage 2 Prompt Pipeline Review — History, Drift Diagnosis, Proposed Design

Date: 2026-07-02 · Branch: `dev` @ `9ca3f8c6` · Scope: outlining, shot selection, storytelling, and inter-agent communication in the agent-prompt layer.

## Executive summary

The pipeline has evolved through roughly six prompt-shape eras in two months. Each era solved a real problem (schema violations, entity hallucination, spatial incoherence, cost), but the cumulative effect is that **narrative intent was progressively squeezed out of the artifacts that flow between agents**. The current skeleton's `beats[]` record carries only `id, title, time_of_day, cast_present, primary_location, props_present, source_anchor` — no beat summary, no dramatic purpose, no arc position. Per-beat frame workers and Stage 2 scene agents therefore reconstruct "what this moment means" from a raw source slice and a title, independently per beat/scene, which is exactly the condition under which outlines drift.

The fix is not to undo the hermetic/stateless architecture — it is correct and hard-won (`53935dbb`, `e2eec853`). The fix is to add a small, explicit **narrative spine**: a compact story-arc artifact authored once at the skeleton pass and injected verbatim into every downstream call, the same way the entity ledger already is. Entities got this treatment (`750cf66a`); story never did.

## 1. Current architecture (as of `9ca3f8c6`)

**Stage 1 (hermetic manifest).** `manifest_hermetic_skeleton.md` (728 lines; DSL variant for DeepSeek via `987f8700`) authors the entity ledger + beat list in one pass. Then `manifest_hermetic_frame.md` (364 lines) runs once per beat, receiving: (1) a *beat-scoped* skeleton ledger — full detail only for the target beat's entities, stubs for everything else (`c55c8eeb`, default `MORPHEUSWIRE_MANIFEST_FRAME_LEDGER=scoped`); (2) the target beat id and frame count; (3) the beat header text; (4) the source slice for that beat; (5) the creative-freedom charter (`603ee888`). It does **not** receive: any other beat's frames, a story synopsis, the beat's position in the arc, or what state the story must be in when the beat ends.

**Stage 2 (node-REP).** Five active agents per scene (`pipeline/graph/phase2_node_rep.py`, 7,638 lines): `spatial_distance_agent` and `set_designer_agent` (Tier 0, deterministic-adjacent), `prose_writer` and `scene_stager` (Tier 1), `frame_contract_writer` (Tier 2). Context files are *scene-scoped* by default (`MORPHEUSWIRE_STAGE2_CONTEXT_SCOPE=scene`, `c55c8eeb`). The prose writer's story context is: scene header fields, cast brief, Scene Pack summary truncated to 2,200 chars, dialogue hints to 1,200, frame blueprints to 2,200. Cross-scene narrative context: none.

**Continuity machinery.** Deterministic: directional engine grid blocking (`72b0ca2e`), same-view background anchor (`e2eec853`), identity registry, presence contract (`2c7f2943`), deterministic passes reusing the retired eyeline/pacing/prop-continuity agent labels. Known gap (per `agent_prompts/README.md`): wardrobe/cast-state continuity has no checking agent or deterministic replacement since `cast_state_tracker.md` was retired.

## 2. Era map

| Era | When | Key commits | Shape | Solved | Cost to storytelling |
|---|---|---|---|---|---|
| E1 Monolithic manifest agent | early May | `manifest_agent_prompt.md` (retired), deletions in `c8570976` | one agent writes everything, incl. `creative_coordinator.md` | — | convergence failures, count-parity failures |
| E2 Hermetic skeleton→frame split | mid-May | split into `manifest_hermetic_skeleton/frame` | outline pass + per-beat frame waves | truncation, parallelism, retryable beats (`2ac5c63a`) | beats now authored blind to each other |
| E3 Entity-ledger hardening | 2026-05-28/29 | `750cf66a`, `13dec2fe`, `603ee888`, `afbd0ef1` | cast/locations/props mandated as plan-level records; charter injection; warmth flattening | entity hallucination, id drift | ledger became the *only* mandated plan-level content; narrative fields never got equal status |
| E4 Reciprocal keyframe model | 2026-05-29 | `0fa9687e`, `6b07988b` | `action_summary` split into `frame_state` / `transition_action` / `anchor_role` | frame-to-frame causality inside a beat | semantics live at frame level only; skeleton beats carry no equivalent |
| E5 Directional engine + hermetic frames | 2026-05-25 → 06-12 | `72b0ca2e`, `26f4c62f`, `53935dbb`, `e2eec853`, `2c7f2943` | grid blocking, identity registry, prior-frame image ref removed, same-view anchor, presence contract | spatial incoherence, image-ref hallucination cascade | continuity redefined as *visual/spatial*; no narrative analogue was added |
| E6 Corpus truth + input-volume cuts | 2026-06-09 → 07-01 | `bdc48f95`, `b81686dd`, `b10413ab`, `987f8700`, `0b5f19a3`, `c55c8eeb` | prompts reconciled to live schemas; DSL authoring; beat-scoped ledger; scene-scoped Stage-2 context; FCW user fragment 6.2k→0.7k | schema truth, DeepSeek support, cost/latency | each call now sees *less* global context than ever; whatever implicit story context the full skeleton/manifest provided was scoped away |

`a2489c8c` (today) — surfacing the outline at the skeleton gate — is a UI acknowledgment of the same gap: the outline had no first-class, reviewable representation.

## 3. Drift diagnosis

**Root cause 1 — no narrative spine artifact.** The beat schema (skeleton prompt, `beats[]`) has zero narrative fields. Storytelling intent exists only in (a) the free-text source slice and (b) whatever the skeleton model implied but never wrote down. Every frame wave and every Stage 2 scene agent re-derives intent independently. N independent interpretations of a story = N slightly different stories. This is structural, not a prompt-wording problem.

**Root cause 2 — context scoping removed the accidental spine.** Before `c55c8eeb`, the full skeleton (and in Stage 2, full manifest/outline) rode along in every call, so agents *incidentally* saw the whole story. The scoping change was right for cost and focus, but it cut the only cross-beat story signal without replacing it. Drift reports concentrating after this change would be consistent with that.

**Root cause 3 — asymmetric continuity machinery.** E5 built strong *spatial* anchors (grid, same-view, presence contract) and E4 built *intra-beat* causal anchors (`frame_state`/`transition_action`), but nothing anchors *inter-beat* narrative state: no "beat N ends with X; beat N+1 must open from X" contract, and no wardrobe/cast-state checker (README known gap).

**Root cause 4 — truncated story inputs in Stage 2.** Scene Pack summary capped at 2,200 chars for the prose writer (1,600/1,200 for Tier 0). For dense scenes the cap silently amputates setup/payoff information; the model fills the gap with invention — which reads as digression.

## 4. Proposed final pipeline (Stage 1 + 2)

Design principle: **keep every call hermetic; make the anchors explicit and cheap.** Same pattern as the entity ledger — author once, project everywhere.

### 4.1 Stage 1 skeleton: add the narrative spine

Extend the skeleton schema (both JSON and DSL variants — they must stay in lockstep, see risk note below) with a compact `story_spine` block and per-beat narrative fields:

```
"story_spine": {
  "logline": "",              // one sentence, whole piece
  "arc": ["", "", ""],        // 3–7 movements, each one sentence
  "throughline": ""           // the dramatic question / emotional engine
},
"beats": [ { ...existing fields...,
  "beat_intent": "",          // what this beat DOES to the story (1 sentence)
  "entry_state": "",          // required world/character state at open (1 sentence)
  "exit_state": "",           // guaranteed state at close (1 sentence)
  "arc_position": ""          // which arc movement this beat serves
} ]
```

This is the reciprocal keyframe model (`0fa9687e`) lifted one level: `entry_state`/`exit_state` are to beats what `frame_state`/`transition_action` are to frames. Reciprocity gives you the inter-beat contract for free: beat N+1's `entry_state` must be satisfiable from beat N's `exit_state`, and that is deterministically checkable at the manifest gate (string-presence heuristics at minimum, an LLM QC pass at most — same pattern as scene-plan QC in `72b0ca2e`).

### 4.2 Stage 1 frame waves: inject the spine, keep the scoped ledger

Add to the per-beat frame prompt (in `_request_frames_for_beat`, `pipeline/phases/phase_1_outline.py`) a `STORY SPINE` block: the full `story_spine` plus the target beat's four narrative fields plus *one-line* `beat_intent` of the immediately previous and next beats. Budget: well under 1k chars — compatible with the `c55c8eeb` volume discipline. The frame prompt instruction becomes: frames must open from `entry_state`, land on `exit_state`, and every frame's `transition_action` must serve `beat_intent`. Include the spine text in the frame cache-key hash exactly as the ledger already is.

### 4.3 Stage 2: spine-aware scene context + narrative gate

Three changes, all additive: (1) project the same `STORY SPINE` block into `_stage2_context_file_block` for the scene-scoped context (prose writer, scene stager, FCW) — restores cross-scene awareness at ~1k chars instead of the full manifest; (2) raise or make salience-aware the Scene Pack summary cap for the prose writer — if the summary must be cut, cut it with a head+tail projection rather than a blind `[:2200]` so payoff lines survive; (3) add a deterministic **narrative-continuity gate** alongside the existing spatial gates: verify each scene's first/last frame contracts are consistent with the beat's `entry_state`/`exit_state`, and close the README's known gap by resurrecting `cast_state_tracker` as a deterministic wardrobe/state-tag diff pass (the same "retired agent label reused by deterministic pass" pattern already used for eyeline and pacing).

### 4.4 What NOT to change

Keep: beat-scoped ledger, scene-scoped context, no prior-frame image refs, same-view anchoring, directional engine, presence contract, DSL authoring path, truncation escalation. All of these are load-bearing; drift is fixed by adding the spine, not by re-expanding context.

## 5. Reintegration candidates from history

| Idea | Origin | Reintegrate as |
|---|---|---|
| Reciprocal state model | `0fa9687e`, `6b07988b` | beat-level `entry_state`/`exit_state` (§4.1) |
| Plan-level mandated records + retry correction | `750cf66a`, `13dec2fe` | same mandate + retry-correction wording for the four narrative fields |
| Scene-plan QC gate pattern | `72b0ca2e` | narrative-continuity gate (§4.3) |
| Deterministic pass reusing retired agent label | eyeline/pace/prop passes | `cast_state_tracker` as deterministic diff (§4.3) |
| Charter tier-filtering | `603ee888`, `afbd0ef1` | spine block is tier-invariant (strict and creative tiers both need it) |
| Ledger projection + cache-key hashing discipline | `c55c8eeb` | spine projected and hashed identically |
| Outline surfaced at gate | `a2489c8c` | render `story_spine` in the same gate UI so drift is human-catchable before frames run |

## 6. Rollout & verification

Sequence: (1) schema + skeleton prompt (JSON **and** DSL — the dual-skeleton files are the highest sync-risk surface; add the spine to the truth-pass test from `b10413ab` so corpus/schema divergence fails CI); (2) frame-wave injection + cache-key update; (3) Stage 2 context block; (4) gates. Each step is independently shippable and independently revertible via env flag, following the `MORPHEUSWIRE_MANIFEST_FRAME_LEDGER` precedent.

Measure drift directly: for a fixed benchmark source, diff `beat_intent`/`exit_state` chains against frame-level `transition_action` chains across runs; count narrative-gate violations before/after. The existing quarantined directional tests (`62a4b947`) suggest adding these as *advisory* first, gating later — same de-risking path used for the manifest completeness gate (`bfdd22fa`).

## Appendix: key files

Stage 1 prompts: `agent_prompts/manifest_hermetic_skeleton.md`, `manifest_hermetic_skeleton_dsl.md`, `manifest_hermetic_frame.md`, `manifest_canonical_cleanup.md`. Stage 1 runtime: `pipeline/phases/phase_1_outline.py` (`_request_frames_for_beat`, `_frame_ledger_skeleton_text`), `pipeline/manifest_language.py`. Stage 2 prompts: `agent_prompts/stage2/phase2/{prose_writer,scene_stager,frame_contract_writer,spatial_distance_agent,set_designer_agent}.md`. Stage 2 runtime: `pipeline/graph/phase2_node_rep.py` (`_run_prose_writer` L3742, `_run_frame_contract_writer` L4216, `_stage2_context_file_block`, `_scoped_outline_text` L1993). Shared craft: `agent_prompts/shared/` (charter, writing_craft, output_chain_discipline).
