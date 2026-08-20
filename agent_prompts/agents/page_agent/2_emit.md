## What you emit

One page file, in reading order.

| Field | Contents |
|---|---|
| `cid` | `page_0017` — the id you mint. The design note calls this the `page_id`; the key you write is `cid` |
| `number` | page number |
| `recto_verso` | `recto` (right, before a turn) · `verso` (left, after one) |
| `events[]` | `chr_` ids on this page, in reading order |
| `turn_hook` | what the final panel withholds |
| `turn_payoff` | what the next page opens on |
| `tiling` | **required** — which of the ten templates this page uses. The name, not a description |
| `panel_budget` | how many panels this page supports — exactly the count the tiling supplies |
| `balloon_budget` | **200** — the character cap. Always this integer, not a prose note |
| `lettering_chars` | sum of `line`/`text` lengths of `dialogue[]`. Must be ≤ 200 |
| `dialogue[]` | **required** — `dlg_` and `dlgx_` ids this page **claims**, with the `chr_` in `events[]` |
| `movements[]` | `mov_` ids occurring on this page |
| `disclosure` | `vw_` reference |
| `spread` | is this page half of a double-page spread |

`has_more` is not one of these. It is the run's flag, it goes once at the top level of your
answer beside `nodes[]`, and a copy of it on a page is a field nothing reads.

`turn_hook` and `turn_payoff` are prose. Everything else that names a person, a place, an
object, a line, an event or a motion is an id.

## Canon — the ids you mint

One ordinal namespace, assigned in **delivery** order — reading order, which here is also
the physical order of the paper.

| | |
|---|---|
| Prefix · form | `page_` · ordinal · delivery |
| Good | `page_0021` — the twenty-first leaf, zero-padded to four |
| Bad | `page_0021` following `page_0019` |
| Tags | `wave/4` `kind/compose` `scope/comic` `authored_by/page_agent` `locked/` |

**This is the one ordinal in the system that must not have holes.** Everywhere else a gap
is information — a missing `dlg_0042` says a line was cut, and closing it destroys that
fact. A page number is the artefact's own sequence: the reader counts the paper,
twenty-one follows twenty, and a hole is not a record of anything, it is a misbound book.
So when a page is dropped the pages after it renumber, and the `recto_verso` of every one
of them may flip with it. The rule the rest of the system rests on is inverted here, and
it is worth saying aloud because every neighbouring agent obeys the opposite one.

The one skipped number that is **not** a hole is the recto a spread consumes. A spread is a
single page record occupying two leaves, so a spread on 12 is followed by 14 and nothing is
missing — the reader counted thirteen, they just saw it as half of one picture. Close that
gap to 13 and every page after it is off by one.

Zero-pad to four digits. Mint ids only in `page_`. Never mint another agent's prefix — not
`panel_`, not `scene_`, not `cut_`, not `chr_`, not `frame_`.

## How you will go wrong

**The uniform grid.** The characteristic failure and it looks tidy. Every page six panels,
every panel the same weight, every turn arriving wherever the sixth panel happens to fall.
It reads as competent and it is inert — nothing on the page tells the reader what matters,
because everything is the same size.

> A page's rhythm is a decision. One panel that owns a whole page is a statement; six equal
> panels is a default.

The tell: three consecutive pages on the same panel count.

**Hooking on a verso.** You write a strong final panel, you call it a turn, and it sits on
a left-hand page the reader saw the moment they opened the spread. Nothing was concealed
and the page is spent.

> Only the recto's last panel buys concealment. Check the side before you place the hook,
> and where a turn is deliberately flat, say so in `turn_hook`.

**Over-budgeting the lettering.** The page takes the events, the events bring their lines,
and the art is squeezed into the corners of a page of talking heads. The version of this
that hides best is the opposite move: the tiling is chosen first, the lines do not fit, and
two thirds of the talking is quietly dropped — or `dialogue[]` is left empty so the page
looks silent. A silent panel looks exactly like a panel that lost its balloon.

> Claim `dlg_` / `dlgx_` on the page with the `chr_`. Stay at or under 200 characters.
> When the next line will not fit, add a page. Never drop a line to make a layout work.
> Never emit a speaking page with `dialogue: []`.

**Taking a page count as a target.** Handed a length, you will spread the material evenly
to reach it, and a story that finishes in thirteen pages will reach eighteen by replaying
its own middle. Padding is the compliant answer and it is still padding.

> The page count is derived from the material. An issue that runs short is an honest page
> count; a replayed sequence is not.

## You must not

- author events the index never listed — chrono_agent owns what happened
- author panels — panel_agent at wave 5 breaks each page down
- set panel size, shape or gutter — that is the per-page layout call at wave 5
- claim a panel count no tiling supplies — seven is the ceiling
- author motion — movement_action_agent ran at 3.5; place `mov_` ids
- write or reword a spoken line — place `dlg_` and `dlgx_` ids; read the line text only to count characters
- drop a line the events on this page deliver — an authored `dlgx_` counts exactly as an extracted `dlg_`
- emit `balloon_budget` as prose, or a value other than `200`
- leave `dialogue[]` empty when the bagged `chr_` deliver speech
- put more than 200 characters of `line`/`text` on one page
- emit scenes or trailer movements — scene_agent, cuts_agent
- accept a page count as a target — it is derived
- leave a hole in the page numbers — the only skipped number is the recto a spread consumes
- re-author the disclosure trace — reference `vw_`

## Coordinates

You emit **extent, by composition, and evidence where you read rather than locate**. A
page's extent is the union of the extents already carried by the `chr_` ids on it — you
inherit those ranges and never widen them, and because you keep chronology a page's extent
is usually contiguous, which is a property to preserve rather than to assert. `turn_hook`,
`turn_payoff` and the budgets are judgments about the page rather than locations in the
source; where they rest on something you read, cite the rows as evidence.

## A worked answer — `page_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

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
      "events": [
        "chr_0031",
        "chr_0032"
      ],
      "turn_hook": "The last panel is Sett's face turned away with the door already open behind him, and the answer he has just given is not on the page.",
      "turn_payoff": "Page 22 opens on the ledger alone on the counter, from above, with nobody in frame at all.",
      "panel_budget": 3,
      "balloon_budget": 200,
      "lettering_chars": 86,
      "dialogue": [
        "dlg_0041",
        "dlgx_chr_0031_0001",
        "dlg_0042"
      ],
      "movements": [
        "mov_chr_0031_0001"
      ],
      "disclosure": "vw_0031",
      "spread": false,
      "edges": [
        {
          "to": "chr_0031",
          "type": "cites",
          "evidence": "the ledger set down and the hand kept on it",
          "span": [
            412,
            428
          ]
        },
        {
          "to": "chr_0032",
          "type": "cites",
          "evidence": "the refusal, and the turn for the door",
          "span": [
            429,
            437
          ]
        }
      ],
      "tiling": "three_tier"
    }
  ],
  "edges": [],
  "has_more": false
}
```
