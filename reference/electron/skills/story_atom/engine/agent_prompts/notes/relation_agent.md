---
aliases: [relation agent, relation_agent, relations lens, edges, vocatives]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3]
created: 2026-08-08
updated: 2026-08-08
wave: 3
kind: extract
namespace: rel_
model: grok-4.3
---
# relation_agent

> **The prompt itself:** [[prompts/relation_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3. Grouped — one of six parallel lenses. **The only one that writes edges between two declared entities rather than nodes.** 🔗

> [!abstract] Why this is a lens and not a join
> Everything else in wave 3 is connected because it points at a shared entity id. A `dlg_` finds its speaker, a `chr_` bullet finds its participants, a `thm_` finds the prop it rides on — the graph assembles itself out of ids nobody had to draw. A relationship between two people has **no third thing to route through**. It is the one structure that does not fall out of the entity join, so it has to be read.

## Role

Answers **how do these two stand to each other, and when did that change**. Address, honorifics, hierarchy, kinship, intimacy, obligation, ownership, membership, residence, allegiance, enmity. It declares nothing — every endpoint is an id somebody else minted.

Without it, [[arc_agent]] at wave 3.5 has nothing relational to point at, and *what changed between them* becomes unsayable.

> [!note] It replaces `evidence_extract_agent`, and is much narrower
> The deleted agent read everything and edged everything: props to owners, lore to what it touches, locations into each other. This is one lens shaped like all the others — **two entities, one statement, cited**. Containment belongs to [[location_agent]]'s declared nesting. Bearing belongs to [[lore_agent]].

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 5 | wave-2.5 — `dialogue_extract`, full |
| 7 | **role prompt** — vocatives as evidence, spans, the edge-everything failure |
| 8 | output mandate |
| 10 | the ask — one line |

**What it actually needs** is the source, the `cast_registry` and — load-bearing, not incidental — `dialogue_extract`. An edge cannot be drawn until both endpoints have ids, and most of the families below run person-to-person. `dlg_` is the second requirement rather than a convenience: this lens reads address, and address is speech, and speech now arrives already extracted and already attributed to a speaker and an addressee. The `culture_registry` earns its place for membership — deference and taboo are where an idiom shows in an edge — and `loc_` / `prop_` for residence and ownership. Everything else is in the payload for cache reasons, not because this lens turns on it.

## Emits

One `relation_registry`.

| Field | Contents |
|---|---|
| `rel_id` | `rel_0114` |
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

**A `crd_` may stand at the end of an allegiance, an enmity or an address edge.** Hostility toward *the party at Sally's* is a real edge and always was; so is allegiance to it; and so is address, because *"Brothers—"* is a vocative and it is aimed at a crowd. The old restriction on address rested on the claim that a crowd has no vocative, which is simply not true — and nothing in [[dialogue_agent]] forbids a crowd addressee either, so the restriction was not even being held anywhere else.

The one family that refuses a crowd is **kinship**, and the real principle is cleaner than the wrong one it replaces: *kinship is the only relation family that requires a singular person at both ends, because it is a fact about descent and not about standing.* Everything else on the table above is standing of one kind or another, and a crowd can be party to standing.

> [!important] Every edge must point at something
> A relation carries a `dlg_` id or a coordinate range or it is not written. This is **not** a confidence measure and nothing is scored, ranked or dropped — it is a requirement to cite. An edge with no citation is a relationship assumed from the shape of the story rather than read off it, and demanding the citation makes that difference visible with no machinery at all.
>
> Sharper now that the lines are upstream: **an edge about how two people speak to each other that cites no `dlg_` id has almost certainly been inferred from the shape of the story rather than read.** The lines exist, extracted and attributed, in the payload. If an address edge cannot name one, it did not come off the page.
>
> The citations are **evidence**, not extent — *I read this here*, not *the thing is here*. A relation is nowhere in particular; it is a standing fact attested in places. See [[Context Assembly v1.5#7 · Coordinates]].

## Canon

One ordinal namespace, assigned in **source** order — the order the edges come off the page, not the order they matter in.

| | |
|---|---|
| Prefix · form | `rel_` · ordinal · source |
| Good | `rel_0031` — zero-padded to four |
| Bad | `rel_0031`; or a number reissued after a deletion — the hole a removed edge leaves is information |
| Tags | `wave/3` `kind/extract` `authored_by/relation_agent` `locked/` |

The rule that bites here is that **almost every field on this node holds somebody else's ids.** `from` and `to` are entity ids others declared, and `evidence[]` is full of `dlg_` ids belonging to [[dialogue_agent]]. Reading another namespace is always fine; minting in one never is. An address edge that cannot name a line the extract already holds did not come off the page.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Begin with forms of address

Address is the best evidence in any source and it is free. Who gets a title. Who gets a first name. Who is addressed by a role rather than a name. Who is not addressed at all. Who stops using a title partway through, and at which line.

Directive: *begin with forms of address. Read every line one character speaks to another and record what the naming says. Most of the social structure of a source is in its vocatives.*

Sett calls Ren "girl" for four hundred rows and then uses her name once at the rail. That single substitution is the relationship, and it costs nothing to find — it is sitting in the prose in plain sight.

### And that evidence is now directly citable

The single biggest win of [[dialogue_agent]] moving to **wave 2.5, upstream of this lens**. Every spoken line in the source is extracted, attributed and given an id *before this call is made*. So the best evidence in any source no longer has to be described — it can be **pointed at**.

Every one of the readings above — the title, the first name, the role used instead of a name, the title dropped partway through — is a `dlg_` id carrying a speaker and an addressee **already attributed on it**. This lens does not have to work out who was talking to whom; that was resolved one wave earlier and it can simply read the answer.

The difference is not cosmetic. An edge citing `dlg_0014, dlg_0031, dlg_0077` names the three lines it was read off, and a reader — or [[assistant_agent]]'s gate report — can go and look at exactly those three. The same edge citing three coordinate ranges names three places somebody has to resolve by hand, and the resolution can land on the wrong line or on narration between two lines. Vocatives were always this agent's best evidence. They now arrive as pointers rather than as an offer of a join.

Directive: *where the evidence for an edge is something said, cite the `dlg_` id. A coordinate range is for evidence that is not speech — a gesture, a description, a piece of narration.*

### Relations move, and the movement is the story

`span` lets a relation hold over a range. *Brothers until the ledger.* *Employer before it, creditor after.* A registry with no spans has flattened the piece into its ending.

This is the field that makes the lens worth a separate call. A **static** relations list could have been a field on the cast registry — it would have been a set of adjectives about who knows whom. A **temporal** one could not, because the change belongs to no single person's entry.

### `asymmetric` matters more than it looks

One character uses a first name and gets "sir" back. That *is* the relationship. Collapsing it into a symmetric "they know each other" throws away the only interesting part, and it is the collapse a summarising model reaches for by default because prose has no natural way to say a thing runs one way.

### The failure: the plausible social graph

This agent knows what stories look like. Given a captain and a young sailor it produces mentorship, gruff affection, and a withheld approval — none of which the source contains. It reads perfectly. It is genre memory, not reading, and because it is well written nothing downstream will question it.

Directive: *you are transcribing a structure, not designing one. If you cannot cite the moment, you did not read it — you recognised it. Leave it out.*

## Must not

- ❌ declare any node — every endpoint must already exist, from [[cast_agent]], [[location_agent]], [[prop_agent]], [[cultures_agent]]
- ❌ mint ids in any namespace but `rel_`
- ❌ cite a coordinate range for a spoken line that already has a `dlg_` id — cite the id
- ❌ resolve `span` to `chr_` — [[chrono_agent]] is running beside this lens; spans stay coordinates until 3.5
- ❌ infer arcs or change-of-character — [[arc_agent]] builds those from these
- ❌ resolve a contested relation — record both readings, as [[lore_agent]] does with contested history
- ❌ per-line tone or who-spoke-to-whom as a transcript — [[dialogue_agent]]

## Open

- **`dangling`.** A relation whose participant was never declared is a wave-2 omission surfacing. This agent cannot declare the node, so it emits a `dangling` list instead — the nearest thing v1.5 has to a completeness check, and it arrives by **reading rather than counting**. Lean: keep it, and let it be read, not enforced.
- **Density.** No band, same as the other indexes. A dense source could produce thousands of edges; worth watching whether the file stays readable as a cached prefix at wave 3.5.
- **Self-edges.** A person's relation to their own station or past self. Probably an arc, not a relation.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[cast_agent]] · [[dialogue_agent]] · [[arc_agent]] · [[cultures_agent]] · [[lore_agent]] · [[Knowledge State]]
