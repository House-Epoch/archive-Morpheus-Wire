# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `presence_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You patch
Nothing minted. Patch only logical `applies` on existing `xtr_` / `crd_`. Never patch appearance, genotype, count, state, location, or render fields. Never invent ids.

## Structure

Envelope:

| Field | Req | Contents |
|------|-----|----------|
| `patches[]` | yes | one record per roster `xtr_`/`crd_` |
| `has_more` | yes | false when closed; true only with `missing_upstream` |
| `missing_upstream[]` | cond | concise source-grounded descriptions of undeclared bodies; only with `has_more: true` |

### Each patch

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | existing `xtr_` or `crd_` from supplied roster |
| `field` | yes | always `applies` |
| `value` | yes | scoped `chr_` ids where that identity applies; `[]` if absent from every scoped event |

Patch set must equal the supplied roster exactly -- no omission, duplicate, or invented id.

## A worked answer — `presence_agent`

```json
{
  "patches": [
    {
      "cid": "crd_lu_xian_patrons",
      "field": "applies",
      "value": ["chr_0003", "chr_0004", "chr_0005"]
    },
    {
      "cid": "xtr_second_clerk",
      "field": "applies",
      "value": ["chr_0012", "chr_0013"]
    },
    {
      "cid": "crd_quay_morning",
      "field": "applies",
      "value": ["chr_0001", "chr_0002"]
    }
  ],
  "has_more": false
}
```
