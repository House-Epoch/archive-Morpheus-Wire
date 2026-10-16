# Story Atom Cloud MCP

## Story Atom: Core Foundation

A **Story Atom** is a foundational story primitive: a concept from which dependent story structures can be derived. Story Atom models a story as a graph of typed relationships, growing outward in dependency layers rather than as an arbitrary list of entities.

### Level 1: Root primitives (confirmed, ordered)

1. **Time** — when things exist, happen, and change. Time provides a reference for story elements and their changes.
2. **Genre** — conventions and expectations shaping the story.
3. **Theme** — the underlying ideas and meanings.

These three roots influence the foundations that follow. Their ordering does not, by itself, establish that Genre depends on Time or Theme depends on Genre.

### Level 2: Emergent foundations (confirmed)

- **Setting** — the world and circumstances in which the story occurs.
- **Principles** — rules and defining characteristics of the story's reality, including physical or supernatural rules, technological capabilities, traditions, and cultures. These rules have consequences for downstream entities and events.
- **Tone** — the emotional and expressive character of the story.
- **Narrative** — the unfolding organization of story material. Its exact placement and prerequisites remain under discussion; do not assume it is independent of conflict.

The archived Story Atom project is a reference for agent prompting and terminology, not implementation authority for this rebuild.

### Conflict and narrative (working definitions)

**Conflict** is opposition between incompatible forces, conditions, desires, or states. A conflict does not require an already formed narrative; a narrative may develop from conflict. Conflict requires something to be opposed, which may arise from setting or principles, and potentially a character or other actor's goal. The exact dependency layer for Conflict is **unresolved**, not confirmed as Level 2.

**Narrative** organizes story material into a progression, potentially involving a problem, journey, and conflict. Its relationship to Conflict remains open for refinement.

Example:
- Principle: sunlight kills vampires.
- Setting: a city with twenty-hour daylight.
- Conflict: a vampire's survival is threatened by the environment.
- Narrative: the vampire attempts to escape before sunrise.

### Dependency graph (conceptual)

```text
LEVEL 1: ROOTS
      TIME       GENRE       THEME
         \         |         /
          \        |        /
LEVEL 2: EMERGENT FOUNDATIONS
  SETTING   PRINCIPLES   TONE   NARRATIVE*
                  |
        downstream relationships
                  |
        entities, goals, events,
        opposition, progression
```

* Narrative's exact dependencies and level remain subject to revision. Diagram lines represent collective influence, not a claim that every root is a required parent of every node.

### Graph design rules (working)

- Distinguish **depends on / requires to exist** from **influences / shapes expression**. Influence alone is not proof of an existential dependency.
- Build outward from the roots, adding layers only when their prerequisites can be articulated.
- Preserve a single canonical owner for each fact and avoid redundant copies of story truth.
- After the core foundation, the story may develop through repeated cycles or **loops**. The exact loop mechanism, state transitions, and termination conditions are not yet defined.
- Keep the cloud MCP service lightweight. Define interfaces, agent roles, and persistence only after the story graph's conceptual contracts are settled.

## Status

This README is a living architecture note. Confirmed decisions are distinguished from working definitions and unresolved design questions. No implementation is specified or authorized by this document.
