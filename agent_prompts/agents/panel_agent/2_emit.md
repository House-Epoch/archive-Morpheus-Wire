## What you emit

Agent: `panel_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`panel_` only -- `panel_<page_cid>_<nnnn>`, reading order. Never bare `panel_0092`. Never mint `evt_`, `chr_`, `mov_`, `spk_`, `dlgx_`, `page_`, `frame_`. Return exactly `panel_budget` panels -- no more, no fewer.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `panel_page_0021_0001` |
| `page_id` | yes | owning page |
| `delivery_order` | yes | reading order on the page, from 1 |
| `size` | yes | share of the page (rhythm decision) |
| `shape` | yes | `wide` / `tall` / `inset` / `bleed` / `borderless` |
| `description` | yes | visual instant -- poses/props/framing; no spoken words |
| `cast_age_state[]` | yes | structured `{cast_id, age_id, state_id, condition_state_ids}` for featured cast |
| `prop_state[]` | yes | `{prop_id, mode_id}` (may be empty) |
| `location` | yes | `loc_` / `subloc_` |
| `dialogue[]` | yes | `{id, lettering}` refs only -- ids claimed on this page; silent = `[]` |
| `sfx_lettering[]` | yes | sound-as-drawing strings (may be empty) |
| `motion_phase` | yes | `<mov_id> anticipation|execution|aftermath` |
| `gutter_jump` | yes | what the reader supplies before this panel (`none` allowed) |
| `source_events[]` | no | `chr_` ids this panel depicts |
| `presence[]` | no | visible extras/crowds. Each `xtr_` is `{xtr_id, band, state}` copied from the `xtr_` node (`band` + `dress`). Each `crd_` is `{crd_id}`. Bare id strings fail. |
| `edges[]` | yes | `belongs_to` page; `delivers` each `dialogue[].id`; `cites` each `source_events[]` `chr_` and the `mov_` in `motion_phase` |

`dialogue[].lettering`: `balloon` / `whisper` / `shout` / `caption` / `thought` (etc). Key is `id`, never `cid`.
When a claimed `dlgx_` replaces a source through `rewords`, place only the
`dlgx_`; the source is provenance, not a second lettering slot.

### Required edges (each `panel_`)

| `type` | `to` | When |
|------|------|------|
| `belongs_to` | this panel's `page_id` | always |
| `delivers` | each `dialogue[].id` | when `dialogue[]` is non-empty |
| `cites` | each `source_events[]` `chr_` | when `source_events[]` is present |
| `cites` | the `mov_` named in `motion_phase` | when `motion_phase` names a `mov_` |

## Fail conditions
- Wrong panel count vs `panel_budget`; bare `panel_` id
- Missing `belongs_to` to `page_id`
- `dialogue[]` without matching `delivers` edges; `source_events[]` or `motion_phase` `mov_` without `cites`
- Spoken words in `description`; dialogue id not on page claim
- Placing both a source `spk_` and its replacing `dlgx_`
- Bare `xtr_` id in `presence[]`; inventing `band` / `state` the `xtr_` node did not write
- Invented motion / identity / panel geometry grid
- Storyboarding every beat equally; every gutter `none`
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `panel_agent`

```json
{
  "nodes": [
    {
      "cid": "panel_page_0021_0001",
      "tags": {"wave": "5", "kind": "compose", "scope": "comic", "authored_by": "panel_agent"},
      "page_id": "page_0021",
      "delivery_order": 1,
      "size": "the top third, full width",
      "shape": "wide",
      "description": "The counting house from the door, both men small against the counter.",
      "cast_age_state": [
        {"cast_id": "cast_ren", "age_id": "age_ren_grown", "state_id": "state_ren_walked_the_sea_wall", "condition_state_ids": []},
        {"cast_id": "cast_sett", "age_id": "age_sett_grown", "state_id": "state_sett_good_coat", "condition_state_ids": []}
      ],
      "prop_state": [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
      "location": "subloc_harbour_countinghouse",
      "source_events": ["chr_0031"],
      "dialogue": [{"id": "dlgx_chr_0031_0001", "lettering": "balloon"}],
      "sfx_lettering": [],
      "motion_phase": "mov_chr_0031_0001 anticipation",
      "gutter_jump": "none",
      "presence": [
        {"xtr_id": "xtr_market_clerk", "band": "adult", "state": "Ink-stained wool coat, fastened high."}
      ],
      "edges": [
        {"to": "page_0021", "type": "belongs_to"},
        {"to": "dlgx_chr_0031_0001", "type": "delivers"},
        {"to": "chr_0031", "type": "cites"},
        {"to": "mov_chr_0031_0001", "type": "cites"}
      ]
    },
    {
      "cid": "panel_page_0021_0003",
      "tags": {"wave": "5", "kind": "compose", "scope": "comic", "authored_by": "panel_agent"},
      "page_id": "page_0021",
      "delivery_order": 3,
      "size": "the bottom third, full width",
      "shape": "bleed",
      "description": "Sett's face turned away, the door behind him already open.",
      "cast_age_state": [
        {"cast_id": "cast_sett", "age_id": "age_sett_grown", "state_id": "state_sett_good_coat", "condition_state_ids": []}
      ],
      "prop_state": [],
      "location": "subloc_harbour_countinghouse",
      "source_events": ["chr_0033"],
      "dialogue": [{"id": "spk_dlg_0042_0001", "lettering": "whisper"}],
      "sfx_lettering": [],
      "motion_phase": "mov_chr_0031_0001 aftermath",
      "gutter_jump": "the refusal itself",
      "edges": [
        {"to": "page_0021", "type": "belongs_to"},
        {"to": "spk_dlg_0042_0001", "type": "delivers"},
        {"to": "chr_0033", "type": "cites"},
        {"to": "mov_chr_0031_0001", "type": "cites"}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```