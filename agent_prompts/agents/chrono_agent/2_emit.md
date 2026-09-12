# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `chrono_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`lane_` and `chr_` only. Lanes first, then bullets in mint order (`chr_0001`, zero-padded four). Source-backed bullets keep source order; graph-authored bullets take their proper story position in the same list. Never mint any other prefix. Never reuse or restart counters.

## Structure

### `lane_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `lane_2` -- ordinal, not zero-padded |
| `name` | yes | lane in the story's terms |
| `relation` | yes | `present` · `prior` · `later` · `parallel` · `unplaced` |

### `chr_` bullet

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `chr_0031` -- sequential in mint/index order |
| `lane` | yes | owning `lane_` id |
| `line` | yes | one temporal happening in ids — never “A and later B”, never a next-day jump; what is occurring while any attached `spk_` is spoken, or one verbal-act cue when speech is needed without `spk_` |
| `extent` | cond | source range for source-backed happening; omit on graph-authored-only happening |
| `participants[]` | yes | declared `cast_` / `xtr_` / `crd_` / `loc_` / `subloc_` / `prop_` / `mode_` actually participating in this happening |
| `dialogue[]` | yes | the one `spk_` speech tag this happening holds — exactly one per speech-bearing `chr_`, never two, never a parent `dlg_` id; every registry `spk_` placed exactly once; empty on verbal cues for later `dlgx_` |
| `lane_seq` | yes | position within its lane in story order |
| `grain_check` | no | semantic consistency note when useful; record a `cho_` place/path divergence here; never rows-per-event arithmetic as a quality target |
| `warrant` / `authored_from` | graph | required for graph-authored events; omit `extent`, invent no `spk_`, tag freedom tier |

### Runtime-owned fields

Do not emit `grain`, `sweep_close`, or node `edges`. The run's scope policy owns the
event-grain directive once; the runtime derives `delivers` from `dialogue[]` and
`participates_in` from `participants[]` (except `mode_`). Do not repeat wave,
kind, scope, or authored_by tags: execution identity comes from this call.
The chronology still requires every registry speech unit exactly once. There
is no continuation flag and no event-count ceiling. Return the whole chronology.

A `chr_` is one selectable canonical happening in story time with one dominant story motion. A night-to-morning change, a request then an answer, or an arrival then a listen are separate `chr_`.

## A worked answer — `chrono_agent`

```json
{
  "nodes": [
    {
      "cid": "lane_1",
      "name": "the harbour night",
      "relation": "present"
    },
    {
      "cid": "chr_0001",
      "lane": "lane_1",
      "line": "cast_ren faces cast_sett at loc_harbour over prop_ledger",
      "extent": [
        "r0009",
        "r0014"
      ],
      "participants": [
        "cast_ren",
        "cast_sett",
        "loc_harbour",
        "prop_ledger"
      ],
      "dialogue": [
        "spk_dlg_0001_0001"
      ],
      "lane_seq": 1
    }
  ],
  "edges": []
}
```
