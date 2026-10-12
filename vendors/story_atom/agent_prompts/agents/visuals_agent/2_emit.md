# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `visuals_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`vis_` only -- named by the spec (`vis_main`; extra only when the piece truly carries more than one). Never mint `aes_`, `cul_`, `spc_`, `loc_`.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `vis_` id |
| `tags` | yes | `wave/1` `kind/interpret` `authored_by/visuals_agent` |
| `palette` | yes | closed role set below; omit a role only when source gives nothing |
| `palette_logic` | yes | why this scheme, what it means, and **when it breaks** (or state that it never does) |
| `contrast` | yes | how far light-to-dark pushes, and where hardest |
| `light_behaviour` | yes | sources, quality, direction tendencies, what shadows do |
| `texture` | yes | surfaces, condition, edge behaviour -- never manufacture of the image |
| `depth` | yes | layer separation; what stays readable behind a person |
| `signature_image` | yes | one recurring composition (what/where/light), not a plot moment |
| `evidence[]` | yes | evidence ranges, never extent |
| `kind` | yes | `stated` · `implied` |

### `palette` roles (closed; never rename)

| Role | Contents |
|------|----------|
| `ground` | base of most of the frame -- `{value, where}` |
| `flesh` | how skin reads against ground |
| `accent` | colour that means something when it appears |
| `void` | what the darks are made of |
| `signal` | reserved for danger / arrival / turn |

Described values, not hex/Kelvin/f-stops.

## A worked answer — `visuals_agent`

```json
{
  "nodes": [
    {
      "cid": "vis_main",
      "tags": {
        "wave": "1",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "visuals_agent"
      },
      "palette": {
        "ground": {"value": "cold green-grey like harbour water under cloud", "where": "water, wet stone, sky, most exteriors"},
        "flesh": {"value": "weathered and ruddy at hands and face, bloodless elsewhere", "where": "hands and faces"},
        "accent": {"value": "tarnished brass, warm and low", "where": "ledger clasp, counting-house lamp, good-coat buttons"},
        "void": {"value": "warm brown-black like tar", "where": "doorways, night water, deep interiors"},
        "signal": {"value": "dull sealing-wax red", "where": "ledger binding only"}
      },
      "palette_logic": "Cold ground, warm accent, never mixed in the same third of frame. Breaks once: night counting house, lamp floods and ground colour disappears.",
      "contrast": "Wide and soft outdoors; hard and narrow in lamplit interiors.",
      "light_behaviour": "One source, usually low and to one side. Hard shadows indoors; barely present outdoors under cloud. Nothing lit from behind.",
      "texture": "Matte, salt-dulled, scratched at hand height. Hard edges where dry materials meet; soft wherever wet.",
      "depth": "Three layers always legible: near silhouette, subject, harbour behind. Never lose what is behind a person.",
      "signature_image": "A figure small and centred against a sea wall running out of frame right; flat light sky above, flat dark water below.",
      "evidence": ["r0006-r0031", "r0412-r0428"],
      "kind": "implied"
    }
  ],
  "edges": [],
  "has_more": false
}
```
