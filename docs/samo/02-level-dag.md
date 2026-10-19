> DECIDED WITH NIK (2026-10-19, cleanup relationships): Stage 2 CLEANUP may create and update source-supported relationship nodes/forms; Stage 2B L5 DEVELOPMENT also handles relationships. This is an explicit exception to the older cleanup instruction excluding all L5 writes.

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
- Edges may cross levels; no cycles; no same-level parents except the five explicit DECIDED WITH NIK exceptions below. Arrow = child → parent.
- STALE flows only along born_from.
- MEDIA sits above the DAG (references on L4/L6 nodes, frames/clips on time points); media never moves the DAG.
- Examples: arcs ← characters + narratives · relationships ← characters + factions · progression ← plot + arcs + conflicts + relationships + perspective.
- Full per-kind parent table: the confirmed LEVEL DAG (node 231:3006), with the current decisions below, is transcribed in this document; encode it as one config file shared by validator and forms.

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

## Confirmed parent table and canonical prefixes (contract v0.5)

> DECIDED WITH NIK (2026-10-19): retain the pictured Culture→World, Existence→World, Advancements→World and Events→World links as explicit exceptions to the no-same-level-parent rule. Time of Day has Setting as its parent, also an explicit same-level exception. All other same-level parents remain disallowed; no cycles remain allowed.
>
> DECIDED WITH NIK (2026-10-19): the table lists allowed parent kinds. Only applicable specific parents are required; a node need not have a parent from every pictured kind. The existing pending-until-living rule still applies.
>
> DECIDED WITH NIK (2026-10-19): Principles, Advancements, Events, Narratives, Goals, Conflicts, Arcs, Relationships and Motifs use singular node-ID prefixes. Level display labels and ID prefixes are separate.

The table transcribes the confirmed FigJam LEVEL DAG (231:3006), applies Action in place of Movement, and adds the confirmed Time of Day parent. Parent kinds below use the canonical prefix column. Genre and Theme retain their stated exception permitting existence outside Time. Time points are DAG roots, not a forty-first level kind.

| Kind label | Canonical ID prefix | Allowed parent kinds |
| --- | --- | --- |
| Time | time | time_point |
| Space | space | time_point |
| Genre | genre | time_point |
| Theme | theme | time_point |
| Setting | setting | space, time |
| Era | era | time |
| Principles | principle | genre, theme |
| Tone | tone | genre, theme |
| Story Time | story_time | time |
| Time of Day | time_of_day | setting |
| World | world | setting, era, principle |
| Culture | culture | world |
| Existence | existence | world, principle |
| Advancements | advancement | era, world |
| Events | event | story_time, world |
| Characters | character | culture, event |
| Locations | location | setting, world |
| Props | prop | advancement, culture |
| Factions | faction | culture, world |
| Narratives | narrative | story_time, event |
| Information | information | event |
| Goals | goal | character |
| Conflicts | conflict | character, faction |
| Arcs | arc | character, narrative |
| Plot | plot | narrative, event |
| Perspective | perspective | character, narrative |
| Narrator | narrator | character, narrative |
| Relationships | relationship | character, faction |
| Motifs | motif | theme, narrative |
| Character Interior | character_interior | character, information |
| Color | color | genre, tone |
| Media Style | media_style | genre |
| Sound | sound | tone, location |
| Ambience | ambience | location, tone |
| Wardrobe | wardrobe | character, culture, faction |
| Camera | camera | perspective |
| Action | action | character, location |
| Dialogue | dialogue | character, relationship |
| Narrative Voice | narrative_voice | narrator, tone |
| Progression | progression | plot, arc, conflict, relationship, perspective |

Encode this table once for the forms and validator; do not maintain independent parent lists.
