## What you emit

Agent: `prop_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`prop_` (named) and owned `mode_` (`mode_<prop_slug>_<condition>`). Copy owner slug from the parent `prop_` cid exactly. Never mint `loc_`, `subloc_`, `state_`, `cast_`.

## Field contract

### `prop_` nodes

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `prop_` id |
| `tags` | yes | `wave/2` `kind/declare` `authored_by/prop_agent` |
| `name` | yes | canonical name |
| `aliases[]` | yes | expressions + `first_seen` |
| `first_seen` | cond | first-use source coordinate when attested; omit on graph-authored objects |
| `description` | yes | the object alone: material, scale, age, make, condition, marks |
| `function` | yes | what it is for |
| `operation` | yes | how used / how it sits in a hand, where the story shows use |
| `modes[]` | yes | peer `mode_` ids (empty only when none shown) |
| `seen` | yes | `true` if ever present; `false` if only spoken of |
| `entered` | no | `true` only when a scene happens *inside* the object |

Every `modes[]` id has exactly one peer top-level `mode_` node; every top-level `mode_` appears in exactly one prop's `modes[]`.

### `mode_` nodes

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `mode_<prop_slug>_<name>` |
| `tags` | yes | same wave/kind/authored_by pattern |
| `name` | yes | condition word (`lit`, `open`, `broken`...) |
| `appearance` | yes | what it looks like in this mode -- object alone |
| `cause` | yes | what put it in this mode (story-produced) |
| `edges[]` | yes | `[{"to": "<parent prop_ cid>", "type": "belongs_to"}]` |

`description` / `appearance` never name holder, place, light, or later plot. Spoken-only props: `seen: false`, no modes.

## Fail conditions
- Wrong prefix; orphan/duplicate modes; mode owner slug not matching parent
- Fixtures as props; speculative modes; two modes with same appearance
- Holder/place/light inside description; `unknown`/`n/a` placeholders
- Minting foreign ids; prose / markdown / second object instead of one JSON envelope

## A worked answer — `prop_agent`

```json
{
  "nodes": [
    {
      "cid": "prop_ledger",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "prop_agent"
      },
      "name": "the ledger",
      "aliases": [
        {"expression": "the ledger", "first_seen": "r0412"},
        {"expression": "the book", "first_seen": "r0458"}
      ],
      "first_seen": "r0412",
      "description": "Quarto account book, sealing-wax red under dirt, pasteboard with half-leather spine black at head and tail. Brass clasp bent so it needs a press. Fore-edge grey for two thirds, clean white for the last.",
      "function": "record of what the quay is owed and by whom",
      "operation": "Opened flat on a counter with both hands; clasp pressed with a thumb before the cover lifts.",
      "modes": ["mode_ledger_shut", "mode_ledger_open"],
      "seen": true
    },
    {
      "cid": "mode_ledger_shut",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "prop_agent"
      },
      "name": "shut",
      "appearance": "Clasp seated; red boards closed; fore-edge a hard two-colour line.",
      "cause": "resting state left deliberately at the counting house",
      "edges": [{"to": "prop_ledger", "type": "belongs_to"}]
    },
    {
      "cid": "mode_ledger_open",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "prop_agent"
      },
      "name": "open",
      "appearance": "Flat and wide; spine cracked back; two ruled columns of upright hand; clasp hanging off the near edge.",
      "cause": "pressed open with a thumb and both hands",
      "edges": [{"to": "prop_ledger", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
```