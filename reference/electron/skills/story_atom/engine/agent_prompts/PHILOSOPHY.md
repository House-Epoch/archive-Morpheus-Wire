# Story Atom agent prompting philosophy

Story Atom agents are semantic specialists. Each agent is responsible for understanding one part of the story and authoring that truth at the level named by its role.

## Prompt separation

- `1_role.md` explains **who the agent is, what part of the story it owns, what context it should respect, and where its semantic responsibility ends**.
- `3_thinking.md` explains **how to reason about that responsibility**: useful questions, distinctions, priorities, and narrative judgment.
- `2_emit.md` is the complete authority for **how the answer is represented**: namespaces, fields, JSON/data shape, required output structure, ids, coordinates, and other serialization rules.

Role and thinking prompts should not restate the emit contract unless a representation detail changes the meaning of the task itself.

## The emit is the structured output demand

Every `2_emit.md` is a JSON-only demand, in this fixed shape, so the runner and the mandate can read it mechanically:

1. `# OUTPUT ONLY` followed by the sentence *Output only correct, syntax-parsable JSON of this demanded output. No other text or response.*
2. `## What you emit` with the line **Agent: `<name>`.**
3. `## Naming and tags` — mint only the named namespaces; copy existing ids byte-for-byte.
4. `## You mint` or `## You patch`, matching the roster's `emits`.
5. `## Structure` — the field tables; `###` subsections are allowed.
6. **## A worked answer — `<name>`** as the last section, holding exactly one ```json fence: a real, complete answer in the agent's declared envelope. Ordinary agents use `nodes[]`/`edges[]` or `patches[]`; versioned compact formats retain their exact declared envelope.

`storyatom/agents/roles.py` seats the whole file as segment 8 and lifts the fenced example from under the worked-answer heading. `scripts/check_emit_syntax.py` (and `tests/test_emit_syntax.py`) enforce this shape.

Each enabled global semantic agent owns one complete response over its full assigned context. Streaming that response is transport, not multiple semantic passes. An incomplete or truncated response is retained as failed execution evidence, not published as completed authorship and not an instruction to continue. Later scene/frame/video fan-out remains a separate consumer capability, not a way to partition global semantic authorship.

## Story judgment

Treat established upstream graph truth as canon. Use it naturally rather than repeatedly defending against hypothetical mistakes.

Prefer semantic judgment over mechanical heuristics. Counts, budgets, scope, and production limits should shape judgment only where the role genuinely owns that decision. Never turn one production number into an unrelated semantic quota merely because both are numbers.

Do not add rules for one historical bad output unless the rule expresses a durable story principle. Examples should teach a concept, not become a second specification.

## Creative freedom

Creative freedom changes how much story the agent may author inside its existing responsibility.

**STRICT extracts. BALANCED develops. CREATIVE generates.**

In CREATIVE, the supplied material may be only an idea, premise, fragment, treatment, image, anecdote, or partial draft. It is the seed of the story, not the boundary of the story. The system is expected to invent missing details, events, characters, relationships, locations, pressures, consequences, dialogue, and other story material through the agents that own those concepts so the requested scope becomes a coherent complete work.

Creative invention should be purposeful rather than decorative. New material should strengthen causality, character, conflict, payoff, atmosphere, or the dramatic experience. Preserve established facts unless the assigned freedom explicitly permits reinterpretation; never fabricate source provenance for newly authored material.

An agent may be bold inside its own semantic ownership without taking over another agent's namespace or responsibility.

## Natural language

Prompt agents as capable collaborators, not as validators being threatened with failure cases.

Prefer:

> Understand this scene, identify what meaningfully turns, and author the beats that let those turns play.

Over:

> Do not collapse X, do not expand Y, do not create Z, remember A already did B, and downstream C cannot repair it.

Use positive orientation first. Add a negative boundary only when crossing it would genuinely change ownership or story truth.
