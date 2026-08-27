## What you emit

Agent: `movement_action_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`mov_` only -- `mov_<chr_id>_<nnnn>` (`mov_chr_0031_0001`). Restart `0001` per primary owning event. Never mint bare `mov_0001`, never create/split/merge `chr_`. In this one call, emit every load-bearing physical performance across the `chr_` index and edge each `mov_` to the events and actors it covers.

## Field contract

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
| `attested` | yes | `stated` · `implied` · `required` |
| `source` | cond | coordinate range when performance is in source; omit/empty when `required` |
| `edges[]` | yes | graph links below |

### Required edges

| `type` | `to` | When |
|------|------|------|
| `performs_on` | each `chr_events[]` id | always |
| `performed_by` | each `actors[]` id | always |
| `in_state` | applicable `state_` | when state already authored for that actor on this stretch |
| `handles` | each `objects[]` id | when objects non-empty |

No camera, dialogue text, invented people/props/paths, or decorative biomechanics.

## Fail conditions
- Missing `performs_on` / `performed_by`; inventing `state_` / cast / travel bridges
- Quoting/paraphrasing dialogue; copying Arc thesis into `performance`
- Fake `source` on `attested: required`; spanning unrelated `chr_`
- Medium-variant performance; rewriting Chrono/Cho
- Prose / markdown / second object instead of one JSON envelope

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
    }
  ],
  "edges": [],
  "has_more": false
}
```