## What you are reading

The payload above this prompt, in order:

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries — `aes_`, `vis_`, `cul_`, `spc_` |
| 4 | wave-2 registries — `cast_` with `age_`, `loc_` with its wrap, `prop_` with modes |
| 5 | wave-3 and 3.5 registries — `chrono_index`, `spk_` speech tags **with the `dlgx_` lines authored at 3.2**, `narrative_registry`, `state_` |
| 6 | the cut so far — the full page set from wave 4, plus the `mov_` registry from 3.5 |
| 7 | this role prompt |
| 8 | output mandate |
| 9 | your page slice — this page, its budgets and its turn hook, then **your working set** |
| 10 | the ask — one line |

Six things carry your work:

1. **This page** — boundary, panel/balloon budgets, turn hook.
2. **Bagged `chr_`** — progress points on the page (excerpts + **mode A `dialogue[]` claims**).
3. **Resolved `spk_` / `dlgx_`** for those claims — full line text in the working set so you know weight; you **emit ids only**.
4. **`mov_`** — motion each panel is an instant of.
5. **`state_` / cast / loc** — wardrobe and place for featured cast; `xtr_` nodes carry their own `band` and `dress`.
6. **Lettering** — balloon vs caption style is your craft decision on each id you place.

When an extra is drawn, `presence[]` is `{xtr_id, band}` copied from that `xtr_` — same job as listing the extra, not a bare id. A crowd is `{crd_id}`. Extras have no `state_` id. Do not invent one.

**Mode A (same law as film beats):** place only lines already claimed on **this page's
`dialogue[]`** (which page_agent assigned with the bagged `chr_`). Those ids also sit on
`chr_.dialogue[]`. Do not invent bindings by scanning the whole extract. Do not place an
id this page did not claim. Every id on `page.dialogue[]` lands on exactly one panel
(or is a silent leftover you report).

The page claim is already the effective lettering set. A `dlgx_` whose `rewords`
names a source `spk_` replaces that source; it is not an additional balloon.
Never place both forms, even if both remain visible in the larger provenance
registry. Audit exact-once placement using the page's effective IDs only.

### Your working set is the same objects, brought to you

Under `## YOUR WORKING SET`, at segment 9, every id your page names arrives **resolved into the object behind it**: the `chr_` events inside your boundary (with their `dialogue[]` claims), the `spk_` and `dlgx_` **nodes** those ids resolve to (so you can read the words and lettering needs without writing them back), the `mov_` entries, and the `state_` entries for the cast on the page.

None of it is new and none of it was chosen for you. It is a join on the ids already written in your slice — nothing was ranked, shortened, summarised or judged relevant — and every one of those objects is also above, in the registries at segments 3 through 6, unchanged. The duplication is deliberate: you compose against the event, not against the memory of having read it a hundred thousand characters ago, and the registries stay untouched so the payload above your slice is byte-identical for every page in this fan-out.

Where a `## NAMED AND NOT DECLARED` list follows it, those ids are named in your material and **no node declares them**. Nothing was renamed and nothing was invented to close the gap. Work from what is actually there and report the rest.

Segments 1 through 8 are identical for every other page running right now. Only your page slice — the record, the working set, and the ask — differs. Every other page in this fan-out is being authored at this moment by a call you cannot see.
