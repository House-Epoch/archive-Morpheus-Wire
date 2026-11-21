# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `page_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`page_` only -- contiguous delivery/reading order, zero-padded four. No holes except the recto a spread consumes. Never mint `panel_`, `scene_`, `cut_`, `chr_`, `frame_`.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `page_0021` |
| `number` | yes | page number (matches cid ordinal) |
| `recto_verso` | yes | `recto` / `verso` |
| `events[]` | yes | `chr_` ids on this page, reading order |
| `turn_hook` | yes | what the final panel withholds |
| `turn_payoff` | yes | what the next page opens on |
| `tiling` | yes | exactly one canonical template name from the table below |
| `panel_budget` | yes | the integer panel count paired with that exact template name |
| `balloon_budget` | yes | always integer `200` |
| `lettering_chars` | yes | sum of claimed line/text lengths; must be <= 200 |
| `dialogue[]` | yes | `spk_` / `dlgx_` ids claimed with the bagged `chr_` |
| `movements[]` | yes | `mov_` ids on this page |
| `disclosure` | yes | `vw_` reference |
| `spread` | yes | boolean -- half of a double-page spread |
| `edges[]` | no | `cites` to bagged `chr_` with evidence and `span: [first_row, last_row]`; both span entries are JSON integers from the current source grid |

The complete `tiling` vocabulary is closed. Copy the name exactly; never
invent a synonym such as `six_panel` or infer the name from the panel count.

| `tiling` | `panel_budget` |
|---|---:|
| `spread` | 1 |
| `splash` | 1 |
| `two_stack` | 2 |
| `three_tier` | 3 |
| `feature_pair` | 3 |
| `four_grid` | 4 |
| `feature_row` | 4 |
| `five_beat` | 5 |
| `six_grid` | 6 |
| `seven_beat` | 7 |

`dialogue[]` is the effective lettering set. If `dlgx_.rewords` names a source `spk_`, include only the `dlgx_`.
The source is provenance: never claim or count both as separate balloons.

For a source-backed `cites` edge, copy the row numbers from the supplied grid
as integers: `"span": [1, 2]`. The grid prints labels such as `r0001` so a
reader can locate the words, but those labels are not the JSON type of either
span entry. Do not put row-label strings in an array, cite rows outside the
current grid, or add a span to a journey that has no source location.

## A worked answer — `page_agent`

```json
{
  "nodes": [
    {
      "cid": "page_0021", "number": 21,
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
  "edges": []
}
```
