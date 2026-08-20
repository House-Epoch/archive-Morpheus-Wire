## What you are reading

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries — `aes_` with its `restraint` |
| 4 | wave-2 registries — `loc_` with its wrap, `prop_` with its `mode_`, `cast_` |
| 5 | wave-3 registries — `dialogue_extract` **with `delivery`**, the wave-3.2 `dlgx_` authored lines **with their `delivery`**, and the narration entries with their `distance`, `tense` and `access` |
| 6 | the cut so far — the `scene_`s and `beat_`s your chunk sits among, and the `mov_` set its sound follows. **Not the frames.** A frame registry in a shared segment would be the largest object in the system repeated on every call, and one patch onto it would move the prefix under every chunk still in flight |
| 7 | **this role prompt** — sourcing, silence, the failure modes |
| 8 | the output mandate — a patch shape, not a node shape |
| 9 | **your chunk** — this `scene_` / `page_` / `cut_`'s frames in order, then **your working set**. Not the chunk before it: nothing hands you that |
| 9.5 | your role restated in a paragraph — a summary of 7, never a new instruction |
| 10 | the ask — one line |

What you actually need out of that: the chunk's frames, `mov_`, `dlg_` and `dlgx_`, and `aes_`. The frames are what you patch. `mov_` is where nearly every effect comes from. `dlg_` and `dlgx_` say what is being said and how, which decides how it is heard — a line dlgx_agent authored at wave 3.2 lands in the frame and is heard there exactly as a quoted one is. `aes_` says what the piece refuses.

Under `## YOUR WORKING SET` your chunk's `mov_` entries and the `dlg_` and `dlgx_` lines it delivers arrive **resolved**, joined on the ids your chunk and its frames already name. Nothing there is new, nothing was ranked or shortened, and every one of those objects is also above in the registries at segments 4b and 5, unchanged. It is duplicated so you hear the motion off its phases rather than off the memory of having read them, and so the payload above your slice stays byte-identical for every chunk in this fan-out.
