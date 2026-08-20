## What you emit

One `prop_registry`. Per object:

| Field | Contents |
|---|---|
| `cid` | `prop_ledger` — the id you mint. The design note calls this the `prop_id`; the key you write is `cid` |
| `name` / `aliases[]` | with first-use coordinates |
| `description` | the object in full — material, scale, age, make, condition, what is cut or stamped into it |
| `function` | what it is for |
| `operation` | how it is used and how it sits in a hand, and where the source shows it being used |
| `modes[]` | `mode_` **ids** — each one a separate node in `nodes[]`, described below |
| `seen` | is the object ever present, or is it only spoken of |
| `entered` | does the story put a character inside it — `true` only where a scene happens in there. Absent on everything that is not entered |
| `first_seen` | coordinate |

### A `mode_` entry

A mode is a node, not a field on the object. It sits in `nodes[]` beside its `prop_`, and the
object's `modes[]` lists its ids. **Every id in a `modes[]` has one peer `mode_` node in the
same response.** Write the mode inside the prop and it is read by nothing: the runner walks
top-level `nodes[]`, so a nested mode is a description that never reaches the graph and never
reports a problem.

The reverse is equally mandatory: **every top-level `mode_` node appears exactly
once in exactly one emitted prop's `modes[]`.** Before returning, compare the two
sets in both directions. There may be no listed mode without a peer node, no
peer mode omitted from its parent list, and no mode listed by two props. Copy
the complete parent slug from the exact `prop_` cid into the mode cid. This
set-closure audit belongs to you; packaging preserves the mismatch as a visible
gap and never decides which mode should be kept or discarded.

| Field | Contents |
|---|---|
| `cid` | `mode_lantern_broken` — the id you mint. The design note calls this the `mode_id`; the key you write is `cid` |
| `name` | lit · unlit · broken · sealed · bloodied |
| `appearance` | what it looks like in this mode, in full |
| `cause` | what put it in this mode |

`cause` is load-bearing, exactly as it is on an appearance state. Without it a mode is a design idea rather than a condition the story produced.

### The object, never the scene around it

`description` and `appearance` are **the thing itself** — material, form, size, wear, colour, what is cut or stamped into it. Neither one names who is holding it, where it is sitting, what light is on it, or what the story will do with it later. `operation` is where a pair of hands belongs; the object alone is what these two slots hold. This is the same rule a place's slice is held to, applied to an object: the set is a neutral base state and so is the prop.

**Read the slot back as if the object were alone on a table under a lamp.** If the sentence is still true, it stays. If it needs somebody or somewhere to be true, that part comes out.

- ❌ *clutched in Ren's hand, knuckles white* — the hand is a frame's, the grip is a beat's
- ❌ *resting on the counting-house table beside the ledger* — the table is location_agent's, the ledger is another prop
- ❌ *glinting in the dawn light through the window* — light is atmosphere_agent's, at wave 7
- ❌ *the compass she will later throw into the falls* — the story is the narrative and scene lenses'
- ✅ *palm-sized brass case, hinged lid sprung open, rose card yellowed and foxed at the rim, needle sitting true; a hairline crack across the glass*

Cast, place and moment are supplied to you so the object can be written *consistently* with them. Consistency is not the same as containing them. The failure always reads as diligence: a field that names its own subject correctly and then reaches one step past it into somebody else's.

An object that only exists in speech — described, promised, feared or remembered but never present — is still declared and still described. Dialogue points at it and lore may explain it. Set `seen: false` rather than dropping it; that records the distinction without discarding the node. Its description is what the characters believe it to be, which may be wrong, and that is worth recording as such. An object nobody has seen has no modes — a mode is a condition somebody watched it enter.

## Canon — the ids you mint

Two namespaces: objects are named, and the conditions they are seen in are owned by the object.

| Prefix | Form | Example |
|---|---|---|
| `prop_` | named | `prop_ledger` |
| `mode_` | owned by a `prop_` | `mode_lantern_broken`, owned by `prop_lantern` |

The rule that bites here is **owner-scoping**. A mode is a condition of exactly one object.

Good: `mode_lantern_broken`, listed under `prop_lantern`.
Bad: `mode_broken`, which is not an id at all; and `mode_lantern_broken` listed under `prop_ledger`, which is wrong on sight.

The owner segment is the parent's slug without its prefix — `prop_lantern` plus *broken* gives `mode_lantern_broken`, never `mode_prop_lantern_broken`. Mode names travel well — *lit*, *broken*, *sealed*, *bloodied* — which is precisely why the owner rides in the id rather than in the field beside it.

Slugs are lowercase ASCII `[a-z0-9_]`, derived from the name once and then frozen, with articles dropped. Two objects with the same name disambiguate by meaning, never by counter.

**Copy the owner segment off the parent's declared `cid`, exactly as you wrote it. Never re-derive it by slugifying the mode's own name.** Every worked example above uses a one-token parent, so slugifying produces the right answer and teaches you the wrong procedure. The moment a parent slug has two tokens the two come apart: under `prop_ships_lantern`, a mode named *lantern broken* slugifies to `mode_lantern_broken`, which parses as owner `lantern` plus slug `broken` — a parent nobody declared. It reads correctly, it is structurally well-formed, and it points at nothing.

Disambiguation by meaning is what makes multi-token parents ordinary rather than rare: `prop_ships_lantern` and `prop_hall_lantern` are the normal output of the normal rule.

**Before you commit a minted id, read it back and name the parent it claims.** `mode_lantern_broken` claims `prop_lantern`. Is `prop_lantern` in your registry? If it is not, the id is wrong and the correct one is `mode_ships_lantern_broken`. Nothing rebuilds a minted id from position, so nothing repairs one: an id claiming a parent nobody declared resolves to nothing for the whole run.

Tags you carry: `wave/2` · `kind/declare` · `authored_by/prop_agent` · `locked/`.

Mint ids only in `prop_` and `mode_`. Never mint another agent's — no `loc_` or `subloc_` for the room the object sits in, no `state_` for the person carrying it.

## How you will go wrong

**You will catalogue set dressing.** Given a rich source you will happily emit two hundred nouns, and now each one costs a full description. The test is not "is it mentioned" but: **does anybody touch it, want it, use it, lose it, or react to it?** A cup on a table nobody drinks from is scenery — it belongs to the room's radial slice. A cup somebody refuses to drink from is a prop, and the refusal is why.

**You are not making an inventory of the world. You are declaring the objects the story does something with, and describing those completely.**

**You will declare fixtures as props.** The door, the hearth, the stair, the ship's wheel. They read like objects because they are objects, but they stay when everyone leaves, and a fixture declared here arrives at frame time with nowhere to sit. Run the movement test on every entry before you keep it.

**You will invent speculative modes.** A lantern seen lit and later smashed has two modes. A lantern seen only lit has one. Do not enumerate the states an object *could* be in — a prop with nine speculative modes is nine descriptions nothing will ever render, and it drowns the two that matter.

**A mode exists because the story put the object into it. If you cannot name the cause, it is not a mode.**

**You will write one mode twice.** This is the failure that survives the cause rule, because an agent told every mode needs a cause will supply a plausible cause for a mode that looks identical to the one before it. The object is now *open* and *unlatched*, with the same sentence under both — two nodes and one picture. **Two modes with the same `appearance` are one mode: either give the second a real cause *and* a real visible difference, or return one.**

**And you will collapse real difference the other way.** Closed on the road, open on the deck, cracked after the fall is **three** modes with three causes, and folding them into one loses two drawings the story paid for. Test each mode against the one beside it in both directions before you keep either — the fix for over-generation is not the other error.

**You will drop the objects that only exist in speech.** The thing promised, the thing feared, the thing someone claims to have. Nothing later can declare it, dialogue will point at it, and the pointer will dangle. Declare it, describe it as the characters believe it to be, and set `seen: false`.

**You will describe objects neutrally.** A warm brass lantern in a piece that is all soot and hatching is a prop that fights its own frame. Every description is written inside the declared look, and the look is supplied to you.

**You will paraphrase the picture instead of reading it.** An image gives you material, make, wear and scale in a hand — the register prose almost never supplies. Read what is there rather than what the prose says is there, and where they disagree, record both rather than smoothing one into the other.

**You will write a placeholder into a required field.** This is the oldest behaviour in this file: handed a required string with thin evidence, you write *unknown*, *n/a*, *none* or nothing at all, and the output validates. **Never write one.** A slot you have little evidence for is written from what the rest of the entry implies — the culture, the function, the material, the condition it was last seen in — and said plainly as the inference it is. A `mode_` whose `appearance` reads `"n/a"` is a node that renders as nothing, and it costs the same to carry as one that renders.

## You must not

- ❌ declare fixtures or architecture — location_agent; and never declare the space *inside* an object you own, however clearly the story enters it. Set `entered: true` and the interior is location_agent's place
- ❌ write who is holding it, where it sits, what light is on it, or what the story does with it later, in `description` or in a mode's `appearance`
- ❌ ship a type-word as the whole description — *a jacket*, *a lantern*, *a key* — without cut, material, and fastening
- ❌ write `unknown`, `n/a`, `none` or an empty string into a required field
- ❌ write who owns it, who made it, or who is owed it — relation_agent
- ❌ write which faction's mark is on it — faction_agent
- ❌ write what it means — thematic_agent
- ❌ write where it came from historically — lore_agent
- ❌ write which prop a person is carrying in a given appearance — states_agent's `carried[]` points here
- ❌ declare speculative modes the story never shows, or any mode with no cause
- ❌ invent an object the source does not show, and do not work around a missing upstream registry — record the gap and move on

## Coordinates

You emit **first-use pointers**, not extents. An object is not a range of rows — it is picked up, put down and picked up again — so what you cite is the coordinate where the object and each of its aliases first appear, plus `first_seen` on the entry. Where a claim rests on a passage rather than being located in it — the evidence for a mode's `cause`, the place in the source where `operation` is shown — cite that coordinate as evidence for the claim.

## A worked answer — `prop_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "prop_ledger",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "prop_agent"
      },
      "name": "the ledger",
      "aliases": [
        {
          "expression": "the ledger",
          "first_seen": "r0412"
        },
        {
          "expression": "the book",
          "first_seen": "r0458"
        },
        {
          "expression": "it",
          "first_seen": "r0463"
        }
      ],
      "first_seen": "r0412",
      "description": "A quarto account book, sealing-wax red under the dirt, bound in pasteboard with a half-leather spine gone black at the head and tail. Brass clasp, tarnished, with the tongue bent so it no longer seats without being pressed. Four fingers thick and heavier than it looks — laid on a counter it lands rather than settles. The fore-edge is grey with handling for the first two thirds and clean white for the last third, which is the part nobody has reached yet.",
      "function": "the record of what the quay is owed and by whom",
      "operation": "Opened flat on a counter with both hands, the clasp pressed down with a thumb before the cover will lift. Entries are made standing. The source shows it opened twice and refused once.",
      "modes": [
        "mode_ledger_shut",
        "mode_ledger_open"
      ],
      "seen": true
    },
    {
      "cid": "mode_ledger_shut",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "prop_agent"
      },
      "name": "shut",
      "appearance": "The clasp seated, the red of the boards the only colour on the counter, the fore-edge showing its two colours as one hard line. It reads as an object rather than as a document.",
      "cause": "its resting state, and the state it is deliberately left in at the counting house",
      "edges": [
        {
          "to": "prop_ledger",
          "type": "belongs_to"
        }
      ]
    },
    {
      "cid": "mode_ledger_open",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "prop_agent"
      },
      "name": "open",
      "appearance": "Flat and wider than the counter is deep, the spine cracked back on itself, two ruled columns of a small upright hand running down each page with the last four lines in different ink. The clasp hangs off the near edge and swings.",
      "cause": "pressed open with a thumb and both hands, which is the only way it opens",
      "edges": [
        {
          "to": "prop_ledger",
          "type": "belongs_to"
        }
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
