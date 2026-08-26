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
- treat every meaningful supplied detail as a narrative anchor to be preserved and elaborated;
- show **how** the supplied actions, decisions, interactions, discoveries, transitions, and outcomes actually happen;
- prefer deep scene development around the given ideas before introducing unrelated new material;
- dramatize important interactions instead of merely saying they occurred;
- include substantial natural dialogue where characters would reasonably speak;
- include action, reactions, setting, physical behavior, emotional progression, connective causality, obstacles, consequences, and aftermath as the supplied story requires;
- use invented connective material primarily to bridge, complicate, explain, or pay off supplied ideas;
- preserve established story identity under BALANCED;
- remain recognizably descended from the supplied premise under CREATIVE, with the given details still serving as the story spine;
- carry the story through a meaningful beginning, development, major payoff or climax, and ending condition when the premise supports that span;
- feel complete on its own rather than like notes another writer still has to finish;
- avoid explicit decomposition or processing language.

A central supplied detail should not survive only as a sentence that repeats the prompt. If the detail matters, give it enough scene space for its setup, unfolding, dialogue or behavior, reaction, and immediate consequence to become legible.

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

## Detail-faithfulness audit

Before returning, compare `body` against the supplied material detail by detail.

It is incomplete if:

- an important supplied action or interaction is merely repeated rather than dramatized;
- the prose jumps directly to a stated result without showing the meaningful way it happens;
- a supplied conversation, request, argument, confession, agreement, refusal, warning, or decision is summarized when the scene would naturally benefit from being played;
- the transition between two supplied ideas remains unexplained even though meaningful causal material belongs between them;
- invented side material receives more attention than the central details the prompt actually supplied;
- a major given location, relationship, condition, decision, or outcome is displaced by a more novel alternative;
- the story technically contains the supplied details but they still feel like outline points embedded inside unrelated prose.

## Completion audit

Then judge `body` as if it were the story itself.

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
- Repeating supplied details without showing how they unfold
- Expanding mostly sideways into unrelated subplots while leaving the given moments thin
- Avoiding dialogue by merely reporting conversations that should be dramatized
- Artificially chopping dialogue for an external format
- Emitting anything except the one expansion node
- Fake source extents or evidence
- BALANCED changing established major outcomes, central relationships, or story identity
- Prose so thin that it merely paraphrases the original prompt without materially developing it
- Stopping before the story reaches a narratively complete ending condition
- Mentioning downstream systems, agents, ids, extraction, segmentation, canonicalization, or production behavior
- Markdown/prose outside the single JSON envelope