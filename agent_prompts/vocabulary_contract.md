# VOCABULARY CONTRACT (binding)

Some fields on this graph hold **prose** and some hold **terms**. A prose field is read by a person
or by the next agent, so a synonym costs nothing. A term field is read by `if value in TUPLE` and by
nothing else, so a synonym does not soften the value — **it empties it.**

That failure is invisible in the artifact, which is why it is stated here rather than left to be
noticed. A unit whose `role` is `"establishing shot"` is not a slightly-off establishment unit; it
is a unit with no role, dropped from the rhythm check, indistinguishable afterwards from a moment
nobody described. A beat paced `"tense arrival"` is not a fast beat; it is a beat with no weight,
excluded from the variance the piece is measured on.

**Every list below is closed.** Where a coercion exists it is named, and it is a courtesy, not a
contract — do not write to it deliberately.

## The lists

| Field | Emitted by | Closed list | An off-list term |
|---|---|---|---|
| `sector` · `facing` · `camera.facing_direction` · `view` · `position_sector` | beat, frame, page, cut | `northwest` `north` `northeast` `southeast` `south` `southwest` | resolves to no direction, so no `*_view` is selected and the shot is composed against no set |
| `depth_ring` | beat, cut | `near` `mid` `far` | drops the placement's depth; `foreground`/`middle`/`background` are coerced |
| `tension.pace` · shot `pace` · page `pace` | beat, cut, page | `still` `suspended` `slow` `measured` `deliberate` `building` `quick` `urgent` `breakneck` | carries no weight, so that beat is absent from the acceleration measurement. **Lead with the term**; a qualifier after it ("building, cuts tightening") is read |
| `role` (units, shots, panels, coverage) | scene, cut, page | `establishment` `motion` `action` `dialogue` `reaction` `weight` `transition` | leaves the moment un-roled and out of the rhythm check |
| `style` (lettering) | page | `balloon` `caption` `thought` `whisper` `burst` `off_panel` | is lettered as a `balloon`, which puts a tail on narration |
| `layout` | page | `spread` `splash` `two_stack` `three_tier` `feature_pair` `four_grid` `feature_row` `five_beat` `six_grid` `seven_beat` | is an unknown template; the page falls back to a four-grid it was not written as |
| `movement` | cut | `hook` `promise` `escalation` `button` | is not a movement of the act shape and cannot be placed in the cut |
| excerpt `cat` | every phase | `dg` dialogue · `lr` lore · `sn` scene range · `ds` description/action | is an untyped pointer; the packager cannot route it |
| `zone` | world, location, scene, beat, page | `interior` `exterior` | matches no zone, so the sub_location is unreachable |
| `culture_register` | cast | `everyday` `labor` `formal` `ceremonial` | points at no register of the culture's `dress` |
| `scale.enum` | world, location | `world` `galaxy` `country` `building` `home` `city` `region` | use `scale.custom` instead — that is what it is for |
| `genotype.gender` | world | `male` `female` `non_binary` | fails the schema |
| `relations[].entity_type` | world | `cast` `prop` `location` `faction` `culture` | edges to no family |
| `species.enum` | world | see the SPECIES ENUM directive | use `species.custom[]` instead |

`role` is the same seven terms wherever it appears — a scene's `units`, a cut's shots, a page's
panels, and the `coverage_plan` a frame is handed. One vocabulary, so a moment keeps its job as it
travels down the graph. It is **the job the moment does, never a shot size**: `dialogue` means *this
moment exists because someone speaks*, `weight` means *the beat needs to land before it ends*.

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
