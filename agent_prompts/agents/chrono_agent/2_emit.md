## What you emit

Agent: `chrono_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`lane_` and `chr_` only. Lanes first (named, not zero-padded), then bullets in mint order (`chr_0001`, zero-padded four). Source-backed bullets keep source order; graph-authored bullets take their place in the same list. Never mint any other prefix. Never reuse or restart counters.

## Field contract

### `lane_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `lane_2` -- ordinal, not zero-padded |
| `name` | yes | lane in the story's terms |
| `relation` | yes | `present` · `prior` · `later` · `parallel` · `unplaced` |

### `chr_` bullet

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `chr_0031` -- sequential in mint/index order; source-backed bullets follow source order |
| `lane` | yes | owning `lane_` id |
| `line` | yes | short what-is-going-on in ids; or brief verbal-act cue when speech is needed without `dlg_` (never conversation) |
| `grain` | yes | scope unit string -- identical on every bullet |
| `extent` | cond | full event range; omit on graph-authored only |
| `participants[]` | yes | declared `cast_` / `xtr_` / `crd_` / `loc_` / `subloc_` / `prop_` / `mode_` |
| `dialogue[]` | yes | `dlg_` delivered here; empty on summary cues for later `dlgx_` |
| `lane_seq` | yes | position within its lane |
| `grain_check` | pos | on position-statement bullets -- row reached and rows/event |
| `sweep_close` | last | on final bullet only -- last row, event count, no-cap claim, opening vs closing density, unclaimed rows |
| `warrant` / `authored_from` | graph | graph-authored events only -- omit `extent`, invent no `dlg_`, tag `attested/required` and the `freedom/` tier |
| `edges[]` | yes | on every `chr_`: `delivers` each `dialogue[]` id; `participates_in` each `cast_` / `xtr_` / `crd_` / `prop_` / `loc_` / `subloc_` in `participants[]`. `mode_` stays a field. No `arc_` edge. |

### Required edges (each `chr_`)

| `type` | `to` | When |
|------|------|------|
| `delivers` | each `dialogue[]` id | always when `dialogue[]` is non-empty |
| `participates_in` | each `cast_` / `xtr_` / `crd_` / `prop_` / `loc_` / `subloc_` in `participants[]` | always |

Disperse each `dlg_` onto the event that delivers it, in the field and as a `delivers` edge. Every source row sits inside some source-backed `extent`. Graph-authored bullets omit `extent` and do not claim rows. One grain end to end; no density cap.

Scope deltas (append into `sweep_close` / first `grain_check` as applicable): comic -- count of bullets naming nobody visible; short-film -- unclaimed ranges + longest content; trailer -- project density vs shot count, longest uncovered stretch.

## Fail conditions
- Indexing place/pose with no happening; fusing two happenings in one `line`
- Re-narrating rows; dumping all nearby `dlg_` onto one bullet
- Writing conversation / inventing `dlg_`; leaving verbal acts without cue or tags
- `dialogue[]` or `participants[]` without the matching `delivers` / `participates_in` edges
- Stopping early; restarting counters; story-order sort; minting outside `chr_`/`lane_`
- Interpreting theme/weight; segmenting scenes; authoring motion between events
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `chrono_agent`

```json
{
  "nodes": [
    {
      "cid": "lane_1",
      "tags": {"wave": "3", "kind": "index", "scope": "feature-length", "authored_by": "chrono_agent"},
      "name": "the harbour week",
      "relation": "present"
    },
    {
      "cid": "lane_2",
      "tags": {"wave": "3", "kind": "index", "scope": "feature-length", "authored_by": "chrono_agent"},
      "name": "the harbour war, twenty years prior",
      "relation": "prior"
    },
    {
      "cid": "chr_0031",
      "tags": {"wave": "3", "kind": "index", "scope": "feature-length", "authored_by": "chrono_agent"},
      "lane": "lane_1",
      "line": "cast_ren and xtr_dock_crew unload through the night at subloc_harbour_countinghouse",
      "grain": "a change that advances a thread or discloses something",
      "extent": [389, 428],
      "participants": ["cast_ren", "xtr_dock_crew", "prop_crates", "subloc_harbour_countinghouse"],
      "dialogue": ["dlg_0038", "dlg_0039", "dlg_0040", "dlg_0041"],
      "lane_seq": 18,
      "edges": [
        {"to": "dlg_0038", "type": "delivers"},
        {"to": "dlg_0039", "type": "delivers"},
        {"to": "dlg_0040", "type": "delivers"},
        {"to": "dlg_0041", "type": "delivers"},
        {"to": "cast_ren", "type": "participates_in"},
        {"to": "xtr_dock_crew", "type": "participates_in"},
        {"to": "prop_crates", "type": "participates_in"},
        {"to": "subloc_harbour_countinghouse", "type": "participates_in"}
      ]
    },
    {
      "cid": "chr_0032",
      "tags": {"wave": "3", "kind": "index", "scope": "feature-length", "authored_by": "chrono_agent"},
      "lane": "lane_1",
      "line": "cast_ren puts prop_ledger in front of cast_sett",
      "grain": "a change that advances a thread or discloses something",
      "extent": [429, 437],
      "participants": ["cast_ren", "cast_sett", "prop_ledger", "subloc_harbour_countinghouse"],
      "dialogue": ["dlg_0042"],
      "lane_seq": 19,
      "edges": [
        {"to": "dlg_0042", "type": "delivers"},
        {"to": "cast_ren", "type": "participates_in"},
        {"to": "cast_sett", "type": "participates_in"},
        {"to": "prop_ledger", "type": "participates_in"},
        {"to": "subloc_harbour_countinghouse", "type": "participates_in"}
      ]
    },
    {
      "cid": "chr_0033",
      "tags": {"wave": "3", "kind": "index", "scope": "feature-length", "authored_by": "chrono_agent"},
      "lane": "lane_1",
      "line": "cast_sett refuses to open prop_ledger",
      "grain": "a change that advances a thread or discloses something",
      "extent": [438, 451],
      "participants": ["cast_ren", "cast_sett", "prop_ledger", "subloc_harbour_countinghouse"],
      "dialogue": ["dlg_0043", "dlg_0044"],
      "lane_seq": 20,
      "edges": [
        {"to": "dlg_0043", "type": "delivers"},
        {"to": "dlg_0044", "type": "delivers"},
        {"to": "cast_ren", "type": "participates_in"},
        {"to": "cast_sett", "type": "participates_in"},
        {"to": "prop_ledger", "type": "participates_in"},
        {"to": "subloc_harbour_countinghouse", "type": "participates_in"}
      ],
      "grain_check": "at r0451 -- 32 events over r0001-r0451, 451 / 32 = 14.1 rows/event"
    },
    {
      "cid": "chr_0034",
      "tags": {"wave": "3", "kind": "index", "scope": "feature-length", "authored_by": "chrono_agent"},
      "lane": "lane_2",
      "line": "the west wall of loc_harbour comes down in the night and is not rebuilt",
      "grain": "a change that advances a thread or discloses something",
      "extent": [1204, 1219],
      "participants": ["loc_harbour"],
      "dialogue": [],
      "lane_seq": 4,
      "edges": [
        {"to": "loc_harbour", "type": "participates_in"}
      ]
    },
    {
      "cid": "chr_0035",
      "tags": {
        "wave": "3",
        "kind": "index",
        "scope": "feature-length",
        "authored_by": "chrono_agent",
        "attested": "required",
        "freedom": "balanced"
      },
      "lane": "lane_1",
      "line": "cast_ren chooses the costly course required by ke_ledger_refused",
      "grain": "a change that advances a thread or discloses something",
      "participants": ["cast_ren", "cast_sett", "prop_ledger", "subloc_harbour_countinghouse"],
      "dialogue": [],
      "lane_seq": 21,
      "authored_from": ["nar_the_ledger", "ke_ledger_refused", "cfl_debt_called_in"],
      "warrant": "ke_ledger_refused requires this choice to turn cfl_debt_called_in and advance nar_the_ledger",
      "edges": [
        {"to": "cast_ren", "type": "participates_in"},
        {"to": "cast_sett", "type": "participates_in"},
        {"to": "prop_ledger", "type": "participates_in"},
        {"to": "subloc_harbour_countinghouse", "type": "participates_in"}
      ],
      "sweep_close": "last row examined r1219, last row of source · 87 events, no cap submitted · 180/13=13.8 over r0001-r0180 vs 119/8=14.9 over r1100-r1219 · 0 rows unclaimed"
    }
  ],
  "edges": [],
  "has_more": false
}
```