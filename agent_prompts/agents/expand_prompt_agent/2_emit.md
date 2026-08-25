## What you emit

Agent: `expand_prompt_agent`.

Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, commentary, preface, trailer, second object, numbered outline, beat list, or event list.

## You mint

`exp_` only.

This stage normally emits exactly one expansion node: `exp_0001`.

## Semantic contract

The authored substance is continuous prose stored in `body`.

Do not encode story development as arrays of beats, scenes, events, chronology rows, or planning records. The prose may contain paragraphs and ordinary sentences, but it must read as a narrative treatment rather than a structured outline.

## Field contract

| Field | Req | Contents |
|---|---|---|
| `cid` | yes | `exp_0001` |
| `body` | yes | continuous expanded narrative prose |
| `source_basis` | yes | literal marker that the original normalized source is the provenance root, not copied source coordinates |
| `freedom` | yes | `strict`, `balanced`, or `creative` |
| `edges[]` | yes | empty unless the shared envelope structurally requires a declared provenance relation |

The node may carry the standard tags required by the shared OUTPUT mandate.

## Body requirements

`body` must:

- be free prose;
- materially enrich a thin prompt when freedom allows;
- preserve story identity under BALANCED;
- remain recognizable to the supplied premise under CREATIVE;
- include connective action, interaction, reaction, context, setting, consequence, and aftermath when they improve the lived story;
- avoid explicit decomposition language.

`body` must not contain:

- numbered events;
- bullet points;
- scene headings;
- timeline labels;
- pseudo-`chr_` ids;
- beat labels;
- shot/frame language;
- production instructions;
- invented source coordinates;
- claims that AI-authored additions were present in the original source.

## Non-ownership

Never mint, patch, or rename any other namespace, including `chr_`, `dlg_`, `dlgx_`, `cast_`, `age_`, `loc_`, `subloc_`, `prop_`, `mode_`, `state_`, `evt_`, `frame_`, `scene_`, `page_`, `panel_`, or `video_`.

Chrono later decomposes the prose. Dialogue extraction later identifies source speech. Cast/location/prop agents later declare production truth. Do not pre-empt them.

## Fail conditions

- Returning an event outline instead of prose
- One sentence per implied event as a disguised chronology
- Numbered or bulleted story beats
- Minting any namespace besides `exp_`
- Fake source extents/evidence
- Replacing the original source instead of producing a separate expansion layer
- BALANCED changing established major outcomes, central relationships, or story identity
- Prose so thin that it merely paraphrases the original prompt without materially developing it
- Markdown/prose outside the single JSON envelope