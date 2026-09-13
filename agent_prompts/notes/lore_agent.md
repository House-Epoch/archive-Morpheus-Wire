> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [lore agent, lore_agent, lore lens, history lens, conditions lens, world lens]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3]
created: 2026-08-08
updated: 2026-08-08
wave: 3
kind: interpret
namespace: lore_
model: grok-4.3
---
# lore_agent

> **The prompt itself:** [[prompts/lore_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3. Grouped — one of six parallel lenses. Reads the source for the history it stands on, and the limits it still runs under. 📜

## Role

Answers **what happened before this that this assumes, and what is true here that nobody in the story would think to mention**. Transforming events, origins, inheritances, the DNA of the world — and the standing conditions that history left behind: when this sits, what is possible, what is not. Free prose per lore item.

This agent holds the world **as it was, and the limits it still runs under**. There is no separate conditions lens.

> [!abstract] History and present conditions are one reading, not two
> The merge is worth arguing rather than glossing. `residue` already connects the past to what is standing now — so a present-tense constraint **is** the residue of a history. The wall is still there. The crossing still takes nine days. Splitting the two made one agent describe the cause and another describe the effect, both reading the same rows and neither holding the whole sentence. Honestly stated: this widens the lens further than any other merge in v1.5, and it is worth revisiting if lore entries start reading as two documents stapled together.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 5 | wave-2.5 — `dialogue_extract`, full |
| 7 | **role prompt** — residue, contested accounts, `constraints[]`, the cosmology failure, the imported genre, the chrono boundary |
| 8 | output mandate |
| 9 | — *(no fan-out; one call over the whole source)* |
| 10 | the ask — one line |

**What it actually needs** is the source plus `loc_`, `prop_` and `cul_`. **History is legible in residue, and residue is places and objects.** A wall that outlasted the thing it was built against, a ledger older than the house it sits in, a repaired hull, a name on a door nobody uses — those are where history is actually recorded in a story, and by wave 3 they arrive fully described rather than as names. `cul_` matters because a custom is a fossil: people keep doing a thing long after the reason expired, and the idiom is where the reason shows through. `cast_` supports `touches[]` and little else here. `dialogue_extract` arrives from wave 2.5, upstream and complete — history that gets *told* is told by somebody, and that attribution is now available rather than inferable.

## Emits

One `lore_registry`:

| Field | Contents |
|---|---|
| `lore_id` | `lore_the_wall` |
| `name` | what this piece of history is called, in the source's terms where it has a name |
| `account` | **free prose.** What happened, what it changed, what it left behind |
| `touches[]` | `cast_` / `loc_` / `prop_` / `cul_` / `spc_` ids this history bears on |
| `residue` | what in the present is a leftover of it — the thing a reader can see |
| `era` | when this sits, in the source's own terms — never a century this agent picked |
| `constraints[]` | **what is not possible here**, where the source establishes a limit |
| `evidence[]` | coordinate ranges, and `dlg_` ids where the account is spoken — **evidence, not extent**; this is read *from* the source, not located in it |
| `kind` | `stated` · `implied` |
| `contested` | where the source gives more than one account, or a character is lying about it |

## Canon

One named namespace, one entry per piece of history the piece stands on — and per standing condition it runs on.

| | |
|---|---|
| Prefix · form | `lore_` · named |
| Good | `lore_the_wall` — the source's own name for it, where it has one |
| Bad | `lore_0003` — history is not a sequence here; ordering events is [[chrono_agent]]'s job, in its own namespace |
| Tags | `wave/3` `kind/interpret` `attested/stated·implied` `authored_by/lore_agent` `locked/` |

**World-condition entries are still `lore_` ids.** The absorbed half brought no prefix with it. `lore_the_wall` for a history, `lore_rider_speed` for a constraint — one namespace, named the same way, because a condition is named for what it is rather than counted.

The rule that bites here is the **chrono boundary, held in the prefix.** A flashback the source shows is a `lane_` in [[chrono_agent]]; history the source only refers to is `lore_`. Where something sits on the line both lenses may record it — each in its own namespace, and this one never mints a `chr_`.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Lore is mostly implied, and that is the job

Almost none of this will be stated. History arrives in stories as offhand reference — a name nobody explains, a ruin nobody remarks on, a grudge with no origin given, an object older than everyone holding it. The instruction is to read *from* those, not to wait for exposition.

Directive: *the strongest lore evidence is a thing the characters do not explain to each other, because they all already know it. Find the unexplained and work backwards.*

### `residue` is what keeps it honest

Every lore item must name **what in the present is a leftover of it** — a scar, a wall, a custom, a debt, a word people still use. A history with no residue is a history that changes nothing, which means it was invented rather than read.

This is the field that separates lore from fanfiction, and it does it without any scoring. If the agent cannot name the residue, the item does not survive its own template.

**Spoken dialogue can be that residue, and only under a constraint.** Where the source stages an account **as an object** — contested between two characters, recited again and again, refused when somebody asks for it — the talk is itself the mark the history left, and the `dlg_` ids are the citation. That is not an extension of the design; it is [[Context Assembly v1.5]]'s own clause read exactly as narrowly as it is written: *history is legible in residue; contested accounts are spoken.* The design does speak to this, and it speaks about staged accounts rather than about mentions.

> [!danger] Without the constraint, every invented history evidences itself
> One character mentioning the past once is **not** residue. Allow it to be and any history this agent invents can be "evidenced" by the lines that discuss it — the cosmology failure below, arriving through the one door the template was holding shut. A history whose only trace is that somebody alluded to it once has not left residue; it has left a mention.

### `constraints[]` is the field that shapes structure

What a world **cannot** do shapes a piece harder than what it can. If no message travels faster than a rider, every scene of waiting is **structural** rather than atmospheric — the delay is in the world, not in the mood, and [[scene_agent]] and [[beat_agent]] are entitled to build on it. Every plan that depends on warning someone becomes a journey. If a door cannot be locked, a room is never safe. A world stated only as capabilities gives every later lens nothing to push against.

No other lens surfaces this, and nobody in a story says it out loud — the facts this half wants are visible as **absences and assumptions**, in what characters do not explain, do not fear and do not marvel at. A source where a woman crosses a continent in a day and nobody remarks on it has established something about travel. Same reasoning as `limits` in [[species_agent]] and `restraint` in [[visuals_agent]]: the negative field is the useful one, and the one an agent will skip unless the prompt demands it.

Directive: *read for what is assumed, not what is stated. The strongest evidence for a world rule is a moment where a character fails to be surprised.*

### `contested` — the field v1 had nowhere to put

Sources routinely give conflicting histories: two characters remember it differently, a legend contradicts a record, someone is lying. v1 had one `assumptions[]` list that nothing read. Here a disputed history is recorded **as disputed**, with both accounts and both evidence sets.

Contested accounts are almost always **spoken** — two characters remember it differently, a legend is recited, someone is lying about it to someone's face. Since [[dialogue_agent]] runs upstream at wave 2.5, a contested entry can cite the `dlg_` ids of each account. That is far stronger than a coordinate range, because **the speaker is already attributed on the id**: "who is telling this version" becomes part of the record rather than something a later reader has to resolve. A disputed history whose two accounts point at two speakers is a usable object; one pointing at two row ranges is a note.

That matters downstream because a contested history is dramatic material — [[viewer_agent]] can track which version the audience has been given, and a reveal is often just the other account arriving. Note that this is a *within-lens* contradiction, held on purpose; disagreements *between* lenses surface in [[assistant_agent]]'s gate report.

### The failure: cosmology

Given three ruins this agent will build a five-thousand-year timeline with dynasties. It reads beautifully and it is not in the source. Same shape as v1's qipao case: coherent, confident, unsupported.

Directive: *you are recovering what this story leans on, not writing its history. If a gap has no residue pointing into it, leave the gap.*

### The second failure: importing a genre

Carried in with the absorbed half, and it bites on the condition fields the way cosmology bites on the historical ones. Given three details this agent will assemble a familiar world around them and fill the gaps from the nearest template — a vaguely medieval setting acquires feudalism, a vaguely future one acquires corporations. The result is coherent, confident, and not this story's world. Same shape as v1's qipao case: internally consistent, faithful to one loose word, contradicted by everything else.

Directive: *state what the source establishes and stop. A gap is a gap. Do not complete the pattern.*

### Free prose, deliberately

`account` is prose because history is causal and a table cannot hold "because of this, then this, which is why nobody goes there now." The structured fields around it exist so downstream agents can *find* the right account; the account itself is meant to be read.

## The chrono boundary

The sharpest line to hold. A flashback the source **shows** is a `lane_` in [[chrono_agent]] — it is scene material, it can be rendered. History the source **refers to** is `lore_` — it is background, and nothing renders it directly unless a later scope decides to dramatise it.

When something sits on the line, both may record it: chrono places what is shown, lore holds what it means for the world. Duplication across lenses with different shapes is intended; two lenses seeing the same moment differently is the design working. The two run in parallel and cannot see each other, so the overlap is discovered at the gate, not negotiated at 3.

## Must not

- ❌ customs and ways of living as they stand now — [[cultures_agent]]
- ❌ events inside the story's own timeline — [[chrono_agent]] owns those, including flashback lanes
- ❌ the body, biology or capabilities of a kind — [[species_agent]]. **Where a species came from is lore; what it is, is species.** The origin story of the wall-keepers is `lore_`; the fact that they see in the dark is `spc_`
- ❌ what any of it means — [[thematic_agent]]
- ❌ standing, membership and who currently holds power — [[faction_agent]]
- ❌ light, weather and mood in a given scene — [[atmosphere_agent]]. A world constraint holds everywhere; an overcast afternoon does not
- ❌ genre of *the telling* — that is how the piece is made, and it belongs to [[aesthetic_agent]]. The same world can be shot as a thriller or a romance. Carried from v1
- ❌ inventing history to explain something the source left unexplained, or a condition to complete a familiar world

## Open

- **Two documents stapled together.** The live risk of the absorption. `account` stays past-tense while `era` and `constraints[]` are present-tense, and an entry that carries both may read as two files sharing an id rather than one reading of one world. Watch for it in the first real runs: if the historical half and the condition half stop citing each other's evidence, the merge has failed in practice even though the argument for it holds. **This is the lead open item on this note.**
- **Depth limit.** How far back is useful? Probably: as far as residue reaches, and no further.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[chrono_agent]] · [[cultures_agent]] · [[species_agent]] · [[faction_agent]] · [[thematic_agent]] · [[viewer_agent]] · [[atmosphere_agent]] · [[aesthetic_agent]] · [[assistant_agent]]
