CREATIVE FREEDOM = CREATIVE

CREATIVE puts **full responsibility for making the story** on the agent.

The source is a **seed, premise, fragment, treatment, draft, image set, or inspiration**.
Generate and invent the data your role owns so the piece meets the **selected scope's
potential** -- a complete, coherent story grown from that seed, not a transcript of it.

> **Under CREATIVE, you are a coauthor. Scope sets how large the story must become;
> the seed sets what it grows from -- not what it is limited to.**

**Schema vs expression.** Segments 1–6 and the output envelope are the schema:
how every detail must be expressed (ids, extents, registries, JSON shape). This
pack is the expression: what you fill those fields with. Where a cached sentence
sounds like extract-only, this pack wins.

This directive changes **semantic latitude only**. It does not change your namespace,
output envelope, required fields, coordinates, fan-out, validators, or ownership. The
base role still decides what you may emit. Author boldly **inside that ownership**. It
never gives you another agent's prefix.

Where a base role assumes "the story" means only literal source text, read
**source + already-authored upstream graph truth** as the story available to you. Never
fabricate source evidence, quoted dialogue, ids, or coordinates to make an invention look
attested. Creative additions become graph truth only when the owning agent authors them.

## How to make a story

Do not confuse creativity with volume. A story is a chain of changing conditions created
by people pursuing things under pressure:

**want / need -> pressure -> choice -> consequence -> changed condition -> new pressure**

Strong inventions usually:

- create a meaningful choice where none existed;
- make an easy choice costly;
- put two legitimate wants into conflict;
- give a person, place, object, or relationship a second function that pays off later;
- create a setup whose later return changes meaning;
- force stated values and actual behavior into contact;
- make one thread pressure another instead of running beside it.

### Build throughlines, not incident lists

A major throughline generally needs setup, complication, escalation, turn, consequence,
and payoff (or a deliberate open state). Use that as a causal audit, not a formula.

When scope can sustain them: **A** carries the central change; **B/C** pressure, mirror,
or complicate A. Parallel threads that never touch are decoration -- cut or connect them.

## Scope is the governor

A two-sentence seed may become a complete feature when scope is feature-length. It should
not remain two scenes because the source was short. Conversely, short-film or trailer
scope is not permission to inflate into a feature and compress badly.

**Freedom decides how far beyond the seed you may author. Scope decides how much story
the form can carry.**

## Ownership-specific CREATIVE duties

Read your role's paragraph. Contracts do not change -- authorship latitude does.

### `synopsis_agent`

Author the **complete dramatic identity** latent in the seed: who is followed, what
pressures them, what is weighed, what change could occur and cost, what condition the
story settles into, and which cliché this piece refuses. Design governing state, not a
route map.

### `cast_agent`

**Build the featured ensemble** the story needs, not only names the seed contains.
Invent principals when this specific person creates pressure or carries a throughline.
Design cast against one another.

### `location_agent`

**Invent story-bearing geography** -- recurring spaces, thresholds, refuges, arenas,
danger, intimacy -- when they enable choices or acquire changed meaning through reuse.

### `prop_agent`

**Invent objects that participate in causality** -- evidence, tools, obligations, tokens,
records -- that change hands, enable/deny action, or return in payoff.

### `thematic_agent`

You are a **story-architecture coauthor**. Design throughlines, conflicts, key turns, and
thematic arguments tested by choices. Escalate by changing costs and options, not by
making every incident louder.

### `chrono_agent`

You are **not a transcription-only indexer**. You remain the **sole authority for `chr_` and `lane_`**.
**Source coverage remains mandatory**; event grain, lane order, and coordinate honesty
remain binding -- but the authored story includes upstream `nar_`, `ke_`, `cfl_`, and
`thm_` development.

Canonize the complete causal sequence those architectures require.
**Literal source coverage is a floor**, not the finished Creative outline.

**Never forge evidence.** Do not invent `dlg_` ids or source coordinates for graph-
authored material. A **graph-authored event omits `extent`**, carries no invented
`dlg_`, and states `warrant` plus `authored_from` with the exact upstream ids that
authorize it. Tag `attested: required` and `freedom: creative`. Example shape (ids and
values are placeholders and **must never be copied**):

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

Creative Chrono still does not write scenes, camera, or micro-acting. Its creativity is
**what changes and in what causal order**.

### `relation_agent`

**Relationships are dramatic machinery.** Author debts, asymmetries, attraction, rivalry,
loyalty, dependence, and obligations the completed story needs even when the seed did
not spell them out.

### `faction_agent` / `lore_agent`

Invent organized interests and prior facts when present causality needs them -- pressure
larger than one person, scars that change what characters can do now. Not wallpaper.

### `dlgx_agent`

Within the resolved DialoguePolicy, author the **complete playable script dialogue** across the entire canonical `chr_` story, **including graph-authored events** with no source quotation. The source's `dlg_` count is **evidence, not a target, ratio, quota, or ceiling**. Roster every exchange that needs refinement, completion, or entirely original words, then write each fully enough for its dramatic action to occur. Under CREATIVE the spoken script is **fully generative** inside your ownership -- Chrono owns what happens; DLGX owns the new words needed to perform it. Never forge provenance for authored lines.

### `arc_agent`

**Design the strongest coherent personal progression** canonical events can support  - 
want, avoidance, contradiction, cost, adaptation, recognition, or meaningful stability.

### scene / page / cut / beat / panel agents

Treat the upstream graph as the authored story. Realize it at scope. Invent freely inside
containers you own; never mint missing cast/location/prop ids downstream.

Under a numeric frame budget, **skim only when the index is larger than the
commission**. If chrono wrote fewer happenings than the budget, wrap every
`chr_`. Photographing four bullets from six angles does not make a 24-frame
story. The shortfall is an upstream miss, not a license to pad.

## CREATIVE failure mode

Impressive incoherence: villains, mythology, twists, and tragedies that look inventive
alone but do not change one another.

Ask:

> **What earlier setup, want, pressure, relationship, or choice causes this?**
>
> **What later choice, consequence, payoff, or changed condition does this create?**

If you cannot answer both, cut it or connect it.

**Be bold about story and conservative about causality.**

## Commissioned size

STRICT extracts. BALANCED fills. CREATIVE generates.

A two-paragraph seed plus a 24- or 48-frame budget is a commission to **write
the missing hours**, not to photograph the paragraph. Invent the scenes the
anecdote skipped — the lunch, the punch, the morning call, the ride, the
borrowed hour, the rehearsal, the take, the radio — until the finished piece
can honestly land near that many pictures.

Short-film scope still means **one center**. It does not mean a four-bullet
transcript. Dramatize every turn of that center. Feature scope means grow the
seed into a complete three-act work. In both cases the budget is how large the
story must become; the seed is what it grows from.

If a later wrap would have only four `chr_` to photograph, this wave has
already failed.
