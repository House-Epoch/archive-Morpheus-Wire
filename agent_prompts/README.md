# Agent Prompts — Index

This directory holds the system-prompt and craft-rule files pipeline
agents load at runtime. The active Phase 1 runtime is the hermetic
manifest writer that produces only `creative_output/manifest.md`.

**Default (O1b / Q-H):** `MORPHEUSWIRE_STAGE1_BEAT_ONLY=1` — skeleton owns
story topology (beats); the runtime synthesizes empty **camera shells** in
code. The per-beat frame prompt is **not** invoked.

**Legacy rollback:** `MORPHEUSWIRE_STAGE1_BEAT_ONLY=0` — skeleton plus
per-beat LLM frame waves via `manifest_hermetic_frame.md`.

Prompt iteration is decoupled from code deploys because those active prompts
live in markdown files.

## Layout

```
agent_prompts/
├── README.md                            (this file)
├── manifest_hermetic_skeleton.md        ACTIVE — Phase 1 graph skeleton prompt (JSON authoring mode)
├── manifest_hermetic_skeleton_dsl.md    ACTIVE (conditional) — Phase 1 skeleton prompt when the marker-DSL
│                                        authoring path is selected (non-json_schema provider, e.g. DeepSeek,
│                                        or MORPHEUSWIRE_MANIFEST_AUTHORING_FORMAT=dsl)
├── manifest_hermetic_frame.md           LEGACY / flag-off — per-beat frame invent wave (JSON). Skipped when STAGE1_BEAT_ONLY=1 (default)
├── manifest_canonical_cleanup.md        ACTIVE — manifest cleanup pass prompt
├── manifest_agent_prompt.md             Retired monolithic manifest prompt; pending deletion if no compatibility validator needs it
│
├── stage1/                              Claim-mode Stage 1 (opt-in MORPHEUSWIRE_STAGE1_MODE=claim)
│   ├── bible_claim.md                   S2 — what EXISTS (arbitration + entity shells; no prose)
│   ├── story_claim.md                   S2 — what HAPPENS (spine + beats + bullets + continuity)
│   └── fields/                          S4 — one plain-string field prompt per enrichable slot
│
├── shared/                              Craft modules inlined via #include
│   ├── world_grounding.md               Era / cultural / consistency-directive discipline
│   ├── controlled_vocabularies.md       Central enum reference (postures, eye-direction, etc.)
│   ├── cinematic_grammar.md             Shot grammar, eye-line, reaction, blocking, composition
│   ├── physics_grounding.md             Causal physical reasoning + sensitivity emission
│   ├── output_chain_discipline.md       Canonical Logic/Shape/Instruction text (copied inline into agent prompts; keep copies in sync)
│   ├── creative_freedom_charter.md      Per-tier creative mandate (injected at build time)
│   ├── field_definitions.md             Field-by-field authoring contract reference
│   ├── voice_craft.md                   Tone / pitch / accent / delivery_style craft
│   ├── wardrobe_craft.md                Period-aware wardrobe-stylist craft
│   ├── physical_craft.md                Anatomy / hair / skin / build craft
│   └── writing_craft.md                 Cross-cutting visual-first writing craft (six elements, act-while-talk, dialogue/solo/background)
│
└── stage2/phase2/                       Stage 2 node-REP prompts
    │                                    ACTIVE (the ONLY five loaded at runtime —
    │                                    see phase2_node_rep.py run entry):
    ├── prose_writer.md                  ACTIVE — scene prose + dialogue writer (Tier 1)
    ├── scene_stager.md                  ACTIVE — scene-level frame marker writer (Tier 1)
    ├── frame_contract_writer.md         ACTIVE — per-frame contract writer incl. all cast/prop bundles (Tier 2)
    ├── spatial_distance_agent.md        ACTIVE — grid-blocking spatial sensitivities (Tier 0)
    ├── set_designer_agent.md            ACTIVE — top-down floorplan + set dressing (Tier 0)
    │
    │                                    NOT LOADED — historical reference only
    │                                    (each carries a banner; deterministic
    │                                    passes in phase2_node_rep.py reuse some
    │                                    of these agent_id labels):
    ├── per_cast_bundle_writer.md        NOT LOADED — role absorbed by frame_contract_writer
    ├── per_prop_bundle_writer.md        NOT LOADED — role absorbed by frame_contract_writer
    ├── eyeline_coordinator.md           NOT LOADED — deterministic eyeline-repair pass reuses the label
    ├── pace_shaper.md                   NOT LOADED — deterministic pacing pass reuses the label
    ├── prop_continuity_tracker.md       NOT LOADED — deterministic pass runs as prop_continuity_coordinator
    └── cast_state_tracker.md            NOT LOADED — no live replacement (see Known gaps)
```

## Known gaps

- **Wardrobe-state continuity has no checking agent.** The retired
  `cast_state_tracker.md` is not loaded and no deterministic pass
  replaces it — nothing currently verifies that `active_state_tag`
  transitions (wet/torn/bloodied/etc.) line up with declared states and
  trigger beats across frames.

## Loading model

Under the default provider (xAI `grok-latest`) all runtime text agents use
structured JSON output: agents that naturally produce prose still receive a
plain string at the Python call site, but the xAI response is constrained by a
strict JSON schema and carries that string in a `text` field. Manifest-specific
agents emit richer JSON construction blocks, and `creative_output/manifest.md`
is a deterministic compatibility projection from validated JSON construction
blocks, not the model-authored contract.

The marker-DSL authoring path is NOT retired — it is the weak-provider
fallback. `_manifest_authoring_format()` (pipeline/manifest_language.py)
derives the Phase-1 skeleton format from the provider's `supports_json_schema`
capability: a json_schema provider (xAI) authors JSON via
`manifest_hermetic_skeleton.md`; a json_object-only provider (DeepSeek)
authors the tolerant marker DSL via `manifest_hermetic_skeleton_dsl.md`.
An explicit `MORPHEUSWIRE_MANIFEST_AUTHORING_FORMAT` env value overrides the
derivation. When editing skeleton behavior, edit BOTH skeleton prompts or the
two paths drift.

**Phase 1 load path**

| Mode | Skeleton | Frames |
|---|---|---|
| **Default** `STAGE1_BEAT_ONLY=1` | `manifest_hermetic_skeleton.md` or `_dsl.md` | Code-synthesized camera shells (`synthesize_stage1_camera_shells`) — **no** frame LLM |
| Legacy `STAGE1_BEAT_ONLY=0` | same | `manifest_hermetic_frame.md` (JSON) per beat |

The active Phase 2 pipeline loads exactly FIVE Stage 2 node-REP prompts under
`stage2/phase2/` — `prose_writer.md`, `scene_stager.md`,
`frame_contract_writer.md`, `spatial_distance_agent.md`,
`set_designer_agent.md` — plus any `#include <shared/X.md>` craft files they
reference. The other six `stage2/phase2/` files are NOT loaded (see the layout
above). The retired prose REP prompt was removed; Phase 2 no longer falls back
to scene-draft prose workers.

This means:
- **Editing `manifest_hermetic_skeleton.md` (+ DSL twin) changes Stage 1
  entity + beat/story-atom declaration behavior.**
- **Editing `manifest_hermetic_frame.md` only affects the legacy frame invent
  wave** (flag off). Under default beat-only it is not loaded; Stage 2 / FCW
  owns full camera prompt fields after shells land.
- **Editing `stage2/phase2/` changes mandatory Stage 2 node-REP frame
  contract authoring.**
- **Editing `shared/` affects only prompt modules that explicitly include
  those shared craft rules.**

## Iteration pattern

These are *patterns*, not project-specific instructions. Keep
project-specific examples to **a representative variety of project
types** (period courtly, contemporary action, mid-century noir,
sci-fi, fantasy) so the craft transfers to any future story. If
you find yourself writing "for project X, do Y" — that's a project
configuration, not a prompt. Move it to the project's
`onboarding_config.json` or `manifest.worldGrounding`.

## When to update which file

| change concerns                        | edit                                  |
|----------------------------------------|---------------------------------------|
| project/world/cast/location/prop/beat schema language | `manifest_hermetic_skeleton.md` + `graph/schema.py` + `pipeline/graph/parser/core.py` |
| Stage 1 beat story atoms / camera-shell policy | `manifest_hermetic_skeleton.md` (+ DSL) + `pipeline/phases/stage1_flags.py` + `synthesize_stage1_camera_shells` |
| legacy per-beat frame invent wave (flag off only) | `manifest_hermetic_frame.md` + `pipeline/phases/phase_1_outline.py` + `pipeline/manifest_language.py` |
| per-frame visible cast, dialogue, props, sound, and driving shot-description (Stage 2) | `stage2/phase2/frame_contract_writer.md` + `pipeline/graph/phase2_node_rep.py` + parser |
| parser canonical spelling or rejected retired fields | `pipeline/orchestrator.py` manifest gate + `pipeline/graph/parser/core.py` |
| prompt nodes used by asset/frame generation | `pipeline/graph/prompt_assembler/core.py` and prompt-node materialization in `pipeline/graph/parser/core.py` |
| Stage 2 node-REP frame-contract behavior | `stage2/phase2/<name>.md` + `pipeline/graph/phase2_node_rep.py` |

## Prompt text also lives in code (edit BOTH layers)

The `.md` corpus is NOT the whole prompt surface. Instruction text is also
assembled per call in Python, and the strict JSON schemas in
`pipeline/graph/phase2_node_rep.py` are the enforcement layer the transport
actually applies. When changing agent behavior, check all three:

| layer | where |
|---|---|
| Frame-contract user fragment (camera system, pose, grid-scale, tier rules) | `pipeline/graph/phase2_node_rep.py` (`_run_frame_contract_writer` prompt assembly) |
| Camera-facing LOCKED-view block | `pipeline/graph/phase2_node_rep.py` (frame-contract prompt assembly) |
| Phase-1 skeleton user prompts (charter, tier values, beat-only directive) | `pipeline/phases/phase_1_outline.py` (`_request_skeleton`) |
| Phase-1 legacy frame wave user prompts (flag off only) | `pipeline/phases/phase_1_outline.py` (`_request_frames_for_beat`) |
| Strict writer schemas (the arbiter) | `pipeline/graph/phase2_node_rep.py` (`_frame_contract_schema` et al.), `pipeline/manifest_language.py` (`MANIFEST_*_SCHEMA`) |
| Inline system prompts (scene map, frame QC, frame director, refiners, Morpheus, storyboard audit, cover summary) | `pipeline/graph/scene_map/mapper.py`, `pipeline/frame_qc.py`, `pipeline/frame_director.py`, `pipeline/graph/prompt_assembler/refiner.py`, `pipeline/llm/morpheus_agent.py`, `pipeline/llm/project_tools.py`, `pipeline/project_cover.py` |

`tests/test_agent_prompt_schema_truthfulness.py` pins the `.md` corpus to the
schemas — extend it whenever a schema gains or loses fields.

## Agent prompt-load tooling

The prompt-load helper in `pipeline/graph/phase2_node_rep.py`:
1. Reads the Stage 2 .md file from disk
2. Walks any `#include <shared/X.md>` lines
3. Inlines the shared content (preserving section headers)
4. Returns the assembled string for use as the LLM `system_prompt`

If a prompt file is missing on disk, the loader falls back to a
minimal hardcoded string and logs a warning — the pipeline never
hard-fails on a missing prompt, but the agent's quality drops
significantly without the craft layer.
