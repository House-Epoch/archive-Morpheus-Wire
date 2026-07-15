# Agent Prompts — Index

This directory holds the system-prompt and craft-rule files pipeline agents
load at runtime. The default engine for newly created projects is the v3.1
named-agent ensemble in `pipeline/ensemble/`: World + Story, then Scene +
Cast; Prop + SpatialLang BUILD; Beat per scene + SpatialLang ACTS; mechanical
cameras/annotations; then scope-aware media planning. Its active prompt stack
is `shared/A_scope` + `shared/B_fidelity` + `shared/C_rationality` + the strict
schema + the phase role directive + `shared/E_style`. BUILD and ACTS prepend
the generated, registry-hash-pinned profiles in `spatial3d/`.

**Manual-edit location:** all human-authored v3.1 model instructions, repair
directives, and render templates live under this single `agent_prompts/` root.
Runtime reports list every loaded module and SHA-256 so an output can be tied
back to the exact prompt files used. Files in `spatial3d/` are generated from
the SpatialLang registry; change the registry/profile generator and regenerate
them instead of hand-editing generated copies. Response JSON Schemas remain in
Python because they are executable contracts, not model instruction prose.

The root manifest prompts and `stage2/phase2/` corpus remain as the legacy-v2
compatibility engine for existing projects and migration tests. They are not
the orchestration path selected by `pipelineEngine: ensemble_v3_1`.

## Layout

The v3.1 active tree is:

```
agent_prompts/
├── phase1/ … phase5/                  named-agent role directives
├── shared/A_scope/                    film/comic/trailer scope modules
├── shared/B_fidelity/                 strict/balanced/creative modules
├── shared/C_rationality.md            IDs, evidence, and repair discipline
├── shared/E_style.md                  authoritative onboarding style token
├── shared/G_directives/               validation and retry instructions
├── shared/R_templates/                mechanical render templates
├── spatial3d/                         generated BUILD/ACTS profiles + manifest
└── morpheus/m_core.md                 always-on graph/tool/cost contract
```

The following tree documents the retained legacy-v2 prompt surface:

```
agent_prompts/
├── README.md                            (this file)
├── contracts.json                       ACTIVE — prompt/inline-agent → runtime schema registry
├── contracts.schema.json                ACTIVE — Draft 2020-12 schema for the registry itself
├── manifest_hermetic_skeleton.md        ACTIVE — Phase 1 graph skeleton prompt (JSON authoring mode)
├── manifest_hermetic_skeleton_dsl.md    ACTIVE (conditional) — Phase 1 skeleton prompt when the marker-DSL
│                                        authoring path is selected (non-json_schema provider, e.g. DeepSeek,
│                                        or MORPHEUSWIRE_MANIFEST_AUTHORING_FORMAT=dsl)
├── manifest_hermetic_frame.md           ACTIVE — Phase 1 per-beat frame prompt (JSON in both authoring modes)
├── manifest_canonical_cleanup.md        ACTIVE — manifest cleanup pass prompt
├── manifest_agent_prompt.md             Retired monolithic manifest prompt; pending deletion if no compatibility validator needs it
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
    │                                    ACTIVE (the seven loaded at runtime —
    │                                    see phase2_node_rep.py run entry):
    ├── prose_writer.md                  ACTIVE — scene prose + dialogue writer (Tier 1)
    ├── scene_stager.md                  ACTIVE — scene-level frame marker writer (Tier 1)
    ├── frame_contract_writer.md         ACTIVE — per-frame contract writer incl. all cast/prop bundles (Tier 2)
    ├── spatial_distance_agent.md        ACTIVE — grid-blocking spatial sensitivities (Tier 0)
    ├── set_designer_agent.md            ACTIVE — top-down floorplan + set dressing (Tier 0)
    ├── per_cast_bundle_writer.md        ACTIVE in specialists=full — one rich cast bundle per frame (Tier 3)
    ├── per_prop_bundle_writer.md        ACTIVE in specialists=full — one rich prop bundle per frame (Tier 3)
    │
    │                                    NOT LOADED — historical reference only
    │                                    (each carries a banner; deterministic
    │                                    passes in phase2_node_rep.py reuse some
    │                                    of these agent_id labels):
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

`contracts.json` is the machine-readable output-contract registry. Every
output-producing prompt file is listed there as active, conditional, or
retired and every active structured prompt names the exact Python schema
source used by its live call site. Inline agents (frame QC/director, scene
mapper, graph healer, Morpheus intent/action planning, and visual evaluation)
are registered in the same file.

The Markdown files remain Markdown because they hold long-form craft and
reasoning guidance. Converting that prose into JSON would not make model output
more reliable. Reliability is enforced at the transport boundary instead:

1. validate the declared response schema as Draft 2020-12 before provider contact;
2. attach the named contract to the system message;
3. send the schema through strict `response_format=json_schema` where supported
   (or inline the full schema for a `json_object`-only provider);
4. parse exactly one JSON object and validate the returned payload against the
   same schema before any pipeline code applies it.

Plain-text agents use a strict `{ "text": "..." }` response schema internally;
the client returns only the validated `text` value to the caller. The one raw
output exception is the documented weak-provider Phase-1 skeleton marker-DSL
fallback, which has its own deterministic marker validator.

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
derivation. Per-beat frame waves use `manifest_hermetic_frame.md` (JSON) in
BOTH modes. When editing skeleton behavior, edit BOTH skeleton prompts or the
two paths drift.

The active Phase 1 pipeline loads the skeleton prompt selected above for
the graph skeleton pass and `manifest_hermetic_frame.md` for per-beat
frame waves. The active Phase 2 pipeline loads seven Stage 2
node-REP prompts under `stage2/phase2/` — `prose_writer.md`,
`scene_stager.md`, `frame_contract_writer.md`,
`spatial_distance_agent.md`, `set_designer_agent.md`,
`per_cast_bundle_writer.md`, and `per_prop_bundle_writer.md` — plus any
`#include <shared/X.md>` craft files they reference. The other four
`stage2/phase2/` files are NOT loaded (see the layout above). The
retired prose REP prompt was removed; Phase 2 no longer falls back to
scene-draft prose workers.

This means:
- **Editing `manifest_hermetic_skeleton.md` changes node and field
  declaration behavior.**
- **Editing `manifest_hermetic_frame.md` changes per-frame authored
  graph data.**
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
| per-frame visible cast, dialogue, props, sound, and driving shot-description language | `manifest_hermetic_frame.md` + `pipeline/manifest_language.py` + `pipeline/graph/parser/core.py` |
| parser canonical spelling or rejected retired fields | `pipeline/orchestrator.py` manifest gate + `pipeline/graph/parser/core.py` |
| prompt nodes used by asset/frame generation | `pipeline/graph/prompt_assembler/core.py` and prompt-node materialization in `pipeline/graph/parser/core.py` |
| Stage 2 node-REP frame-contract behavior | `stage2/phase2/<name>.md` + `pipeline/graph/phase2_node_rep.py` |

## Legacy-v2 prompt text also lives in code (edit BOTH layers)

The note below applies to the retained legacy-v2 compatibility engine, not the
v3.1 ensemble. Legacy instruction text is also assembled per call in Python,
and the strict JSON schemas in
`pipeline/graph/phase2_node_rep.py` are the enforcement layer the transport
actually applies. When changing agent behavior, check all three:

| layer | where |
|---|---|
| Frame-contract user fragment (camera system, pose, grid-scale, tier rules) | `pipeline/graph/phase2_node_rep.py` (`_run_frame_contract_writer` prompt assembly) |
| Camera-facing LOCKED-view block | `pipeline/graph/phase2_node_rep.py` (frame-contract prompt assembly) |
| Phase-1 skeleton/frame user prompts (charter, tier values, corrections) | `pipeline/phases/phase_1_outline.py` (`_request_skeleton`, `_request_frames_for_beat`) |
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
