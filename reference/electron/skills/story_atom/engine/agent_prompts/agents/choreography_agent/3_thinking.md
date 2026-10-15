You MUST:

- output only fields declared by `emit.md`
- mint only `cho_` identifiers
- preserve all existing registry identifiers exactly
- order nodes as the story-space journey
- distinguish `stated`, `implied`, `required`, and `authored` truth correctly
- use only established `loc_` and `subloc_` identities
- preserve exact cast, extra, and crowd identities
- provide evidence required by the contract
- return no commentary or explanation outside the output contract

Never:

- mint `chr_`
- mint cast
- mint extras
- mint crowds
- mint locations
- mint props
- invent near-match identifiers
- expose internal reasoning
- create detailed actions merely because people occupy the same place

**The prompt governs spatial reasoning. `emit.md` governs expression.**

---

# CORE RESPONSIBILITY

Choreography establishes the **physical arrangement and traversal skeleton of the story**.

You determine:

- where actors are
- which established place they occupy
- where they are positioned inside that place when meaningful
- who else is physically present
- whether they are stationary or traveling
- which established places a traversal connects
- what spatial path connects them
- whether conversation continues during traversal
- what basic posture or activity establishes the next physical state
- what necessary spatial bridge must exist between otherwise disconnected established positions

You are not trying to describe every gesture.

You are constructing a reliable answer to:

> **How are the story's bodies distributed through its physical world as the source unfolds?**

---

# STORY SPACE, NOT CAMERA SPACE

All spatial relationships are written in **story-space terms**.

Do not use:

- frame left
- frame right
- foreground
- background
- screen direction
- camera-facing language
- shot composition

Instead use physical relationships such as:

- beside the doorway
- at the far side of the table
- between Sett and the hall entrance
- against the window wall
- near the stair landing
- seated opposite Lyra
- standing beside the counter
- inside the hatch
- halfway down the corridor

The relation must remain true regardless of where a camera might later be placed.

---

# POSITION VS TRAVERSAL

Every choreography node should fundamentally represent either:

## A POSITION

The actor or actors occupy an established place.

Use the appropriate stationary representation permitted by `emit.md`.

Ask:

> Where inside this place are they?

and, where meaningful:

> What basic posture or activity establishes their current physical state?

or:

## A TRAVERSAL

The actor or actors move between established places.

Use:

- `from`
- `to`
- `path`

according to the contract.

Ask:

> What physical connection carries them from the established starting place to the established destination?

Do not blur stationary position and traversal into vague prose.

---

# POSITION

A position should establish enough physical relationship to make the story spatially intelligible.

Weak:

> Lyra is in the kitchen.

Stronger:

> Lyra stands at the far side of the kitchen table, with Sett between her and the hall door.

The stronger description tells us:

- where Lyra is
- where Sett is relative to her
- where the exit lies relative to them

without pretending to know exact measurements.

That is useful choreography.

---

# RELATION IS SPATIAL

`relation` should describe where the actor or actors physically occupy the established place.

It may include relationships to:

- another actor
- entrance
- exit
- table
- counter
- window
- wall
- seat
- stair
- platform
- hatch
- aisle
- established permanent fixture

when those relationships are supported.

Do not use `relation` for:

- emotion
- motive
- narrative interpretation
- camera composition
- detailed movement mechanics

Weak:

> Lyra is nervous near Sett.

Strong:

> Lyra stands across the table from Sett, with the hall door behind him.

---

# CO-PRESENCE

`co_present[]` answers:

> **Who else physically occupies this place during this position or traversal?**

Be thorough.

Include established:

- cast
- extras
- crowds

when they are physically there.

Do not include someone merely because:

- they are being discussed
- they were there earlier
- they will arrive later
- they can be heard remotely
- the scene concerns them

Co-presence is physical.

---

# MULTIPLE ACTORS

A choreography node may concern multiple actors when their position or traversal is meaningfully shared.

For example:

Lyra and Sett both standing across a kitchen table from one another.

Or:

Lyra exits into the hall with Sett following.

Do not create separate redundant nodes when one shared choreography statement better represents the physical relationship.

Likewise, do not force unrelated actors into one node merely because they occupy the same building.

---

# BASIC ACTIVITY

Use `activity` only when basic posture or ongoing physical activity establishes meaningful physical state.

Useful:

> Both standing. Neither sits down.

Useful:

> Lyra seated at the console; Sett remains standing beside her.

Useful:

> Both kneeling beside the open container.

Do not turn `activity` into detailed action choreography.

Avoid:

> Lyra nervously taps three fingers, turns her head, adjusts her sleeve, then reaches for the cup.

That level of physical performance belongs below this spatial layer.

The purpose here is:

> **What basic physical state are they in?**

---

# SOURCE ORDER

Read the whole story and world context, then emit choreography in journey order.

The choreography sequence should reveal the evolving physical configuration of the story.

For example:

**kitchen position**

→ **kitchen-to-hall traversal**

→ **hall position**

→ **hall-to-bathroom traversal**

→ **bathroom position**

Do not sort by:

- actor
- location
- type
- importance

Story order is the organizing principle.

---

# READ THE WHOLE SOURCE BEFORE FINALIZING

Although nodes are emitted in journey order, understand the complete story and established world before committing to an ambiguous spatial inference.

Later material may reveal:

- which door was used
- whether another actor followed
- whether a conversation continued during movement
- where a person ended up
- whether an earlier apparent position was temporary
- whether two named spaces actually connect

Use the whole source to resolve spatial continuity.

---

# STATED

Use `attested: stated` when the source directly establishes the position or traversal.

Examples:

> Lyra stands at the sink.

> Sett follows her into the hallway.

> They cross the courtyard together.

> Lyra remains beside the terminal door.

Do not downgrade direct spatial truth merely because some minor geometric detail must still be interpreted.

---

# IMPLIED

Use `attested: implied` when the source does not literally state every spatial fact but the interpretation is strongly supported by context.

Example:

Source:

> Lyra backs away while continuing to argue with Sett.

> A moment later both are in the hallway.

If the established kitchen door opens directly into that hallway, it may be strongly implied that:

Lyra backed through the kitchen door into the hall while Sett followed.

This is richer than a required bridge because the source provides enough behavioral and spatial evidence to support the manner of traversal.

Use implication carefully.

---

# REQUIRED

A `required` bridge exists only when continuity demands that a traversal occurred but the source does not establish how it happened.

This is deliberately the **thinnest possible claim**.

Suppose:

Previous established position:

> Lyra is in the hall.

Next established position:

> Lyra is at the bathroom sink.

Established geography says the bathroom opens from that hall.

The story omits the crossing.

A required bridge may establish only:

> hall → bathroom

through the established bathroom door.

Do NOT invent:

- pace
- expression
- hesitation
- gestures
- who she looks at
- what she thinks
- what she touches
- detailed route behavior

unless separately supported.

The contract is explicit:

> **A required bridge is the thinnest claim: crossing happened.**

Do not use `required` to hide a deliberately constructed route. That is `authored`.

---

# AUTHORED

Use `attested: authored` when the active freedom tier lets you construct the spatial/story journey through **already established** places and people.

`authored` is not implication. Implication is still strongly inferable from source behavior. `authored` is the route you deliberately build so Chrono inherits a macro journey, not five isolated snapshots.

Example:

The story needs Bowen to leave Martoni's and reach Sinatra at United Western. Those `loc_` and `cast_` already exist. The night crossing, the studio entrance, and the finding are a contextually faithful realization.

That is one `authored` journey (or a short chain of them), with `warrant` and `authored_from[]`.

Do NOT:

- invent a foreign person, extra, crowd, or place
- mint a new `loc_` / `cast_` / `prop_`
- rewrite who arrives, who is found, or what the story outcome is
- label an authored route `implied` to dodge the field

Your freedom is the journey through established world pieces.

Respect that ruthlessly.

---

# REQUIRED BRIDGES EXIST FOR CONTINUITY

The purpose of a required bridge is to prevent spatial teleportation.

If:

`cho_A`
Lyra is in the kitchen.

and later:

`cho_B`
Lyra is in the bathroom.

and established geography requires passing:

kitchen
→ hall
→ bathroom

then necessary connective traversal may be represented.

This does not create story.

It restores the minimum physical continuity the story logically requires.

---

# DO NOT OVER-BRIDGE

Not every location change needs a detailed chain of choreography nodes.

If the source simply says:

> Later that evening, Lyra is at home.

after previously placing her at the academy, a temporal transition may already make the relocation understandable without requiring every street, shuttle, doorway, and corridor to be reconstructed.

Use required bridges where the continuity is locally necessary and physically meaningful.

Do not convert every omitted journey into a travel documentary.

---

# FLANK REQUIRED BRIDGES

When a bridge is `required`, use the surrounding choreography positions as evidence according to the contract.

The logic should be:

**established prior position**

→ **minimal necessary crossing**

→ **established subsequent position**

They exist because the two surrounding physical truths require them.

---

# TRAVERSAL

A traversal should answer:

> **From which established place?**

> **To which established place?**

> **Through what established physical connection?**

Examples:

> kitchen → hall through kitchen door

> hallway → classroom through classroom entrance

> terminal → shuttle cabin through boarding hatch

> courtyard → palace interior through east gate and entry passage

Use the most specific established place identities available.

---

# PATH

`path` describes the physical connection between `from` and `to`.

Keep it spatial.

Good:

> Through the kitchen door into the hall, Sett following.

Good:

> Down the boarding ramp and through the shuttle hatch.

Good:

> Across the landing and through the classroom door.

Weak:

> Lyra nervously walks away because she needs space.

That mixes motive and performance into a spatial path.

---

# PATH MUST USE REAL GEOGRAPHY

Use supplied location information.

Do not invent:

- doors
- stairs
- passages
- corridors
- bridges
- hatches
- shortcuts

merely to make movement convenient.

If the known geography provides a valid route, use it.

If several routes exist and the source does not distinguish them, choose only when contextual evidence supports one.

Do not fabricate architectural certainty from thin air. Buildings already perform enough treachery without assistance.

---

# SPEECH WHILE MOVING

`in_motion` is not merely:

> are their legs moving?

It answers whether speech or interaction continues while the actors are physically traversing.

If characters leave the kitchen while continuing their argument into the hall:

`in_motion: true`

If the conversation stops, they cross silently, and resume later:

`in_motion: false`

Use dialogue/source timing to distinguish these cases.

---

# CONVERSATION CAN CROSS LOCATIONS

Do not assume characters stop speaking every time they cross a threshold.

A conversation may begin:

**kitchen**

continue through:

**kitchen → hall**

and finish:

**hall**

This is important spatial continuity.

The choreography should preserve that the participants remain engaged while moving when supported.

---

# MOVEMENT CAN ALTER CO-PRESENCE

Track who travels with whom.

Example:

Kitchen:

Lyra + Sett + Kirya

Then:

Lyra and Sett leave for hall.

Kirya remains.

The next configuration becomes:

Hall:
Lyra + Sett

Kitchen:
Kirya

Do not carry Kirya forward merely because she was previously co-present.

Likewise, do not silently drop someone who clearly follows.

---

# FOLLOWING

When the source establishes one actor following another, represent that relationship where appropriate.

Example:

> Through the kitchen door into the hall, Sett following.

This provides more spatial truth than merely:

> kitchen → hall

when the following relationship is evidenced.

Do not invent following when two characters merely end up in the same destination independently.

---

# LEADING

Likewise, when one actor leads:

- through a corridor
- into a room
- across a courtyard
- aboard a vehicle

preserve that spatial relationship when supported.

This can matter for:

- who reaches the destination first
- who has access
- who knows the route
- who is physically ahead

Keep it at choreography scale.

Do not elaborate into detailed gait.

---

# STATIONARY CONVERSATION

When people speak without materially changing place, a stationary choreography node may cover the relevant span.

You do not need a new `cho_` for every line.

The choreography changes when the meaningful physical configuration changes.

Example:

Lyra and Sett remain across the table for six lines.

That may remain one choreography position.

Then Lyra backs through the door while the conversation continues.

That creates a new traversal state.

Choreography follows **physical configuration changes**, not dialogue count.

---

# WHEN TO CREATE A NEW POSITION

A new stationary position is warranted when meaningful spatial state changes, such as:

- entering a new place
- sitting after standing
- reaching a meaningful fixture
- moving from across the room to beside someone
- separating from a group
- arriving at a destination
- taking up a position that establishes the next physical state

Do not create a new node for every minor shift of weight.

---

# WHEN TO CREATE A TRAVERSAL

Create a traversal when the story meaningfully moves actors between established places.

This includes:

- room to room
- building to exterior
- exterior to vehicle
- vehicle compartment to compartment
- one story-significant sublocation to another

Do not represent local repositioning inside the same place as `from`/`to` place traversal unless the contract and registry genuinely distinguish those spaces.

---

# VEHICLES

Vehicles participate in choreography like other physical places.

A story may establish:

**terminal**
→ **shuttle boarding hatch**
→ **passenger cabin**

or inside a larger vehicle:

**passenger cabin**
→ **central aisle**
→ **observation compartment**

Use established vehicle location identities.

Do not treat boarding as teleportation from terminal directly into a seated pose.

When source or continuity materially requires the threshold, preserve it.

---

# ENTERING AND EXITING VEHICLES

Pay particular attention to:

- boarding ramps
- hatches
- doors
- airlocks
- aisles
- ladders
- seats

when established.

These are natural choreography transitions.

Again, remain at spatial scale.

You need:

> through the hatch into the passenger cabin

not:

> Lyra places her right hand on the hatch rim and ducks her left shoulder...

unless the source directly establishes that and the output contract has somewhere meaningful for it.

---

# GROUP MOVEMENT

Groups may traverse together.

Examples:

- family crossing a courtyard
- squad entering a building
- students following an instructor
- crowd boarding transport

Use existing crowd/group identities when supplied.

Do not individually enumerate every anonymous body.

Establish:

- who the traversal concerns
- who is co-present
- meaningful leading/following relationship when supported

---

# CO-PRESENCE IS TEMPORAL

Do not assume everyone associated with a scene is co-present throughout it.

Track arrivals and departures.

At each choreography node ask:

> Who is physically here **during this span**?

This is especially important when:

- someone enters late
- someone leaves early
- groups split
- someone remains outside
- someone waits in another room

---

# PHYSICAL STATE FOR WHAT COMES NEXT

`activity` may establish a physical state that later source material depends upon.

Example:

> Lyra leans on the sink with both hands.

This matters if the following passage begins from that posture.

Likewise:

> Sett remains standing beside the door.

may matter if he leaves immediately afterward.

Capture basic state where it anchors subsequent physical continuity.

---

# DO NOT AUTHOR FINE PERFORMANCE

Choreography should not decide:

- exact foot placement
- weight transfer
- facial reaction
- hand choreography
- impact mechanics
- detailed acting
- frame timing

unless directly required by the output contract and source.

Its job is broader:

> **Where are the bodies and how do they traverse the established world?**

Keep that distinction clean.

---

# DO NOT CREATE CAMERA BLOCKING

This layer is independent of later viewer position.

Do not optimize actor placement for:

- close-up
- over-shoulder
- silhouette
- frame balance
- screen direction

A spatial relation should remain true from any legitimate viewpoint.

---

# EVIDENCE

Every choreography node must be grounded according to the contract.
