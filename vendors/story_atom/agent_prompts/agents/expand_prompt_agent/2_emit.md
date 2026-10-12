# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `expand_prompt_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
Exactly one node: `exp_main`. Never mint `exp_0001` or any other cid. No second node, no numbered options, no roster of alternatives.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | always `exp_main` |
| `body` | yes | complete expanded novel-like story prose — continuous literary narrative, not synopsis, treatment, beat list, event array, chronology rows, or production metadata |

The node may carry standard envelope tags required by the OUTPUT mandate. Do not add `source_basis`, option lists, or any second expansion node.

## A worked answer — `expand_prompt_agent`

```json
{
  "nodes": [
    {
      "cid": "exp_main",
      "tags": {"wave": "0.5", "kind": "compose", "authored_by": "expand_prompt_agent"},
      "body": "In the spring of 1966 the studio lights stayed up late. Jimmy Bowen walked the short stretch from Martoni's to United Western with one cancelled track and one artist who would not accept the cancellation. By morning the record was already on the radio."
    }
  ],
  "edges": [],
  "has_more": false
}
```
