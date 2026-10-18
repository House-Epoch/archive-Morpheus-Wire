---
name: story-atom
description: Build a Story Atom graph from time-point-marked source by filling server-issued forms through the Story Atom MCP. Use whenever the user asks to graph, atomize, or analyze a story, script, or approved conversation text.
---

# Story Atom skill

You fill out forms. The Story Atom MCP server holds all state, schedules the work, and joins your answers into the graph. You never hold the graph in your head.

## The loop

1. Call `story_atom_start` with the source path (or `story_atom_next` to resume). It returns one job: the form to fill, the time points (each `[T_n] text`), and any graph slice you need.
2. Fill the form exactly as described below. Return JSON only.
3. Call `story_atom_submit` with your answer. The server validates it, stores it, and returns the next job.
4. Repeat until the server returns `{ "done": true }`. Never stop early, never skip a job, never read files outside these tools.

If the server rejects an answer, it says why. Fix that one thing and resubmit.

## Universal rules

- **Point, don't describe.** Every find names the thing and the time point(s) where you saw it. The server builds ranges and edges.
- **Source only.** Use only what is in the time points you were given. No outside knowledge, no guesses about later text.
- **Label each point by its own text.** Neighbouring points overlap; that is fine. Report what each point contains.
- **Empty is a valid answer.** If a node type is absent at a point, leave its list empty.
- **Never copy dialogue.** Dialogue is a speaker plus start and end time points.
- **Names as written.** Keep titles attached ("Officer Reed"). One multi-word name is one find. Use the roster the server gives you to reuse existing names; add new ones freely.

## Canonical names

- One thing, one id. Ids are lowercase snake case with a type prefix: `chr_` person, `loc_` place, `prop_` object, `fac_` group.
- Use the fullest name the source gives: `chr_evan_mercer`, `loc_second_chance_records`, `chr_officer_reed`.
- Every other spelling ("EVAN", "Mercer", "Mr. Mercer") is an alias of that id, never a new id.
- If two people share a name, add a word from the source: `chr_rosa_neighbor`.
- Once an id exists in CANON, always use it exactly.

## Windows and passes

Source arrives in windows of about 1000 words, marked `[T_n]` every 25 words.
- Pass 1 (`P1_point`): fill Form 1 for each window, names as written.
- Pass 2 (`P2_canon`): the server returns the canon built so far plus the same window. Fill Form 1 again using canonical ids, merge aliases, add anything missed, fix anything wrong.

## Form 1 — Point form (Job 1, fast scaffold)

One read per batch. For every time point in the batch, return:

```json
{ "T_0012": {
  "characters":        [{ "name": "Julie" }],
  "locations":         [{ "name": "Second Chance Records" }],
  "props":             [{ "name": "the ledger", "holder": "Ben" }],
  "dialogue":          [{ "speaker": "Evan", "start": "T_0012", "end": "T_0013" }],
  "sound":             [{ "cue": "glass shatters" }],
  "movement":          [{ "actors": ["Milo"], "action": "runs out the back" }],
  "ambience":          [{ "time_of_day": "night", "mood": "rain, neon" }],
  "wardrobe":          [{ "character": "Julie", "state": "hospital gown" }],
  "camera":            [{ "shot": "CU", "subject": "Evan" }],
  "character_interior":[{ "character": "Ben", "state": "guilty, hiding it" }],
  "information":       [{ "fact": "Ben knows about the debt", "known_by": ["Ben"] }],
  "story_time":        [{ "lane": "flashback" }],
  "events":            [{ "event": "the fire at the bar" }]
} }
```

Short phrases only, taken from the text. `camera` only when the source states framing (scripts). `story_time` only on a jump (flashback, flash-forward, parallel cut).

## Form 2 — Links form (Job 2, per thread)

The server sends one subject (a character, place, prop, or thread) with every time point it touches and the matching text. Return the connective nodes for that subject, each citing time points:
`relationships`, `goals`, `conflicts`, `arcs`, `plot`, `factions`, `narratives`, `motifs`, `perspective`.
Fields follow the payload contracts in `story-atom-seed-specification-v2.md`.

## Form 3 — Story-wide form (Job 3, once)

The server sends the assembled graph summary. Return the global nodes, each with the time points that are your evidence:
`genre`, `theme`, `tone`, `era`, `setting`, `world`, `culture`, `existence`, `advancements`, `principles`, `progression`, `narrator`, `narrative_voice`, `media_style`, `color`.

## Server-owned (never filled by you)

`time` (the time points themselves) and `space` (compiled from locations and movement).

## No source?

If the user has no text, write it with them in conversation. When the user approves it, call `story_atom_add_source`; it becomes the source and gets time points like any other.
