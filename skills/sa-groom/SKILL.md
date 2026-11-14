---
name: sa-groom
description: Story Atom graph grooming. The conversational agent runs story_atom_audit
  lenses on a built graph, reads the candidates with the person, and applies only
  what the person agrees with through story_atom_change. Candidates are advice; nothing
  is changed by the audit.
owner: story-atom
plan: spec 2026-11-09 WP5
permalink: luna-portal/repos/story-atom/skills/sa-groom/skill
---

# sa-groom

Errors of placement survive a build because nothing looks for them: a celebrity who is only mentioned stored as cast, "a boat" or
"estate sales" stored as places, "Boardwalk" beside "Beach Walk", "window" as a location, outfits called "shirt" or "A fourth on
Evan.", a feeling stored as a confirmed visual state. `story_atom_audit` finds candidates; you and the person decide.

## The tool

`story_atom_audit {project_id, lens?, limit?}` returns `candidates[]`, each with:

- `nodes`: the node ids, kinds and names involved
- `source`: up to two verbatim source slices
- `reason`: why it was picked, in plain words
- `suggested_op`: a `story_atom_change` call to start from (fill any `<...>` placeholder; `confirm: false` asks first)

It never edits. A lens is plain code over the stored graph, so a wrong candidate costs only a "no".

## When to run each lens

| Lens | Run it | Typical answer |
|---|---|---|
| `identity` | after the build and after adding a source | `alias` (one person), `persona` (a disguise or alter ego), or nothing (two people) |
| `presence` | before cast and place pictures are ordered | `retire` a mention-only node, or `place` / `link present_at` when it is really on screen |
| `place` | before location pictures | `fold` two names of one place, `nest` a room in its building, or keep both |
| `wardrobe` | before wardrobe pictures | `rename` to "who: what", `link worn_by`, or `retire` a fragment |
| `state` | before state pictures | `retire` an emotional beat stored as a look; keep real visual changes |
| `continuity` | before storyboards | move an outfit off the time points it overlaps |

## How to read candidates with the person

1. Run one lens at a time; read at most five candidates per turn.
2. For each, say the names and the quoted source, then the reason in your own words ("Marilyn Monroe is only mentioned in a line of dialogue; should she leave the cast?").
3. Propose the suggested op, or a better one. Wait for the person's yes; a "no" is the end of that candidate.
4. Apply with `story_atom_change` (op form). Read the outcome; report what changed.

## What you write stays

Every edit made through `story_atom_change` by you or the person is pinned (`fields._pinned`): a rebuild or
`story_atom_enrich_start` keeps the name, fields and links you set, and never removes a node you edited.