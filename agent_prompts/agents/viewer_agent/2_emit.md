## What you emit

Agent: `viewer_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`vw_` only -- ordinal keyed to `chr_` (`vw_0117` annotates `chr_0117`). Never invent a `vw_` for a missing `chr_`. Re-traces after a cut take next free ordinals and set `retrace_of`. Never reuse ids.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `vw_` matching `chr_` number on story-order trace |
| `chr_id` | yes | annotated event |
| `holds[]` | yes | cumulative audience knowledge by now |
| `disclosed[]` | yes | new this event: `{what, how}` with `how` = `shown` · `stated` · `implied` (often empty) |
| `withheld[]` | yes | what the piece is actively keeping back (raised, unanswered) |
| `asymmetry[]` | yes | who on the page knows less/more than the reader |
| `tension` | yes | prose -- what audience waits for or fears |
| `delivery` | yes | reveal · confirmation · escalation · relief · restatement · misdirection |
| `retrace_of` | no | prior `vw_` id on post-cut re-trace only |

One entry per chrono event in story order. Carry `holds[]` forward; restatement is not disclosure. Cite `dlg_` / `dlgx_` / `nar_` / `lore_` ids for evidence -- no extent.

## Fail conditions
- Treating most events as reveals; listing trivia in `withheld[]`
- Independent numbering; minting `vw_` without matching `chr_`
- Softening withholds for anticipated cuts; numeric tension scores
- Segmenting events; authoring content; prescribing shots
- Reading sibling 3.5 agents; reproducing dialogue text
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `viewer_agent`

```json
{
  "nodes": [
    {
      "cid": "vw_0031",
      "tags": {"wave": "3.5", "kind": "interpret", "scope": "full-feature", "authored_by": "viewer_agent"},
      "chr_id": "chr_0031",
      "holds": [
        "there is a quay account and Ren keeps it",
        "Sett has owed against it for a long time, length unstated",
        "the west wall has been open for twenty years and the Company benefits"
      ],
      "disclosed": [
        {"what": "the debt is exactly eleven years old", "how": "stated"},
        {"what": "Ren has been keeping the record himself by hand the whole time", "how": "shown"}
      ],
      "withheld": [
        "what the debt is actually for",
        "which account of the wall is true; audience holds both"
      ],
      "asymmetry": [
        "Audience has known since chr_0014 that Ren's hand goes wrong in the eighth year. Ren does not until chr_0067."
      ],
      "tension": "Waiting for the number to be answered rather than absorbed; afraid Ren spends his leverage in a room with a clerk.",
      "delivery": "reveal"
    },
    {
      "cid": "vw_0032",
      "tags": {"wave": "3.5", "kind": "interpret", "scope": "full-feature", "authored_by": "viewer_agent"},
      "chr_id": "chr_0032",
      "holds": [
        "there is a quay account and Ren keeps it",
        "Sett has owed against it for a long time, length unstated",
        "the west wall has been open for twenty years and the Company benefits",
        "the debt is exactly eleven years old",
        "Ren has been keeping the record himself by hand the whole time"
      ],
      "disclosed": [],
      "withheld": [
        "what the debt is actually for",
        "which account of the wall is true; audience holds both"
      ],
      "asymmetry": ["the eighth-year error still stands between audience and both men"],
      "tension": "Nothing new; Sett refuses the book without being told what is in it.",
      "delivery": "restatement"
    },
    {
      "cid": "vw_0148",
      "tags": {"wave": "3.5", "kind": "interpret", "scope": "full-feature", "authored_by": "viewer_agent"},
      "chr_id": "chr_0031",
      "retrace_of": "vw_0031",
      "holds": [],
      "disclosed": [],
      "withheld": [],
      "asymmetry": [],
      "tension": "Read first in the cut, the number lands on an audience holding nothing -- a man putting a book down and saying a number.",
      "delivery": "misdirection"
    }
  ],
  "edges": [],
  "has_more": false
}
```