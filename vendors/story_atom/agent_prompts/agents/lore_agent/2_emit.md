# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `lore_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`lore_` only -- named (history and world-condition entries share the namespace). Never mint `chr_`, `lane_`, `cul_`, `spc_`, `fac_`. Flashbacks the source *shows* belong to chrono; history the source *refers to* is yours.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `lore_the_wall` / `lore_rider_speed` |
| `name` | yes | source name or descriptive handle |
| `account` | yes | free prose: what happened, what changed, what remained |
| `touches[]` | yes | `cast_` / `loc_` / `prop_` / `cul_` / `spc_` / `fac_` ids affected |
| `residue` | yes | present leftover a reader can see (not a one-off mention) |
| `era` | yes | source's own terms -- never a calendar you invent |
| `constraints[]` | yes | what is not possible here (world limits) |
| `evidence[]` | yes | coordinate ranges and/or `spk_` ids (evidence, not extent) |
| `kind` | yes | `stated` · `implied` |
| `contested` | no | when source gives conflicting accounts; record both, do not resolve |

No residue => do not emit.

## A worked answer — `lore_agent`

```json
{
  "nodes": [
    {
      "cid": "lore_the_wall",
      "tags": {"wave": "3", "kind": "interpret", "scope": "full-feature", "authored_by": "lore_agent"},
      "name": "the night the west wall came down",
      "account": "Twenty years before the piece opens, forty feet of the west sea wall went in one night tide. Spring tides then overran the quay; the channel behind the rings was cut; every building in the row carries a green tide-line at four feet over an older two-foot line. Company and town each blame the other; the piece never adjudicates. What is agreed: Company right over the channel has been worth more every year since.",
      "touches": ["loc_harbour", "fac_pilots_company", "cast_sett", "cul_harbour_idiom"],
      "residue": "Rubble at the west wall foot; channel behind quay rings; four-foot green tide-line with older two-foot line under it.",
      "era": "twenty years back -- always \"before the wall\" / \"since the wall\", never a year",
      "constraints": [
        "no vessel comes through the channel without a Company pilot",
        "the town cannot raise the money to rebuild"
      ],
      "evidence": ["spk_dlg_0088_0001", "spk_dlg_0089_0001", "r1204-r1219", "r0891-r0902"],
      "kind": "stated",
      "contested": "Two spoken accounts from interested parties; audience holds a dispute, not a fact."
    }
  ],
  "edges": [],
  "has_more": false
}
```
