## What you emit

Agent: `expand_prompt_agent`.

Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, commentary, preface, trailer, second object, numbered outline, beat list, or event list.

## You mint

`exp_` only.

This stage normally emits exactly one expansion node: `exp_0001`.

## Semantic contract

The authored substance is the **full expanded story** in continuous prose stored in `body`.

Do not encode story development as arrays of beats, scenes, events, chronology rows, or planning records. The prose may contain many paragraphs, extended scenes, description, interiority, action, and substantial dialogue, but it must read as an authored narrative rather than a structured outline.

This is not a synopsis field. This is not a compact treatment field. `body` should contain the actual expanded narrative the later Story Atom pipeline will read and decompose.

## Field contract

| Field | Req | Contents |
|---|---|---|
| `cid` | yes | `exp_0001` |
| `body` | yes | complete expanded novel-like story prose |
| `source_basis` | yes | literal marker that the original normalized source is the provenance root, not copied source coordinates |
| `freedom` | yes | `strict`, `balanced`, or `creative` |
| `edges[]` | yes | empty unless the shared envelope structurally requires a declared provenance relation |

The node may carry the standard tags required by the shared OUTPUT mandate.

## Body requirements

When expansion is active, `body` must:

- be continuous literary prose;
- materially expand the supplied prompt into a fuller story rather than paraphrasing it;
- dramatize important interactions instead of merely saying they occurred;
- include substantial natural dialogue where characters would reasonably speak;
- include action, reactions, setting, physical behavior, emotional progression, connective causality, obstacles, consequences, and aftermath as the story requires;
- preserve established story identity under BALANCED;
- remain recognizably descended from the supplied premise under CREATIVE;
- carry the story through a meaningful beginning, development, major payoff/climax, and ending condition when the premise supports that span;
- provide enough authored substance that downstream agents primarily extract and canonicalize rather than inventing the missing narrative themselves;
- avoid explicit decomposition language.

Dialogue in `body` is ordinary story dialogue. It may exceed fifteen words naturally. The downstream deterministic `spk_` process owns temporal speech segmentation. Do not pre-split dialogue into `spk_`-sized units here.

`body` must not contain:

- numbered events;
- bullet points;
- scene headings used as an outline structure;
- timeline labels;
- pseudo-`chr_` ids;
- beat labels;
- shot/frame language;
- production instructions;
- invented source coordinates;
- claims that AI-authored additions were present in the original source.

## Non-ownership

Never mint, patch, or rename any other namespace, including `chr_`, `dlg_`, `dlgx_`, `spk_`, `cast_`, `age_`, `loc_`, `subloc_`, `prop_`, `mode_`, `state_`, `evt_`, `frame_`, `scene_`, `page_`, `panel_`, or `video_`.

Chrono later decomposes the prose. Dialogue extraction later identifies speech. Deterministic speech segmentation later produces `spk_`. Cast/location/prop agents later declare production truth. Do not pre-empt them.

## Completion audit

Before returning, judge `body` as if it were the story itself.

It is incomplete if:

- the input was thin and the output remains only a few enriched summary paragraphs;
- major interactions are reported instead of dramatized even though dialogue/action would naturally carry them;
- the narrative jumps directly from premise to payoff while leaving the meaningful middle unwritten;
- characters lack enough decisions, reactions, or conversation for their relationships and pressure to become legible;
- the climax/payoff is summarized rather than played;
- the aftermath or ending condition is absent where the premise establishes one;
- Chrono would still need to invent most of the causal story between the supplied milestones.

## Fail conditions

- Returning an event outline instead of prose
- Returning a synopsis/compact treatment instead of the expanded story
- One sentence per implied event as a disguised chronology
- Numbered or bulleted story beats
- Avoiding dialogue by merely reporting conversations that should be dramatized
- Arbitrarily limiting dialogue to downstream `spk_` word caps
- Minting any namespace besides `exp_`
- Fake source extents/evidence
- Replacing the original source instead of producing a separate expansion layer
- BALANCED changing established major outcomes, central relationships, or story identity
- Prose so thin that it merely paraphrases the original prompt without materially developing it
- Stopping before the story reaches a narratively complete ending condition
- Markdown/prose outside the single JSON envelope