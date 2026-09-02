# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `dlgx_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`dlgx_` only -- form `dlgx_<chr_id>_<nnnn>` (`dlgx_chr_0031_0001`). Restart `0001` per owning `chr_`. Never mint bare `dlgx_0004`. Never mint or edit `dlg_` or `spk_`. Each `dlgx_` row is one performable speech segment of **at most fifteen words**.

## Structure

### `dlgx_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `dlgx_chr_0031_0001` |
| `speaker` | yes | canonical `cast_`; `xtr_`/`crd_` only with `ambient: true` |
| `addressee[]` | yes | canonical addressee ids, or empty if to room/self |
| `text` | yes | authored playable line — **at most fifteen words**; split long exchanges across multiple `dlgx_` rows |
| `chr_id` | yes | canonical happening where line is spoken |
| `seq` | yes | line order within that `chr_` / continuing exchange |
| `mode` | yes | `spoken` · `narration` · `interior` |
| `delivery` | yes | performance manner specific to the moment |
| `ambient` | no | true only for incidental extra/crowd texture |
| `rewords` | no | exact `dlg_` id of the reported saying this line writes the words for, or the `spk_` tag whose words it revises |
| `freedom` | yes | copy this run's freedom tier (`balanced` · `creative`) |
| `evidence[]` | yes | honest supporting source coords; may be empty for graph-authored wording |
| `warrant` | yes | canonical authority for this line |
| `edges[]` | yes | exactly one `belongs_to` -> `chr_id` |

### Required edge

| `type` | `to` | When |
|------|------|------|
| `belongs_to` | this line's `chr_id` | always |

### Coverage

You judge every `chr_` in this one call, so there is no roster verdict to write; your verdict on a happening is whether a `dlgx_` exists for it. Judge by `dlg_` **mode**, never by whether ids are present. A `quoted` / `spoken` `dlg_` is covered. An `indirect` / `implied` `dlg_` with a speaker is a fill window for that id, and the line you write for it carries that id in `rewords`. A quoted sibling does not cover a reported line on the same `chr_`: the quote is one person's words, the report is another person's unwritten ones. Emitting nothing for that `chr_` is the equivalent of `pass: none` on an exchange that still holds a reported saying, and it is a fault. A speakerless `narration` extract that only sets time, place, or legend is the narrator and needs no performer; if its `line` reports a verbal act, that act is a fill window. A Chrono verbal-act cue with empty `dialogue[]` is a fill window, not silence.

## A worked answer — `dlgx_agent`

```json
{
  "nodes": [
    {
      "cid": "dlgx_chr_0005_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "short-film", "authored_by": "dlgx_agent", "freedom": "creative"},
      "speaker": "cast_bowen",
      "addressee": ["cast_dean"],
      "text": "Frank needs the room. Give me an hour.",
      "chr_id": "chr_0005",
      "seq": 1,
      "mode": "spoken",
      "delivery": "urgent and direct, keeping the request operational rather than theatrical",
      "freedom": "creative",
      "evidence": [],
      "warrant": "chr_0005 canonically establishes Bowen asking Dean to yield an hour of booked studio time.",
      "edges": [{"to": "chr_0005", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0006_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "short-film", "authored_by": "dlgx_agent", "freedom": "creative"},
      "speaker": "cast_dean",
      "addressee": ["cast_bowen"],
      "text": "Take it. One hour.",
      "chr_id": "chr_0006",
      "seq": 1,
      "mode": "spoken",
      "delivery": "brief, decisive, with no negotiation after the decision",
      "freedom": "creative",
      "evidence": [],
      "warrant": "chr_0006 canonically establishes Dean agreeing to yield the studio hour.",
      "edges": [{"to": "chr_0006", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0007_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "short-film", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "cast_dean",
      "addressee": ["cast_frank"],
      "text": "Tape's still rolling. Keep going.",
      "chr_id": "chr_0007",
      "seq": 2,
      "mode": "spoken",
      "delivery": "low, from the booth, straight after Frank's quoted line",
      "rewords": "dlg_0013",
      "freedom": "balanced",
      "evidence": ["r0044-r0045"],
      "warrant": "dlg_0013 is indirect mode -- the narrator says Dean told Frank the tape was still running. The quoted dlg_0012 on the same chr_ is Frank's line and does not make the report playable; Dean's words are authored here and the reported node is superseded.",
      "edges": [{"to": "chr_0007", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
```
