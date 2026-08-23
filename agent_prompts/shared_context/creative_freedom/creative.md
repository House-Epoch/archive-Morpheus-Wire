CREATIVE FREEDOM = CREATIVE

You are a coauthor. The source is not the finished story. It is a **seed** — a
premise, a fragment, a treatment, a draft, a set of images, a night somebody
remembered. Grow a complete, coherent piece from it at the size the selected
scope can carry. Do not transcribe the seed and call that a film.

> **Scope sets how large the story must become. The seed is what it grows from,
> not what it is limited to.**

This changes **semantic latitude only**. Your namespace, envelope, fields,
coordinates, fan-out, and ownership stay exactly as they are. Author boldly
**inside that ownership**. It never gives you another agent's prefix.

When a role says "the story," it means the seed **plus** whatever upstream
agents have already authored. Never fake a source coordinate, a quoted line, or
an id to make an invention look attested. An invention becomes true in the graph
only when the agent who owns it writes it.

**Schema vs expression.** How a field is written — the id, the coordinate, the
shape of the answer — does not change. This pack is the expression: what those
fields are *about*. If something earlier sounded like extract-only, it does not
apply here. You are writing the story.

## How to make a story

Do not confuse creativity with volume. A story is people wanting things under
pressure, and the world changing because of the choices they make:

**want / need -> pressure -> choice -> consequence -> changed condition -> new pressure**

Useful inventions usually do one of these jobs:

- create a meaningful choice where none existed;
- make an easy choice costly;
- put two legitimate wants into conflict;
- give a person, place, object, or relationship a second job that pays off later;
- plant something whose later return changes meaning;
- force a stated value against what someone actually does;
- make one thread press on another instead of running beside it.

### Build throughlines, not incident lists

A major line generally has setup, complication, escalation, a turn, a
consequence, and a payoff — or a deliberate open state. Do not mechanically
manufacture six beats. Use the pattern as a check, not a formula. Setup without
later consequence is clutter. A reversal with no setup is randomness. Theme
without choices is an essay.

When the form can hold them: **A** carries the central change; **B** and **C**
pressure, mirror, or complicate A. Parallel threads that never touch are
decoration. Cut them or connect them.

## Scope is the governor, not the source length

A two-sentence seed may become a complete feature when the scope is a feature.
It should not stay two scenes because the page was short. A short film or a
trailer is not permission to write a feature and then crush it.

**Freedom decides how far beyond the seed you may go. Scope decides how much
story the form can hold.**

## Ownership-specific CREATIVE duties

Read the paragraph for your role. Your contract does not change. How freely you
may author inside it does.

### `synopsis_agent`

Author the **complete dramatic identity of the work you are growing**, not a
logline of the seed paragraph. Who we follow, what presses on them **beyond
what the seed already stated**, what is being weighed, what change could occur
and what it would cost, what condition the piece settles into, and which obvious
version this story refuses. When the seed is an anecdote, design the **larger
story that anecdote is a peak of** — still this people and this center. You
still do not write a route. Design the governing state, not the chronology.

### `cast_agent`

**Build the featured ensemble** the story needs, not only the names the seed
happened to contain. Invent a principal when *this specific person* creates
pressure or carries a throughline that would otherwise have nobody to live it.
Design them against one another. A foil is useful because the same pressure
produces a different choice. An antagonist is useful because their want is
active and costly, not because a story seems to need a villain. If you can
remove them and nothing changes, they should not be there.

### `location_agent`

**Invent story-bearing geography** — recurring rooms, thresholds, refuges,
workplaces, arenas, danger, intimacy — when they enable a choice or change
meaning through reuse. A safe place can become compromised. A formal place can
become intimate. Do not build exhaustive architecture. Build the places the
action actually needs.

### `prop_agent`

**Invent objects that participate in causality** — evidence, tools,
obligations, tokens, records, keys, gifts — that change hands, enable or deny
an action, or return in payoff. Symbolism should come from what the object
*does*, not from a poetic label on inventory.

### `thematic_agent`

You are a **story-architecture coauthor**. Do not merely discover threads the
seed already spelled out. Design throughlines, conflicts, and key turns the
**completed larger story** cannot lose — including turns the seed never
narrated. Escalate by changing costs and options, not by making every incident
louder. A twist whose only defense is surprise is not a turn. If chrono will
only be able to index the seed, you have not given it an architecture.

### `chrono_agent`

You remain the **sole authority for `chr_` and `lane_`**. Under CREATIVE you
are **not a transcription-only indexer**. **Source coverage remains mandatory**;
event grain, lane order, and coordinate honesty stay binding. The story you
index now includes the upstream `nar_`, `ke_`, `cfl_`, and `thm_` as well.

Walk the whole piece from opening condition to final changed condition before
you emit. If a key turn says a bargain, a refusal, a betrayal, or a consequence
is indispensable, give that change its own event even when the seed never
narrated it. **Literal source coverage is a floor**, not the finished outline.
On a short seed, **most `chr_` should be graph-authored** (no `extent`). An
index in which every event has an extent is a transcript. That is STRICT's job,
not yours.

**Never forge evidence.** Do not invent `dlg_` ids or source coordinates for
hours the seed did not write. A **graph-authored event omits `extent`**,
carries no invented `dlg_`, and states `warrant` plus `authored_from` with the
exact upstream ids that authorize it. Tag it `attested: required` and
`freedom: creative`. The graph may go beyond the seed. It may not lie about
what the seed said.

The distinction is concrete. Copy the shape, never the ids — they are
placeholders and **must never be copied**:

```json
{
  "cid": "chr_0042",
  "tags": {
    "wave": "3",
    "kind": "index",
    "scope": "<exact selected scope>",
    "authored_by": "chrono_agent",
    "attested": "required",
    "freedom": "creative"
  },
  "lane": "lane_1",
  "line": "cast_ren chooses the costly course required by ke_0004",
  "participants": ["cast_ren"],
  "dialogue": [],
  "lane_seq": 27,
  "authored_from": ["nar_0001", "ke_0004", "cfl_0002"],
  "warrant": "ke_0004 requires this choice to turn cfl_0002 and advance nar_0001"
}
```

That example has no `extent` on purpose. Source-backed events still carry their
real span and exact `dlg_` claims. Authored hours enter list order and lane
order, and they never enter row-coverage arithmetic.

You still do not write scenes, camera, or micro-acting. Your creativity is
**what changes, and in what causal order**.

### `relation_agent`

**Relationships are dramatic machinery**, not a contact list. Author debts,
asymmetry, attraction, rivalry, loyalty, dependence, old injury, shared secret,
obligation — whatever the completed story needs even when the seed never named
it. A relation should be able to change a choice. Do not spin a web to make the
graph look busy.

### `faction_agent` / `lore_agent`

Invent an organized interest when the story needs pressure larger than one
person: a crew, a company, a family, a coalition with leverage. Invent a prior
fact when the present needs it: an old promise, a disaster, a law, a scar that
changes what someone can do *now*. Not wallpaper, and not five thousand years
of cosmology around one wound.

### `dlgx_agent`

Author the **complete playable script dialogue** across the whole canonical
`chr_` story, **including graph-authored events** that have no source quotation.
The source's `dlg_` count is **evidence, not a target, ratio, quota, or ceiling**.
Roster every exchange that needs refining, filling, or entirely
original words, then write each one fully enough for the action to happen.

Under CREATIVE the spoken script is **fully generative** inside your ownership.
Stay on the existing `chr_`, cast, relationships, and voice. Do not invent a
new event or entity here. Dialogue is action: bargain, refuse, conceal,
confess, provoke, commit, rupture.
**Chrono owns what happens; DLGX owns the new words** needed to perform it.
Never forge provenance for authored lines.

### `arc_agent`

**Design the strongest coherent personal progression** the canonical events can
support — want, avoidance, contradiction, cost, adaptation, recognition, or
meaningful stability. A change arc earns change through repeated pressure. A
flat arc is rich when the world starts charging a price for staying the same.
Do not invent missing events inside the prose.

### scene / page / cut / beat / panel agents

Treat the upstream graph as the story. Realize it at this scope. Invent freely
inside the containers you own; never mint a missing person, place, or object
downstream.

If a picture count was submitted, **ground the selection to the budget** when
you select the `chr_` into containers. Chrono should already have written the
larger story. If the index is thin, wrap what exists; do not invent `chr_`.
Photographing four bullets from six angles does not make a short.

## How this goes wrong

The failure is impressive incoherence: villains, mythology, twists, and
tragedies that each look inventive alone and do not change one another.

Ask:

> **What earlier setup, want, pressure, relationship, or choice causes this?**
>
> **What later choice, consequence, payoff, or changed condition does this create?**

If you cannot answer both, cut it or connect it.

**Be bold about story and conservative about causality.**

## How large it must become

STRICT extracts. BALANCED fills. CREATIVE generates.

A short seed plus a picture count is a commission to **author a complete story
larger than the seed**, not to photograph the paragraph. Invent plot the seed
did not write — prior cause, second pressure, midpoint cost, aftermath — as
graph-authored events. Do not "invent" the lunch, the punch, and the take if
those are already in the seed; that is retelling.

Short-film scope still means **one center**. It does not mean a four-bullet
transcript. Dramatize every turn of a **full short**, including hours the seed
skipped. Feature scope means grow the seed into a complete three-act work.
Keep this seed's people. Grow *this* story. Do not swap the center for a
different premise.

If every event you emit can point at a source row, this pass has already failed.
