# Ripple Effect Protocol

This project uses the REP definition from `$MORPHEUS_DOCS_ROOT/REP.pdf`.

## Definition

Ripple Effect Protocol is a coordination layer for agent populations. It is not just agent-to-agent messaging. REP agents share decisions plus lightweight sensitivities: signals describing how their decision would change if relevant conditions changed.

The protocol separates responsibilities:

- Agents think: each agent uses its own reasoning or policy to choose a local decision and produce sensitivities.
- Protocols coordinate: REP exchanges, aggregates, and optionally converges those sensitivities into coordination state.

This matters for Morpheus because multiple LLM passes can otherwise behave like isolated agents: each pass may be locally reasonable while the group drifts, loops, duplicates work, or fails to converge.

## REP Round Model

The practical loop is:

```text
receive neighbor decisions and sensitivities
generate local decision and sensitivity
aggregate neighbor sensitivities into local coordination state
optionally apply consensus
broadcast updated decision and sensitivity
```

REP can aggregate numeric or textual sensitivities. For Morpheus, textual sensitivity is the important form: agents should report what would change their output, what constraints are tight, what assumptions they are relying on, and what downstream surfaces are affected.

## Morpheus Interpretation

Use REP as the coordination definition for local multi-agent/A2A or multi-pass structured work:

- Decision: the concrete output an agent proposes.
- Sensitivity: the conditions that would make that output change.
- Coordination variables: shared project constraints such as canonical schema, frame budget, dialogue policy, prompt-node contracts, media availability, phase status, and validation failures.
- Aggregation: synthesizing sensitivities across agents or passes before changing architecture.
- Consensus: the final chosen plan when multiple outputs must converge.

## Required Agent Behavior

Agents working on Morpheus must include sensitivity information when coordinating substantial work:

- What node or phase owns the data?
- What upstream delimiter or graph field is the source of truth?
- What downstream prompt, manifest, UI, or generation behavior changes?
- What validation proves convergence?
- What would make the conclusion wrong?

Do not treat free-form chat between agents as REP. REP requires structured coordination signals, not only decisions or summaries.

## REP And The Rebuild

The rebuild architecture uses REP to prevent architectural drift:

- Parser work reports delimiter-contract sensitivities.
- Prompt work reports node-field and generation-output sensitivities.
- Validator work reports blocking conditions and repairable drift.
- UI/manifest work reports surfaces that might disagree with graph truth.

When outputs disagree, the canonical graph node wins unless the redesign document explicitly says another node owns that behavior.
