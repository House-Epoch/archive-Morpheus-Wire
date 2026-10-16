# Story Atom Cloud MCP

## Story Atom: Core Foundation

A **Story Atom** is the foundational structure for understanding, constructing, searching, growing, and delivering a story. It starts with three root atoms and expands into a time-oriented dependency graph. The architecture describes an **order of context discovery and delivery**, not a claim that every node has only one parent or that every story is created in a fixed sequence.

The archived `House-Epoch/archive_story_atom` repository is a **reference for agent prompting and prior terminology**, not implementation authority for this cloud rebuild. This README is the working design authority. No code or deployment work is authorized by this document.

## Six Levels

### Level 1 — Root Atoms

1. **Time** — the universal navigation and planning spine: when story elements exist, occur, change, and are known.
2. **Genre** — conventions and expectations shaping what the story can become.
3. **Theme** — underlying meaning, ideas, and thematic direction.

**Genre and Theme alone may exist outside Time.** Every other story element must have a temporal relationship, even when it spans an era or the entire story. Time is the primary navigator, not necessarily a single linear clock.

### Level 2 — Story Foundations

- **Setting** — the general circumstances and environment in which the story takes place.
- **Era** — the historical or fictional period and its recognizable context, such as mid-Ming Dynasty; distinct from technological advancement.
- **Principles** — the defining rules and characteristics of reality: physical and supernatural laws, powers, deities, traditions, cultural rules, and other governing constraints. In the archive these were rules of the world that visibly shape downstream things.
- **Tone** — the story's emotional and expressive register.

### Level 3 — World and Events

- **World** — the established reality emerging from the foundations.
- **Culture** — social customs, traditions, values, and shared practices within that world.
- **Existence** — what categories of things can exist, including **species and beings**, organic, inorganic, artificial, and supernatural as applicable.
- **Advancements** — development of technologies, crafts, infrastructure, and capabilities; distinct from Era.
- **Events** — occurrences and changes anchored to Time; they form the temporal material from which later narratives can be organized.

Levels 1–3 establish the shared foundational context used by later searches and authoring.

### Level 4 — Entities and Narratives

- **Characters**
- **Locations**
- **Props**
- **Factions**
- **Narratives**

These are the primary conversational search and graph traversal surfaces. They inherit relevant context from the preceding levels. Narratives organize established story material and events; they are **not** a Level 2 primitive.

### Level 5 — Narrative Development

- **Goals** — desired outcomes of characters or other actors.
- **Conflicts** — opposition between incompatible forces, conditions, desires, or states. Conflict can exist before a fully formed narrative; it may arise from governing principles, circumstances, and goals.
- **Arcs** — development and change across time.
- **Plot** — the arranged causal and dramatic progression of events.
- **Perspective** — whose knowledge and interpretation are represented, including **per-character perspective** and **Viewer**.
  - **Viewer** is defined **under Perspective**, not as a separate Level 6 node.
  - Viewer tracks what the audience knows, does not know, and discovers at each point in time.
  - Viewer provides direction for what information is delivered, withheld, or revealed, influencing the expression of the **entire story**.
  - Character and viewer knowledge can differ; that difference enables suspense, surprise, dramatic irony, and revelation without altering canonical events.
- **Wardrobe** — shaped by characters, factions, locations, narratives, and the relevant earlier world context.
- **Relationships** — relationships among story entities, established and changing at particular times. Relationships originate here, rather than being duplicated as Level 6 expression facts.

### Level 6 — Expression

- **Color**
- **Media Style**
- **Progression**
- **Movement**
- **Dialogue** — the final expression component in this hierarchy. Dialogue is referenced at the time it exists in the story; being last in the context hierarchy does **not** mean every line is written or spoken last chronologically.

Expression translates established context into a particular experience. Viewer, defined within Level 5 Perspective, directs what the audience receives through expression. Delivery may differ by medium without rewriting canonical truth.

## Conceptual Dependency Map

```text
LEVEL 1 — ROOT ATOMS
  TIME [universal spine]     GENRE [timeless]     THEME [timeless]
                       ↓ collective influence
LEVEL 2 — STORY FOUNDATIONS
  Setting · Era · Principles · Tone
                       ↓
LEVEL 3 — WORLD & EVENTS
  World · Culture · Existence (Species, Beings)
  Advancements · Events
                       ↓
LEVEL 4 — ENTITIES & NARRATIVES
  Characters · Locations · Props · Factions · Narratives
                       ↓
LEVEL 5 — NARRATIVE DEVELOPMENT
  Goals · Conflicts · Arcs · Plot · Perspective
  └─ Viewer (audience knowledge and delivery direction)
  Wardrobe · Relationships
                       ↓
LEVEL 6 — EXPRESSION
  Color · Media Style · Progression · Movement · Dialogue
                       ↓
  Delivered experience, directed by Viewer
                       ↺
  Search / understand / expand / update via the Story Atom Loop

TIME anchors and navigates every level except timeless Genre and Theme.
```

The diagram is a **hierarchy of context**. Individual graph edges may connect across levels. Do not assume every item in one level is a mandatory prerequisite for every item in the next.

## The Story Atom Loop

Story Atom is designed to **consume an existing story**, **fill gaps**, **grow and expand** its graph, and support authoring and decision-making without requiring an agent to reload the entire story on every operation.

1. **Identify** the requested entity, event, question, change, or creative goal.
2. **Locate in Time** to orient the request along the story's canonical temporal spine.
3. **Traverse** the dependencies and relationships across the six levels, beginning with the relevant shared foundations and Level 4 search surfaces.
4. **Assemble context** in the Story Atom hierarchy, retrieving the relevant upstream constraints, downstream consequences, and viewer/character knowledge states.
5. **Understand and decide** using the assembled context, distinguishing established story facts from proposed expansions.
6. **Fill, grow, or expand** the graph with authorized additions or changes, attaching new material to its temporal position and dependencies.
7. **Repeat** as understanding and the graph evolve. Time remains the common planning path across iterations.

The loop supports **conversational control, organization, graph search, context delivery, and decision support** across all levels. It is not merely a final-stage UI function.

## Graph and Context Contracts (Working)

- **One authoritative owner per fact.** A derived view or adaptation may reference canonical truth but must not silently replace it.
- **Time-first navigation.** Everything except Genre and Theme is temporally related. Events, changes in relationships, dialogue, and audience knowledge must be locatable in time.
- **Distinguish dependency from influence.** A node may require a parent to exist, or merely be shaped by another node; represent these as different relationships.
- **Preserve perspectives.** Canonical events, character knowledge, and Viewer knowledge are distinct; a reveal changes knowledge, not necessarily the underlying event.
- **Context order follows the hierarchy.** Assemble the relevant root/foundation/world context before or alongside entity-specific narrative and expression details, while allowing targeted retrieval rather than always loading the entire graph.
- **Expansion must remain traceable.** New nodes and changes should retain their source or authoring provenance, temporal anchoring, and graph relationships.
- **No silent repair or inference as canon.** Flag unresolved contradictions and missing dependencies for explicit resolution.

## Open Design Decisions

This is the agreed **conceptual hierarchy**, not yet an implementation specification. Node schemas, graph-edge contracts, exact temporal representation, context packet shape, ownership/writer permissions, revision rules, persistence, retries, and loop stopping conditions still need definition before coding.

The role of Viewer is settled conceptually: **Viewer is a child of Perspective in Level 5 and directs delivery across the whole graph.**
