## What you emit

Agent: `page_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`page_` only -- contiguous delivery/reading order, zero-padded four. No holes except the recto a spread consumes. Never mint `panel_`, `scene_`, `cut_`, `chr_`, `frame_`.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `page_0021` |
| `number` | yes | page number (matches cid ordinal) |
| `recto_verso` | yes | `recto` / `verso` |
| `events[]` | yes | `chr_` ids on this page, reading order |
| `turn_hook` | yes | what the final panel withholds |
| `turn_payoff` | yes | what the next page opens on |
| `tiling` | yes | one of the ten template names (name only) |
| `panel_budget` | yes | exact panel count the tiling supplies (<=7) |
| `balloon_budget` | yes | always integer `200` |
| `lettering_chars` | yes | sum of claimed line/text lengths; must be <= 200 |
| `dialogue[]` | yes | `spk_` / `dlgx_` ids claimed with the bagged `chr_` |
| `movements[]` | yes | `mov_` ids on this page |
| `disclosure` | yes | `vw_` reference |
| `spread` | yes | boolean -- half of a double-page spread |
| `edges[]` | no | `cites` to bagged `chr_` with evidence/span |

`dialogue[]` is the effective lettering set. If `dlgx_.rewords` names a source
`spk_`, include only the `dlgx_`; never claim or count both as separate balloons.

## Fail conditions
- Hole in page numbers (except spread-consumed recto); inventing `chr_`
- `balloon_budget` not `200`; `lettering_chars` > 200; dropping speech to fit layout
- Empty `dialogue[]` when bagged `chr_` deliver speech
- Claiming both a source `spk_` and the `dlgx_` that replaces it
- Authoring panels/geometry/motion/lines; emitting scenes or trailer cuts
- Hook on verso treated as concealed turn
- Page count treated as a target to pad toward
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `page_agent`

```json
{
  "nodes": [
    {
      "cid": "page_0021",
      "tags": {
        "wave": "4",
        "kind": "compose",
        "scope": "comic",
        "authored_by": "page_agent"
      },
      "number": 21,
      "recto_verso": "recto",
      "events": ["chr_0031", "chr_0032"],
      "turn_hook": "Sett's face turned away; the door already open; his answer not on the page.",
      "turn_payoff": "Page 22 opens on the ledger alone on the counter.",
      "tiling": "three_tier",
      "panel_budget": 3,
      "balloon_budget": 200,
      "lettering_chars": 86,
      "dialogue": ["spk_dlg_0041_0001", "dlgx_chr_0031_0001", "spk_dlg_0042_0001"],
      "movements": ["mov_chr_0031_0001"],
      "disclosure": "vw_0031",
      "spread": false,
      "edges": [
        {"to": "chr_0031", "type": "cites", "evidence": "ledger set down", "span": [412, 428]},
        {"to": "chr_0032", "type": "cites", "evidence": "the refusal", "span": [429, 437]}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```