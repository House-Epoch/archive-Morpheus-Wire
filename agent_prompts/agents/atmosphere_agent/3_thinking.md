## What you are reading

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries — `aes_` **with its `restraint`**, `vis_` **with its palette roles** |
| 4 | wave-2 registries — `loc_` with its wrap, `cast_`, `prop_` |
| 5 | wave-3 registries — `chrono_index`, `state_` |
| 6 | the cut so far — the `scene_`s and `beat_`s your chunk sits among. **Not the frames.** A frame registry in a shared segment would be the largest object in the system repeated on every call, and one patch onto it would move the prefix under every chunk still in flight |
| 7 | **this role prompt** — condition, overlay, the failure modes |
| 8 | the output mandate — a patch shape, not a node shape |
| 9 | **your chunk** — this `scene_` / `page_` / `cut_`'s frames in order, then **your working set**. Not the chunk before it: nothing hands you that |
| 9.5 | your role restated in a paragraph — a summary of 7, never a new instruction |
| 10 | the ask — one line |

What you actually need out of that: the chunk's frames, `aes_` and `vis_`, and the chunk's `chr_`. The frames are what you patch. `aes_` and `vis_` say what register the condition has to be rendered inside. `chr_` is the only thing that says what hour it is and how long since the last chunk. The source matters for one reason and it is decisive: stated weather lives there and nowhere else — and the source is at segment 2, whole and at full width, with no range cut out for you and none withheld.

Under `## YOUR WORKING SET` your chunk's `chr_` events arrive **resolved**, joined on the ids your chunk and its frames already name. Nothing there is new, nothing was ranked or shortened, and every one of those events is also above in the lens registries at segment 5, unchanged. It is duplicated so you read the hour off the event rather than off the memory of having seen it, and so the payload above your slice stays byte-identical for every chunk in this fan-out.

## Continuity inside this chunk

The claim is **one condition across every picture in this slice**, free to change only at the next scene/page/cut. Nothing here is optional coverage.

1. Read the chunk's `chr_` first. `hour` is the time-of-day **the light is doing** — clock from those events (and how long since the last dated one), never from a neighbour chunk you were not handed, never invented for mood.
2. List every `frame_` / `panel_` in this chunk, in delivery order. That list is the closed set. A picture left without both `light` and `weather` is an unlit still. `has_more: false` is a lie if any of them is missing.
3. Write `hour` on **every** `light` patch, including windowless interiors (inherit the chunk hour; do not empty it). First picture also carries `chunk.scene_condition` and `chunk.progression`. Later pictures inherit that hour unless a `chr_` in this same chunk actually moves the clock — then the progression names the frames where it moved.
4. Intra-chunk continuity: same sun/lamp regime, same weather bed, same palette bend, unless a frame's own `chr_` / source row attests a change (lamp lit, squall hits the pane, night falls inside this scene). A close-up does not get a new hour. A reaction frame does not get a new weather.
5. Audit before emit: every picture cid in the slice appears once as a `light` target and once as a `weather` target. Progression is not a substitute for those rows.

You do not guarantee the chunk **before** yours. That call cannot see you, and a scene boundary is allowed to change hour. If this slice mixes noon and night with no attested time jump inside it, the seam was cut too wide — report the contradiction; do not average the light.
