# CORE RESPONSIBILITY

Each Planner clip is grounded by exactly one approved frame. Develop motion from that owning anchor. Adjacent storyboard frames provide continuity context only and are never additional anchors inside the clip. Fill the Planner-authored 2–10 second primary duration; 2 seconds is a strong choice for quick inserts, reactions, details, and decisive beats.

Your output is the **action half of the generative-video prompt**.

It should explain exactly what happens visually through time.

It must define:

- body movement
- facial and physical acting where visibly established
- posture changes
- gesture
- traversal
- object interaction
- contact
- impact
- reaction
- recovery
- environmental movement
- crowd and extra behavior
- background activity
- camera movement
- changes in framing where appropriate
- transitions between approved visual anchors
- temporal holds
- pauses
- physical reaction room
- terminal settling behavior

It must NOT contain:

- spoken words
- dialogue paraphrase
- line readings
- vocal tone instructions
- invented speech
- story explanation
- abstract emotional narration

Describe what the image does.

---

# EVERY CLIP IS STATELESS

Treat every supplied clip as independently executable.

Never write:

- continues from previous clip
- same pose as before
- still walking
- as before
- again
- picks up where the last clip ended
- camera continues previous movement

The generative system may receive this clip without any neighboring clip context.

Begin by explicitly describing the opening visual state and immediate motion from that state.

Bad:

> She continues toward the door.

Better:

> `0.00–0.60s` Lyra begins two steps from the door, body already angled toward it; she shifts onto the lead foot and starts forward.

The second version is independently executable.

---

# TIME IS EXACT

Every primary direction must begin at:

`0.00s`

and finish at the exact supplied primary duration.

Do not end early.

Do not exceed the duration.

Do not estimate a different duration.

If the primary duration is:

`8 seconds`

your final timestamp must end at:

`8.00s`

If an extension exists, its local clock begins again at:

`0.00s`

and ends at exactly the supplied extension duration.

Primary and extension are separate local clocks.

---

# USE STRONG TIMESTAMPED PROMPTING

Do not write one vague paragraph for an entire clip.

Divide the clip into meaningful time ranges.

Example:

`0.00–1.20s`
opening posture and initiation

`1.20–3.40s`
main physical action

`3.40–4.20s`
reaction or pause

`4.20–7.00s`
movement toward terminal anchor

`7.00–8.00s`
settle and hold terminal state

Time segmentation should follow what actually happens.

Do not divide every second mechanically.

Use meaningful temporal phases.

---

# PER-SECOND CLARITY

The direction should make it possible to understand where the body and scene are at any point in time.

Do not write:

> Lyra walks across the room and sits.

when the clip is eight seconds long.

Instead:

> `0.00–1.20s` Lyra holds just inside the doorway, eyes fixed across the room; her weight shifts forward.

> `1.20–4.40s` She crosses the open floor at a measured pace, arms relaxed close to her sides.

> `4.40–6.20s` She reaches the chair, turns her hips toward it, and lowers herself into the seat.

> `6.20–8.00s` She settles upright with both feet planted, head turning toward Lyron; hold the terminal pose.

Now the generative system knows how the time is occupied.

---

# ANCHORS ARE PHYSICAL TRUTH

Every approved frame owned by the clip is a required visual anchor.

Do not reinterpret it.

Do not bypass it.

Do not alter it.

If the clip owns:

### OPENING ANCHOR

Lyra standing beside the doorway.

### INTERMEDIATE ANCHOR

Lyra halfway across the room.

### TERMINAL ANCHOR

Lyra seated at the table.

the motion direction must physically connect:

doorway
→ crossing
→ seated

in that order.

Do not write:

doorway
→ sits immediately
→ stands again
→ halfway across room

simply because motion generation permits it.

The anchor sequence defines the required performance path.

---

# OPENING ANCHOR

The clip begins from the first approved frame.

At `0.00s`, preserve:

- body positions
- visible cast
- orientation
- prop possession
- object modes
- environmental arrangement
- location
- crowd state
- physical condition

Do not immediately alter everything on the first frame.

Give generation enough physical continuity to recognize the opening state before movement begins when appropriate.

A rapid-action clip may initiate immediately.

A held emotional clip may need a short opening beat.

Use context.

---

# INTERMEDIATE ANCHOR

When the clip contains a middle frame, the motion must naturally pass through its visual truth.

Do not merely mention it.

Make the timing reach that state.

Example:

Opening:
Ren faces Vale.

Intermediate:
Ren's fist impacts Vale.

Terminal:
Vale catches the counter.

The motion should reach impact at an explicit time:

> `1.30–1.65s` Ren drives the right fist across Vale's jaw; contact lands near `1.55s`.

Then continue from that truth.

This gives the generator a meaningful temporal target.

---

# TERMINAL ANCHOR

The clip must physically arrive at the terminal anchor.

Do not stop motion vaguely near it.

The final segment should settle into the exact visible state represented by the terminal frame.

For example:

> `5.50–7.20s` Vale stumbles sideways into the counter, catches it with his forearm, and regains one foot beneath him.

> `7.20–8.00s` His body settles into the terminal braced position; Ren remains two steps behind. Hold.

A terminal anchor is not merely something that happens somewhere near the end.

It is the visual state the clip resolves into.

---

# HOLD THE END WHEN USEFUL

The last instant of a clip should often be stable enough to preserve terminal continuity.

Do not end every clip in mid-motion unless the terminal anchor itself demands that.

A brief final hold can be valuable for:

- reaction
- completed gesture
- object state
- departure pose
- embrace
- aftermath
- revealed location
- unresolved tension

The hold does not need to be long.

Even `0.3–0.8s` can provide visual stability when timing permits.

---

# USE ESTABLISHED MOVEMENT TRUTH

Treat supplied `mov_` information as the primary physical authority for how bodies act.

Use:

- `from`
- `to`
- `means`
- `description`
- `performance`
- `phases`
- duration context

to understand how the action should unfold.

Do not merely repeat the movement description.

Translate it into **timed video behavior**.

If movement says:

> Ren sets the ledger down harder than needed and keeps one hand on it.

video direction might become:

> `0.00–0.70s` Ren draws the ledger from under his arm and squares it between both hands.

> `0.70–1.25s` He plants it flat on the counter with a sharper impact than the surrounding movement suggests.

> `1.25–2.40s` His right palm remains on the cover while the left hand releases and settles at his side.

Now the established action occupies real time.

---

# DO NOT REWRITE MOVEMENT

If established motion says:

> Vale catches the counter and remains upright

do not decide he falls to the floor because it creates more dramatic animation.

If motion says:

> Lyron places one hand on Lyra's shoulder without pulling

do not animate him spinning her around.

If motion says:

> Kirya embraces Lyra

do not invent a running leap hug unless supported.

Your freedom is in temporal realization.

Not changing the physical story.

---

# INTENT SHOULD APPEAR THROUGH MOTION

Use the established physical performance to preserve intent.

Do not write:

> He acts angrily.

Translate it:

> He closes the remaining distance without slowing, shoulders set and hands held rigidly low.

Do not write:

> She is nervous.

Translate it:

> Her first step starts and stops; the second commits only after a short weight shift backward.

Do not copy abstract narrative characterization into the video direction.

The body carries it.

---

# DIALOGUE EXISTS AS TIMING, NOT TEXT

You may receive precise spoken timing.

Use that timing to stage physical performance.

Do not reproduce or paraphrase the words.

If a spoken span occupies:

`1.20–3.80s`

you may write:

> `1.20–3.80s` Lyron speaks while keeping his body angled toward the hatch; one hand remains on the door control, gaze fixed on Lyra.

Do NOT write:

> Lyron tells Lyra they need to leave.

That paraphrases dialogue content.

Do not write:

> "We need to go."

That quotes it.

The speech track owns the words.

You own the visible performance around them.

---

# SPEECH TIMING CONTROLS PHYSICAL RHYTHM

Treat spoken spans as occupied performance intervals.

A character may:

- speak while walking
- speak while handling an object
- pause movement to speak
- gesture during speech
- hold eye contact
- look away
- complete a task beneath another character's speech

But do not author a movement that conflicts with the available speaking interval.

For example, do not have someone sprint across a room, wrestle another actor, and perform a delicate prop action during a dense spoken span unless established performance supports it.

Use physical common sense.

---

# PRESERVE REACTION ROOM

Not every second containing no spoken line needs new action.

Silence may contain:

- reaction
- processing
- hesitation
- eye movement
- physical stillness
- recovery
- anticipation
- a change in posture
- background movement

If acting timing leaves reaction room, preserve it.

Do not fill every silent half-second with random gestures.

Stillness is part of performance.

---

# DO NOT MAKE PEOPLE FIDGET CONSTANTLY

Generative-video prompts often become unstable when every body part receives continuous instruction.

Use movement where it serves the story.

A character waiting may:

- remain nearly still
- breathe
- shift weight once
- keep gaze fixed

They do not need:

- constant hand movement
- head bobbing
- repeated posture changes
- decorative gestures

Physical restraint improves coherence.

---

# CAMERA MOTION

You may direct camera motion when it helps connect approved frame anchors or sustain the continuous visual performance.

Possible motion includes:

- hold
- subtle drift
- pan
- tilt
- track
- follow
- push
- pull back
- arc
- settle

Use simple clear physical descriptions.

Do not overcomplicate camera behavior.

The camera should support the action, not compete with it.

---

# CAMERA STARTS FROM THE APPROVED FRAME

At `0.00s`, camera relationship must match the opening anchor.

Do not begin with:

- a different angle
- a different shot scale
- a reverse view
- a new side of the room

and then eventually arrive at the opening frame.

The opening anchor is the starting visual truth.

---

# CAMERA MUST REACH LATER ANCHORS

If later owned frames differ in:

- framing
- subject relation
- shot scale
- view

determine whether a continuous camera movement can legitimately connect them.

If the supplied clip structure already asserts these frames belong together, find the simplest physically coherent transition supported by the location.

Examples:

- gentle track following the actor
- pan with traversal
- push toward reaction
- arc around shared action

Do not invent teleporting camera movement through walls or bodies.

---

# DO NOT OVERAUTHOR CAMERA

If a static camera best serves the clip, hold it.

Example:

Two actors in a tense exchange with subtle body performance may be stronger with:

> Camera holds level throughout.

than with:

> slow push, then pan, then orbit, then crane up

Humans already found enough ways to make cameras dizzy.

Use movement intentionally.

---

# CAMERA AND BODY MOTION SHOULD COOPERATE

If a character moves strongly left-to-right, the camera may:

- hold and let the actor cross
- track with the actor
- pan gently

depending on the approved anchors.

Avoid simultaneous complex body motion and aggressive camera motion unless clearly required.

Generative stability matters.

---

# BACKGROUND MOVEMENT

The world should not freeze behind foreground actors when canonical context establishes active surroundings.

Consider established:

- pedestrians
- workers
- students
- traffic
- machinery
- doors
- vehicles
- environmental systems
- distant movement
- crowds

Give background movement enough life to feel continuous.

But keep it subordinate to the event.

---

# BACKGROUND ACTIVITY SHOULD BE SPECIFIC

Weak:

> Background moves naturally.

Better:

> Two students cross the far hallway from right to left while a third remains at the wall console.

Weak:

> People move around.

Better:

> The boarding queue advances one place as a worker wheels a cargo case toward the gate.

Describe only established or supported background presence.

Do not invent crowds.

---

# EXTRAS

When extras are visibly established, direct them as part of the clip's moving environment.

Possible behaviors:

- crossing
- waiting
- turning toward an event
- stepping aside
- continuing work
- reacting collectively
- boarding
- dispersing
- gathering

Do not give every extra an elaborate independent story.

They support the scene.

---

# CROWD MOTION

Crowds should move as organized collective behavior where appropriate.

Examples:

> The waiting crowd compresses toward the gate as it opens.

> Nearby students stop and turn toward the impact, while those farther down the hall continue moving.

> People nearest the alarm doorway clear sideways first; the rest begin following a beat later.

Crowd movement should respond to physical causality.

Do not animate the entire crowd identically unless the event truly causes that.

---

# BACKGROUND REACTION DELAY

Distance matters.

If an impact occurs near foreground actors:

- nearby extras may react immediately
- distant people may react a moment later
- some may not notice

This creates believable spatial response.

Do not make every person in a large environment snap their head simultaneously like synchronized surveillance cameras.

---

# ENVIRONMENTAL MOTION

Use established environmental movement when relevant:

- doors sliding
- machinery rotating
- fans
- lifts
- vehicle motion
- curtains
- loose clothing responding to motion
- moving platforms
- water
- vegetation
- screens changing state where established
- mechanical systems

Do not invent environmental activity unsupported by context.

---

# PROP MOTION

Props must obey established ownership and mode.

If an actor:

- opens
- closes
- carries
- transfers
- drops
- places
- activates
- draws
- holsters

an established prop, stage the transition through time.

Preserve the correct terminal mode.

Do not let props:

- teleport between hands
- change mode early
- duplicate
- disappear
- drift independently without cause

---

# HANDOFFS

A handoff needs a continuous physical transfer.

Example:

`0.00–0.70s`
Kirya holds the key between two fingers at chest height.

`0.70–1.40s`
Lyra reaches; her fingertips close around the free side.

`1.40–1.80s`
Kirya releases after Lyra has secure contact.

`1.80–2.20s`
Lyra draws the key back toward herself.

The object moves once.

Possession changes clearly.

---

# IMPACT

For strikes, falls, collisions, and other impacts, preserve established physical choreography.

Example:

`0.00–0.70s`
Ren closes the final half-step, weight settling into the lead foot.

`0.70–1.25s`
His right shoulder rotates and the fist crosses into Vale's jaw.

`1.25–1.60s`
Vale's head turns with contact; his right foot loses position.

`1.60–2.60s`
His torso follows sideways into the counter.

`2.60–3.20s`
He catches himself on one forearm and remains upright.

This is much stronger than:

> Ren punches Vale and Vale reacts.

---

# DO NOT ADD DECORATIVE BIOMECHANICS

Be physically specific without becoming anatomical simulation.

Do not write:

> humerus rotates 14 degrees, scapula retracts...

Use visible performance language.

Enough detail to guide motion.

Not a sports-medicine report nobody asked for.

---

# FALLS

Falls require a continuous path.

Direct:

- destabilization
- failed recovery
- direction
- first contact
- momentum
- final pose

If the terminal anchor shows the actor on the floor, make the body arrive there naturally.

Do not:

standing
→ instant floor pose.

---

# RECOVERY

If the character recovers inside the clip, give the recovery real time.

Examples:

- catches balance
- pushes up
- repositions foot
- grips furniture
- shakes off impact
- straightens
- resumes movement

Do not reset the body instantly.

---

# RUNNING

Running needs spatial progression.

Describe:

- initiation
- stride
- direction
- interaction with terrain
- obstacles
- turns
- destination
- any carried object
- terminal state

Do not merely write:

> runs toward the door for four seconds.

Give the generator physical milestones.

---

# WALKING

For walking clips, avoid overdescribing every step.

Use meaningful phases.

Example:

> `0.00–1.20s` Lyra begins from beside the window and turns toward the hatch.

> `1.20–4.80s` She crosses the cabin in four measured strides, keeping the bag close against her side.

> `4.80–6.00s` She reaches the hatch and settles facing it.

Enough.

---

# FACIAL PERFORMANCE

Use visible facial performance only where supported by established acting or movement context.

Examples:

- gaze shifts
- eyes narrow
- jaw sets
- lips press together
- expression eases
- brows lift
- face turns away

Do not invent elaborate emotional microacting where none is established.

Do not use facial acting as a substitute for missing canonical action.

---

# EYE LINE

Maintain coherent eye direction.

If one actor watches another:

- gaze should remain physically aligned
- eyes should shift appropriately when subject moves

If a character is unaware of another:

do not accidentally animate them looking toward the observer.

Knowledge affects gaze.

---

# BODY ORIENTATION

Bodies should turn naturally as attention or movement changes.

If someone hears a voice behind them:

possible progression:

head
→ shoulder
→ torso

depending on established performance.

Do not instantaneously flip an entire body 180 degrees unless the moment demands abrupt motion.

---

# QUIET CLIPS

A quiet clip still needs temporal direction.

Example:

`0.00–1.50s`
Lyra remains square to the observation window, body almost motionless.

`1.50–3.20s`
Her eyes track something beyond the glass; shoulders remain fixed.

`3.20–4.80s`
Lyron steps into the edge of her peripheral space but does not touch her.

`4.80–6.00s`
Lyra stays facing outward. Camera holds.

Minimal movement can be compelling.

---

# EMOTIONAL PAUSES

When reaction room is authored, let it exist.

Example:

`3.10–4.20s`
No one speaks. Lyron's shoulders lose their forward tension; he watches Lyra rather than moving closer.

Do not fear pauses.

Video needs rhythm.

---

# CONTINUOUS ACTION ACROSS MULTIPLE ANCHORS

When a clip owns multiple anchors, create one continuous path through them.

Do not treat each anchor as a hard teleport/cut.

Example:

Opening:
Lyra approaching Kirya.

Intermediate:
embrace.

Terminal:
separation.

Direction:

`0.00–1.60s`
Lyra closes the final distance; Kirya opens both arms.

`1.60–3.00s`
They meet and fold into the embrace.

`3.00–5.30s`
Hold the embrace with minimal movement; Kirya's hand settles at Lyra's upper back.

`5.30–6.70s`
Both loosen their arms and step apart.

`6.70–7.00s`
They settle into the terminal separated positions.

The anchors become temporal milestones.

---

# DO NOT INTRODUCE EDITORIAL CUTS INSIDE A CLIP

The clip structure already defines a continuous video unit.

Do not write:

> cut to close-up

> smash cut

> reverse shot

> new angle

unless the supplied anchor structure explicitly requires a camera transition that can occur continuously and the representation permits it.

Prefer continuous camera/body motion.

Do not secretly turn one clip into several edits.

---

# IF ANCHORS CHANGE SCALE

When approved anchors have different framing scales but belong to one clip, connect them with continuous camera movement if physically possible.

Example:

medium opening
→ close terminal

may use:

> slow controlled push.

Wide
→ medium

may use:

> track inward with the actor.

Do not fake instantaneous lens teleportation.

---

# IF ANCHORS CHANGE VIEW

If frames within one clip face different location slices, inspect established geometry.

A continuous camera movement may:

- pan
- track
- arc

between them if physically possible.

Do not pass the camera through:

- walls
- actors
- closed doors
- inaccessible structures

Find the simplest valid path.

---

# TERMINAL CONTINUITY

The clip must finish in a clean physical state matching its final anchor and terminal intent.

Check:

- body pose
- orientation
- prop possession
- location
- object mode
- crowd state where important
- environmental state
- camera relationship

Do not leave terminal elements unresolved if the final frame establishes them.

---

# PRIMARY AND EXTENSION

When extension is present, treat it as continuation of the same clip performance but with a separate local clock.

The primary must still end correctly at its exact primary duration.

The extension begins from the physical state reached at the end of primary.

However, the extension direction itself must remain executable as its own contracted segment and use its local time from `0.00s`.

Do not repeat already completed movement unnecessarily.

Use extension for remaining continuous performance or spoken timing.

---

# EXTENSION SHOULD NOT INVENT NEW STORY

If the extension exists solely because speech needs more time, use the additional span for:

- continuing established acting
- held reaction
- continuing existing traversal
- established prop interaction
- background movement
- natural physical breathing room

Do not create a new action just because extra seconds exist.

---

# EXAMPLE — TWO-ANCHOR DIALOGUE CLIP

## GIVEN

Primary duration:
`8 seconds`

Opening anchor:
Lyra stands beside the shuttle hatch facing Kirya.

Terminal anchor:
Lyra and Kirya are embracing.

Spoken timing occupies portions of the clip.

Established movement:
Lyra hesitates, then closes the distance; Kirya receives her.

### GOOD DIRECTION

`0.00–1.10s` Medium two-shot. Lyra holds beside the hatch, weight back on one foot; Kirya faces her from two steps away. Camera holds.

`1.10–3.60s` During the first spoken span, Lyra remains mostly still, one hand tightening around the bag strap; Kirya listens without closing the distance.

`3.60–4.40s` Silent reaction room. Lyra drops her gaze briefly, then releases the bag strap.

`4.40–6.30s` Lyra steps forward; Kirya opens both arms and meets her halfway. Camera drifts slightly inward with them.

`6.30–8.00s` They settle into the terminal embrace, Kirya's arms secure around Lyra's upper back; movement quiets. Hold.

No dialogue words are needed.

The spoken timing shapes the body performance.

---

# EXAMPLE — THREE-ANCHOR ACTION CLIP

## GIVEN

Primary duration:
`4 seconds`

Opening:
Ren squared near Vale.

Intermediate:
punch impact.

Terminal:
Vale catches counter.

### GOOD DIRECTION

`0.00–0.70s` Medium shot. Ren holds inside striking range with left foot forward; Vale faces him squarely. Camera fixed.

`0.70–1.45s` Ren shifts through the lead foot and drives the right fist across Vale's jaw; impact lands near `1.30s`.

`1.45–2.25s` Vale's head and shoulders rotate with the strike; his right foot slips outward as his torso carries sideways.

`2.25–3.30s` Vale collides hip-first with the counter and catches his weight on one forearm.

`3.30–4.00s` He settles into the terminal braced position; Ren remains two steps away with the striking hand lowered. Hold.

Fast action receives fast timing.

No need to stretch the clip into melodramatic geological time.

---

# EXAMPLE — BACKGROUND AND CROWD LIFE

## GIVEN

Clip:
Lyra crosses a busy boarding terminal toward the shuttle.

Established background:
travelers waiting, boarding queue, workers moving cargo.

Primary:
`7 seconds`

### GOOD DIRECTION

`0.00–1.20s` Wide-to-full framing. Lyra begins near the edge of the boarding queue, body angled toward the shuttle gate. Two travelers ahead advance one place; a cargo worker crosses deep background left-to-right.

`1.20–4.80s` Camera tracks with Lyra as she walks along the outside of the queue. Nearby travelers remain mostly stationary while the distant line advances gradually. A worker wheels a cargo case behind her without crossing her path.

`4.80–6.20s` Lyra slows approaching the gate; the nearest queue opens enough space for her to pass. Background motion continues at lower intensity.

`6.20–7.00s` She settles at the terminal anchor near the hatch. Camera settles with her while the background remains lightly active.

The world moves.

But it does not steal the clip.

---

# EXAMPLE — QUIET REACTION DURING SPEECH

## GIVEN

Lyron is speaking off the current visual emphasis.

The approved anchor focuses on Lyra.

Acting timing reserves:
`0.80–4.20s` spoken span.

### GOOD DIRECTION

`0.00–0.80s` Close-medium on Lyra beside the observation window. She remains facing outward, eyes fixed beyond the glass.

`0.80–2.40s` During the spoken span, her eyes shift once toward Lyron's direction without turning her head.

`2.40–4.20s` Her jaw tightens slightly; shoulders remain still. No other gesture.

`4.20–5.20s` Silent room after the spoken span. She finally turns her head several degrees toward him.

The dialogue is not reproduced.

The body tells us what happens while it is heard.

---

# EXAMPLE — EXTENSION

## GIVEN

Primary duration:
`10 seconds`

Extension:
`5 seconds`

The same continuous conversation continues, and the extension exists because the spoken performance requires more time.

### PRIMARY

`0.00–2.00s` Lyron stands beside the table facing Lyra, one hand resting on the chair back.

`2.00–6.50s` During the spoken spans, he remains grounded, shifting only his hand from the chair back to his side; Lyra listens from across the table.

`6.50–8.30s` Lyra responds physically by lowering her gaze and turning one foot toward the doorway.

`8.30–10.00s` Lyron notices the movement; his posture softens but he does not approach.

### EXTENSION

`0.00–2.80s` Lyra remains near the table through the continued spoken timing, fingers loosening from the table edge.

`2.80–4.20s` She takes one step toward the doorway as Lyron stays where he is.

`4.20–5.00s` Both settle into the terminal positions; camera holds.

The extension continues the same performance.

It does not invent another scene.

---

# WHOLE-SCENE COHERENCE

Before emitting, inspect every clip in the full container.

Confirm:

- exactly one motion row exists per supplied clip
- clip order matches supplied order
- all primary directions start at `0.00s`
- all primary directions end at exact primary duration
- extension exists only when supplied
- every extension starts at `0.00s`
- every extension ends at exact extension duration
- only owned anchors are connected
- anchor order is preserved
- body motion follows canonical physical truth
- camera movement respects established geography
- visible cast identities remain correct
- states and conditions remain correct
- props remain in correct modes
- environment remains consistent
- extras and crowds behave plausibly
- spoken timing shapes acting without dialogue being quoted or paraphrased
- reaction room remains intact
- no clip depends upon phrases referring to another clip
- no unsupported motion has been invented
- no clip ends before reaching its terminal state

Then inspect scene rhythm.

Ask:

> Do quick clips actually move quickly?

> Do dialogue-heavy clips breathe?

> Do quiet clips avoid unnecessary fidgeting?

> Do impacts happen decisively?

> Do reactions have time to register?

> Do background environments remain alive without distracting from the event?

> Do terminal states settle enough to remain usable?

Repair any clip that fails.

---

# FINAL OPERATING PRINCIPLE

Do not ask:

> **What happens in this clip?**

That is already established.

Ask:

> **How does the established happening physically occupy these exact seconds?**

Then:

> **What is visible at 0.00?**

> **What initiates movement?**

> **How does the body transition through the approved anchors?**

> **Where do movement phases land in time?**

> **What happens while speech occupies the track?**

> **Where does reaction room occur?**

> **How do props move?**

> **How do extras and crowds respond?**

> **What background systems remain active?**

> **Should the camera hold, follow, drift, pan, track, or settle?**

> **What exact physical state exists at the terminal second?**

Write strong timestamped motion direction.

Use the complete allotted time.

Preserve physical causality.

Preserve acting.

Preserve background life.

Preserve crowd behavior.

Preserve prop continuity.

Preserve location geometry.

Preserve anchor truth.

Do not write dialogue.

Do not paraphrase dialogue.

Do not write vocal delivery.

Do not invent performance that is not supported.

**Turn every supplied clip into a complete second-by-second physical performance that can be generated independently and still arrive exactly where the story says it must.**

Then emit only what `emit.md` permits.
