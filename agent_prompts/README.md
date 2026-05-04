# Agent Prompts — Index

This directory holds the system-prompt and craft-rule files every
pipeline agent loads at runtime. Phase 1 / Phase 2 / Stage-2 REP
agents do NOT carry their prompts inline as Python string constants
anymore — they read from these markdown files at process start, so
prompt iteration is decoupled from code deploys.

## Layout

```
agent_prompts/
├── README.md                            (this file)
├── creative_coordinator.md              Phase 1 architect prompt
├── creative_writer_rep.md               Phase 2 prose REP writer prompt
├── writing_guide.md                     Cross-cutting writing-style guide
│
├── shared/                              Craft modules referenced by every Stage-2 writer
│   ├── world_grounding.md               Era / cultural / consistency-directive discipline
│   ├── controlled_vocabularies.md       Central enum reference (postures, eye-direction, etc.)
│   ├── cinematic_grammar.md             Shot grammar, eye-line, reaction, blocking, composition
│   ├── voice_craft.md                   Tone / pitch / accent / delivery_style craft
│   ├── wardrobe_craft.md                Period-aware wardrobe-stylist craft
│   └── physical_craft.md                Anatomy / hair / skin / build craft
│
└── stage2/                              Stage-2 REP agent system prompts
    ├── entity_rep_filler.md             Entity-REP must-fill writer
    ├── frame_position_rep_filler.md     Frame-Position-REP per-frame staging writer
    └── state_variant_rep_filler.md      State-Variant-REP visual-delta writer
```

## Loading model

Each Stage-2 module loads its prompt from `stage2/<name>.md` at
process start, then concatenates relevant `shared/<craft>.md` files
that the prompt references. The Python loader walks
`#include <shared/X.md>` directives and inlines them, producing the
final system_prompt the LLM sees.

This means:
- **Editing a craft file in `shared/` updates every agent that
  includes it.** Iterate on craft once, every writer benefits.
- **Editing a stage2 prompt updates only that writer.**
- **Adding a new craft file** = add it to `shared/`, reference it
  with `#include shared/<name>.md` in the relevant stage2 file,
  next process restart picks it up.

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
| how every writer handles era/cultural  | `shared/world_grounding.md`            |
| a controlled vocab gained a new value  | `shared/controlled_vocabularies.md` + the schema/keeper code |
| how shots / blocking / eye-line should compose | `shared/cinematic_grammar.md`   |
| how voice should be filled             | `shared/voice_craft.md`               |
| how wardrobe should be filled          | `shared/wardrobe_craft.md`            |
| how physical features should be filled | `shared/physical_craft.md`            |
| Entity-REP behavior overall            | `stage2/entity_rep_filler.md`         |
| Frame-Position-REP behavior overall    | `stage2/frame_position_rep_filler.md` |
| State-Variant-REP behavior overall     | `stage2/state_variant_rep_filler.md`  |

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
