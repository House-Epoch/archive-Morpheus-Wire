# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `blocking_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You patch
Mint nothing. Patch only `frame_` or `panel_` picture nodes. Owned fields: `position` (every picture) and `bearing` (once, on the chunk's first picture). Never patch `scene_` / `page_` / `cut_`.

## Structure

Patch envelope row: `{cid, field, value}` where `field` is `position` or `bearing`.

### `field: "bearing"` -- once on first picture

| Field | Req | Contents |
|------|-----|----------|
| `bearings[]` | yes | per visited place: `{place, wrap, degrees, why}` from declared wrap only |

### `field: "position"` -- per frame

| Field | Req | Contents |
|------|-----|----------|
| `staging` | yes | prose: open on `view`/wedge, then every **visible** body/prop pose |
| `mark[]` | yes | one short entry per visible subject |
| `reuse` | no | piggyback the **nearest earlier eligible** same-chunk frame in delivery order if >=75% same picture |

### Each `mark[]` row

| Field | Req | Contents |
|------|-----|----------|
| `subject` | yes | `cast_` / `xtr_` / `prop_` / `crd_` |
| `placement` | yes | where / how held |
| `facing` | people | `front` / `side` / `profile` / `back` / `partial` -- omit on props |
| `looking` | people | gaze/attention target -- omit on props |
| `mark` | yes | `attested` / `placed` |
| `from` | yes | source words or `mov_` handle (no coordinates) |

### Optional `reuse`

| Field | Req | Contents |
|------|-----|----------|
| `of` | yes | the nearest earlier eligible `frame_` / `panel_` in this chunk by delivery order |
| `same` | yes | integer 75-100 |
| `difference` | yes | what changed -- not a restatement of what stayed |

Stage only who this camera sees. No `as before`. No light/sound.

Never emit a bare continuity flag. Continuity is an exact authored pointer: scan
backward in delivery order and choose the first earlier picture that clears the
75% visible-picture gate. If none clears it, omit `reuse`. Do not skip a nearer
eligible picture for an older one, and do not point forward or across chunks.

## A worked answer — `blocking_agent`

```json
{
  "patches": [
    {
      "cid": "frame_scene_0012_0001",
      "field": "bearing",
      "value": {
        "bearings": [
          {
            "place": "subloc_harbour_countinghouse",
            "wrap": "radial",
            "degrees": "180",
            "why": "Counter and shut inner door -- measured from the street-door zero."
          }
        ]
      }
    },
    {
      "cid": "frame_scene_0012_0001",
      "field": "position",
      "value": {
        "staging": "Faces rad_180 -- the counter. cast_ren near side, weight forward on one hand pinning prop_ledger shut under the palm; clasp toward the far side. Rest of body above frame. xtr_clerk_harbour stands mid behind the counter edge.",
        "mark": [
          {
            "subject": "cast_ren",
            "placement": "near side of counter, hand flat on ledger",
            "facing": "partial",
            "looking": "down at prop_ledger",
            "mark": "attested",
            "from": "mov_chr_0031_0001"
          },
          {
            "subject": "xtr_clerk_harbour",
            "placement": "mid behind the counter edge",
            "facing": "front",
            "looking": "toward cast_ren and the ledger",
            "mark": "attested",
            "from": "frame_scene_0012_0001 presence"
          },
          {
            "subject": "prop_ledger",
            "placement": "shut under palm, clasp toward far side",
            "mark": "placed",
            "from": "source states shut; clasp direction supplied"
          }
        ]
      }
    }
  ],
  "has_more": false
}
```
