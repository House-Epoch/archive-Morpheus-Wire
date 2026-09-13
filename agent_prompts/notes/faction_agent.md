> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [faction agent, faction_agent, factions lens, guilds, orders, crews]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3]
created: 2026-08-08
updated: 2026-08-08
wave: 3
kind: declare
namespace: fac_
model: grok-4.3
---
# faction_agent

> **The prompt itself:** [[prompts/faction_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3. Grouped — one of the parallel lenses. Declares every organised grouping of people, and what belonging to one does to how a person looks. 🏴

## Role

Answers **what organised groups exist here, who is in them, and what they wear**. An army, a guild, a ship's crew, a house, a congregation, a gang, a trading company, a family treated as an institution, a political bloc. Anything with **membership and a purpose**.

## The three-way line, drawn first

This is the confusion the note exists to prevent, so it goes before the fields.

| Prefix | Owner | Wave | What it is |
|---|---|---|---|
| `cul_` | [[cultures_agent]] | 1 | a **way of living**. An idiom — how people eat, defer, dress, bury |
| `fac_` | this agent | 3 | an **organised group** with membership, purpose, and usually insignia or attire |
| `crd_` | [[cast_agent]] | 2 | a **visual mass** in one place at one time |

A faction **has** one or more cultures. A crowd **may be composed largely of** a faction. They are three different questions and collapsing them is the characteristic confusion of this part of the graph.

The harbour idiom is a `cul_`. The Pilots' Company that keeps the harbour is a `fac_`, and it dresses in the harbour idiom's working register plus a knot at the shoulder. The forty people on the quay when the tide turns are a `crd_`, most of them pilots. Three nodes, three questions, none substitutable.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 7 | **role prompt** — belonging, attire drawn through cultures, the org-chart failure |
| 8 | output mandate |
| 10 | the ask — one line |

**What it actually needs** is the source, the `cast_registry` and the `culture_registry`. It is wave 3 because it names its members by `cast_` / `xtr_` / `crd_` id, and those ids are minted at wave 2. Cultures are load-bearing for a different reason — `cultures[]` is what turns a faction into wardrobe, and without it `attire` is invented rather than lifted. `loc_` supports `territory[]` and nothing else here turns on it.

## Emits

One `faction_registry`.

| Field | Contents |
|---|---|
| `fac_id` | `fac_pilots_company` |
| `name` | as the source names it, or a descriptive handle where it names none |
| `aliases[]` | every referring expression — *the Company*, *the pilots*, *them* |
| `purpose` | **what it exists to do.** The field that decides whether this is a faction at all |
| `structure` | how authority runs inside it — ranks, elders, a single head, none |
| `members[]` | a **structured reference** per member — `{"id": <a `cast_` / `xtr_` / `crd_` id>, "rank": <rank where the source gives one>}`. The key is `id`, never `cid`: `cid` is what says *this object is a node*, and a member entry points at a person [[cast_agent]] already declared |
| `cultures[]` | `cul_` ids that apply to its members. The load-bearing link to wardrobe |
| `attire` | the group's dress, in the same four slots — see below |
| `insignia` | the observable sign of belonging — mark, colour, badge, knot, tattoo, cut of a sleeve |
| `standing` | how the world regards it — sanctioned · tolerated · hunted · secret |
| `rivals[]` / `allies[]` | other `fac_` ids |
| `territory[]` | `loc_` ids |
| `evidence[]` | coordinate ranges |
| `kind` | `stated` · `implied` |

### `attire` — the same four slots, deliberately

`headware` · `top` · `bottoms` · `footware`. Identical to the register slots [[cultures_agent]] declares and identical to the wardrobe slots a `state_` fills, so faction dress **lifts into a state without translation**. Same contract, one link further along the chain.

## The wardrobe chain is the point of this agent

A person's wardrobe in a given `state_` can now come from three places, and the state records which:

```
personal   — the page says what they are wearing
cultural   — cul_ register, occasion-selected        (wave 1)
factional  — fac_ attire, drawn through fac_.cultures (wave 3)
```

The factional path runs: **faction → its `cultures[]` → the four slots → [[states_agent]] lifts it.** A pilot with nothing stated about her dress is not dressed from the model's memory of pilots; she is dressed in `fac_pilots_company`'s attire, which is `cul_harbour_idiom`'s working register with the Company's knot at the shoulder — and the state says so.

v1 carried a `faction_attire: true/false` boolean on wardrobe for exactly this distinction. v1.5 keeps the distinction and makes it a pointer instead of a flag, so the state names *which* faction it dressed from. Same reasoning as `culture_id` on a state: provenance stays readable, and [[assistant_agent]]'s gate report can see where the source was silent without anything being scored.

## Canon

One named namespace. A faction takes the source's name for it, or a descriptive handle where the source names none.

| | |
|---|---|
| Prefix · form | `fac_` · named |
| Good | `fac_wall_keepers` · `fac_pilots_company` |
| Bad | `fac_harbour_idiom` — a way of living is `cul_`, and [[cultures_agent]] declared it at wave 1 |
| Tags | `wave/3` `kind/declare` `attested/stated·implied` `authored_by/faction_agent` `locked/` |

The rule that bites here is the **namespace boundary rather than the slug**. `fac_` is minted only for a grouping with membership and a purpose. The idiom it dresses in stays a `cul_`; the forty people on the quay stay [[cast_agent]]'s `crd_`. Minting a `fac_` for either is the characteristic confusion of this part of the graph.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The failure: institutionalising a crowd

Three people who happen to work at the same dock become the Dockworkers' Guild, with a charter, a rank structure, a hall and a rival. It reads as thoroughness. It is invention, and every downstream lens inherits an institution the story does not have.

Directive: *a faction exists because the source treats it as a body with a purpose, not because several people share a job or a place. If you cannot name what it exists to do, it is a crowd or a culture.*

`purpose` is placed early in the emit table for this reason — it is the test, not a decoration. An entry that cannot fill it should not have been written.

### The second failure: the two-sided political map

Given one organised group this agent invents an opposing one, because factions in the abstract come in pairs and a single faction feels incomplete. The invented rival then acquires territory, an insignia and a grievance.

Directive: *cite `rivals[]` and `allies[]` only where attested. A source with one faction has one faction.*

### Membership versus relation

This agent declares the group and lists the roster. The **nature** of a person's standing inside it — who defers to whom, who is owed what, who is quietly leaving — is [[relation_agent]]'s, running in parallel right now. The line is **roster versus relationship**: this lens says *Ren is in the Company, third rank*; the other says *Ren defers to Sett and stopped calling him sir at the rail*.

Both are true, neither duplicates the other, and the ids join them at wave 3.5.

### Evidence, not extent

A faction is nowhere in particular. Its coordinates are what the reading rests on — the line that named it, the moment a badge was recognised, the order somebody obeyed without asking. See [[Context Assembly v1.5#7 · Coordinates]].

## Must not

- ❌ declare a person, an extra or a crowd — [[cast_agent]]; `members[]` points only
- ❌ author or edit a culture register — [[cultures_agent]] owns `cul_`
- ❌ write a person's actual wardrobe in a moment — [[states_agent]]
- ❌ the standing between two members — [[relation_agent]]
- ❌ the faction's history, founding, or what it once was — [[lore_agent]]
- ❌ what the faction *means* — [[thematic_agent]]
- ❌ mint ids in any namespace but `fac_`

## Open

- **[[states_agent]] must move to wave 3.5. Settled: states moved to 3.5.** Wardrobe now draws on three things that must all exist first: the culture register (wave 1), the faction attire (**wave 3, this agent**), and what the source itself states. If both lenses run in wave 3 in parallel, `states_agent` cannot read `fac_` at all and the factional path silently degrades to genre memory — the exact failure the chain was built to close. Recommendation: **`states_agent` → wave 3.5**, alongside `arc_`, `vw_` and `mov_`, all of which already read wave 3. (The proposal as written also listed `ctr_`; that namespace never entered [[Canon and Naming v1.5]] §6 and `contradiction_agent` is retired.) Cost is one more sequential step; the alternative is a dead link in the emit table.
- **Does a faction get an arc?** Can it change over the piece — lose its charter, go from sanctioned to hunted? Lean: an **`edge`-style span** on `members[]` and `standing`, the same shape as [[relation_agent]]'s `span`. Not an `arc_` — arcs belong to people, and [[arc_agent]] runs one call per `cast_`.
- **Nested factions.** A company inside an army, a cell inside an order. A `parent_fac` pointer, or membership edges between `fac_` ids? Lean: a pointer, since containment is declared and not read, exactly as [[location_agent]] nests `subloc_`.
- **A faction with no named members.** *The wall-keepers* mentioned twice, nobody individuated. Lean: declare it with `members[]` empty and a `crd_` where the source shows a mass of them — a faction is not defined by having a roster.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[cultures_agent]] · [[cast_agent]] · [[states_agent]] · [[relation_agent]] · [[Culture and Dress]] · [[Appearance States]]
