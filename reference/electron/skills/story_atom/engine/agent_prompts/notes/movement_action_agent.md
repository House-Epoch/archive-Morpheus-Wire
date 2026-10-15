---
aliases: [movement action agent, movement_action_agent, performance layer]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.5]
wave: 3.5
kind: compose
namespace: mov_
model: grok-4.3
---
# movement_action_agent

Movement is the event-local physical-performance layer.

Final causal position:

```text
CHRONO -> ARC (execution stage 3.4) -> MOVEMENT 3.5
```

Choreography has already established story-space before Chrono. Arc has already established active character continuity after Chrono. Movement consumes both and authors how the current `chr_` is physically performed.

## Ownership boundary

- **Choreography:** where bodies are and how continuity got them there.
- **Arc:** who a featured character is through this stretch.
- **Movement:** how this indexed event is physically executed now.

Movement owns acting/action, meaningful reactions, contact, handling, event-local body/environment interaction, dialogue performance and anticipation/execution/aftermath. It does not repair travel, invent destinations, rewrite Arc, create events, or prescribe camera/blocking.

`mov_` remains owner-scoped to the canonical `chr_` it expands. It is direct grounding for Frame, Panel, SFX and terminal Video.

Runtime only validates ordering, ids, ownership and graph integrity. It never chooses the performance.
