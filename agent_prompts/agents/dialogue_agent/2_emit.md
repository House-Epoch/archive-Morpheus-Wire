# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `dialogue_agent`.

## Naming and tags

Copy canonical body identities exactly; mint only source-ordered dialogue IDs.

## You mint

Mint only `dlg_` ordinals in source order, one record per uninterrupted source
utterance or reported verbal act. Read the entire normalized source in one call.
Do not split an utterance for duration or word count: mechanical `spk_` segmentation
runs afterward. Never invent words, source coordinates, speakers or chronology.

## Structure

| Field | Required | Authority |
|---|---|---|
| `cid` | yes | Unique `dlg_` ordinal in source order |
| `speaker` | conditional | Exact declared `cast_`, `xtr_` or `crd_`; omit if unresolved |
| `speaker_gap` | when unresolved | Source expression and `first_seen` row; do not invent a registry identity |
| `extent` | yes | Narrowest true source coordinate range containing the complete delivery |
| `mode` | yes | quoted, indirect, implied, thought, written, sung, or narration |
| `line` | yes | Verbatim source wording; retained because current speech segmentation and downstream readers require it |
| `addressee` | source-established only | Exact canonical identities; omit when absent |
| `attribution` | source-established only | tagged, alternation, context, inferred, or unnamed; attribution provenance, not performance |
| `tone`, `delivery` | explicit source evidence only | Short quoted source cue; omit when not stated. Never author performance prose |

Do not emit inferred voice_source, distance, tense, access, or overlap commentary.
Legacy stored fields remain readable; new extraction does not own those judgments.
`indirect` and `implied` line text is the source report, never invented playable words.
A quote interrupted by attribution may be joined without changing its words; cite
all source rows it spans. No JSON null: omit absent optional fields.

Envelope: `nodes`, `edges`, `coverage`, `has_more`. Coverage records
`last_row_examined` equal to `source_last_row` and `silent` source ranges (empty
when none). A partial extraction is a failed artifact, not a continuation request.

## A worked answer — `dialogue_agent`

`tags` identify wave, kind and author; they do not add narrative interpretation.

```json
{
  "nodes": [{
    "cid": "dlg_0001",
    "tags": {"wave": "2.5", "kind": "extract", "authored_by": "dialogue_agent"},
    "speaker": "cast_ren",
    "line": "Wait for me.",
    "extent": [421, 421],
    "mode": "quoted"
  }],
  "edges": [],
  "coverage": {"last_row_examined": "r1503", "source_last_row": "r1503", "silent": []},
  "has_more": false
}
```
