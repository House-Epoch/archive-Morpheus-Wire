# Story Atom Hybrid - PLAN (NK-Plan v2, Markdown Mirror)
Board: "Story Atom Hybrid - NK-Plan" https://www.figma.com/board/BwMKLYlXzYyR3SET4CnDzD
Status: GREEN (approved by Nik). v2 folds in the research review (2026-11-06). Next: experiment tickets.

## AGENT COPY-PASTE

### Flow
| Step | Wave | What runs | Feeds |
|---|---|---|---|
| 0 | Intake | Source in, extract to plain text, cut 25 tokens = 7.5 s (4 = 30 s). L1 time is set here by consumption; no chr_ nodes | Cached front |
| 1 | Cached front | System = instructions + whole source (tp ids marked) + snapshot; task only in user message; sharded cache key, warm-up per shard; cached share logged per call | Every wave |
| 2 | Wave 0 (parallel) | Roster: canonical people and places (Building - room). Lane pool: story lanes (name, period, order) | Time Graph |
| 3 | Wave 1 Time Graph | One call per time point, all parallel; picks from the roster, adds new entries by the naming rule; story_time lane; time_of_day; dialogue; action; camera; narrative_voice (optional). Roster and pool in the cached snapshot | Mop-up bind |
| 4 | Wave 1 grouped single calls | 3 calls off the cache: (a) space, genre, theme, setting, era, principles, tone; (b) world, existence, advancements; (c) events anchored to tp ids | Wave 2 |
| 5 | Wave 2 | Culture, born under its world. Mop-up bind: only new entries go through a collision pass | Enrich |
| 6 | Wave 3 Enrich | One call per whole entity (person, prop, extra/crowd) with all its time points in the user message: identity + wardrobe/states with spans in one pass. One call per building covering all its rooms (six-view wraps, matching doors). All parallel off the cache; size capped by instruction; evidence or inferred | L5 |
| 7 | Wave 4 L5 | Goals, conflicts, arcs, plot, perspective, narrator, relationships, motifs, character_interior. After this, L1-L5 are filled | Pre-storyboard |
| 7b | Wave 4b Pre-storyboard L6 | Color, sound, ambience, progression inferred from full context. media_style = supplied style reference image | Staging |
| 8 | Wave 5 Staging | One call per 4 time points (one 30 s board), all parallel; reads one halo time point before and after; per moment: shot, angle, wall faced, every visible person | Compile |
| 9 | Compile (code) | Builds time_points and involves on every node from the time point data (organizing and indexing only) | Graph out |
| 10 | Out | Graph read by Morpheus Wire through tools | - |

### L1-L6 Reference Table
| Level | Kinds |
|---|---|
| L1 | time, space, genre, theme |
| L2 | setting, era, principles, tone, story_time, time_of_day |
| L3 | world, culture, existence, advancements, events |
| L4 | characters, locations, props, factions, narratives, information |
| L5 | goals, conflicts, arcs, plot, perspective, narrator, relationships, motifs, character_interior |
| L6 | color, media_style, sound, ambience, wardrobe, camera, action, dialogue, narrative_voice, progression |

### Rules
- Waves sequential, calls inside parallel. No code checks, validates or repairs model output.
- Code may organize and index (choose inputs, build time_points/involves, measure).
- Pull from archive: 4-slot wardrobe, carried props, wall views, prop states, roster-first naming. Leave: chr_, dlgx_, dlg, movement, roster-as-separate-nodes.

### Decided (green)
1. Time point = 25 tokens = 7.5 s; 4 = 30 s.
2. L1 time from ingestion; L1 space = story's maximum reach.
3. story_time = lanes from a lane pool declared up front.
4. Roster first; Time Graph picks from it; binding is a mop-up of new entries only.
5. Roster and lane pool live in the cached snapshot, never the user message.
6. L1-L3 single kinds run as 3 grouped calls off the cache in parallel with the Time Graph (one naming voice); culture follows world in Wave 2.
7. Enrichment = one wave: one call per whole entity with all its time points; one call per building with all its rooms. (Replaces micro + reduce.)
8. Enrichment size capped by instruction, never code, via the viability rubric.
9. Viability rubric: T1 keep = drawable, one short line each; T2 keep = continuity; T3 cut = backstory prose, non-visual adjectives, unseen detail. Test: does it change a picture or a cut? Backstory lives only in L5 character_interior. Identity = permanent traits; anything temporary = wardrobe/state with a time span.
10. Supplied cast image = identity; enrichment only describes it and the state per moment. Without an image, the look is inferred.
11. L6: dialogue, action, camera, narrative_voice (optional) from the Time Graph; wardrobe from enrichment; color, sound, ambience, progression in the pre-storyboard wave.
12. media_style = supplied style reference image, short text mirror at most.
13. Staging: one call per 4 time points, with one halo time point read on each side.
14. Staging is the order; SpatialLang only fulfills it and creates no details.
15. Strict JSON schema = shape contract only. No code validates completeness or blocks. No name enums.
16. time_points and involves are built by code from the time point data (indexing, not checking).

### Open (yellow)
None.

### Acceptance (draft)
- Julie five checks pass on 3 runs; Exodus place duplicates gone; 40/40 kinds; 0 gaps; cost and time below cached-build v1.

### Experiment tickets (red = not built; run only on Nik's go; build and verify on NK-Onyx)
| # | Ticket | Done when |
|---|---|---|
| 1 | Cache price + snapshot hits | Real cached-input price confirmed; roster/lane pool read from cache on Wave 1 |
| 2 | Wave 0 roster + lane pool | Julie and Exodus timed; misses listed |
| 3 | Time Graph on roster + camera | Julie five checks pass on 3 runs |
| 4 | Grouped single calls + culture + mop-up bind | No Exodus place duplicates; one Core Chamber parent |
| 5 | Enrich one call per entity / per building | 0 gaps; doors match across rooms; field size and cost logged |
| 6 | L5 + pre-storyboard L6 + code compile | 40/40 kinds; every node has time_points and involves |
| 7 | Staging, 4 tp per call with halo | Every frame faces a declared wall |
| 8 | Full chain on a prose source | Morpheus Wire paints one board from it |
| 9 | A/B: 30 s board call (Time Graph + L6 + staging in one) vs per-time-point | Julie five checks, speed and cost compared |
| 10 | Wall anchors in the roster | Room wraps and staging run in the same wave; frames still face declared walls |
| 11 | Slug rule for new walk-ons (kind + room + noun), code merges exact matches only | Mop-up bind calls drop; no wrong merges on Julie |
