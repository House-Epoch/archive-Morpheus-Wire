# Story Atom Hybrid Build (frozen reference, 2026-11-06)

A self-contained build of the Story Atom graph: the cached-front pipeline with roster-first naming, lane pool, change-point wardrobe and 30-second staging. It is not wired into the live service; nothing in `service/`, `pregraph/` or `skill/` calls it.

The contract is `PLAN.md`. It covers the waves, the L1-L6 table, the rules, the 16 decisions and the tickets.

## Layout
- `src/` covers the front half: Wave 0 roster and lane pool, the Wave 1 Time Graph and grouped single calls, and the Wave 2 culture and mop-up bind.
- `src-back/` covers the back half: Wave 3 enrichment, Wave 4 L5, Wave 4b L6, Wave 5 staging and the code compile. It also holds the A/B harness and the measurement scripts.
- `reference/` holds the metrics and compile results of the two reference runs.

## Run
Put the source text in `ref/sources/<name>.txt`, then run:

    node --env-file=<secrets> src/pipeline.mjs --source julie --run <front-run>
    node --env-file=<secrets> src-back/back.mjs --base <front-run> --run <back-run>

Model: gpt-6-luna, effort low; Wave 0 runs at effort medium.

## Reference results (both scripts, 0 failed calls)
| | Julie (1,188 tps) | Exodus (1,711 tps) |
|---|---|---|
| Kinds | 40/40, 3,989 nodes | 40/40, 5,211 nodes |
| Nodes without time_points / involves | 0 / 0 | 0 / 0 |
| Visible people with an active wardrobe state | 2,917/2,919 | 5,314/5,316 |
| Frames with a look (color, sound, ambience) | 1,188/1,188 | 1,711/1,711 |
| Back half | $0.83, 7.4 min | $1.34, 9.3 min |
| Julie five identity checks | 5/5 | - |

Front half: Julie about $0.94 and 4 min; Exodus about $1.69 and 6 min.

## Rules
- A strict JSON schema is a contract for shape only. No code validates, checks, gates or repairs model output; a wrong result is fixed in the prompt.
- Code may choose inputs, organize, index and measure.
