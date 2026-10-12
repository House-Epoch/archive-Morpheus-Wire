# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `movement_action_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`mov_` only -- `mov_<chr_id>_<nnnn>` (`mov_chr_0031_0001`). Restart `0001` per primary owning event. Never mint bare `mov_0001`, never create/split/merge `chr_`.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `mov_chr_0031_0001` |
| `tags` | yes | include `chr/<id>`, `actor/<id>` plus wave/kind/scope/authored_by |
| `chr_events[]` | yes | owning `chr_` id(s); multi only for one continuous physical act |
| `kind` | yes | `action` · `reaction` · `contact` · `handling` · `traversal` · `dialogue_performance` · `crowd` |
| `actors[]` | yes | declared `cast_` / `xtr_` / `crd_` |
| `objects[]` | yes | declared `prop_` / environment ids; empty if none |
| `from` / `to` | yes | start/end place or pose (registry id and/or established phrase) |
| `means` | yes | how traversal/handling is done, or `null` |
| `duration` | no | event-local timing (incl. gaps between `spk_` / `dlgx_` speech) |
| `description` | yes | what the body does -- visible physical facts |
| `performance` | yes | how -- manner under active Arc; not Arc prose copy |
| `phases` | no | `{anticipation, execution, aftermath}` when they differ |
| `attested` | yes | `stated` · `implied` · `required` · `authored` |
| `source` | cond | coordinate range when performance is in source; omit/empty when `required` or `authored` |
| `warrant` | cond | why this physical realization is the existing action, not a new happening; **required** on `authored` |
| `authored_from[]` | cond | owning `chr_` / `cho_` / `state_` / identity ids; **required** on `authored` |
| `edges[]` | yes | graph links below |

### Required edges

| `type` | `to` | When |
|------|------|------|
| `performs_on` | each `chr_events[]` id | always |
| `performed_by` | each `actors[]` id | always |
| `in_state` | applicable `state_` | when state already authored for that actor on this stretch |
| `handles` | each `objects[]` id | when objects non-empty |

## A worked answer — `movement_action_agent`

```json
{
  "nodes": [
    {
      "cid": "mov_chr_0031_0001",
      "tags": {
        "wave": "3.5",
        "kind": "compose",
        "scope": "full-feature",
        "authored_by": "movement_action_agent",
        "chr": "chr_0031",
        "actor": "cast_ren"
      },
      "chr_events": ["chr_0031", "chr_0032"],
      "kind": "action",
      "actors": ["cast_ren"],
      "objects": ["prop_ledger"],
      "from": "the near side of the counter, two paces inside the door",
      "to": "the counter itself, hand still on the cover",
      "means": null,
      "duration": "About four seconds, filling the gap between spk_dlg_0041_0001 and spk_dlg_0042_0001.",
      "description": "Brings the ledger from under the near arm, squares it to the counter edge with both hands, sets it down harder than needed, keeps the right hand on it.",
      "performance": "Deliberate to the point of ceremony; no hurry. Extra force on the set-down is the only uncontrolled part.",
      "phases": {
        "anticipation": "Book out from under the arm, turned square; both hands on it, weight forward.",
        "execution": "Lands flat; clasp rings once against the counter.",
        "aftermath": "Right hand stays flat on the cover through Sett's answer."
      },
      "attested": "stated",
      "source": [412, 428],
      "edges": [
        {"to": "chr_0031", "type": "performs_on"},
        {"to": "chr_0032", "type": "performs_on"},
        {"to": "cast_ren", "type": "performed_by"},
        {"to": "state_ren_harbour_coat", "type": "in_state"},
        {"to": "prop_ledger", "type": "handles"}
      ]
    },
    {
      "cid": "mov_chr_0033_0001",
      "tags": {
        "wave": "3.5",
        "kind": "compose",
        "scope": "full-feature",
        "authored_by": "movement_action_agent",
        "chr": "chr_0033",
        "actor": "cast_ren"
      },
      "chr_events": ["chr_0033"],
      "kind": "traversal",
      "actors": ["cast_ren"],
      "objects": ["prop_ledger"],
      "from": "subloc_harbour_countinghouse",
      "to": "loc_harbour_front",
      "means": "on foot, ledger clamped under the near arm",
      "duration": "Length of the sea wall -- about two minutes.",
      "description": "Out the door, along the quay, down three steps, along the wall until the counting house is behind him.",
      "performance": "Faster than he came; ceremony gone from how he carries the book.",
      "attested": "implied",
      "source": [438, 441],
      "edges": [
        {"to": "chr_0033", "type": "performs_on"},
        {"to": "cast_ren", "type": "performed_by"},
        {"to": "state_ren_harbour_coat", "type": "in_state"},
        {"to": "prop_ledger", "type": "handles"}
      ]
    },
    {
      "cid": "mov_chr_0034_0001",
      "tags": {
        "wave": "3.5",
        "kind": "compose",
        "scope": "full-feature",
        "authored_by": "movement_action_agent",
        "chr": "chr_0034",
        "actor": "cast_ren",
        "freedom": "balanced"
      },
      "chr_events": ["chr_0034"],
      "kind": "contact",
      "actors": ["cast_ren", "cast_vale"],
      "objects": [],
      "from": "two paces off Vale, weight on the back foot",
      "to": "the planted left foot, right fist recovered across the body",
      "means": null,
      "description": "Plants the left foot, turns through hip and shoulder, drives the right fist across Vale's jaw, recovers onto the planted foot.",
      "performance": "Committed, short, no flourish; the force is in the hip, not a wind-up.",
      "phases": {
        "anticipation": "Left foot plants; shoulder loads.",
        "execution": "Fist crosses the jaw.",
        "aftermath": "Recovery step; Vale's head turns with the contact."
      },
      "attested": "authored",
      "warrant": "chr_0034 is already the punch. Stance, weight shift, contact path, and recovery are how that existing action physically happens, not another happening.",
      "authored_from": ["chr_0034", "cast_ren", "cast_vale"],
      "edges": [
        {"to": "chr_0034", "type": "performs_on"},
        {"to": "cast_ren", "type": "performed_by"},
        {"to": "cast_vale", "type": "performed_by"}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
