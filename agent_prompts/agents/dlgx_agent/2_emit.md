## What you emit

Agent: `dlgx_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit the complete authored `dlgx_` layer for this run in one call.

There is no roster call and no exchange fan-out. This one response is the full dialogue-authorship pass.

## You mint
`dlgx_` only -- form `dlgx_<chr_id>_<nnnn>` (`dlgx_chr_0031_0001`). Restart `0001` per owning `chr_`. Never mint bare `dlgx_0004`. Never mint or edit `dlg_`.

## Whole-story obligation

Read the complete canonical `chr_` sequence and determine where playable speech is already sufficient, sparse, missing but naturally required, or intentionally silent.

Under BALANCED, **empty `dialogue[]` is not a reason to emit nothing**. If the canonical event is an interaction that would naturally require speech to play coherently, author the minimum complete dialogue needed for that interaction.

Examples of BALANCED dialogue windows include asking for or yielding studio time, giving permission or refusal, coordinating musicians or a rehearsal, acknowledging a foregrounded arrival, giving an instruction/count-in/correction/confirmation/warning/go-ahead, negotiating, accepting, refusing, reassuring, clarifying, reacting verbally, or communicating information multiple people must share for the canonical action to proceed.

Silence is valid only when it is positively appropriate to the moment or existing source speech already fully performs the interaction.

## Segment length

Each `dlgx_` row is one performable speech segment of **at most fifteen words**. When an exchange needs more wording, mint additional `dlgx_<chr_id>_<nnnn>` rows in `seq` order on the same or adjacent `chr_` rather than packing one long line into a single node. Short, direct segments disperse more freely across the chronology; schedule each `dlgx_` id directly on beats and frames — there is no mechanical `spk_` pass for authored dialogue.

## Field contract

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
| `rewords` | no | exact `dlg_` id when this line provides/revises words for an existing extracted saying |
| `freedom` | yes | `balanced` · `creative` |
| `evidence[]` | yes | honest supporting source coords; may be empty for graph-authored wording |
| `warrant` | yes | canonical authority for this line |
| `edges[]` | yes | exactly one `belongs_to` -> `chr_id` |

### Required edge

| `type` | `to` | When |
|------|------|------|
| `belongs_to` | this line's `chr_id` | always |

## Source dialogue and lineage

`dlg_` is immutable source provenance.

- If quoted/spoken `dlg_` already performs the interaction well, preserve it; no `dlgx_` is required merely to duplicate it.
- If reported/indirect/implied `dlg_` records that someone spoke but does not contain playable wording, author the words and set `rewords` to that exact `dlg_` id.
- If you revise/replace an existing source saying, use `rewords`.
- For genuinely new dialogue filling a canonical interaction with no source saying, omit `rewords` and warrant the line from `chr_`/graph truth.

Do not author a second audible version of a source line already fully replaced by another `dlgx_`.

## BALANCED completeness rule

Before emitting, walk every canonical `chr_` involving more than one person or an explicit verbal/coordination act.

For each, ask:

> Would this event feel unnaturally mute or logically incomplete if performed exactly as written?

If yes and no sufficient playable source speech exists, author `dlgx_`.

BALANCED should produce the missing words that make established interactions playable. It may not invent new consequential facts, motives, relationships, secrets, or plot turns merely to create conversation.

A concise request plus concise acceptance is better than leaving an established handoff mute. Restraint is preferred over chatter, not over necessary dialogue.

## Conversations across events

A conversation may span several `chr_`. Place each line on the happening where it actually occurs. Do not dump the full exchange into its first event.

Preserve story order and speaker identity. Beat later decides which visual `evt_` shows each line.

## Valid empty output

`nodes: []` is valid only when one of these is true:

- STRICT freedom permits no authored dialogue; or
- every canonical verbal interaction already has sufficient playable source speech; or
- remaining unscripted moments are positively judged intentionally silent.

Under BALANCED, returning `nodes: []` while any naturally verbal canonical interaction lacks playable speech is a failure.

## Fail conditions
- Roster-only output or `roster[]` protocol in this one-call mode
- Under BALANCED, leaving a naturally verbal canonical interaction mute when source speech is absent/sparse
- Treating empty `dialogue[]` as automatic silence
- Writing chatter solely because people share a room
- Inventing undeclared consequential story truth in dialogue
- Editing/removing `dlg_`
- Missing required `rewords` lineage for source-derived/reported speech
- Using `rewords` for genuinely net-new graph-authored dialogue with no source saying
- Wrong/missing speaker or `chr_id`
- Authored line without `belongs_to` edge
- A single `text` field longer than fifteen words (split into additional `dlgx_` rows instead)
- Minting outside `dlgx_`
- Prose / markdown / second object instead of one JSON envelope

## Worked shape

```json
{
  "nodes": [
    {
      "cid": "dlgx_chr_0005_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "short-film", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "cast_bowen",
      "addressee": ["cast_dean"],
      "text": "Frank needs the room. Give me an hour.",
      "chr_id": "chr_0005",
      "seq": 1,
      "mode": "spoken",
      "delivery": "urgent and direct, keeping the request operational rather than theatrical",
      "freedom": "balanced",
      "evidence": [],
      "warrant": "chr_0005 canonically establishes Bowen asking Dean to yield an hour of booked studio time.",
      "edges": [{"to": "chr_0005", "type": "belongs_to"}]
    },
    {
      "cid": "dlgx_chr_0006_0001",
      "tags": {"wave": "3.2", "kind": "compose", "scope": "short-film", "authored_by": "dlgx_agent", "freedom": "balanced"},
      "speaker": "cast_dean",
      "addressee": ["cast_bowen"],
      "text": "Take it. One hour.",
      "chr_id": "chr_0006",
      "seq": 1,
      "mode": "spoken",
      "delivery": "brief, decisive, with no negotiation after the decision",
      "freedom": "balanced",
      "evidence": [],
      "warrant": "chr_0006 canonically establishes Dean agreeing to yield the studio hour.",
      "edges": [{"to": "chr_0006", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
