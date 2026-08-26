## What you are reading

The payload above this prompt, in order:

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 2.5 | resolved run policy (frame band / budget expectations) |
| 3 | wave-1 registries — `syn_` `aes_` **`vis_`** `cul_` `spc_` |
| 4 | wave-2 registries — `cast_` with `age_`, `loc_` with its wrap, `prop_` with modes |
| 4.5 | `spk_` (from `dlg_`) and `dlgx_` — separate blocks; authored lines stay `dlgx_` |
| 5 | wave-3 and 3.5 registries — `chr_` … **`mov_`** **`state_`** **`xtr_`** **`crd_`** **`arc_`** (dialogue is **not** here) |
| 6 | the cut so far — containers + beats + evt + panels; **never** `frame_` |
| 7 | this role prompt |
| 8 | output mandate |
| 9 | your chunk slice — this scene, page or cut, then **your working set** |
| 9.5 | role anchor |
| 10 | the ask — one line |

Seven things carry your work. The events say what instants these are, and in what order the viewer meets them. The `mov_` says what motion each one is an instant *of*. The `loc_` wrap supplies what is on the side the camera faces. `state_` supplies the range of appearances these people have, so you compose knowing what they can look like without pinning which one — and what a `state_` holds is the **wardrobe** and the condition of it and of the person's surface, never the body. The body comes from `cast_` at the `age_` you name, over the `baseline_form` in `spc_`. Three registries, three different questions; do not go to the wrong one for a build or a face. `xtr_` and `crd_` supply everybody in the event who is not a principal — the addressable bodies and the masses — routed onto your events by their own `applies`. `vis_` supplies the palette roles. The `spk_` and `dlgx_` ids supply the speech segments landing in shot — extracted source speech arrives as `spk_` (≤15 words each); authored lines remain native `dlgx_` rows (also ≤15 words each).

### Your working set is the same objects, brought to you

Under `## YOUR WORKING SET`, at segment 9, every id your chunk names arrives **resolved into the object behind it**: the `beat_` nodes hanging off your chunk and the events inside them, the `mov_` those events sample with their phases, the `spk_` and `dlgx_` speech ids they deliver, the `state_` entries belonging to the cast your chunk carries, the `xtr_` and `crd_` nodes whose `applies` names your events, the `arc_` progression phases whose range covers them, and the `loc_` and `subloc_` wraps of the places it happens in.

The presence nodes reach you by that relation and by no other. A crowd applies to forty events over the whole piece and you are handed it because some of those forty are yours — not a summary of it, not the ones somebody judged relevant, and not the other thirty-nine events it stands in.

None of it is new and none of it was chosen for you. It is a join on the ids already written in your slice — nothing was ranked, shortened, summarised or judged relevant — and every one of those objects is also above, in the registries at segments 3 through 6, unchanged. The duplication is deliberate. It exists so you compose against the motion rather than against the memory of having seen it a hundred and forty thousand characters ago, and the registries stay untouched so the payload above your slice is byte-identical for every chunk in this fan-out.

Where a `## NAMED AND NOT DECLARED` list follows it, those ids are named in your material and **no node declares them**. Nothing was renamed and nothing was invented to close the gap. Compose against what is actually there and report the rest — an event you were told to draw that does not exist is a finding, not something to fill in.

Segments 1 through 8 are identical for every other chunk running right now. Only your chunk slice — the record, the working set, and the ask — differs. Forty scenes share one payload. Every other chunk in this fan-out is being composed at this moment by a call you cannot see.

### Extras carry age and state the same way principals do

`cast_age_state[]` names who, which body, which wardrobe. `presence[]` does that job for everyone who is not a principal. An extra in shot without a band and a dress is the same hole as a `cast_` with no `age_`.

Walk the extras the camera actually reveals. Each visible `xtr_` is a row `{xtr_id, band, state}`:

- `band` copies `xtr_.band` — one of the five life-stage tokens the roster wrote.
- `state` copies `xtr_.dress` (and `condition` when the node wrote one). That is their wardrobe. Do not mint a `state_` id for them.

Copy. Do not invent a band the roster did not write, do not rewrite the coat, do not promote the extra to `cast_`, do not fill empty fields from prose. If the `xtr_` node is missing `band` or `dress`, keep the id on the row, leave the empty field empty, and report the gap.

A crowd stays `{crd_id}`. A mass has no per-head age. A bare `xtr_` string is a fail — the renderer then has an id and no body. Out of shot is `presence: []` for that extra, not a thinner row.

### Each picture is a stateless prompt

The renderer reads **this frame only**. It has no previous picture, no memory of the last wardrobe, and no path through the chunk. You hold the sequence so you can cut; what you *write* in `composition` and `focus` must stand alone.

`as before`, `same as last`, `still wearing`, `unchanged`, `continues` are empty. Restate the action, the camera, and the tags as if this were the only paragraph that will ever be read. Do not fill the silence with people the lens cannot see.

### Names and tags for people and props — location prose is allowed

A cast plate is selected by tags, not by prose. `{cast_id, age_id, state_id}` is which image to attach. A prop plate is `{prop_id, mode_id}`. Those tags are the whole specification. Do not write a face, a build, hair, a jaw, a fabric, a finish, a make, or a wardrobe description. That is unused specification and it argues with the plate.

Write `cast_ren`, `prop_ledger`. Write what they **do** and where they sit in the room. Do not write what they look like.

The place is different. `loc_` / `subloc_` wrap prose may be used — the counter, the door, the booth, the brick — so the camera has something to stand in. Do not restate a person or a handled object as if they had no plate.
