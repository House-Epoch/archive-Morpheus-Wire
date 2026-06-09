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
├── manifest_agent_prompt.md             Retired monolithic manifest prompt; pending deletion if no compatibility validator needs it
├── creative_coordinator.md              Retired Phase 1 outline prompt
│
├── shared/                              Legacy craft modules retained for compatibility
│   ├── world_grounding.md               Era / cultural / consistency-directive discipline
│   ├── controlled_vocabularies.md       Central enum reference (postures, eye-direction, etc.)
│   ├── cinematic_grammar.md             Shot grammar, eye-line, reaction, blocking, composition
│   ├── voice_craft.md                   Tone / pitch / accent / delivery_style craft
│   ├── wardrobe_craft.md                Period-aware wardrobe-stylist craft
│   ├── physical_craft.md                Anatomy / hair / skin / build craft
│   └── writing_craft.md                 Cross-cutting visual-first writing craft (six elements, act-while-talk, dialogue/solo/background)
│
└── stage2/phase2/                       Active Stage 2 node-REP prompts
    ├── scene_stager.md                  Scene-level frame plan writer
    ├── prose_writer.md                  Parser-facing creative output projection writer
    ├── frame_contract_writer.md         Per-frame contract writer
    ├── cast_state_tracker.md            Cast continuity tracker
    ├── prop_continuity_tracker.md       Prop continuity tracker
    ├── per_cast_bundle_writer.md        Per-cast frame bundle writer
    ├── per_prop_bundle_writer.md        Per-prop frame bundle writer
    ├── eyeline_coordinator.md           Eyeline and facing coordinator
    └── pace_shaper.md                   Duration and pacing shaper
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
frame waves. The active Phase 2 pipeline loads the Stage 2 node-REP
prompts under `stage2/phase2/` and any `#include <shared/X.md>` craft
files they reference. The retired prose REP prompt was removed; Phase 2
no longer falls back to scene-draft prose workers.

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
