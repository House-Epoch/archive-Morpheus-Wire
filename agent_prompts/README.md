# Agent Prompts — Index

This directory holds the system-prompt and craft-rule files pipeline
agents load at runtime. The active Phase 1 runtime is the hermetic
manifest writer: a skeleton pass plus per-beat frame passes that produce
only `creative_output/manifest.md`. Prompt iteration is decoupled from
code deploys because those active prompts live in markdown files.

## Layout

```
agent_prompts/
├── README.md                            (this file)
├── manifest_hermetic_skeleton.md        Active Phase 1 graph skeleton prompt
├── manifest_hermetic_frame.md           Active Phase 1 per-beat frame prompt
├── manifest_agent_prompt.md             Retired monolithic manifest prompt
├── creative_coordinator.md              Retired Phase 1 outline prompt
├── creative_writer_rep.md               Retired Phase 2 prose REP prompt
├── writing_guide.md                     Cross-cutting writing-style guide
│
├── shared/                              Legacy craft modules retained for compatibility
│   ├── world_grounding.md               Era / cultural / consistency-directive discipline
│   ├── controlled_vocabularies.md       Central enum reference (postures, eye-direction, etc.)
│   ├── cinematic_grammar.md             Shot grammar, eye-line, reaction, blocking, composition
│   ├── voice_craft.md                   Tone / pitch / accent / delivery_style craft
│   ├── wardrobe_craft.md                Period-aware wardrobe-stylist craft
│   └── physical_craft.md                Anatomy / hair / skin / build craft
│
└── stage2/                              Retired Stage-2 enrichment prompts
    ├── entity_rep_filler.md             Entity-REP must-fill writer
    ├── frame_position_rep_filler.md     Frame-Position-REP per-frame staging writer
    └── state_variant_rep_filler.md      State-Variant-REP visual-delta writer
```

## Loading model

All runtime text agents use `grok-latest` with structured JSON output. Agents
that naturally produce prose still receive a plain string at the Python call
site, but the xAI response is constrained by a strict JSON schema and carries
that string in a `text` field. Manifest-specific agents emit richer JSON
construction blocks; model-authored marker/DSL output is retired. The current
`creative_output/manifest.md` file is a deterministic compatibility projection
from validated JSON construction blocks, not the model-authored contract.

The active Phase 1 pipeline loads `manifest_hermetic_skeleton.md` for
the graph skeleton pass and `manifest_hermetic_frame.md` for per-beat
frame waves. The retired Stage-2 modules can still load
`stage2/<name>.md` and any `#include <shared/X.md>` craft files if a
compatibility path is explicitly used, but they are not the normal
runtime source of graph fields.

This means:
- **Editing `manifest_hermetic_skeleton.md` changes node and field
  declaration behavior.**
- **Editing `manifest_hermetic_frame.md` changes per-frame authored
  graph data.**
- **Editing `shared/` or `stage2/` affects only retired compatibility
  enrichment paths unless the active pipeline is intentionally changed.**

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
| parser canonical spelling or rejected retired fields | `run_pipeline.py` manifest gate + `pipeline/graph/parser/core.py` |
| prompt nodes used by asset/frame generation | `pipeline/graph/prompt_assembler/core.py` and prompt-node materialization in `pipeline/graph/parser/core.py` |
| retired Stage-2 enrichment behavior    | `stage2/<name>.md` only if compatibility enrichment is restored |

## Agent prompt-load tooling

The `_load_system_prompt()` helper in each Stage-2 module:
1. Reads the stage2 .md file from disk
2. Walks any `#include <shared/X.md>` lines
3. Inlines the shared content (preserving section headers)
4. Returns the assembled string for use as the LLM `system_prompt`

If a prompt file is missing on disk, the loader falls back to a
minimal hardcoded string and logs a warning — the pipeline never
hard-fails on a missing prompt, but the agent's quality drops
significantly without the craft layer.
