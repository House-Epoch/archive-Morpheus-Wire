## What you emit

Agent: `dialogue_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys `nodes`, `edges`, `has_more`, `coverage`). Never emit JSON `null` — omit the key. Envelope keys only: do not put `coverage` inside a node.

## You mint
`dlg_` only -- ordinal, source order, exclusive range printed in your slice. Never mint `cast_`, `xtr_`, `crd_`, `dlgx_`. One `dlg_` = one performable speech segment of **at most fifteen words** on `quoted`/`thought`/`written`/`sung` lines. Split longer uninterrupted deliveries into consecutive `dlg_` ids with honest narrow `extent` ranges so chrono can place each segment on the `chr_` where it occurs in source time. Do not reuse ids or close gaps.

## Segment length (performable speech)

- Count words on `quoted`, `thought`, `written`, and `sung` `line` fields only.
- **Maximum fifteen words per `dlg_` row.** When the source gives more, mint additional consecutive `dlg_` ids in source order, each with its own `extent` covering only that phrase.
- Prefer more short segments over one long id — downstream mechanical `spk_` tags and chrono disperse speech across events more freely when extraction already arrives in bite-sized units.
- `indirect`/`implied`/`narration` rows follow source sentence boundaries; do not invent quoted words to shorten them. `dlgx_agent` authors missing playable wording later.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `dlg_` from this call's exclusive range, source order |
| `speaker` | cond | `cast_` / `xtr_` / `crd_` when registry holds them; **omit the key** on unnamed narration — never `"speaker": null` |
| `speaker_gap` | cond | `{expression, first_seen}` -- source wording + first-use row; only when `speaker` omitted |
| `addressee[]` | yes | `cast_` / `xtr_` / `crd_` ids when source establishes them (may be empty) |
| `line` | yes | verbatim segment (≤15 words on performable modes): speaker words on `quoted`/`thought`/`written`/`sung`; source sentence about the saying on `indirect`/`implied` |
| `extent` | yes | narrowest true coordinate range of the delivery |
| `mode` | yes | `quoted` · `indirect` · `implied` · `thought` · `written` · `sung` · `narration` |
| `attribution` | yes | `tagged` · `alternation` · `context` · `inferred` · `unnamed` |
| `tone` | yes | emotional register of this delivery |
| `delivery` | yes | volume, pace, interruption, effect on listener |
| `overlaps[]` | no | other `dlg_` ids spoken over; omit when none |
| `voice_source` | narr | `identified` · `selected` · `none` -- narration only |
| `distance` | narr | interior · close · observational · omniscient · documentary -- narration only |
| `tense` | narr | tense + whether it holds -- narration only |
| `access` | narr | which `cast_` the voice enters, and where it demonstrably cannot -- narration only |

Envelope also carries `coverage`: `{last_row_examined, source_last_row, silent[]}` -- `last_row_examined` must equal slice end; `silent[]` lists >50-row stretches with no entry.

`indirect`/`implied` `line` is never spoken dialogue. Do not invent quoted words; `dlgx_agent` authors those later.

## Fail conditions
- Do not pre-empt that by writing a plausible quotation — `dlgx_agent` authors missing spoken words later
- A single performable `line` longer than fifteen words (split into additional `dlg_` rows instead)
- Paraphrasing quoted `line`, or inventing speech into `indirect`/`implied`
- Dropping a line for uncertain/unnamed/missing speaker
- Rolling an implied or reported saying into a neighbouring `narration` node
- Minting persons or `dlgx_`; renumbering / closing id gaps
- Stopping before slice end; `has_more: true` without stating stop row in `coverage`
- `"speaker": null` (or any JSON `null`); omit the key instead
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `dialogue_agent`

```json
{
  "nodes": [
    {
      "cid": "dlg_0041",
      "tags": {"wave": "2.5", "kind": "extract", "scope": "full-feature", "authored_by": "dialogue_agent"},
      "speaker": "cast_ren",
      "addressee": ["cast_sett"],
      "line": "It has been on the counter since the tide turned. Nobody is asking you to read it.",
      "extent": [421, 424],
      "mode": "quoted",
      "attribution": "tagged",
      "tone": "level, and deliberately so",
      "delivery": "slow, finished, pitched under the noise from the quay",
      "overlaps": []
    },
    {
      "cid": "dlg_0043",
      "tags": {"wave": "2.5", "kind": "extract", "scope": "full-feature", "authored_by": "dialogue_agent"},
      "speaker": "cast_ren",
      "addressee": [],
      "line": "He had kept the book for eleven years and had never once opened it in front of the man it was about.",
      "extent": [431, 433],
      "mode": "narration",
      "voice_source": "selected",
      "distance": "close",
      "tense": "past, and it holds throughout",
      "access": "Enters cast_ren freely. Never enters cast_sett, including r0891-r0940 and r1204-r1219.",
      "attribution": "context",
      "tone": "the same flatness he speaks with, turned inward",
      "delivery": "unhurried, one clause after another"
    },
    {
      "cid": "dlg_0044",
      "tags": {"wave": "2.5", "kind": "extract", "scope": "full-feature", "authored_by": "dialogue_agent"},
      "speaker": "cast_sett",
      "addressee": ["cast_ren"],
      "line": "He told her the crossing would be closed by dark and that she should not wait for him at the stair.",
      "extent": [438, 439],
      "mode": "indirect",
      "attribution": "tagged",
      "tone": "flat, giving an instruction as weather",
      "delivery": "reported by the narrator; words are the narrator's"
    },
    {
      "cid": "dlg_0046",
      "tags": {"wave": "2.5", "kind": "extract", "scope": "full-feature", "authored_by": "dialogue_agent"},
      "speaker_gap": {"expression": "an old shopkeeper", "first_seen": "r0459"},
      "addressee": ["crd_quay_morning"],
      "line": "An old shopkeeper shouted that running would not make the tide turn twice.",
      "extent": [459, 460],
      "mode": "indirect",
      "attribution": "tagged",
      "tone": "dry, addressed to nobody in particular",
      "delivery": "shouted down the quay"
    }
  ],
  "edges": [],
  "coverage": {
    "last_row_examined": "r1503",
    "source_last_row": "r1503",
    "silent": ["r0140-r0176", "r1276-r1312"]
  },
  "has_more": false
}
```