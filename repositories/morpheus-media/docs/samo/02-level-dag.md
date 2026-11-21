---
permalink: luna-portal/repos/morpheus-media/docs/samo/02-level-dag
title: 02-level-dag
type: note
---

# 02 · LEVEL DAG — node kinds + born_from

ROOTS: time points (`time_point_0001`).

| Level | Kinds |
|---|---|
| L1 Roots | Time · Space · Genre · Theme |
| L2 Foundations | Setting · Era · Principles · Tone · Story Time · Time of Day (tied to Setting; only when stated; holds until next stated change) |
| L3 World & Events | World · Culture · Existence · Advancements · Events |
| L4 Entities & Narratives | Characters · Locations · Props · Factions · Narratives · Information |
| L5 Development | Goals · Conflicts · Arcs · Plot · Perspective (incl. Viewer: Background / Unknowing / Knowing / Subjective) · Narrator · Relationships · Motifs · Character Interior |
| L6 Expression | Color · Media Style · Sound · Ambience · Wardrobe · Camera · Action · Dialogue · Narrative Voice · Progression |

Progression is L6. Ambience is L6. Action is L6 and supersedes Movement (what happens on screen in a moment, incl. how bodies, objects and camera move); Stage 1 writes one Action per time point. Genre and Theme may exist outside Time; everything else has a temporal link.

## Rules
- Every node carries `born_from[]` = specific parents, not "everything below".
- Every node links to the time points where it appears.
- Edges may cross levels; no cycles; no same-level parents. Arrow = child → parent.
- STALE flows only along born_from.
- MEDIA sits above the DAG (references on L4/L6 nodes, frames/clips on time points); media never moves the DAG.
- Examples: arcs ← characters + narratives · relationships ← characters + factions · progression ← plot + arcs + conflicts + relationships + perspective.
- Full per-kind parent table: board section LEVEL DAG (node 231:3006) is the confirmed first dependency definition; encode it as one config file shared by validator and forms.

## born_from timing (decided with Nik)
born_from may be PENDING: Stage 1 writes nodes before their parents (e.g. Genre, Theme) exist, so missing parents are stored as pending, not as errors. Cleanup and the L5 pass fill what they can. The validator enforces complete born_from only after the LIVING STAGE has run; from then on (incl. REHYDRATE) a missing parent = flag.

## Validator (code)
Rejects: DAG-disallowed edge · cycle · missing time point link (except Genre/Theme). Rejection = flag; never silent fix.

## Which stage writes what
- Stage 1 EXTRACT (window = 1 time point): cast, location, prop, action, dialogue, time of day, wardrobe; born_from empty.
- Stage 2 CLEANUP (window = 30): merges, nesting (parent), owners, wardrobe worn_by, L1–L4 easy reaches incl. space, narratives, factions + information; fills born_from.
- Stage 2B L5 PASS (same window): goals, conflicts, arcs, plot, perspective, narrator, relationships, motifs, character interior as window candidates.
- Stage 3 LIVING STAGE: whole-story join, one theme + one genre, Progression; remaining L6 raised as talking points with the person.
- REHYDRATE: new source → same kinds over new time points; state flags + REBASE flags.
- Only CONFIRM STATES (inside Generate References) writes states.