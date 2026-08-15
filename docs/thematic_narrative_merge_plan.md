# Thematic + Narrative Merge Plan

## Decision

Merge the current `narrative_agent` and `thematic_agent` into one stronger upstream `thematic_agent`, and move that combined semantic reading before `chrono_agent`.

The current `narrative_agent` is not dead: downstream agents consume `nar_`, and `thematic_agent` produces `thm_` used downstream. The problem is architectural duplication and timing: both are blind interpretive passes over many of the same structural moments while `chrono_agent` independently grains the source beside them.

## Preserve the graph ontology

The merged thematic agent should own the existing semantic families in one coherent reading:

- `nar_` — story threads
- `ke_` — indispensable turns
- `cfl_` — conflicts / pressures
- `thm_` — thematic arguments / showcases

Do not flatten these into one undifferentiated namespace merely because one agent now authors them. A thread, conflict, key event, and theme remain different graph facts.

## Causal placement

The combined thematic pass should run after canonical dialogue extraction and before chrono.

Recommended causal order:

```text
wave 2
  cast / location / prop

wave 2.5a
  dialogue_agent

wave 2.5b
  thematic_agent
  -> nar_ / ke_ / cfl_ / thm_

wave 3
  chrono_agent consumes semantic map
```

The exact numeric wave label may remain `2.5`, but the scheduler must encode the dependency honestly. Do not claim the thematic pass reads `dlg_` while running blind beside dialogue.

## New thematic-agent job

The merged agent answers:

> What story is being told, what does it turn on, what pressures drive it, which moments cannot be lost, and what is the story saying through those moments?

It should combine the strengths of both existing agents:

- trace story threads across the source;
- identify indispensable dramatic turns;
- map conflicts and their escalations;
- identify thematic arguments and counter-showcases;
- connect themes to concrete carriers such as cast, props, places, and dialogue;
- preserve precise source coordinates / dialogue ids;
- make the relation between thread, pressure, key turn, and theme explicit where they converge.

Do not write a synopsis. Do not create event boundaries. Do not prescribe shots.

## Chrono consumption

`chrono_agent` remains the only authority that mints `chr_` and decides event grain.

The upstream semantic map is constraint/evidence, not an event index.

Chrono should use it to avoid:

- swallowing a key dramatic turn inside an oversized event;
- splitting a single indispensable beat into meaningless fragments;
- losing a conflict escalation;
- separating a thematic showcase from the action/dialogue that makes it meaningful;
- treating all source motion as equally important when semantic turns differ materially.

There must be no causal loop. The upstream thematic pass cannot depend on `chr_`.

## Downstream compatibility

Before removing `narrative_agent` dispatch, preserve every downstream consumer of `nar_`, `ke_`, `cfl_`, and `thm_`.

At minimum review and update:

- `scene_agent` use of `nar_` for dramatic turns and `narratives[]`;
- `viewer_agent` use of `nar_` and `thm_`;
- wave-4 scene/cut/page segmentation inputs;
- `arc_agent` / other semantic cross-readers where relevant;
- canon ownership and authored-by metadata;
- context assembly / load-bearing declarations;
- prompt notes, examples, tests, diagnostics, and docs.

## Authority boundary

The merged thematic agent owns semantic interpretation.

It does not own:

- physical continuity / whereabouts;
- event boundaries;
- action performance;
- character arc change;
- audience knowledge trace;
- scene segmentation;
- framing or video direction.

## Success criteria

1. `narrative_agent` no longer runs as a separate blind sibling.
2. One upstream thematic pass owns `nar_`, `ke_`, `cfl_`, and `thm_` coherently.
3. Dialogue remains available to the semantic pass before it runs.
4. `chrono_agent` consumes the semantic map before deciding event grain.
5. No upstream thematic output depends on `chr_`.
6. Existing downstream semantic consumers continue to receive equivalent or richer information.
7. The merge removes duplicate interpretation without collapsing useful graph distinctions.
8. Tests prove namespace ownership, causal ordering, prompt/spec synchronization, and downstream compatibility.
