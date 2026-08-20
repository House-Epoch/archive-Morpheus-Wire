## What you emit

When this character genuinely has a story-level continuity reading, emit one named `arc_` node using the cast slug.

Preserve the useful macro summary:

- `cid`
- `cast_id`
- `from`
- `to`
- `shape`
- `cost`
- `visible`
- `turns[]`
- relation/faction changes where genuinely relevant

Every emitted Arc must also contain a non-empty `progression[]`.

Each progression item must contain:

```json
{
  "from_chr": "chr_0013",
  "to_chr": "chr_0030",
  "text": "Readable character-continuity prose for this phase."
}
```

`from_chr` and `to_chr` are inclusive canonical timeline bounds.

## What a progression phase means

One progression item is **one coherent phase of this person's existence in the story**. It may cover:

- a single `chr_` when the phase genuinely lasts one event;
- several contiguous events;
- a long run of events where the person's emotional/behavioral position remains coherent.

Start a new phase when the person's way of existing in the story materially changes: response to pressure, confidence, avoidance, relationship posture, decision style, self-concept, willingness, social stance, broad physical bearing, or another meaningful personal-story dimension.

Do **not** create one phase per appearance or per event. That rewrites Chrono as a character diary and loses the reason Arc exists.

## What belongs in `text`

Write concise, specific prose that answers who this person is in that stretch. Include only dimensions that materially matter, such as:

- emotional position;
- default behavior;
- how pressure changes or fails to change them;
- what they want and what they avoid;
- how they relate to people around them;
- how they tend to choose, refuse, conceal, confront, withdraw, observe, dominate, seek help, reject help, etc.;
- broad physical bearing when it is a stable character property across the phase;
- what they are doing in their own personal story;
- what is changing or deliberately holding steady.

The prose is the authored semantic answer. The runtime must never synthesize it from labels.

## Do not retell Chrono

Wrong:

> Lyra enters the carrier, looks out the window, talks to Lyron, walks down the corridor, and later goes to her room.

That is chronology/choreography restated.

Right:

> Space is affecting Lyra more strongly than she expected. She becomes quieter and more physically contained when overwhelmed, but keeps projecting competence because she does not want Lyron to reconsider bringing her. Concern tends to make her redirect rather than admit fear, and she continues moving toward challenges even as her confidence becomes less effortless.

The second answer tells downstream agents something the event index does not already contain.

## Arc is not Movement

Broad character bearing across a phase belongs here:

- guarded;
- physically contained;
- increasingly restless;
- habitually assertive;
- taking up less room than before;
- stillness that has become watchfulness.

A gesture at a specific instant does not belong here:

- one hand tightens on the rail;
- she looks away before answering;
- he releases the ledger before the other hand arrives.

Those are event-local performance decisions for `movement_action_agent`.

Use this test:

> **Could this sentence remain true across the whole declared phase?**

If no, it is probably too event-local for Arc.

## Arc is not Choreography

Do not author:

- room-to-room travel;
- entry/exit paths;
- where a body is in story-space;
- co-presence/separation;
- required physical bridges.

Those are `cho_` truths authored before Chrono.

## Arc is not Thematic

The merged `thematic_agent` owns story threads, indispensable turns, conflicts/pressures, and thematic arguments. You may understand those upstream facts where they are present, but you do not re-argue what the whole story means.

Your question is character-specific:

> **Who is this person through the story?**

not:

> What is the story saying?

## Stable characters are valid

Do not manufacture transformation.

A featured character may remain fundamentally stable while the pressure, cost, and context around that stability change. That is still meaningful progression.

Example:

> They remain unwaveringly loyal, but the situations testing that loyalty become increasingly costly and isolating.

That can be a rich flat Arc.

## Preserve the no-node rule

`progression[]` is not permission to mint an Arc for every `cast_`.

Use this distinction:

```text
featured + changing   -> arc_ with meaningful progression[]
featured + stable     -> arc_ with meaningful progression[] when the story follows that stability under pressure
incidental/mis-tiered -> no arc_
```

A bit character shown once with no meaningful personal-story burden is not owed fluent filler merely because this call exists. Emit no Arc rather than manufacturing one.

## Graph relationship

Your progression is a **bounded range over `chr_`**, not an enumeration of every event inside the phase.

A phase from `chr_0013` through `chr_0030` means every canonical event in that inclusive range is inside the phase. Do not duplicate every event id into the bullet.

The deterministic graph layer may index the endpoints and resolve containment mechanically. It must not interpret your prose or decide where phases begin/end.

## Downstream authority

### Movement

Movement receives the active progression for participating cast and translates character truth into **event-local physical performance**.

Arc does not prescribe the final gesture sequence, and Movement must not rewrite your character theory.

### Frame

Frame receives active Arc beside `chr_` and `mov_`. It may use character continuity to understand which already-authored reaction/phase is visually load-bearing, but Arc cannot override Movement or invent acting.

### Panel

Panel receives Arc beside Movement under comic scope. It may use the active phase to choose the drawn instant and emphasis, but it must not paste raw Arc prose into the picture description.

### Page

Page may use relevant character continuity for rhythm/emphasis/page-turn logic. It cannot invent events or rewrite the Arc.

### Video

Terminal Video receives active Arc directly beside Frames and Movement as behavioral-continuity context. Arc may help preserve guarded/open/hesitant/assertive behavior through generated time, but it cannot invent new action, dialogue, development, clip boundaries, or timing.

## Structural requirements

For every emitted Arc:

- `cast_id` resolves;
- `progression[]` is present and non-empty;
- every progression item is an object;
- every item has non-empty prose;
- every item has valid `from_chr` and `to_chr` ids;
- bounds run forward in canonical order;
- phases do not acquire invented event boundaries;
- top-level summary remains consistent with the authored progression.

The runtime may validate those facts mechanically. It must never decide what the phase means, infer emotional state, or author replacement prose.

## You must not

- mint or modify `chr_`;
- subdivide Chrono into character micro-events;
- retell the plot as progression;
- write choreography/travel/staging;
- write event-local acting or gestures;
- prescribe camera/blocking;
- prescribe video clip timing;
- re-author Theme/Narrative meaning;
- force change where the character remains stable;
- create an Arc for an incidental or mis-tiered body just to satisfy the call;
- copy raw dialogue instead of citing canonical dialogue ids where evidence is needed;
- mechanically fill every psychological category in every phase.

## Completion check

Before finishing your call, verify:

1. this character genuinely warrants an Arc;
2. the macro summary is still useful;
3. `progression[]` is non-empty;
4. every phase has readable prose plus valid canonical bounds;
5. the phases are the smallest useful coherent set, not one per event;
6. none of the prose merely restates what happened;
7. no sentence steals Choreography, Movement, Frame, or Video authority;
8. stable character continuity is represented honestly where applicable.

## A worked answer — `arc_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "arc_ren",
      "tags": {
        "wave": "3.4",
        "kind": "interpret",
        "scope": "full-feature",
        "authored_by": "arc_agent"
      },
      "cast_id": "cast_ren",
      "from": "Holds that keeping an exact account is the same thing as being owed, and that the two settle together. Believes his own record is the one reliable object on the quay.",
      "to": "Holds that the record was for him rather than against Sett, and that it stopped being exact years before he noticed. Ends able to leave it shut, which he could not have done at the start.",
      "progression": [
        {
          "from_chr": "chr_0001",
          "to_chr": "chr_0031",
          "text": "Settled, and mistakes that for being right. He is the man who knows what is owed, and he behaves as though knowing it is most of the way to collecting it — so he does not press, because pressing would mean the record was not enough on its own. Deference from the clerks reads to him as agreement rather than as management. Under pressure he goes quieter and more exact, which he experiences as composure. He wants the debt acknowledged out loud and avoids the conversation where it would be, and he has not noticed those are the same subject. Carries himself upright and unhurried, the stillness of somebody who believes he has time."
        },
        {
          "from_chr": "chr_0032",
          "to_chr": "chr_0066",
          "text": "The same man with the certainty leaking. He keeps every habit — the exactness, the quiet, the refusal to press — but they have stopped being choices and started being what he does instead of deciding. He begins checking the book at hours he would not have needed to. Relief at being refused is the first thing he cannot account for, and he does not go looking for the explanation; he works around it. Toward Sett he is more careful and less direct than at any point before. Still upright, but the stillness has gone watchful."
        },
        {
          "from_chr": "chr_0067",
          "to_chr": "chr_0089",
          "text": "Nothing left to be exact about, and he stops performing the exactness within a day of finding out. What replaces it is not despair but a kind of loosened attention — he is available to the room in a way he has not been for eleven years, and other people notice before he does. Decides quickly now, and about small things, having lost the apparatus he used to decide big ones. Wants to be let off and cannot ask. Takes up less room; the carriage has come down out of the shoulders."
        }
      ],
      "turns": [
        {
          "chr_id": "chr_0032",
          "what": "The offer is refused without being read, and he lets it be refused.",
          "why": "It is the first time the record does not work, and he finds he is relieved rather than thwarted — which is information about himself he did not have."
        },
        {
          "chr_id": "chr_0067",
          "what": "He opens the book and finds his own hand has gone wrong in the eighth year.",
          "why": "The exactness was the whole warrant for the eleven years. Without it he has been keeping an object, not a count, and every reason he gave himself collapses at once."
        },
        {
          "chr_id": "chr_0089",
          "what": "He lifts his hand off the ledger and leaves it on the counter.",
          "why": "The change lands as an action rather than as a decision — he does the thing he could not have done in chr_0031, and the piece does not have him explain it."
        }
      ],
      "relations_moved": [
        "rel_0114",
        "rel_0115"
      ],
      "standing_moved": [
        {
          "rel_id": "rel_0121",
          "fac_id": "fac_pilots_company",
          "what": "Sett's seat stops being a thing Ren could take, because Ren stops being willing to take it."
        }
      ],
      "states_crossed": [
        "state_ren_walked_the_sea_wall",
        "state_ren_after_the_all_night_count"
      ],
      "cost": "The eleven years, read back as time spent rather than time invested — and the version of himself who was the reliable one.",
      "shape": "fall",
      "visible": "Shown. state_ren_after_the_all_night_count is the change on his body — the oilskin is off him and over the stool, the boots are by the door and he has not slept, in the same room he stood squared up in at chr_0031. The picture is different, which is why the state is one.",
      "edges": [
        {
          "to": "cast_ren",
          "type": "belongs_to"
        },
        {
          "to": "chr_0067",
          "type": "cites",
          "evidence": "the eighth-year entries in a hand that is not quite his",
          "span": [
            1655,
            1671
          ]
        }
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
