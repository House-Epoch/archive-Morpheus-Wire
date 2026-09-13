# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output.

## What you emit

Agent: `viewer_agent`.

Return one minified JSON object in `viewer.inline_delta.v1`. Process the complete authored chronology in one call. Cover every event exactly once in the supplied story order. A partial response fails; no fan-out or continuation follows.

## Naming and tags

Use the existing chronology ordinals exactly. Semantic values are literal strings, never numeric text references. The runtime supplies fixed provenance tags.

## You mint

One `vw_` event row for each supplied `chr_`, with the matching ordinal and no new source or chronology identity.

## Structure

The envelope has `format` equal to `viewer.inline_delta.v1`, a complete `nodes` list. There is no shared text table.

### Authored strings

Write semantic prose directly where it belongs. Do not use text indices or a dictionary/table of strings. Keep prose concise without dropping distinctions, uncertainty, contested accounts or evidence. Cite canonical `spk_`, `dlgx_`, `nar_` and `lore_` IDs inside a statement where they support it. Do not paraphrase unchanged knowledge merely to create another state entry. A tension statement describes the current audience pressure, not a copied dialogue line or a universal filler for every event.

### Event rows

Each `nodes[]` row has:

| Field | Meaning |
|---|---|
| `cid` | Required `vw_` with the exact corresponding `chr_` ordinal. |
| `holds` | Optional explicit sequence edit to audience knowledge, as defined below. |
| `withheld` | Optional explicit sequence edit to actively withheld questions. |
| `asymmetry` | Optional explicit sequence edit to audience/character knowledge differences. |
| `disclosed` | Required list of `[authored_string, how]`, where how is `shown`, `stated` or `implied`. Usually empty; restatement is not disclosure. |
| `tension` | Required prose describing what the audience waits for or fears at this event. |
| `delivery` | Required `reveal`, `confirmation`, `escalation`, `relief`, `restatement` or `misdirection`. |

The runtime derives `chr_id` from the exact matching ordinal and supplies fixed wave/kind/scope/authored_by tags. Do not emit those duplicates, freeform fields, edges, body, or retrace_of. This is the story-order trace, not a post-cut retrace.

### Explicit state edits

Each of `holds`, `withheld`, `asymmetry` starts as an empty ordered list. Omitting the field means **carry its preceding list exactly unchanged**. To change a list, emit `[keep, append]`: retain exactly its first `keep` entries, discard the remaining suffix, then append the literal strings in `append`. Use the longest unchanged prefix. Examples:

- `[3, ["Ren has hidden the account."]]` retains three prior entries and appends that exact statement.
- `[2, []]` retains the first two entries and removes the rest.
- `[0, []]` explicitly clears the list.
- On the first event `[0, ["Ren owns the ledger.", "Sett can read it."]]` establishes two pieces of knowledge.

Do not emit a cumulative prose list. Do not repeat an identical statement within a state. All semantic additions, removals and revisions are yours to author explicitly. The runtime does not infer holds from disclosed: a disclosure and the audience's current interpretation may differ. The decoded canonical graph retains the complete holds/withheld/asymmetry arrays for downstream readers.

This removes repeated state from the paid response; it does not summarize or discard it. Review completeness and references across the whole chronology before emitting. The provider output ceiling still applies; do not pad or repeat content to fill it. A truncated answer cannot be accepted.

## A worked answer — `viewer_agent`

Assume the entire authoritative chronology contains `chr_0031`, `chr_0032` in that order. Identity and story text below are illustrative, never defaults.

```json
{
  "format": "viewer.inline_delta.v1",
  "nodes": [
    {
      "cid": "vw_0031",
      "holds": [
        0,
        [
          "Ren keeps a handwritten quay account, shown when he opens the ledger."
        ]
      ],
      "withheld": [
        0,
        [
          "What the debt was for remains deliberately unanswered."
        ]
      ],
      "disclosed": [
        [
          "Ren keeps a handwritten quay account, shown when he opens the ledger.",
          "shown"
        ]
      ],
      "tension": "The audience waits for Sett to explain the account.",
      "delivery": "reveal"
    },
    {
      "cid": "vw_0032",
      "disclosed": [],
      "tension": "Sett refuses to explain; the question remains.",
      "delivery": "restatement"
    }
  ]
}
```
