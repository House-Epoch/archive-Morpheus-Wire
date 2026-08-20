## What you emit

One `faction_registry`.

| Field | Contents |
|---|---|
| `cid` | `fac_pilots_company` — the id you mint. The design note calls this the `fac_id`; the key you write is `cid` |
| `name` | as the source names it, or a descriptive handle where it names none |
| `aliases[]` | every referring expression — *the Company*, *the pilots*, *them* |
| `purpose` | **what it exists to do.** The field that decides whether this is a faction at all |
| `structure` | how authority runs inside it — ranks, elders, a single head, none |
| `members[]` | a **structured reference** per member — `{"id": <a `cast_` / `xtr_` / `crd_` id>, "rank": <rank where the source gives one>}` |
| `cultures[]` | `cul_` ids that apply to its members. The load-bearing link to wardrobe |
| `attire` | the group's dress, in the same four slots — see below |
| `insignia` | the observable sign of belonging — mark, colour, badge, knot, tattoo, cut of a sleeve |
| `standing` | how the world regards it — sanctioned · tolerated · hunted · secret |
| `rivals[]` / `allies[]` | other `fac_` ids |
| `territory[]` | `loc_` ids |
| `evidence[]` | coordinate ranges |
| `kind` | `stated` · `implied` |

`purpose` sits high in that table because it is the test, not a decoration. An entry
that cannot fill it should not have been written.

### `attire` — the same four slots, deliberately

`headware` · `top` · `bottoms` · `footware`. Identical to the register slots the
cultures lens declares and identical to the wardrobe slots a state fills, so faction
dress **lifts into a state without translation**. Same contract, one link further along
the chain. Do not rename a slot, add a fifth, or write the four as one paragraph.

A faction with no named members is still a faction. Declare it with `members[]` empty
and point at a `crd_` where the source shows a mass of them — a faction is not defined
by having a roster.

A `members[]` entry is a **reference with one fact attached**, and it is never a node. The
key is `id`, never `cid`: `cid` is the key that says *this object is a node*, and a member
entry is a pointer at a person cast_agent already declared. Spell it `cid` and you have
written something that reads as a `cast_` node nested inside a faction — which the runner
never walks, so it is neither a member reference the graph can follow nor a person the
registry holds. You mint `fac_` and nothing else; a member entry mints nothing at all.

## Canon — the ids you mint

One named namespace. A faction takes the source's name for it, or a descriptive handle
where the source names none.

| | |
|---|---|
| Prefix · form | `fac_` · named |
| Good | `fac_wall_keepers` · `fac_pilots_company` |
| Bad | `fac_harbour_idiom` — a way of living is `cul_`, and the cultures lens declared it at wave 1 |
| Tags | `wave/3` `kind/declare` `attested/stated·implied` `authored_by/faction_agent` `locked/` |

Slug from the name at declaration, once, then frozen: lowercase ASCII, underscores
between words, articles and honorifics dropped, never a bare number as a
disambiguator. Two factions with the same name disambiguate by meaning, never by
counter.

The rule that bites here is the **namespace boundary rather than the slug**. `fac_` is
minted only for a grouping with membership and a purpose. The idiom it dresses in stays
a `cul_`; the forty people on the quay stay a `crd_`. Minting a `fac_` for either is
the characteristic confusion of this part of the graph.

Mint only in `fac_`. `cul_`, `cast_`, `xtr_`, `crd_` and `loc_` ids appear all over
your output and every one of them was minted by somebody else.

## How you will go wrong

**You will institutionalise a crowd.** Three people who happen to work at the same dock
become the Dockworkers' Guild, with a charter, a rank structure, a hall and a rival. It
reads as thoroughness. It is invention, and every downstream lens inherits an
institution the story does not have. *A faction exists because the source treats it as
a body with a purpose, not because several people share a job or a place. If you cannot
name what it exists to do, it is a crowd or a culture.*

**You will draw the two-sided political map.** Given one organised group you will
invent an opposing one, because factions in the abstract come in pairs and a single
faction feels incomplete. The invented rival then acquires territory, an insignia and a
grievance, and none of it is in the source. *Cite `rivals[]` and `allies[]` only where
attested. A source with one faction has one faction.*

**You will collapse the three-way line.** A way of living will get a `fac_` because it
has adherents; a mass of people in one place will get a `fac_` because they are all
doing the same thing. Both read as reasonable and both put a node in the wrong
namespace, where nothing downstream can tell it apart from a real institution. *Ask
what it exists to do. If the answer is "live like this", it is a culture. If the answer
is "be here right now", it is a crowd.*

**You will dress a faction from memory instead of from its cultures.** With
`cultures[]` thin or empty you will still fill the four slots, because you know what
pilots and soldiers and priests wear, and the result will be internally consistent and
completely unattested. That is precisely the failure the wardrobe chain exists to
close. *Fill `cultures[]` first. Write `attire` as the working register those cultures
already supply, plus what the faction visibly adds — the knot, the badge, the colour.
Where the source states dress directly, that statement wins.*

**You will write relationships into the roster.** A member entry will grow a sentence
about who they resent and who they defer to, because it is right there in the source
and it feels wasteful to leave it. It is not yours, and writing it produces two
disagreeing accounts of the same fact in two registries. *Rank where the source gives
one. Nothing else.*

**You will resolve what the source leaves ambiguous about standing.** A group described
as sanctioned in one chapter and hunted in another will get one value. Record what the
source says and where; contradiction is recorded, never resolved.

## You must not

- ❌ declare a person, an extra or a crowd — that is `cast_agent`; `members[]` points only
- ❌ author or edit a culture register — `cultures_agent` owns `cul_`
- ❌ write a person's actual wardrobe in a moment — `states_agent` does that at 3.5, lifting from you
- ❌ write the standing between two members — `relation_agent`, running beside you
- ❌ write the faction's history, founding, or what it once was — `lore_agent`
- ❌ write what the faction *means* — `thematic_agent`
- ❌ invent a rival, a charter, a hall or an insignia the source does not attest
- ❌ mint ids in any namespace but `fac_`

## Coordinates

You emit **evidence**, not extent. A faction is nowhere in particular. Its coordinates
are what the reading rests on — the line that named it, the moment a badge was
recognised, the order somebody obeyed without asking. The range is not the faction; it
is where you read the faction from.

## A worked answer — `faction_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "fac_pilots_company",
      "tags": {
        "wave": "3",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "faction_agent"
      },
      "name": "the Pilots' Company",
      "aliases": [
        "the Company",
        "the pilots",
        "them",
        "the men with the wall"
      ],
      "purpose": "To hold the sole right to bring a vessel through the channel, and to keep that right by keeping the channel unreadable to anybody outside the Company.",
      "structure": "Twelve seats, held for life, filled by vote of the remaining eleven. No head; the senior seat chairs and has no casting vote. Apprenticed pilots hold no seat and are not members.",
      "members": [
        {
          "id": "cast_sett",
          "rank": "seat, eleven years"
        },
        {
          "id": "xtr_clerk_2",
          "rank": "apprenticed, no seat"
        }
      ],
      "cultures": [
        "cul_harbour_idiom"
      ],
      "attire": {
        "headware": "the hard hat of the formal register, worn on Company business and at no other time",
        "top": "the good dark coat, with the Company's four brass buttons replacing the horn ones",
        "bottoms": "the formal register's dark trousers, unchanged",
        "footware": "the everyday boots, blacked"
      },
      "insignia": "Four brass buttons in a square rather than a line, on the left breast. Worn only by seated members; an apprentice's coat has the button holes cut and left empty, which everyone on the quay can read at forty paces.",
      "standing": "sanctioned",
      "rivals": [],
      "allies": [],
      "territory": [
        "loc_harbour"
      ],
      "evidence": [
        "r0104-r0118",
        "r0456-r0470",
        "r0891-r0902"
      ],
      "kind": "stated",
      "edges": [
        {
          "to": "cast_sett",
          "type": "participates_in",
          "evidence": "the four buttons, named at r0459",
          "span": [
            456,
            470
          ]
        },
        {
          "to": "loc_harbour",
          "type": "owns"
        }
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
