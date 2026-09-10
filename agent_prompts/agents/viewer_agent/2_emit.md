# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `viewer_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`vw_` only -- ordinal keyed to `chr_` (`vw_0117` annotates `chr_0117`). Never invent a `vw_` for a missing `chr_`. This emit is the ordinary story-order trace: one node per assigned `chr_`, no `retrace_of`. A later post-cut invocation, when the runner names that mode, mints new ordinals and sets `retrace_of`.

## Structure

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
| `retrace_of` | omit | reserved for a separate post-cut invocation |

One entry per assigned chrono event in this interval, in story order. Cite `spk_` / `dlgx_` / `nar_` / `lore_` ids for evidence -- no extent. Do not emit `has_more`. Coverage of this interval is complete or the call failed. Later intervals are separate calls with their own assigned ids.

## A worked answer — `viewer_agent`

This example assumes the assigned event set contains only `chr_0031` and
`chr_0032`. Return every assigned event. Copy the active scope from the
runtime mandate; example scope values and story identities are illustrative,
never defaults.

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
    }
  ],
  "edges": []
}
```
