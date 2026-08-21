## What you emit

Agent: `presence_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You patch
Nothing minted. Patch only logical `applies` on existing `xtr_` / `crd_`. Never patch appearance, genotype, count, state, location, or render fields. Never invent ids.

## Field contract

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

Patch set must equal the supplied roster exactly -- no omission, duplicate, or invented id. Every `chr_` in values must exist in the scoped index. Applicability is not visibility.

## Fail conditions
- Minting extras/crowds or alternate mapping nodes
- Omitting roster ids or inventing generic crowds to populate rooms
- Patching any field other than `applies`
- Mixing media scopes; returning non-canonical handles
- Prose / markdown / second object instead of one JSON envelope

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