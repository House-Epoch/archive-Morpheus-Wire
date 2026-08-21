## What you emit

Agent: `cuts_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`cut_` only -- ordinal in trailer delivery order, zero-padded four. Shots are embedded values (no `shot_` namespace, no shot `cid`).

## Field contract

### `cut_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `cut_0003` |
| `movement` | yes | `hook` / `promise` / `escalation` / `button` |
| `order` | yes | position in the trailer |
| `sells` | yes | one-line question this movement sharpens |
| `shot[]` | yes | embedded shots in delivery order |
| `edges[]` | no | `cites` to lifted `chr_` with evidence/span when read |

### Each shot (embedded; no `cid`)

| Field | Req | Contents |
|------|-----|----------|
| `chr_id` | yes | event this image is lifted from |
| `mov_id` | yes | existing `mov_` |
| `phase` | yes | `anticipation` / `execution` / `aftermath` |
| `cast_present[]` | yes | `cast_` / `xtr_` / `crd_` ids (may be empty) |
| `dlg_id` | no | rare stinger -- `dlg_` or `dlgx_` |
| `duration_feel` | yes | `hold` / `breath` / `pulse` / `clip` / `flash` / `blink` |
| `montage_run` | yes | `true` groups neighbors; duration change closes the run |
| `withholds` | yes | what the shot deliberately does not show |
| `misleads` | yes | what the audience wrongly concludes |

## Fail conditions
- Invented `chr_` / motion / dialogue text; missing `chr_id` on a shot
- Story-order synopsis labeled as trailer; resolved ending in `button`
- Even shot distribution; mood reel with no duration acceleration
- Most shots carrying dialogue (cutting a scene, not a trailer)
- Minting `scene_` / `page_` / any non-`cut_` prefix
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `cuts_agent`

```json
{
  "nodes": [
    {
      "cid": "cut_0003",
      "tags": {
        "wave": "4",
        "kind": "compose",
        "scope": "trailer",
        "authored_by": "cuts_agent"
      },
      "movement": "escalation",
      "order": 3,
      "sells": "what the ledger is worth to the people who want it back",
      "shot": [
        {
          "chr_id": "chr_0061",
          "mov_id": "mov_chr_0061_0002",
          "phase": "execution",
          "cast_present": ["cast_sett"],
          "duration_feel": "clip",
          "montage_run": true,
          "withholds": "who is on the other end of the wire",
          "misleads": "that the call is being placed rather than answered"
        },
        {
          "chr_id": "chr_0027",
          "mov_id": "mov_chr_0027_0003",
          "phase": "execution",
          "cast_present": ["cast_ren"],
          "dlg_id": "dlgx_chr_0027_0001",
          "duration_feel": "flash",
          "montage_run": true,
          "withholds": "the second half of the sentence",
          "misleads": "that the line is aimed at Sett"
        }
      ],
      "edges": [
        {"to": "chr_0061", "type": "cites", "evidence": "the handset left off its cradle", "span": [1180, 1194]}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```