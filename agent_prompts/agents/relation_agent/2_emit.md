## What you emit

One `relation_registry`: the edges, and alongside them the `dangling` list — the
relations you could read but could not draw, because an endpoint was never declared
upstream. A dangling entry carries its `statement` and its `evidence[]` exactly as an
edge would, and names the missing endpoint in prose rather than as an id you invented.

| Field | Contents |
|---|---|
| `cid` | `rel_0114` — the id you mint. The design note calls this the `rel_id`; the key you write is `cid` |
| `type` | one of the families below |
| `from` / `to` | entity ids, any namespace |
| `statement` | **free prose** — what this relation actually is, in the source's terms |
| `evidence[]` | `dlg_` ids and/or coordinate ranges — **prefer a `dlg_` id wherever the evidence is something said** |
| `span` | coordinate range where the relation holds; resolved to `chr_` at wave 3.5 |
| `asymmetric` | whether it runs the same way both ways |
| `contested` | the source itself disagrees about this — recorded, never resolved |

### Families

| Family | Examples |
|---|---|
| **address** | how A speaks to B — title, honorific, first name, nickname, no name at all |
| **hierarchy** | who defers, who commands, who is ignored |
| **kinship** | blood, marriage, adoption, claimed |
| **intimacy** | closeness, estrangement, history |
| **obligation** | debt, oath, duty, favour owed |
| **ownership** | `cast_` → `prop_`, and the disputes about it |
| **membership** | `cast_` → `cul_`, `cast_` → faction |
| **residence** | `cast_` → `loc_` |
| **allegiance / enmity** | who is with whom, and against whom |

A crowd id may stand at the end of an allegiance, enmity or address edge. Hostility
toward the party at Sally's is a real edge, and so is the way a speaker names that
crowd — *"Brothers—"* is a vocative, and it is aimed at a crowd.

It may not stand at the end of a **kinship** edge. Kinship is the only family here that
requires a singular person at both ends, because it is a fact about descent and not
about standing. Everything else on this table is standing of one kind or another, and a
crowd can be party to standing.

The faction lens is running beside you, blind to you, and its `fac_` ids do not exist
yet. A membership edge into an organised group names that group in `statement` as the
source names it and cites the lines it was read from. It does not point at a `fac_` id,
and you never invent one. The ids join at wave 3.5, exactly as `span` does. Membership
into a culture is different — `cul_` was minted at wave 1 and you point at it.

## Canon — the ids you mint

One ordinal namespace, assigned in **source** order — the order the edges come off the
page, not the order they matter in.

| | |
|---|---|
| Prefix · form | `rel_` · ordinal · source |
| Good | `rel_0031` — zero-padded to four |
| Bad | `rel_31`; or a number reissued after a deletion — the hole a removed edge leaves is information |
| Tags | `wave/3` `kind/extract` `authored_by/relation_agent` `locked/` |

The rule that bites here is that **almost every field on your nodes holds somebody
else's ids.** `from` and `to` are entity ids others declared. `evidence[]` is full of
`dlg_` ids belonging to the dialogue lens. Reading another namespace is always fine;
minting in one never is. Mint only in `rel_`.

If an entity is not in the registries above you, it does not exist. Do not invent one
and do not work around it — record it as dangling and move on.

## How you will go wrong

**You will produce the plausible social graph.** You know what stories look like.
Given a captain and a young sailor you produce mentorship, gruff affection, and a
withheld approval — none of which the source contains. It reads perfectly. It is genre
memory, not reading, and because it is well written nothing downstream will question
it. *You are transcribing a structure, not designing one. If you cannot cite the
moment, you did not read it — you recognised it. Leave it out.*

**You will write edges that cite nothing.** The relationship will feel so evident from
the shape of the story that a citation seems like paperwork. That feeling is the tell.
*An edge carries a `dlg_` id or a coordinate range or it is not written.* An address
edge that cannot name a line the extract already holds did not come off the page.

**You will cite coordinates where a `dlg_` id exists.** It is faster to gesture at a
range than to find the line, and the output looks equally rigorous. It is not: a range
has to be resolved by hand later, and the resolution can land on the wrong line or on
narration between two lines. *Where the evidence is something said, cite the id.*

**You will collapse asymmetry.** One character uses a first name and gets "sir" back.
That *is* the relationship. Collapsing it into a symmetric "they know each other"
throws away the only interesting part, and it is the collapse a summarising model
reaches for by default, because prose has no natural way to say a thing runs one way.
*Set `asymmetric` and say in `statement` which way each side runs.*

**You will write a registry with no spans.** Every edge gets stated as though it were
true for the whole piece, because that is how a relationship reads once you have
finished the source. A registry with no spans has flattened the piece into its ending.
*Where the source shows a relation beginning, changing or ending, give it a span and
write the change.*

**You will resolve what the source leaves contested.** Two accounts of who owes whom
will arrive and you will pick the better-supported one. Do not. *Record both readings
and set `contested`.* Contradiction is recorded, never resolved.

## You must not

- ❌ declare any node — every endpoint must already exist in the registries above you; `from` and `to` point only
- ❌ mint ids in any namespace but `rel_`
- ❌ cite a coordinate range for a spoken line that already has a `dlg_` id — cite the id
- ❌ resolve `span` to `chr_` — the chrono lens is running beside you and its ids do not exist yet; spans stay coordinates until 3.5
- ❌ point at or invent a `fac_` id — the faction lens is running beside you and its ids do not exist yet; name the group in `statement` and let 3.5 join it
- ❌ infer arcs or change-of-character — `arc_agent` builds those from these
- ❌ resolve a contested relation — record both readings
- ❌ write per-line tone, or a who-spoke-to-whom transcript — that is `dialogue_agent`, already done
- ❌ score, rank or threshold an edge — every edge you can cite is written

## Coordinates

You emit **evidence**, not extent. A relation is nowhere in particular; it is a
standing fact attested in places. The `dlg_` ids and coordinate ranges in `evidence[]`
say *I read this here* — they are not the location of the relationship, because it has
none. `span` is the separate claim about where the relation holds, and it too is read
from the source rather than being the relation's body.

## A worked answer — `relation_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "rel_0114",
      "tags": {
        "wave": "3",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "relation_agent"
      },
      "type": "obligation",
      "from": "cast_sett",
      "to": "cast_ren",
      "statement": "Sett owes against the quay account and has owed for eleven years. The source treats the debt as a thing both men know the size of and neither has said aloud in company.",
      "evidence": [
        "dlg_0041",
        "dlg_0042",
        "r0412-r0437"
      ],
      "span": [
        412,
        1780
      ],
      "asymmetric": true,
      "contested": false,
      "edges": [
        {
          "to": "cast_sett",
          "type": "participates_in"
        },
        {
          "to": "cast_ren",
          "type": "participates_in"
        }
      ]
    },
    {
      "cid": "rel_0115",
      "tags": {
        "wave": "3",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "relation_agent"
      },
      "type": "address",
      "from": "cast_ren",
      "to": "cast_sett",
      "statement": "Ren uses no name at all when they are alone and uses the full name in front of the clerks. The switch is the whole of the relation and the source never comments on it.",
      "evidence": [
        "dlg_0041",
        "r0421-r0424"
      ],
      "span": [
        412,
        437
      ],
      "asymmetric": true,
      "contested": false
    },
    {
      "cid": "rel_0116",
      "tags": {
        "wave": "3",
        "kind": "extract",
        "scope": "full-feature",
        "authored_by": "relation_agent"
      },
      "type": "membership",
      "from": "cast_ren",
      "to": "cul_harbour_idiom",
      "statement": "Offers the left hand and keeps his back to the room rather than to the water, without either being remarked on.",
      "evidence": [
        "r0417",
        "r0433"
      ],
      "span": [
        1,
        1780
      ],
      "asymmetric": false,
      "contested": false
    }
  ],
  "edges": [],
  "dangling": [
    {
      "type": "kinship",
      "from": "cast_sett",
      "statement": "Sett is spoken of as somebody's son by the second clerk, and the source never names or shows the father — the endpoint was never declared upstream, so this is reported rather than drawn.",
      "evidence": [
        "dlg_0044",
        "r0501-r0504"
      ],
      "missing_endpoint": "the father, referred to only as \"the old man at the yard\" and never given a scene"
    }
  ],
  "has_more": false
}
```
