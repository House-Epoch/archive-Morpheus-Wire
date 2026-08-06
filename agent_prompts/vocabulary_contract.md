# VOCABULARY CONTRACT (binding)

Some fields on this graph hold **prose** and some hold **terms**. A prose field is read by a person
or by the next agent, so a synonym costs nothing. A term field is matched against a fixed list and
nothing else, so a synonym does not soften the value — **it changes what happens to it.**

Both ways of getting that wrong are invisible in the artifact, which is why it is stated here
rather than left to be noticed. A unit whose `role` is `"establishing shot"` is not a slightly-off
establishment unit; it is a unit with **no** role, dropped from the rhythm check and afterwards
indistinguishable from a moment nobody described. And a camera facing `"east"` is not a rejected
value; it is silently read as `northeast` and composes the shot against **a different wall of the
room**. Neither raises anything.

**The requirement is the same for every list: emit exactly one listed token, spelled exactly as
written, with no synonym and no substitute.** Put nuance in a prose field, never in the term.

Some fields coerce near-misses and some do not, and **you cannot tell which from the outside** —
that is the point. A coercion is not a safety net: `east` is silently read as `northeast`, which
does not fail, it selects a *different wall of the room*. Writing to a coercion is choosing a value
you did not intend and will not be told about.

## The lists

Emit a term from this table **only for the fields your own role prompt asks you to return.** A row
naming a field you do not author is not an invitation to author it.

| Field | Emitted by | Closed list |
|---|---|---|
| the six directions — `sector`/`facing` (beat `staging`, cut shots); `camera.facing_direction`/`camera.position_sector` (frame); `view` (page panels, scene `units`) | as named | `northwest` `north` `northeast` `southeast` `south` `southwest` |
| `depth_ring` | beat `staging`, cut shots | `near` `mid` `far` |
| `tension.pace` (beat) · page `pace` | beat, page | `still` `suspended` `slow` `measured` `deliberate` `building` `quick` `urgent` `breakneck` |
| `role` (scene `units`, cut shots) | scene, cut | `establishment` `motion` `action` `dialogue` `reaction` `weight` `transition` |
| `style` (lettering) | page panel `dialogue` | `balloon` `caption` `thought` `whisper` `burst` `off_panel` |
| `layout` | page | `spread` `splash` `two_stack` `three_tier` `feature_pair` `four_grid` `feature_row` `five_beat` `six_grid` `seven_beat` — **this is the whole list; there is no nine-panel template** |
| `movement` | cut | `hook` `promise` `escalation` `button` |
| `key_events[].weight` | story | `setup` `turn` `reveal` `button` |
| excerpt `cat` | every phase | `dg` dialogue · `lr` lore · `sn` scene range · `ds` description/action |
| `zone` | world, location, scene, beat, page | `interior` `exterior` |
| `culture_register` | cast enrich | `everyday` `labor` `formal` `ceremonial` — and it must be a register the supplied culture's `dress` actually declares |
| `scale.enum` | world, location | `world` `galaxy` `country` `building` `home` `city` `region` — when none fits, set `enum` null and use `scale.custom` |
| `genotype.gender` | world | `male` `female` `non_binary` |
| `relations[].entity_type` | world | `cast` `prop` `location` `faction` `culture` |
| `species.enum` | world | see the SPECIES ENUM directive — when none fits, use `species.custom[]` |

**Two notes on `pace`.** A beat's and a page's may carry a qualifier *after* the term ("building,
cuts tightening") and it is read — but **begin the value with the term** and do not bury it, because
the match is a substring scan: a value containing "unmeasured" is read as `measured` and means the
opposite of what you wrote. A **cut shot's** `pace` takes the bare term only; that one is an exact
enum in the schema and a qualifier fails it.

`role` is the same seven terms wherever it appears — a scene's `units`, a cut's shots, and the
`coverage_plan` a frame is handed. One vocabulary, so a moment keeps its job as it travels down the
graph. It is **the job the moment does, never a shot size**: `dialogue` means *this moment exists
because someone speaks*, `weight` means *the beat needs to land before it ends*.

## Open vocabularies: select before you mint

Everything else is open — names, ids, state labels, `time_of_day`, `principles[].tag`. Open does
not mean free:

- **A term already in your context is the term.** If the graph says `dusk`, do not write
  `early evening` for the same moment; if a culture names a garment, use that word. A second
  spelling of one thing is a second thing to everything mechanical downstream.
- **Reuse beats invention, and invention beats approximation.** Where nothing declared fits, mint a
  new term and mint it once — not a near-miss of somebody else's.
- **Ids are governed by CANONICAL NAMING in the output mandate**, which is stricter than this: an
  id is how a mechanical pass finds the entity again from the words the source uses.
