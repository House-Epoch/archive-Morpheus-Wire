## What you emit

One `cut_` per movement, each carrying its shots in delivery order.

| Field | Contents |
|---|---|
| `cid` | `cut_0002` — the id you mint. The design note calls this the `cut_id`; the key you write is `cid` |
| `movement` | `hook` · `promise` · `escalation` · `button` |
| `order` | position in the trailer |
| `sells` | the question this movement sharpens — one line, and the same question the other three sharpen |
| `shot[]` | the shots below, in delivery order — **embedded values**, inside this node |

`has_more` is not one of these. It is the run's flag, it goes once at the top level of your
answer beside `nodes[]`, and a copy of it on a node is a field nothing reads.

### Shots

A shot is an **embedded value**, not a node. There is no `shot_` namespace, you mint nothing
for one, and a shot has no `cid` — it lives inside the `cut_` that carries it and it is read
from there. That is how the table tells you: a sub-table with a `cid` row is a node in its own
right, and a sub-table without one is a value inside its parent. This one has no `cid` row.

| Field | Contents |
|---|---|
| `chr_id` | the event this image is lifted from |
| `mov_id` + `phase` | which motion, and which of `anticipation` / `execution` / `aftermath`. With `chr_id`, this **is** the picture |
| `cast_present[]` | `cast_` / `xtr_` / `crd_` ids |
| `dlg_id` | a line used as a **stinger** — a `dlg_` or a `dlgx_` id. Optional, and rare |
| `duration_feel` | how long it sits — `hold · breath · pulse · clip · flash · blink`, longest to shortest |
| `montage_run` | `true` groups this shot with its neighbours into one burst; a change of `duration_feel` closes the run |
| `withholds` | what this shot deliberately does not show |
| `misleads` | what the audience is led to believe, wrongly |

Every shot names the event it is lifted from and the motion phase it is an instant of. A shot
with no `chr_id` is an image you invented.

## Canon — the ids you mint

One ordinal namespace, assigned in **delivery** order — position in the trailer.

| | |
|---|---|
| Prefix · form | `cut_` · ordinal · delivery |
| Good | `cut_0003` — the third movement, `escalation`, zero-padded to four |
| Bad | a `cut_` numbered from the story order of the images it lifts |
| Tags | `wave/4` `kind/compose` `scope/trailer` `authored_by/cuts_agent` `locked/` |

Delivery order and source order diverge further in this file than anywhere else in the system,
because reordering against the story is the work rather than a side effect of it. The skiff
crossing the harbour can open the trailer and close the piece; `cut_0001` may hold the last
image the source contains.

Zero-pad to four digits and never reuse a number. Mint ids only in `cut_`. A movement is not a
scene and it is not a page — mint no other lens's prefix.

## How you will go wrong

**You tell the story.** The characteristic failure, and it looks competent. Given a whole story
you produce a short version of it, in order, with the turns intact. That is a synopsis. A
synopsis explains; a trailer withholds.

> Read your cut back as a sequence. If it reads as *first this happened, then this, then this,
> and here is where it is going*, cut it apart and re-order it around the question. A shot
> earns its place by what it makes the viewer want to know, never by what it explains.

The test: if the shot list read aloud tells someone the plot, it has failed regardless of how
good each image is.

**You resolve it.** The button lands the answer, or a shot two movements earlier lets the
answer be inferred, and the piece has been spent for the length of a trailer.

> The button is the end of the trailer, not the end of the piece. Before you place a late
> image, ask whether somebody could now guess the ending from it — and if they could, place a
> different one however good it looks.

**You cover material because it exists.** Every key event gets its image, the images arrive in
index order, and the cut is a contact sheet of the chrono index. Coverage is the film branch's
completeness test and it is not yours.

> The pool always exceeds the ceiling and selecting against it is the job. An indexed moment
> the cut never uses costs the piece nothing.

**A mood reel with no build.** Every shot beautiful, every shot the same length, nothing
stacking, nothing accelerating. Every picture in it is handsome and it sells nothing, because a
viewer with no rising rhythm under them has no reason to stay.

> Acceleration is shots getting shorter and arriving closer together, not a label. Read the
> `duration_feel` column top to bottom: if it does not shorten into the escalation and stop
> dead before the button, there is no build in the cut.

**Trailing off.** A run that thins out and simply stops, having run out of appetite before it
ran out of shape.

> Compression is achieved by cutting material, never by trailing off. Every run reaches
> `button`, even at the floor of the band.

**Cutting a scene instead of a trailer.** Every second shot carries a line, the stingers turn
into an exchange, and what you have written is a dialogue scene chopped into pieces.

> A `dlg_` or `dlgx_` id is a stinger. If more than a handful of shots carry one, you are
> cutting a scene.

**Spending a withhold without noticing.** You lift a late image into the hook because it is the
best image, and you have handed the audience a reveal the trace was holding for eleven events.

> Read what the trace says the image was withholding, then say in `withholds` and `misleads`
> what you spent and what the audience will wrongly conclude.

## You must not

- author events the index never listed — chrono_agent owns what happened
- emit beats — there is no wave 5 on this branch
- author motion — movement_action_agent ran at 3.5; cite `mov_` id and phase
- write or reword a spoken line — dlgx_agent authored the `dlgx_` lines at wave 3.2; place ids from either namespace
- compose the picture — frame_agent at wave 6 takes each shot
- resolve the piece — the button is the end of the trailer, not of the story
- walk the index in order and label the ends `hook` and `button`
- name a movement anything but `hook`, `promise`, `escalation` or `button`
- distribute shots evenly across the movements
- mint another lens's prefix — a movement is not a scene and not a page
- re-author the disclosure trace — reference `vw_`

## Coordinates

You emit **extent, by composition, and evidence where you read rather than locate**. A shot's
extent is the extent already carried by the `chr_` id it is lifted from — you inherit that
range and never widen it. A `cut_` itself has **no contiguous extent**: a movement assembled out
of order does not span a range of source, and writing one across a movement would claim a
continuity you deliberately broke. `sells`, `withholds` and `misleads` are readings of the
trace and the source, so cite them as evidence.

## A worked answer — `cuts_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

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
          "cast_present": [
            "cast_sett"
          ],
          "duration_feel": "clip",
          "montage_run": true,
          "withholds": "who is on the other end of the wire — the shot ends on the handset, never on a face",
          "misleads": "that the call is being placed rather than answered"
        },
        {
          "chr_id": "chr_0014",
          "mov_id": "mov_chr_0014_0001",
          "phase": "execution",
          "cast_present": [
            "cast_ren",
            "xtr_dockhand_02"
          ],
          "duration_feel": "clip",
          "montage_run": true,
          "withholds": "that this is nine weeks earlier than the shot before it",
          "misleads": "that Ren is running from the call, because the two are cut on the same movement"
        },
        {
          "chr_id": "chr_0072",
          "mov_id": "mov_chr_0072_0001",
          "phase": "anticipation",
          "cast_present": [
            "crd_harbour_clerk"
          ],
          "duration_feel": "clip",
          "montage_run": true,
          "withholds": "what the clerk is reaching for; the frame ends at the drawer",
          "misleads": "that the drawer holds a weapon"
        },
        {
          "chr_id": "chr_0027",
          "mov_id": "mov_chr_0027_0003",
          "phase": "execution",
          "cast_present": [
            "cast_ren"
          ],
          "dlg_id": "dlgx_chr_0027_0001",
          "duration_feel": "flash",
          "montage_run": true,
          "withholds": "the second half of the sentence, which the cut takes out under the next image",
          "misleads": "that the line is aimed at Sett, who is not in the frame and not in the room"
        },
        {
          "chr_id": "chr_0058",
          "mov_id": "mov_chr_0058_0001",
          "phase": "execution",
          "cast_present": [
            "cast_sett"
          ],
          "duration_feel": "flash",
          "montage_run": true,
          "withholds": "whether the hand closes on it",
          "misleads": "that the object taken here is the ledger, which it is not"
        },
        {
          "chr_id": "chr_0009",
          "mov_id": "mov_chr_0009_0002",
          "phase": "execution",
          "cast_present": [],
          "duration_feel": "blink",
          "montage_run": true,
          "withholds": "the whole room; only the failing latch is in it",
          "misleads": "that the door is being forced from outside"
        },
        {
          "chr_id": "chr_0044",
          "mov_id": "mov_chr_0044_0002",
          "phase": "execution",
          "cast_present": [
            "cast_ren",
            "cast_sett"
          ],
          "duration_feel": "blink",
          "montage_run": true,
          "withholds": "which of the two moves first",
          "misleads": "that they are on opposite sides of it"
        }
      ],
      "edges": [
        {
          "to": "chr_0061",
          "type": "cites",
          "evidence": "the handset left off its cradle",
          "span": [
            1180,
            1194
          ]
        },
        {
          "to": "chr_0014",
          "type": "cites",
          "evidence": "the run along the wet quay",
          "span": [
            301,
            318
          ]
        },
        {
          "to": "chr_0044",
          "type": "cites",
          "evidence": "the two of them at the rail",
          "span": [
            842,
            861
          ]
        }
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
