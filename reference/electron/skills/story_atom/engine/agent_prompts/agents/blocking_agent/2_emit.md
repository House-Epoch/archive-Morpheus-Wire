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
| `reuse` | when it continues | `{of, same, difference}` -- the **nearest earlier** same-chunk picture this shot continues, if >=50% of what this camera sees is that picture |

### Each `mark[]` row

| Field | Req | Contents |
|------|-----|----------|
| `subject` | yes | `cast_` / `xtr_` / `prop_` / `crd_` |
| `placement` | yes | where / how held |
| `facing` | people | `front` / `side` / `profile` / `back` / `partial` -- omit on props |
| `looking` | people | gaze/attention target -- omit on props |
| `mark` | yes | `attested` / `placed` |
| `from` | yes | source words or `mov_` handle (no coordinates) |

### `reuse` -- the picture this shot continues

| Field | Req | Contents |
|------|-----|----------|
| `of` | yes | the nearest earlier `frame_` / `panel_` in this chunk by delivery order that this shot continues |
| `same` | yes | integer 50-100: how much of what **this camera sees** is already in that picture |
| `difference` | yes | one sentence of what to change in that picture -- written as an edit, never a restatement of what stayed |

Stage only who this camera sees. No `as before`. No light/sound.

Emit `reuse` on every picture after the first in a chunk unless a cut breaks
the chain: a new place, a new `view` that shows a different wall, a time jump,
or a picture whose subjects are all new. Same room, same people, same light,
a head turned or a hand moved, a step taken, a tighter or wider framing of the
same arrangement -- these continue, and the renderer edits the earlier still
instead of drawing the room again. Scan backward in delivery order and point at
the first earlier picture that clears 50%. Do not skip a nearer eligible picture
for an older one, and do not point forward or across chunks. `difference` is the
edit instruction the renderer reads first, so write it as one: *"Lyra's head is
now turned toward Lyron; the lantern is lifted to shoulder height."*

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
    },
    {
      "cid": "frame_scene_0012_0002",
      "field": "position",
      "value": {
        "staging": "Faces rad_180 -- the counter. cast_ren near side, hand lifted off prop_ledger and raised toward the clerk, palm open; ledger still shut. xtr_clerk_harbour mid behind the counter edge, leaning in.",
        "mark": [
          {
            "subject": "cast_ren",
            "placement": "near side of counter, hand raised toward the clerk, palm open",
            "facing": "partial",
            "looking": "at xtr_clerk_harbour",
            "mark": "attested",
            "from": "mov_chr_0031_0002"
          },
          {
            "subject": "xtr_clerk_harbour",
            "placement": "mid behind the counter edge, leaning in",
            "facing": "front",
            "looking": "at cast_ren",
            "mark": "attested",
            "from": "frame_scene_0012_0002 presence"
          },
          {
            "subject": "prop_ledger",
            "placement": "shut on the counter, no longer under the palm",
            "mark": "placed",
            "from": "source states shut"
          }
        ],
        "reuse": {
          "of": "frame_scene_0012_0001",
          "same": 80,
          "difference": "Ren's hand is lifted off the ledger and raised toward the clerk, palm open; the clerk leans in over the counter edge."
        }
      }
    }
  ]
}
```
