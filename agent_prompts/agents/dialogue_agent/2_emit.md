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
| `source_quote` | yes | Unique contiguous verbatim source excerpt containing the complete delivery and enough context to locate it |
| `mode` | yes | quoted, indirect, implied, thought, written, sung, or narration |
| `line` | yes | Verbatim source wording; retained because current speech segmentation and downstream readers require it |
| `addressee` | source-established only | Exact canonical identities; omit when absent |
| `attribution` | source-established only | tagged, alternation, context, inferred, or unnamed; attribution provenance, not performance |
| `tone`, `delivery` | explicit source evidence only | Short quoted source cue; omit when not stated. Never author performance prose |

Do not emit inferred voice_source, distance, tense, access, or overlap commentary.
Legacy stored fields remain readable; new extraction does not own those judgments.
`indirect` and `implied` line text is the source report, never invented playable words.
A quote interrupted by attribution may be joined without changing its words; include
the intervening attribution in `source_quote` at its original position and preserve
all words of `line` in source order within the quote. The quote must be unique within one source file; expand it with
surrounding context when necessary. Do not emit `extent` or
`source_anchor_receipt`; the runtime resolves both from the immutable request grid.
No JSON null: omit absent optional fields.

Envelope: `nodes`, `edges`, `coverage`. Coverage records
`last_row_examined` equal to `source_last_row` and `silent` source ranges (empty
when none). A partial extraction is a failed artifact, not a continuation request.

## A worked answer — `dialogue_agent`

`tags` identify wave, kind and author; they do not add narrative interpretation.

```json
{
  "nodes": [{
    "cid": "dlg_0001", "speaker": "cast_ren",
    "line": "Wait for me.",
    "source_quote": "Wait for me.",
    "mode": "quoted"
  }],
  "edges": [],
  "coverage": {"last_row_examined": "r1503", "source_last_row": "r1503", "silent": []}
}
```
