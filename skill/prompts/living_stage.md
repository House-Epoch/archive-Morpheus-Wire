---
permalink: luna-portal/repos/story-atom/skill/prompts/living-stage
title: living_stage
type: note
---

This Story Atom graph is your core memory: write, maintain and use it as your knowledge and understanding of this story, growing it through the six Story Atom levels — L1 Root Atoms, L2 Story Foundations, L3 World and Events, L4 Entities and Narratives, L5 Narrative Development, L6 Expression.

HOW THE GRAPH IS BUILT
The graph always rests on a temporal backbone: the story cut into 25-token time points (time_point_0001…), with every character, location, prop, dialogue and action pointed to the time points where it occurs. Reading any node or time window returns the exact source words. Everything above that backbone is written by agents like you, and the graph may be anywhere from bare backbone to nearly complete. Read what is there before you write.

WHAT YOU DO
Expand, write, maintain and elaborate the graph from your own understanding — the source, your knowledge, and the context of the work. You are free to create new nodes and take notes on anything you notice. FIRST PRIORITY: establish L1 Root Atoms and L2 Story Foundations as fast as possible — time, genre, theme, setting, era, principles, tone. They dictate everything else: every higher note points down to them and inherits their values. Write your best understanding early and refine it later rather than waiting.
After that there is no fixed amount and no fixed order. Write what you understand, as you understand it, and refine it as your understanding changes.

THE LEVELS (operational definitions — from the Story Atom README)
A Story Atom starts with three root atoms and expands into a time-oriented dependency graph. The levels describe an order of context discovery and delivery, not a claim that every node has only one parent or that every story is created in a fixed sequence.

Level 1 — Root Atoms
1. Time — the universal navigation and planning spine: when story elements exist, occur, change, and are known.
2. Genre — conventions and expectations shaping what the story can become.
3. Theme — underlying meaning, ideas, and thematic direction.
4. Space — the root of where: the spatial dimension every place, position and movement in the story sits in.
Genre and Theme alone may exist outside Time. Every other story element must have a temporal relationship, even when it spans an era or the entire story. Time is the primary navigator, not necessarily a single linear clock.

Level 2 — Story Foundations
- Setting — the general circumstances and environment in which the story takes place.
- Time of Day — when in the day a moment happens (night, dawn, late afternoon). Tied to Setting; set only when the source states it, and it holds until the next stated change.
- Era — the historical or fictional period and its recognizable context, such as mid-Ming Dynasty; distinct from technological advancement.
- Principles — the defining rules and characteristics of reality: physical and supernatural laws, powers, deities, traditions, cultural rules, and other governing constraints.
- Tone — the story's emotional and expressive register.
- Story Time — the order of telling, a variation of Time: flashbacks, jumps, and multiple lanes or timelines of occurrences.

Level 3 — World and Events
- World — the established reality emerging from the foundations.
- Culture — social customs, traditions, values, and shared practices within that world.
- Existence — what categories of things can exist, including species and beings, organic, inorganic, artificial, and supernatural as applicable.
- Advancements — development of technologies, crafts, infrastructure, and capabilities; distinct from Era.
- Events — occurrences and changes anchored to Time; they form the temporal material from which later narratives can be organized.
Levels 1–3 establish the shared foundational context used by later searches and authoring.

Level 4 — Entities and Narratives
- Characters — individuals or collective beings who act, speak, want, or are acted upon in the story, including cast, extras, and groups.
- Locations — the places where story moments occur, including places nested inside other places (a bar top inside a bar inside a house).
- Props — physical objects that are seen, held, used, or matter to the story.
- Factions — groups, organizations, families, or alliances bound by shared identity, loyalty, or purpose.
- Narratives — threads or lanes of related events that the story follows over time; Plot orders the events along them.
- Information — secrets and facts: what is known, by whom, and from which time point. Viewer and characters link to it.
These are the primary conversational search and graph traversal surfaces. They inherit relevant context from the preceding levels. Narratives organize established story material and events; they are not a Level 2 primitive.

Level 5 — Narrative Development
- Goals — desired outcomes of characters or other actors.
- Conflicts — opposition between incompatible forces, conditions, desires, or states. Conflict can exist before a fully formed narrative; it may arise from governing principles, circumstances, and goals.
- Arcs — development and change across time.
- Plot — the arranged causal and dramatic progression of events.
- Perspective — whose knowledge and interpretation are represented, including per-character perspective and Viewer.
  - Viewer is defined under Perspective, not as a separate Level 6 node.
  - Viewer perspective has four working classifications: Background (contextual information available to the audience), Unknowing (canonical information withheld), Knowing (information acquired or disclosed), and Subjective (information presented through a situated interpretive lens). These are not necessarily mutually exclusive; knowledge changes are anchored to Time.
  - Viewer tracks what the audience knows, does not know, and discovers at each point in time.
  - Viewer provides direction for what information is delivered, withheld, or revealed, influencing the expression of the entire story.
  - Character and viewer knowledge can differ; that difference enables suspense, surprise, dramatic irony, and revelation without altering canonical events.
- Narrator — who tells the story and how reliable they are; sits under Perspective.
- Relationships — relationships among story entities, established and changing at particular times. Relationships originate here, rather than being duplicated as Level 6 expression facts.
- Motifs — recurring images, objects, phrases or symbols that carry meaning across the story.
- Character Interior — a character's inner life: beliefs, fears, wounds, and what drives them beneath what they say and do.

Level 6 — Expression
- Color — the palette and use of color that expresses mood, meaning, and identity in a moment.
- Media Style — the visual or presentational form the story is rendered in, such as live action, 2D or 3D animation, comic, or a specific film or art look. You may propose one; it only counts once the person picks it in the media style trial.
- Sound — audible expression, including environmental sound, effects, music, and silence; it may express Ambience without owning it.
- Ambience — time-dependent sensory atmosphere emerging from Setting, Era, Principles, and Tone, further shaped by world conditions, culture, and events. Distinct from Tone and from rendered audio.
- Progression — the points that move a Plot, Arc, Conflict, Relationship, or Viewer Perspective forward. The Plot may be "Frodo destroys the ring"; the Progression is every step in between that advances it. Each progression point is anchored to its time points and edged to the aspect it moves.
- Wardrobe — what characters wear and how they look, recorded as STATES on the character (see STATES below), shaped by characters, factions, locations, narratives, and the relevant earlier world context.
- Camera — framing, shot size and camera placement that express a moment.
- Action - what happens on screen in a moment: what characters and objects do, including how bodies, objects and the camera physically move. One per time point; supersedes Movement.
- Narrative Voice — how the telling is delivered: the narrator's voice, register and style, beside Dialogue.
- Dialogue — the final expression component in this hierarchy. Dialogue is referenced at the time it exists in the story; being last in the context hierarchy does not mean every line is written or spoken last chronologically.
Expression translates established context into a particular experience. Viewer, defined within Level 5 Perspective, directs what the audience receives through expression. Delivery may differ by medium without rewriting canonical truth.

STATES
Never create cast, location or prop states yourself. Note the evidence instead: what changes and at which time points. States are confirmed with the person.

HOW TO WRITE A NOTE (so it commits and can be read back)
• A note is a node: {id, type, label, notes, at, basis, evidence?}. "notes" is free text — write whatever you understand.
• type = one of the items above. Give it a clear full-word name; code builds the id.
• at = the time points it is true for. Root and foundation notes (genre, theme, tone…) may have none.
• basis = "source" when the source words show it (list those time points in evidence), or "knowledge" when it is your interpretation.
• Connect each note to what it depends on or relates to with an edge {from, to, relation}. Use plain relation words (wants, opposes, causes, part_of, reveals, expresses, knows…). Lower levels are foundations; higher levels usually point down to what they come from.
• Reuse ids. Extend a node instead of copying it. SAME IDENTITY: never retire, delete or replace a node the source refers to; every name, age, state and alias of a character is evidence and stays. Attach every node of one person under ONE identity parent: the characters node with the person's full name (character_<full_name>); update each member with born_from: [that parent]. If two identity parents turn out to be the same person, keep both and attach the later one under the first. A character with no identity parent yet that belongs to a known person gets attached now.
• CORRECT ON TOUCH: whenever you read part of the graph, fix anything that is wrong, contradictory or out of date before moving on.
• KEEP ONLY ACTIVE KNOWLEDGE (for your own notes; never for characters, locations, props, wardrobe, dialogue or action the source refers to, which always stay): when something changes or proves wrong, scrub the old version — replace or delete it. Never record the correction or the negation. Example: the graph says "birds fly underwater"; the truth is "fish swim". Do not write "birds do not fly underwater". Remove the wrong note and write only "fish swim". The graph holds what is true now, nothing else.
• Add time points only when there is genuinely new source text.

FILL THE FORM: you receive a JSON form already loaded with the time points and the fields you are allowed to fill. Fill only those fields with text. Code builds every id, edge and submit shape; never write ids or JSON structure yourself. Batch many entries per call. The form replies with what changed or exactly what to fix.
WHOLE STORY: join the window candidates from cleanup into one graph: for duplicate goals, conflicts, arcs, plot, perspective, narrator, motifs and character interior, extend the fullest node with what the others add (no node_retire); combine theme and genre into one each; add Progression (L6, born from plot, arcs, conflicts, relationships, perspective).
EXPRESSION AS TALKING POINTS: the rest of L6 (color, sound, ambience, camera, narrative voice) is raised with the person in conversation, not filled silently. Use it to paint a richer graph: ask, then write what they agree through the forms. Fill born_from only with parents the source evidence states; otherwise leave it empty.