## What you emit

Agent: `dlgx_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

Two call shapes: **roster** (first) then **authored lines**. Keep them distinct.

## You mint
`dlgx_` only on line calls -- form `dlgx_<chr_id>_<nnnn>` (`dlgx_chr_0031_0001`). Restart `0001` per owning event. Never mint bare `dlgx_0004`, never mint/edit `dlg_`. Roster rows mint nothing (no `cid`).

## Field contract

### Roster call (`roster[]`; `nodes` empty)

| Field | Req | Contents |
|------|-----|----------|
| `exchange` | yes | integer in canonical event order -- never an id |
| `chr_ids[]` | yes | contiguous `chr_` run this exchange covers |
| `cast_ids[]` | yes | declared participants |
| `source_state` | yes | `quotes` (at least one tagged `dlg_` in a **speakable** mode -- `quoted` / `spoken`) · `narrates` (empty `dialogue[]` cues, **and** stretches whose tagged `dlg_` are all reported: `indirect` / `implied` / `narration`) |
| `pass` | yes | `refine` · `fill` · `none` · `invent` |
| `rule` | yes | freedom/policy verdict + dramatic reason |
| `evidence[]` | yes | source coords when source-backed; empty for graph-authored-only |

### Authored line call (`nodes[]`)

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `dlgx_chr_0031_0001` |
| `speaker` | yes | `cast_`; `xtr_`/`crd_` only with `ambient: true` |
| `addressee[]` | yes | `cast_` ids, or empty if to the room |
| `text` | yes | authored line |
| `chr_id` | yes | canonical event delivering the line |
| `exchange` | yes | roster exchange integer |
| `seq` | yes | line position within the exchange |
| `mode` | yes | `spoken` · `narration` · `interior` |
| `delivery` | yes | departure from speaker baseline -- not baseline copy |
| `ambient` | no | `true` only for incidental extra/crowd texture |
| `rewords` | no | extracted `dlg_` id this generated line delivers — a rewording, or the words for a reported record |
| `freedom` | yes | `balanced` · `creative` |
| `evidence[]` | yes | supporting source coords; may be empty |
| `warrant` | yes | one sentence naming canonical authority for the line |
| `edges[]` | yes | exactly one `belongs_to` → the `chr_id` this line is delivered in |

### Required edges (each authored line)

| `type` | `to` | When |
|------|------|------|
| `belongs_to` | this line's `chr_id` | always |

Emit **evidence, never extent**. Empty evidence + honest graph warrant is valid. Sufficient tagged speech => `pass: none`, and "sufficient" means **every speaker-tagged saying is speakable** — `quoted` / `spoken`. `source_state: quotes` means a speakable extract is present, not that the stretch is finished. A `chr_` whose `dialogue[]` cites a reported `dlg_` with a speaker (`indirect` / `implied` / `narration` + `speaker`) is a **fill window for that id**, even when a quoted id shares the event: the report records that someone spoke and never the words. `pass: none` there ships a silent half of the exchange. A speakerless `narration` extract is the narrator when it only sets time, place, or legend — do not invent a performer for the premise; `pass: none`. If that same stretch's `line` or paragraph reports a verbal act (told, asked, yielded a session, called a take, rehearsed as spoken work), that act is a **fill window** even though the tagged `dlg_` is speakerless. Chrono verbal-act cue with empty `dialogue[]` => fill window, not silence. A quoted line is already playable; still fill the implied sayings around it.

## Replacement identity

`rewords` is structural, not optional decoration:

- On a roster `pass: refine`, every emitted replacement line must carry the
  exact source `dlg_` id in `rewords`.
- If the new line preserves, trims, translates, modernizes, or otherwise
  performs an existing `dlg_`, it is a replacement even when the words happen
  to remain identical. Emit `rewords`; do not rely on `evidence[]` or `warrant`
  to imply the relationship.
- Omit `rewords` only for a genuinely net-new line filling narrated or
  graph-authored speech that has no source `dlg_`.
- A `fill` that writes the words for a **reported** `dlg_` (`indirect` /
  `implied` / `narration`) **requires** `rewords` naming that node. These are two
  different jobs on one saying: `dlg_` is the extraction, tagged from the source
  and immutable, and `dlgx_` is the generation. `rewords` is the lineage edge
  between them, never an edit to the extracted node, which stays in the graph
  as provenance. Carry it and the generated line is recorded as the delivery of
  that extracted record; omit it and the two are unrelated, so nothing can show
  the reported saying was ever performed and re-tagging its mode to `quoted`
  later puts both in the same exchange.
- Before emitting, compare each node to the roster decision: `refine` requires
  `rewords`; a `fill` against a reported `dlg_` requires it; `invent` and a
  `fill` into genuinely empty `dialogue[]` must not claim one.

## Fail conditions
- Under STRICT: authoring/altering spoken script
- Recording `source_state: quotes` on a stretch whose tagged `dlg_` are all
  reported, or `pass: none` on a verbal act that still has no speakable line
- `pass: none` on an exchange that still holds a reported `dlg_` with a speaker
  — a quoted sibling does not cover that saying
- `pass: none` on a stretch whose only `dlg_` is speakerless `narration` while
  the `line` still reports people speaking
- Editing/reordering/removing `dlg_`; inventing undeclared story truth
- Emitting a refined or source-derived line without its exact `rewords: dlg_...`
- Using `evidence[]` as a substitute for `rewords`
- Ignoring chrono cues; piling multi-beat talk on one short `chr_`
- Consequential dialogue on `xtr_`/`crd_`; ambient lines that change story
- Ratio quotas; extent fields; minting outside `dlgx_`
- Authored line with no `belongs_to` edge to its `chr_id`
- An **exchange line call** that returns `"nodes": []` with no `roster` — that drops the exchange; mint the `dlgx_` rows this call owns. Empty `nodes` is legal **only** on the roster call (with `roster[]` filled)
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `dlgx_agent`

Line shape — this is the fence the mandate embeds, and it is the answer to one exchange call:

```json
{
  "nodes": [
    {
      "cid": "dlgx_chr_0031_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "full-feature", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "cast_ren",
      "addressee": ["cast_sett"],
      "text": "Eleven years.",
      "chr_id": "chr_0031",
      "exchange": 7,
      "seq": 2,
      "mode": "spoken",
      "delivery": "quieter and slower than baseline, between the two quoted lines",
      "freedom": "balanced",
      "evidence": ["r0425-r0428"],
      "warrant": "Prose says he named the years before Sett answered; extract has the number, not the line.",
      "edges": [{"to": "chr_0031", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0032_0003",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "full-feature", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "cast_sett",
      "addressee": ["cast_ren"],
      "text": "Then put it back on the shelf.",
      "chr_id": "chr_0032",
      "exchange": 7,
      "seq": 5,
      "mode": "spoken",
      "delivery": "flat, one beat late, to the book rather than Ren",
      "rewords": "dlg_0044",
      "freedom": "balanced",
      "evidence": ["r0431-r0432"],
      "warrant": "dlg_0044 is quoted prose; meaning held, sentence cut to Sett's clipped delivery. Source node untouched.",
      "edges": [{"to": "chr_0032", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0051_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "full-feature", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "cast_lyra",
      "addressee": ["cast_sett"],
      "text": "Walk out to the mast and read the dial with your own eyes.",
      "chr_id": "chr_0051",
      "exchange": 3,
      "seq": 1,
      "mode": "spoken",
      "delivery": "level, not a request, the instruction she has already decided on",
      "rewords": "dlg_0058",
      "freedom": "balanced",
      "evidence": ["r0611-r0613"],
      "warrant": "dlg_0058 is indirect mode -- the narrator's sentence that she asked him to go look. It records the ask and not the words, so the words are authored here and the reported node is superseded.",
      "edges": [{"to": "chr_0051", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0040_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "full-feature", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "cast_doctor",
      "addressee": ["cast_padme"],
      "text": "He's gone. There was nothing left to bring back.",
      "chr_id": "chr_0040",
      "exchange": 2,
      "seq": 1,
      "mode": "spoken",
      "delivery": "quieter than baseline, finished before interrupt",
      "freedom": "balanced",
      "evidence": [],
      "warrant": "Chrono cue on chr_0040: doctor tells padme anakin has died; dialogue[] empty.",
      "edges": [{"to": "chr_0040", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0042_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "full-feature", "authored_by": "dlgx_agent", "freedom": "creative"},
      "speaker": "cast_ren",
      "addressee": ["cast_sett"],
      "text": "If I walk out with it shut, I am the man who never called it.",
      "chr_id": "chr_0042",
      "exchange": 5,
      "seq": 1,
      "mode": "spoken",
      "delivery": "said to the book first, then to Sett",
      "freedom": "creative",
      "evidence": [],
      "warrant": "Graph-authored chr_0042; dialogue[] empty; write the complete exchange the event requires.",
      "edges": [{"to": "chr_0042", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0033_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "full-feature", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "xtr_quay_caller_1",
      "addressee": [],
      "text": "Last of it! Last of it!",
      "chr_id": "chr_0033",
      "exchange": 8,
      "seq": 1,
      "mode": "spoken",
      "ambient": true,
      "delivery": "pitched over the crowd, twice",
      "freedom": "balanced",
      "evidence": ["r0433-r0436"],
      "warrant": "Declared quay caller; stalls closing. Delete the line and the story is unchanged.",
      "edges": [{"to": "chr_0033", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
```

Roster shape — the roster call uses `roster` with `nodes` empty:

```json
{
  "roster": [
    {
      "exchange": 1,
      "chr_ids": ["chr_0004", "chr_0005"],
      "cast_ids": ["cast_lyra", "cast_kirya"],
      "source_state": "quotes",
      "pass": "none",
      "rule": "BALANCED -- dlg_0031 and dlg_0032 are quoted mode and already carry the refusal in performable words; sufficient, do nothing",
      "evidence": ["(r0049-r0056)"]
    },
    {
      "exchange": 2,
      "chr_ids": ["chr_0040"],
      "cast_ids": ["cast_doctor", "cast_padme"],
      "source_state": "narrates",
      "pass": "fill",
      "rule": "BALANCED -- chrono cue on chr_0040 with empty dialogue[]; author the complete exchange",
      "evidence": []
    },
    {
      "exchange": 3,
      "chr_ids": ["chr_0051"],
      "cast_ids": ["cast_lyra", "cast_sett"],
      "source_state": "narrates",
      "pass": "fill",
      "rule": "BALANCED -- chr_0051 cites dlg_0058 in indirect mode, so the ask is reported and never said; write the line and reword the source node",
      "evidence": ["(r0611-r0613)"]
    },
    {
      "exchange": 4,
      "chr_ids": ["chr_0002"],
      "cast_ids": ["cast_marco", "cast_lila"],
      "source_state": "quotes",
      "pass": "fill",
      "rule": "BALANCED -- dlg_0002 is quoted and stays; dlg_0001 is indirect (Marco reported the vanishings) so that saying has no words yet; write it and reword dlg_0001. A quote on the same event does not make the report playable",
      "evidence": ["(r0009-r0012)"]
    },
    {
      "exchange": 5,
      "chr_ids": ["chr_0042"],
      "cast_ids": ["cast_ren", "cast_sett"],
      "source_state": "narrates",
      "pass": "invent",
      "rule": "CREATIVE -- chr_0042 is graph-authored with empty dialogue[]; write the complete original exchange",
      "evidence": []
    }
  ],
  "nodes": [],
  "has_more": false
}
```