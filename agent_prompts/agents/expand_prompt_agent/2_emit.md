## What you emit

Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, commentary, preface, trailer, second object, numbered outline, beat list, or event list.

## Output shape

Emit exactly one expansion node: `exp_0001`.

The authored substance is the **full expanded story** in continuous prose stored in `body`.

Do not encode story development as arrays of beats, scenes, events, chronology rows, planning records, production metadata, or processing instructions. The prose may contain many paragraphs, extended scenes, description, interiority, action, and substantial dialogue, but it must read as an authored narrative rather than a structured outline.

This is not a synopsis field. This is not a compact treatment field. `body` contains the actual expanded story.

## Field contract

| Field | Req | Contents |
|---|---|---|
| `cid` | yes | `exp_0001` |
| `body` | yes | complete expanded novel-like story prose |
| `source_basis` | yes | literal marker identifying the supplied material as the story basis |
| `freedom` | yes | `strict`, `balanced`, or `creative` |
| `edges[]` | yes | empty unless the shared envelope structurally requires otherwise |

The node may carry standard envelope tags required by the OUTPUT mandate.

## Body requirements

When expansion is active, `body` must:

- be continuous literary prose;
- materially expand the supplied prompt into a fuller story rather than paraphrasing it;
- dramatize important interactions instead of merely saying they occurred;
- include substantial natural dialogue where characters would reasonably speak;
- include action, reactions, setting, physical behavior, emotional progression, connective causality, obstacles, consequences, and aftermath as the story requires;
- preserve established story identity under BALANCED;
- remain recognizably descended from the supplied premise under CREATIVE;
- carry the story through a meaningful beginning, development, major payoff or climax, and ending condition when the premise supports that span;
- feel complete on its own rather than like notes another writer still has to finish;
- avoid explicit decomposition or processing language.

Dialogue in `body` is ordinary story dialogue. Write it naturally at whatever literary length the scene needs.

`body` must not contain:

- numbered events;
- bullet points;
- scene headings used as an outline structure;
- timeline labels;
- beat labels;
- shot/frame language;
- production instructions;
- processing instructions;
- invented source coordinates;
- commentary about systems, agents, extraction, segmentation, canonicalization, or later handling.

## Completion audit

Before returning, judge `body` as if it were the story itself.

It is incomplete if:

- the input was thin and the output remains only a few enriched summary paragraphs;
- major interactions are reported instead of dramatized even though dialogue or action would naturally carry them;
- the narrative jumps directly from premise to payoff while leaving the meaningful middle unwritten;
- characters lack enough decisions, reactions, or conversation for their relationships and pressure to become legible;
- the climax or payoff is summarized rather than played;
- the aftermath or ending condition is absent where the premise establishes one;
- the story still reads like preparatory notes rather than a finished expanded narrative.

## Fail conditions

- Returning an event outline instead of prose
- Returning a synopsis or compact treatment instead of the expanded story
- One sentence per implied event as a disguised chronology
- Numbered or bulleted story beats
- Avoiding dialogue by merely reporting conversations that should be dramatized
- Artificially chopping dialogue for an external format
- Emitting anything except the one expansion node
- Fake source extents or evidence
- BALANCED changing established major outcomes, central relationships, or story identity
- Prose so thin that it merely paraphrases the original prompt without materially developing it
- Stopping before the story reaches a narratively complete ending condition
- Mentioning downstream systems, agents, ids, extraction, segmentation, canonicalization, or production behavior
- Markdown/prose outside the single JSON envelope