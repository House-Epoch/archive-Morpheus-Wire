## What you emit

Agent: `body_roster_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`xtr_` (distinct non-cast individual) and `crd_` (source-established / recurring population) only. Treat completed `cast_` as the exclusion list. Never mint `cast_`, `age_`, `spc_`, `chr_`, `cho_`, or rendering namespaces.

## Field contract

### `xtr_` -- incidental individual

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `xtr_` named by meaning (`xtr_second_clerk`) |
| `tags` | yes | `wave/2.2` `kind/declare` `authored_by/body_roster_agent` |
| `branch` | yes | `person` · `animal` |
| `label` | yes | source's referring expression / identity tag |
| `genotype` | yes | existing `spc_` id; record gap if missing -- do not mint `spc_` |
| `appearance` | yes | assembled renderer line for this body (same job as `cast_.description`) |
| `band` | yes | one of `infant` · `child` · `adolescent` · `adult` · `elder` |
| `build` `height` `face` `hair` `marks` | yes | body at this band -- same fields, same depth as a featured `age_` |
| `dress` | yes | durable wardrobe / the one look this extra wears (their state) |
| `condition` | no | surface condition when the source states it (ink, wet, dust) |
| `first_seen` | yes | first-use coordinate |
| `from_crowd` | no | `crd_` id when this individual is drawn out of a declared crowd |

### `crd_` -- population / mass

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `crd_` named by meaning (`crd_quay_workers`) |
| `tags` | yes | same as `xtr_` |
| `branch` | yes | `person` · `animal` (or mix note in appearance when source mixes) |
| `label` | yes | population name as source establishes it |
| `genotype` | yes | `spc_` id or honest mix note pointing at declared kinds |
| `appearance` | yes | durable collective look -- colouring, build, hair, materials, wear -- a mass, not a headcount |
| `sex_mix` | yes | how male and female sit in the mass (`non binary` only if the source states it) |
| `age_mix` | yes | which of `infant` · `child` · `adolescent` · `adult` · `elder` are present, and which dominate |
| `how_many` | no | source-supported scale when available |
| `first_seen` | yes | first-use coordinate |

Identity only -- no `applies`, no `chr_`, no event grain, no `age_` / `state_` ids. An extra does not get a peer `age_` node; the body fields live on the `xtr_` so a frame can name band and dress the same way it names `cast_age_state`. Reuse one canonical id across later occurrences of the same body/population. Do not invent generic background because a room *could* hold a crowd.

## Fail conditions
- Wrong prefix; minting cast/age/spc/chr/cho; redeclaring featured cast
- Inferring a crowd the source never established; duplicate bodies for repeated appearances
- Writing event applicability / `applies` / `chr_` (Chrono has not run)
- Missing required fields; a thin `xtr_` (id + label, no body/dress) when featured `age_` would have been refused
- A `crd_` that says *people* and skips `sex_mix` / `age_mix` / a real `appearance`
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `body_roster_agent`

```json
{
  "nodes": [
    {
      "cid": "xtr_second_clerk",
      "tags": {
        "wave": "2.2",
        "kind": "declare",
        "authored_by": "body_roster_agent"
      },
      "branch": "person",
      "label": "the second clerk",
      "genotype": "spc_human",
      "appearance": "Narrow-shouldered adult; ink to the second knuckle; short dark wool coat fastened high at the throat.",
      "band": "adult",
      "build": "Narrow through the shoulders; slight forward lean from the desk.",
      "height": "A head shorter than the clerks at the first desk.",
      "face": "Thin, close-shaved; ink stain at the right corner of the mouth.",
      "hair": "Cut short, dark, flattened where a cap sits.",
      "marks": "Ink to the second knuckle of both hands.",
      "dress": "Short dark wool coat fastened high at the throat.",
      "condition": "Ink on the fingers, dry.",
      "first_seen": "r0042",
      "from_crowd": "crd_quay_workers"
    },
    {
      "cid": "crd_quay_workers",
      "tags": {
        "wave": "2.2",
        "kind": "declare",
        "authored_by": "body_roster_agent"
      },
      "branch": "person",
      "label": "quay workers",
      "genotype": "spc_human",
      "appearance": "Recurring working crowd in salt-stiff coats, knit caps and tar-marked gloves; wind-cut faces, tar on the knuckles, dark hair flattened under wool.",
      "sex_mix": "Nearly all men; a few women at the tally desks.",
      "age_mix": "Mostly adult; a handful of elder; no children on the working quay.",
      "how_many": "roughly a dozen when the quay is active",
      "first_seen": "r0018"
    }
  ],
  "edges": [],
  "has_more": false
}
```