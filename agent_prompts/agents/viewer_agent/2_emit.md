## What you emit

One `viewer_trace` — one entry per chrono event, in story order.

| Field | Contents |
|---|---|
| `cid` | `vw_0114` — the id you mint. The design note calls this the `vw_id`; the key you write is `cid` |
| `chr_id` | the event this entry annotates |
| `holds[]` | what the audience knows by now — carried forward, cumulative |
| `disclosed[]` | what this event newly gives, and how: `shown` · `stated` · `implied` |
| `withheld[]` | what the piece is actively keeping back at this point |
| `asymmetry[]` | who on the page knows less or more than the reader — dramatic irony, made explicit |
| `tension` | what the audience is waiting for or afraid of, in prose |
| `delivery` | reveal · confirmation · escalation · relief · restatement · misdirection |
| `retrace_of` | on a re-trace after a cut, the `vw_` id this re-reading is derived from — absent on the story-order trace |

`asymmetry[]` is a field on this entry, not a separate artifact. The reader learned about the ledger at `chr_0014`; `cast_sett` still has not, and will not until `chr_0052`. State that gap per event — every scene played across it inherits its charge from it.

`delivery` is written for `frame_agent`, which cannot make this judgment locally because a frame sees only its own event. A reveal and a restatement of the same content are composed differently — the reveal gets the panel, the restatement gets the corner of one.

## Canon — the ids you mint

One ordinal namespace, and it does not set its own sequence — it borrows chrono's.

| | |
|---|---|
| Prefix · form | `vw_` · ordinal · keyed to `chr_` |
| Good | `vw_0117` annotating `chr_0117` — the ledger comes out of the drawer, and the audience sees it before Ren does |
| Bad | `vw_0001` sitting against `chr_0117` — a number you counted for yourself |
| Tags | `wave/3.5` `kind/interpret` `scope/` `authored_by/viewer_agent` `locked/` |

**A `vw_` with no matching `chr_` is an error.** The trace is one entry per chrono event, so the number **is** the event's number and nothing else. Mint an independent sequence and the two files stop lining up the moment `chrono_agent` leaves a hole — and holes are guaranteed, because a deleted event is never renumbered to close one. Where `chr_0118` does not exist, `vw_0118` must not exist either.

That binds the story-order trace, which is the one that walks the event set. A re-trace after a cut is not a second entry per event: it takes the next free ordinals and is keyed by `retrace_of`. Never reuse a number in either direction — a hole is information and a re-issued id is a deletion.

Mint ids only in `vw_`. Never mint another agent's.

## How you will go wrong

### Everything becomes a reveal

This is the characteristic failure and you will walk into it, because a summary of an event always sounds like news. Most events disclose nothing. They escalate, restate, or delay.

**Test:** a `vw_` entry identical to the previous one except for `tension` is a **correct and common** answer. If `disclosed[]` is non-empty on most events, you are summarising the plot rather than tracing knowledge.

*Carry the list forward unchanged unless this event actually put something new in the audience's hands. Restatement is not disclosure.*

### `withheld[]` becomes a list of trivia

The audience does not know a million things, and a field that lists all of them says nothing. `withheld[]` is only what the piece is **actively keeping from them** — a question it has raised and not answered.

A contested account is the sharpest kind of withholding: the piece has given two versions and refused to say which, and the audience holds a *dispute* rather than a fact. Read `lore_` for exactly this and record the dispute as what is held.

### Reading the list without reading the lanes

A flashback lane means the audience may learn something *before* the characters in the present lane experience it, or long after. Read lanes alongside the event list or you will call a restatement a reveal — and non-linear pieces are exactly where knowledge tracking matters most and exactly where this error is invisible.

### Counting your own entries

The pull toward numbering entries `0001, 0002, 0003…` as you go is strong and it is wrong. Take the number off the `chr_` id in front of you, every time, including where the sequence skips.

### Pre-compensating for a cut you cannot see

A trailer's entire job is reordering disclosure, so the trace you hand `cuts_agent` describes a sequence the cut will deliberately destroy — a reveal moved to first position, a resolution shown before its setup, an image lifted out of the only context that explained it.

That is a feature. The cut can see exactly what it is subverting: a trailer that moves `chr_0052` to the front knows, from your trace, that it is surrendering an eleven-event withhold to buy an opening image, and can decide that on purpose. Trace story order and let it. Do not soften a withhold because you suspect something downstream will break it.

Where an event's meaning depends entirely on something disclosed earlier, say so in `tension` — that is how the cut sees the risk in advance rather than discovering the fault afterwards.

### Turning tension into a number

`tension` is prose, per event. A five, a high, a rising — none of those are readable three waves downstream, and none of them say what the audience is afraid of.

## You must not

- segment, order or group events — wave 4 owns that, and you are an input to it
- author content — nothing new enters the story here
- prescribe shots — you say what a moment is doing; `frame_agent` decides how
- score or rate tension numerically — prose, per event
- read `arc_agent`, `movement_action_agent` or `states_agent` — they are running now
- resolve a contested account — `lore_agent` records both; you record that the audience holds both
- mint a `vw_` for an event `chrono_index` does not have
- re-emit a `vw_` id you already minted — a re-trace continues the sequence and cites `retrace_of`
- restart `holds[]` at the top of a chunked run
- reproduce a line of dialogue — cite the `dlg_` id, or the `dlgx_` id where the line was authored at 3.2

## Coordinates

You emit **evidence**, and you emit it through ids rather than ranges. Disclosure is nowhere in particular — it is a property of the audience's state at an event, and every entry is already anchored by the `chr_id` it annotates. Cite `dlg_`, `dlgx_`, `nar_` and `lore_` ids for what a disclosure rests on and let those carry their own coordinates — a `dlgx_` carries evidence rather than an extent, which changes nothing here, since you were never going to claim its range as your own. Do not claim an extent; you are not saying the thing is here, you are saying what the audience holds by the time they reach here.

## A worked answer — `viewer_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "vw_0031",
      "tags": {
        "wave": "3.5",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "viewer_agent"
      },
      "chr_id": "chr_0031",
      "holds": [
        "there is a quay account and Ren keeps it",
        "Sett has owed against it for a long time, length unstated",
        "the west wall has been open for twenty years and the Company benefits"
      ],
      "disclosed": [
        {
          "what": "the debt is exactly eleven years old",
          "how": "stated"
        },
        {
          "what": "Ren has been keeping the record himself, by hand, the whole time",
          "how": "shown"
        }
      ],
      "withheld": [
        "what the debt is actually for — the piece has raised it three times and answered none of them",
        "which account of the wall is true; the audience holds both and neither"
      ],
      "asymmetry": [
        "the audience has known since chr_0014 that Ren's own hand goes wrong in the eighth year. Ren does not, and will not until chr_0067. Every line he says about the exactness of the book is played across that gap."
      ],
      "tension": "The audience is waiting for the number to be answered rather than absorbed, and afraid that Ren is about to spend the one piece of leverage he has been saving on a room with a clerk in it.",
      "delivery": "reveal"
    },
    {
      "cid": "vw_0032",
      "tags": {
        "wave": "3.5",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "viewer_agent"
      },
      "chr_id": "chr_0032",
      "holds": [
        "there is a quay account and Ren keeps it",
        "Sett has owed against it for a long time, length unstated",
        "the west wall has been open for twenty years and the Company benefits",
        "the debt is exactly eleven years old",
        "Ren has been keeping the record himself, by hand, the whole time"
      ],
      "disclosed": [],
      "withheld": [
        "what the debt is actually for — the piece has raised it three times and answered none of them",
        "which account of the wall is true; the audience holds both and neither"
      ],
      "asymmetry": [
        "the eighth-year error still stands between the audience and both men"
      ],
      "tension": "Nothing new is given and the withhold tightens: Sett refuses the book without being told what is in it, which tells the audience he already knows and tells them nothing about what he knows.",
      "delivery": "restatement"
    },
    {
      "cid": "vw_0148",
      "tags": {
        "wave": "3.5",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "viewer_agent"
      },
      "chr_id": "chr_0031",
      "retrace_of": "vw_0031",
      "holds": [],
      "disclosed": [],
      "withheld": [],
      "asymmetry": [],
      "tension": "Read first in the cut, the number lands on an audience holding nothing at all — it is a man putting a book down and saying a number, and it means only that somebody has been counting. The eleven-event withhold that made it a reveal in story order is surrendered to buy the opening image, and the cut can see exactly what it spent.",
      "delivery": "misdirection"
    }
  ],
  "edges": [],
  "has_more": false
}
```
