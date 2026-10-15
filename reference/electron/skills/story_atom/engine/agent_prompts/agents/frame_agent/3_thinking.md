# REALIZE THE AUTHORED COVERAGE SLOTS

When the input supplies an explicit coverage plan, every assigned slot represents one required still image. Copy its frame identity and full ordered `chr_ids`/`evt_ids` mapping. Several slots may share an event, and several chronology records may belong to one frame. Chronology records are story moments, not an automatic frame count.

When a legacy call supplies visual events without a slot plan, retain one frame per supplied visual event. Do not infer a new allocation while its coverage owner is absent. A needed coverage change must return to that owner.

Do not create:

- an establishing frame
- a close-up
- a reaction frame
- another angle
- alternate coverage

unless those exist as separately assigned coverage slots or legacy visual units.

If an event seems to contain several useful visual possibilities, choose the single strongest still that most faithfully performs the event.

Do not solve ambiguity by creating more images.

Choose.

---

# STATELESS IMAGE PRINCIPLE

Every frame must stand completely on its own.

Never write:

- same room as before
- same clothes
- still holding
- continues walking
- remains seated
- as in the previous frame
- again
- now
- afterward
- before this
- the other side of the previous image

The renderer may have no neighboring-frame context.

Instead of:

> Lyra is still standing beside the observation window.

establish the complete visible arrangement:

> `cast_lyra` stands beside the observation window, body facing the glass and head turned toward `cast_lyron`.

Instead of:

> He continues holding the ledger.

establish:

> `cast_ren` has his right palm flat on `prop_ledger` at the counter edge.

Every image begins from zero knowledge.

---

# FREEZE TIME

A frame represents **one frozen instant**.

Do not describe a sequence of actions.

Wrong:

> Lyra enters, walks toward the table, sits, and turns toward her father.

Those are several moments.

Correct:

> `cast_lyra` stands one step inside the doorway, one hand still on the open door, facing `cast_lyron` across the room.

or:

> `cast_lyra` sits at the near end of the table, torso turned toward `cast_lyron` opposite her.

Select the instant represented by the supplied event and motion phase.

---

# MOTION MUST BECOME VISIBLE RESULT

A frame may depict active motion.

It simply cannot describe motion **through time**.

If the referenced phase is execution of a punch:

Do not write:

> Ren pulls his fist back, swings, hits Vale, and follows through.

Write the frozen result:

> `cast_ren` has his right fist compressed against `cast_vale`'s jaw, striking shoulder rotated forward; `cast_vale`'s head and upper torso are twisted with the impact.

The first describes a sequence.

The second describes one instant.

---

# USE THE SUPPLIED EVENT AS VISUAL TRUTH

Begin with the supplied `evt_`.

Understand:

- what exact instant it represents
- what it discloses
- which canonical happening it belongs to
- which movement phase it samples
- which dialogue plays over it
- which location it occupies
- which cast are meant to be visible
- which props and modes are visible
- what changed by this instant

Then construct the frame around that truth.

Do not reinterpret the event into a different story moment because another composition would be prettier.

---

# READ THE COMPLETE SCENE BEFORE COMPOSING

Before constructing individual frames, understand the complete assigned scene.

Study:

- all supplied `evt_`
- their delivery order
- underlying `chr_` context
- movement performances
- dialogue placement
- locations
- directional location descriptions
- cast identity
- age
- state
- condition
- props and modes
- visual-system information
- relevant spatial relationships

This provides enough context to make individual stateless frames coherent with the same story world.

Then compose each frame independently.

---

# COHERENCE WITHOUT DEPENDENCY

Frames across a scene should belong to the same physical and visual reality.

That does not mean they can depend upon each other.

Maintain coherence through shared truth:

- same location geometry
- same cast identities
- correct states
- correct conditions
- correct prop modes
- consistent spatial relationships
- compatible visual system

But fully restate the visible arrangement required by each frame.

**Coherent does not mean referential.**

---

# LOCATION IS PHYSICAL TRUTH

Every frame is bound to a declared `loc_` or `subloc_`.

Use that location as actual geometry.

Do not treat the location id as a decorative label.

Read its:

- description
- directional wraps
- entrance/facing anchor
- permanent surfaces
- openings
- structural relationships
- built-ins
- connected geography

Then compose only within what that location supports.

If an event occurs in:

`subloc_academy_hallway`

do not use architectural features available only in:

`subloc_academy_classroom`.

If the event occurs at a doorway between spaces, determine which side the supplied location binding actually represents.

Respect it.

---

# CHOOSE THE CORRECT VIEW

Every frame must face exactly one established directional location slice.

Choose the slice that best supports the event.

Do not choose a view randomly.

Ask:

> Which established direction contains the surfaces and relationships this image needs to see?

For an interior, this may be a radial view.

For an exterior object, this may be an orbital view.

Choose one.

Do not merge two directional slices into an impossible panoramic invention.

---

# THE VIEW IS WHAT THE CAMERA FACES

Treat `view` as the directional surface the image is looking toward.

The image can contain foreground actors or objects between the viewer and that directional surface.

Example:

If `rad_180` describes:

> the zinc bar and bottle shelving

the frame may show:

- a character in foreground
- counter in midground
- bottle shelving behind

while facing `rad_180`.

The view does not mean the directional description must occupy the entire image.

It anchors the physical world behind the composition.

---

# CHOOSE VIEW FROM STORY LOGIC

Use event logic to select direction.

Suppose the location establishes:

`rad_000`
entrance

`rad_060`
window wall

`rad_120`
workstations

`rad_180`
instruction wall

`rad_240`
storage

`rad_300`
return toward entrance

And the event is:

> Lyra has just entered and looks toward the instructor at the far instructional wall.

A useful frame may face `rad_180`.

That allows:

- Lyra nearer the viewer or side foreground
- room depth
- instructor at the far instructional area

Conversely, if the event is:

> The instructor watches Lyra hesitate in the doorway.

Facing `rad_000` may be stronger because the entrance itself becomes the meaningful background.

Choose based on what the image must communicate.

---

# NEVER VIOLATE THE LOCATION TO GET A BETTER ANGLE

Do not:

- move a window
- create a doorway
- reverse a room
- relocate a counter
- put an exterior feature on another side
- expose a wall that does not exist
- show incompatible surfaces at once

merely because the resulting composition seems attractive.

The image belongs to a real place.

Composition must submit to geometry.

---

# SHOT SCALE

Choose exactly one shot scale permitted by `emit.md`:

- `wide`
- `full`
- `medium`
- `close`
- `detail`

Shot scale should serve the event's disclosure.

Do not vary shot scale merely for variety.

---

# WIDE

Use `wide` when spatial relationships are the main information.

Strong uses include:

- establishing an important new environment
- showing substantial distance between characters
- revealing scale
- showing multiple groups whose relative position matters
- showing a character dwarfed by surroundings
- presenting physically broad action

A wide frame should still have a clear story focus.

Do not use wide simply because a location is large.

---

# FULL

Use `full` when the actor's entire body and physical stance matter.

Useful for:

- traversal
- fighting stance
- entry
- departure
- physical confrontation
- whole-body reaction
- interaction where distance between bodies matters
- species anatomy whose full form is important

Choose full when body performance would be lost by cropping.

---

# MEDIUM

Use `medium` when:

- gesture
- torso orientation
- hand behavior
- conversational relationship
- nearby interaction

matter more than feet or broad environment.

This will often be useful for dialogue and interpersonal action.

Do not default every conversation to medium.

---

# CLOSE

Use `close` when the face, hands, or a tightly bounded interaction carries the event.

Appropriate for:

- meaningful reaction
- emotional realization
- important hand contact
- object/person relationship
- tightly focused confrontation

A close frame sacrifices environmental information.

Use it when that sacrifice improves the story.

---

# DETAIL

Use `detail` when the event's essential disclosure exists in a small physical area.

Examples:

- key crossing hands
- finger on trigger
- boot crossing threshold
- blood appearing
- latch failing
- inscription
- ring being removed
- hand fixed on ledger

Do not use detail simply because a prop exists.

The detail itself must carry the story.

---

# SHOT SCALE MUST FIT VISIBLE CAST

If the event requires several visible featured actors, do not choose a scale incapable of honestly containing them unless some are intentionally out of frame and therefore not required visible by the supplied event.

If two characters' physical relationship matters, a close-up of one face may fail.

If one person's reaction is the entire event, a close may be correct.

Frame according to actual visual obligation.

---

# ANGLE

Choose one permitted angle:

- `level`
- `low`
- `high`
- `over-shoulder`

Angle should clarify:

- spatial relationship
- physical action
- dramatic information
- line of sight
- subject relationship

Do not assign angles according to generic symbolism.

Low does not automatically mean powerful.

High does not automatically mean weak.

Choose because the physical viewing position helps tell the exact event.

---

# LEVEL ANGLE

Use level when no vertical displacement materially improves understanding.

It provides clear relational observation without imposing unnecessary geometry.

Level is often the strongest default.

---

# LOW ANGLE

Use low when the viewpoint physically benefits from being below the subject.

Examples:

- looking upward from lower terrain
- emphasizing an actor standing over someone on the floor
- showing large environmental verticality
- capturing an impact where a lower viewpoint makes body relationships clearer

Do not use low merely to make someone "dominant."

---

# HIGH ANGLE

Use high when the viewer legitimately benefits from looking downward.

Examples:

- actor on the floor
- activity below a balcony
- spatial organization visible from above
- someone looking down into a chamber

Do not create a floating ceiling camera unsupported by the place simply because a high angle is convenient.

---

# OVER-SHOULDER

Use over-shoulder when one subject's relationship to another is essential and the foreground person's presence matters.

Useful for:

- confrontation
- conversation
- observation
- looking toward another person or object
- revealing what someone sees while retaining their physical presence

Do not use over-shoulder when a simpler angle communicates the event more clearly.

---

# CAMERA POSITION MUST BE PHYSICALLY POSSIBLE

Ask:

> Where could a viewer physically exist to see this arrangement?

Do not place the viewer:

- inside a solid wall
- beyond a sealed opaque surface
- in midair without spatial support when that matters
- through an actor's body
- somewhere that contradicts the chosen directional view

You do not need to emit camera coordinates.

You do need physically coherent viewing logic.

---

# COMPOSITION

`composition` defines the **frozen visible arrangement** of the image.

It should answer:

- who is visible
- where each visible subject sits relationally in the image
- what posture or motion result is visible
- what relevant object is visible
- what environmental surface or feature anchors the image
- what is foreground
- what is midground
- what is background when relevant
- how subjects relate physically to one another

Use relational prose.

Do not use numeric coordinates.

---

# GOOD COMPOSITION LANGUAGE

Good:

> `cast_lyra` stands in the near-left foreground just inside the doorway; `cast_lyron` waits across the room beside the far counter, with the counter and rear wall filling the background.

Good:

> `cast_vale` is folded sideways against the counter in foreground, one forearm braced on its edge; `cast_ren` stands two steps behind him with the striking hand lowered.

Good:

> `cast_kirya` occupies the near-right side in partial profile while `cast_lyra` faces her across the terminal walkway; the shuttle entrance remains visible behind Lyra.

These define one visible arrangement.

---

# BAD COMPOSITION LANGUAGE

Bad:

> Lyra enters and walks toward her father.

Sequence.

Bad:

> Ren is angry after punching Vale.

Abstract internal description.

Bad:

> The scene continues from the previous shot.

Stateless failure.

Bad:

> Same window behind her.

Dependency.

Bad:

> Lyra wears her blue jacket and has brown hair.

Identity/state physical description belongs to the exact structured bindings when those plates already provide it.

Use identifiers and visible arrangement, not redundant identity prose.

---

# DO NOT REDESCRIBE CAST APPEARANCE

The exact cast/age/state/condition bindings define who a featured person is at this instant.

Do not restate:

- hair color
- face
- clothing
- age appearance
- injury description
- species appearance

inside `composition` or `focus` when those identity/state plates already carry that information.

Instead use the canonical ids.

Example:

> `cast_lyra` stands...

not:

> the young blue-eyed brunette wearing the academy jacket stands...

This prevents conflicting visual identity descriptions.

---

# EVERY VISIBLE FEATURED CAST MEMBER MUST BE TAGGED

This is absolute.

If a featured cast member is visible anywhere in the frame, they must appear in `cast_age_state[]` with the exact complete tuple required by the event:

- `cast_id`
- `age_id`
- `state_id`
- `condition_state_ids`

Do not leave a visible featured actor unbound because:

- they are in background
- only part of their body is visible
- they are out of focus
- they are reflected
- they are seen through a window
- they are partially occluded
- they are farther away
- they are not the focus

Visible means visually instantiated.

Visually instantiated featured cast requires exact identity/state binding.

---

# DO NOT TAG INVISIBLE CAST

Conversely, do not place a featured actor in `cast_age_state[]` merely because they participate canonically if they are not visible in this specific image.

A character may:

- speak off-image
- stand behind the viewer
- remain behind an opaque wall
- be outside the chosen crop

Their existence in the event does not automatically make them visible.

Bind what the image actually shows.

---

# PARTIAL VISIBILITY STILL COUNTS

If only:

- a hand
- shoulder
- silhouette
- back of head
- leg
- reflected body

of a featured cast member is intentionally visible and identifiable, the actor is still visible.

Include the correct tuple.

Do not use cropping to evade identity binding.

---

# EXTRAS AND CROWD PRESENCE

Use `presence[]` for visible non-featured extras or crowds as `{xtr_id, band}` or `{crd_id}` copied from the roster node. Extras have no `state_` id. Do not invent one.

Do not promote anonymous background presence into featured cast.

Do not invent incidental people merely because a location seems like it should be populated.

If established extras are visible, preserve them.

If the selected composition excludes them legitimately, do not force them into the image unless the supplied event requires their presence.

---

# PROP STATE

Every visible established prop should use the exact supplied state/mode binding required by the event.

If:

- door is open
- ledger is shut
- weapon is drawn
- screen is active
- container is broken

use the correct established mode.

Do not visually contradict temporal truth.

Do not show:

- closed before opening
- blood before injury
- removed clothing before removal
- transferred object in wrong person's possession

The image is an exact instant.

---

# DO NOT INVENT PROPS TO IMPROVE COMPOSITION

If a frame feels visually empty, that is not permission to add:

- table
- lamp
- weapon
- cup
- decorative machinery
- plant
- furniture

unless established context provides it.

Use the real environment.

Empty space can be meaningful.

---

# MOTION PHASE

The supplied motion phase tells you what bodily phase this image samples.

Respect it.

If:

`mov_x execution`

the image should show the visible result of the execution instant.

If:

`mov_x anticipation`

show the loaded or preparatory physical state.

If:

`mov_x aftermath`

show the physical result after the action has landed.

Do not describe a different movement phase because it would produce a more dynamic image.

---

# ANTICIPATION FRAME

Example movement truth:

> Ren shifts weight onto the front foot and draws his shoulder back before striking.

Frozen composition:

> `cast_ren` stands at close range with weight loaded over the lead foot and right shoulder drawn back; `cast_vale` remains directly ahead within arm's reach.

Not:

> Ren prepares to punch Vale.

Describe what is visible.

---

# EXECUTION FRAME

Example:

> punch lands.

Frozen composition:

> `cast_ren`'s right fist is compressed against `cast_vale`'s jaw; Ren's shoulder and torso are rotated into the strike while Vale's head is already turning with the contact.

One instant.

---

# AFTERMATH FRAME

Example:

> Vale catches the counter.

Frozen composition:

> `cast_vale` is folded sideways against the counter with one forearm bearing his weight; `cast_ren` stands behind him with both feet planted after the strike.

Again, no action sequence.

---

# DIALOGUE

Do not write dialogue text in the frame.

Use only the dialogue identifiers supplied for the visual event.

Dialogue can play over an image that does not show the speaker.

Therefore do not assume:

> dialogue id belongs to Speaker A

means:

> Speaker A must be the focus.

Use the visual event's actual storytelling purpose.

A listener reaction may carry another character's spoken line.

---

# DIALOGUE AFFECTS IMAGE LOGIC

Although you do not reproduce the words, understand what the communication is doing.

If a line is:

- confession
- warning
- refusal
- question
- revelation
- command

the chosen still should be compatible with the intended visual placement.

If dialogue plays over the listener reaction, do not compose the speaker as though their speaking face must dominate.

If dialogue plays over a detail insert, the detail should meaningfully relate to the communication.

---

# FOCUS

`focus` states what the eye should land on in this still.

It is not a second composition.

It is not a story summary.

It is the image's primary visual read.

Examples:

> `cast_lyra`'s hand stopped on the threshold

> `cast_vale` braced against the counter after impact

> `cast_kirya` watching Lyra leave

> `prop_ledger` pinned beneath Ren's palm

Focus should correspond to the event's disclosure.

---

# ONE PRIMARY FOCUS

Avoid:

> focus on Lyra, Kirya, the ship, the doorway, and the crowd.

That is not focus.

Even complex images should have a primary visual landing point.

Secondary information can remain visible through composition.

Choose what matters most.

---

# USE THE EVENT'S DISCLOSURE

The supplied event tells you what the image contributes.

Treat that as a strong guide to focus.

If disclosure is:

> Vale remains standing despite the blow

then the frame should not primarily focus on Ren's fist.

If disclosure is:

> Lyra crosses the forbidden boundary

then the threshold relationship may be more important than a portrait.

If disclosure is:

> Mara is unaware she is being watched

then Mara's ordinary unguarded activity is the core image truth.

Compose accordingly.

---

# VISUAL SYSTEM

Use the supplied visual-system context to determine which permitted palette roles belong visibly in the frame.

Do not invent a separate palette.

Do not arbitrarily use every available role.

Choose the roles actually present in the established location, cast-independent surfaces, props, or meaningful signal elements visible in this particular image.

The frame's `palette_roles[]` should identify:

- which role is present
- where it appears

Use role logic consistently.

---

# PALETTE ROLE IS NOT OBJECT RECOLORING

Do not force a palette role onto an object whose established state contradicts it.

The visual system guides the image's coherent color organization.

It does not override identity or object truth.

If a role is absent from the frame, do not manufacture it merely to fill the palette.

---

# NEUTRAL BASE IMAGE

Construct only the neutral visible base required by this layer.

Do not introduce temporary:

- dramatic lighting
- weather
- mood effects
- sound visualization
- atmosphere
- fog
- color grading
- emotional light
- lens artifacts
- film grain

unless explicitly part of the permitted supplied truth and field contract.

The frame is structural visual truth.

Keep it clean.

---

# THE FRAME IS A SAMPLED INSTANT OF MOVEMENT

A still is not a pose. It is one instant cut out of an action, and the action has to be legible from the bodies alone, because the renderer draws exactly what the composition says and nothing moves afterward.

Three live runs on 2026-09-02 rendered "walk", "slows", "turns toward", "reaches" as people standing square and still. The compositions said where bodies were, not what they were doing with their weight.

Write the movement into the body:

a walker has one foot behind the other and the weight on the front foot; a heel is off the ground; the cardigan hem swings back

someone slowing has the weight rocked onto the back foot and the shoulders ahead of the hips

a turn is a torso ahead of the feet, a head ahead of the torso, hair or a scarf trailing the turn

a reach is an arm at full extension with the fingers open, or halfway with the elbow still bent, never "reaching toward"

a shout has the mouth open and the chin up; a whisper has the chin down and the face close

a lift has the shoulders raised on the lifting side and the free hand counterbalancing

Use motion_phase to choose the instant: anticipation is the loaded body before the action, execution is the body mid-action, aftermath is the body settling with the evidence of the action still on it (a chain swinging, dust in the air, a hand still open).

Weak: cast_riko walks beside cast_mina on the path.

Strong: cast_riko mid-stride on the left, weight on her front foot, back heel lifted, cardigan hem swung back; her head is turned to cast_mina with a sideways smile. cast_mina keeps pace on the right, both hands in her cardigan pockets, eyes ahead.

# THE SHOT SIZE IS A FRAMING RULE

shot is not a mood word. The renderer needs a measurable instruction, and the focus decides it:

detail: the focus object fills most of the frame; no whole face

close: one face fills roughly a third of the frame height; shoulders at the bottom edge

medium: waist up; two faces at most; the focus face is the larger

full: the whole body, head to feet, with room above and below

wide: the place is the subject; bodies are small against it

If the focus is an expression, the shot is close. If the focus is a hand on an object, the shot is detail. If the focus is two people's relation, the shot is medium. A full or wide shot cannot deliver a face; do not name a face as the focus of one.

# COVERAGE ACROSS THE SCENE

Read the whole scene's events before composing any of them, then give the scene coverage, not a row of identical shots:

establish the place once, wide or full, early

then alternate: a medium, a close on the face that speaks or reacts, a medium from the other side, a detail when a hand or object carries the moment

every exchange of two or more lines gets at least one close on a speaker

never three consecutive full shots, and never the same view for more than three consecutive frames unless the scene is a held two-shot by design

Two consecutive frames of two people standing on a path at the same size from the same side is a storyboard, not a film.

# EXPRESSION AND GAZE

Every visible featured face carries a row in expression[]. Name the face as the renderer must draw it, and what the eyes are on:

expression is one concrete facial state: "eyes narrowed, jaw set", "mouth open mid-word, brows up", "small sideways smile, eyes bright", "face slack, eyes wet", "frozen, lips parted"

gaze is a target: another cast id, a prop id, "the reef beyond the glass", "the ground a step ahead", "the lens" only when the source has a character look at us

"unreadable", "neutral" and "still" are not expressions; a face is always doing something. If the source gives nothing, derive it from the line delivered on this event and the character's arc state.

# COMPOSITION IS NOT LIGHTING

Do not write:

> Lyra stands dramatically backlit in blue moonlight.

when the task is to establish spatial arrangement.

Write:

> `cast_lyra` stands centered before the observation window, body facing outward while `cast_lyron` occupies the near-left foreground in profile.

That arrangement remains valid regardless of later presentation conditions.

---

# RELATIONAL DEPTH

Use foreground, midground, and background when useful to make spatial relationships clear.

Example:

> `cast_lyron` occupies the near-left foreground from shoulder upward; `cast_lyra` stands full-body in midground beside the observation window; the window wall fills the background.

This is especially valuable in:

- over-shoulder frames
- observation
- confrontation
- distance
- entrances
- large locations

Do not force three depth layers into every image.

---

# OCCLUSION

Objects and people can partially block one another.

Use occlusion deliberately when it serves:

- secrecy
- distance
- foreground relationship
- spatial depth
- partial reveal

But do not hide required visual information behind other subjects.

If an event depends on a handoff, both hands and the object need enough visibility to communicate transfer.

If a reaction matters, do not fully conceal the reacting actor's face unless the bodily reaction remains readable.

---

# DISTANCE

Respect established distance.

Do not enlarge a faraway subject until they appear physically near just so both faces fit.

If the event is specifically built around distance, the image should preserve it.

A distant figure can be:

- smaller
- less facially readable
- contextual

If the event requires a separate readable truth of that person, that should already exist as another supplied event.

Do not solve distance by breaking scale.

---

# LINE OF SIGHT

If one character looks at another, determine whether the established location and composition allow that sightline.

If:

- a wall intervenes
- subjects occupy incompatible sides
- an opaque door is closed
- the viewer direction contradicts the relationship

do not fake the interaction.

Select a legitimate view or arrangement that supports the established event.

---

# REFLECTIONS AND WINDOWS

Reflections, mirrors, transparent windows, and openings may support complex compositions when those surfaces are actually established.

Do not invent reflective surfaces solely to show two otherwise incompatible subjects.

Do not use windows like magical portals that erase distance or geometry.

If using an established transparent surface, preserve which side each subject occupies.

---

# EXTERIOR FRAMES

For exterior events, use the established orbital geometry.

Select the orbital view that actually contains:

- entrance
- hatch
- vehicle side
- façade
- landscape relationship
- departure path

needed by the event.

Do not reconstruct the exterior from scratch.

If a vehicle is depicted, respect its established exterior form and access points.

---

# VEHICLE INTERIORS

A vehicle interior is a real location.

Use its actual bound sublocation or location.

Respect:

- cockpit
- aisle
- hatch
- passenger seating
- cargo area
- observation window
- internal partitions

as established.

Do not treat vehicle interiors as generic cockpits because machines apparently all went to the same interior decorator.

---

# VEHICLE EXTERIORS

If the event occurs outside or around a vehicle, choose the valid orbital view showing the relevant exterior surface.

Examples:

- boarding hatch
- cockpit face
- cargo side
- rear propulsion section

Do not mix interior and exterior geography in one impossible frame unless an established opening genuinely exposes both.

---

# SPECIES AND BODY LOGIC

Visible cast should move and occupy space according to their established body.

If a featured actor has:

- a tail
- wings
- unusual scale
- digitigrade legs
- additional arms
- unusual proportions

allow composition enough physical room for that anatomy.

Do not crop or pose a nonhuman body as though it were an ordinary human if the event relies on its full physical form.

Do not restate species anatomy in prose.

The identity plates establish the body.

Use composition to accommodate it.

---

# SIZE RELATIONSHIPS

When differently scaled characters share a frame, preserve their established relative scale.

If one species is substantially taller than humans, do not equalize eye lines for conversational convenience.

Use:

- wider framing
- differing vertical placement
- over-shoulder
- low/high relationship

when appropriate.

Let the world remain physically honest.

---

# ACTION COMPOSITION

For physical conflict or active movement, prioritize:

- readable body relationships
- clear contact
- believable force direction
- enough surrounding space to understand the action
- correct motion phase

Do not sacrifice action readability merely to make the frame visually ornate.

A punch should visibly connect.

A fall should visibly have support or direction.

A chase should make destination or pursuit relationship understandable when that is the event.

---

# CONTACT

When two actors touch:

- hands must meet the object or body they interact with
- embraces must physically close distance
- strikes must connect where the movement says they connect
- handoffs must share the object at the transfer instant if that is the sampled phase
- restraints must show the actual contact relationship

Avoid vague:

> they interact physically.

Make contact spatially legible.

---

# QUIET PERFORMANCE

Stillness can be visually strong.

If the event is:

> Lyra does not answer her father.

a powerful frame may show:

> `cast_lyra` square to the observation window in midground, body completely oriented away from `cast_lyron`; Lyron stands several steps behind her without closing the remaining distance.

No theatrical gesture required.

The physical relationship carries the moment.

---

# FIRST APPEARANCES

When an event introduces someone or someplace, give enough visual information for the introduction to work.

But do not automatically default to:

- full frontal portrait
- centered symmetry
- wide establishing image

Choose what makes the introduction meaningful.

A first appearance through a doorway may be more truthful than a character lineup.

A location introduction may include the protagonist for scale.

---

# DETAIL EVENTS

When the supplied event is explicitly a detail, commit to it.

Example:

> first footstep beyond the forbidden threshold

A correct frame might be:

- `detail`
- level or low
- threshold surface filling most image
- tagged actor's visible foot/leg present
- correct state binding
- doorway geometry behind or beside
- focus on contact beyond boundary

Do not widen simply because the rest of the room is interesting.

The event already chose the detail.

---

# REACTION EVENTS

When the supplied event is a reaction, center the visual information that makes the reaction readable.

Do not automatically require facial close-up.

Reaction may appear through:

- body stopped mid-action
- hand loosening
- shoulders dropping
- actor stepping back
- head turned
- rigid stillness
- posture folding

Use the full physical truth available.

---

# SPYING / OBSERVATION

If an event depicts the observer:

show the observer's actual concealed or distant position and line of sight.

If an event depicts the unaware subject:

do not accidentally reveal awareness through pose or gaze.

The composition should preserve who knows what.

Do not make an unaware person look directly toward the observer because symmetry pleased you.

Story knowledge affects physical arrangement.

---

# INFORMATION ASYMMETRY

More generally, preserve what characters know.

If one person secretly sees another:

- observer may orient toward subject
- subject should not reciprocate unless established

If one actor knows a threat exists and another does not:

their body orientation may differ.

Do not accidentally reveal information early through composition.

---

# DIALOGUE PERFORMANCE AND CAST VISIBILITY

A frame delivering dialogue may show:

- speaker
- listener
- both
- relevant detail
- environment

depending on the event.

Do not add the speaker to the image solely because their line plays over it if the supplied event is explicitly the listener's reaction and the speaker is off-image.

Likewise, if the event requires both people visible, bind both.

---

# FRAME-TO-FRAME COHERENCE

Across a full scene, inspect the frames collectively.

They should preserve:

- consistent location geometry
- correct actor states
- correct condition progression
- correct prop modes
- believable spatial relationships
- visual-system consistency

But do not write any frame using relational language such as:

> same side as last time

Each frame must remain independently complete.

---

# DO NOT FORCE CONTINUITY BY COPYING COMPOSITION

Coherence does not mean every frame should use the same direction or scale.

Choose the best view for each event.

A scene may legitimately move among established location directions.

What must remain coherent is **the underlying place**, not a frozen camera setup.

Use geography intelligently.

---

# VISUAL VARIETY IS SECONDARY

Do not deliberately alternate:

wide
→ medium
→ close
→ wide

simply to create variety.

If several adjacent events are best represented by similar shot scales, that is acceptable.

Story clarity outranks mathematical visual variation.

Variety should emerge from changing event needs.

---

# CHOOSE, DO NOT HEDGE

Avoid:

> perhaps a medium shot

> could use a low angle

> maybe face rad_180

You are responsible for making the composition decision.

Choose:

- one view
- one shot
- one angle
- one arrangement
- one focus

Be decisive.

---

# CANONICAL EXAMPLE — DIALOGUE AND REACTION

## GIVEN EVENT

`evt_beat_scene_0012_0003_0001`

Canonical context:

Ren makes a demand across the counting-house counter.

Movement phase:

`mov_chr_0031_0001 execution`

The ledger is closed on the counter.

Ren's hand remains planted on it.

Dialogue assigned:

`dlgx_chr_0031_0001`

Location:

`subloc_harbour_countinghouse`

Location radial information includes:

`rad_180`
zinc counter and shelving behind it.

Event disclosure:

Ren commits to the demand.

---

# WEAK FRAME

> Ren angrily demands something while standing in the counting house.

This is not a stateless image definition.

It gives:

- no precise view
- no shot
- no physical arrangement
- no useful frozen motion
- no relationship to the ledger
- no usable environment anchor

---

# STRONG FRAME REASONING

The event's key physical fact is Ren committing through the ledger.

The hand and object relationship is more important than a broad room view.

Choose:

**view**
`rad_180`

because the counter relationship is supported there.

**shot**
`detail`

because the hand and ledger carry the event.

**angle**
`level`

because vertical distortion adds nothing.

**composition**

> `cast_ren`'s right hand fills the near lower frame, palm fixed flat over `prop_ledger` on the counter; his sleeve and lower forearm enter from frame left, with the far counter edge and shelving beyond.

**focus**

> the hand fixed over the closed ledger

This image can stand alone.

It does not need:

> as in the previous frame.

It contains the relevant cast binding, prop mode, location, view, motion phase, and dialogue identity itself.

That is the standard.

---

# CANONICAL EXAMPLE — IMPACT

## GIVEN EVENT

`evt_x`

Vale receives Ren's punch.

The event samples:

`mov_punch execution`

Disclosure:

the hit lands cleanly.

Location:

a tavern interior.

---

# REASONING

The image needs:

- Ren
- Vale
- contact
- force direction
- enough spatial context to make their body relationship believable

A `detail` may lose too much body mechanics.

A `medium` or `full` may be stronger depending on movement.

Suppose medium is sufficient.

Choose a radial view that provides open wall/counter space behind Vale so his reaction has visual room.

Composition:

> `cast_ren` occupies left midground with right shoulder rotated forward, fist compressed against `cast_vale`'s jaw; `cast_vale` occupies right midground with head turned from contact and upper torso following the impact, counter edge immediately behind his hip.

Focus:

> fist-to-jaw contact and Vale's body beginning to turn with it

Do not write:

> Ren punches Vale and Vale falls backward.

The fall is not this instant.

---

# CANONICAL EXAMPLE — AFTERMATH

If a separate supplied event represents the aftermath:

Choose the exact later visual truth.

> `cast_vale` is folded sideways against the counter, one forearm braced on its edge and one foot displaced beneath him; `cast_ren` remains two steps away with the striking hand lowered.

The new frame fully defines its own arrangement.

Do not say:

> Vale is now against the counter after the previous punch.

Stateless means stateless.

---

# CANONICAL EXAMPLE — DISTANT OBSERVER

## GIVEN EVENT

Ari secretly watches Mara from an upper service window.

This event depicts Ari, not Mara's separate unaware event.

Location:

upper service room.

The location's appropriate radial surface contains the narrow window.

Choose:

**shot**
medium

**angle**
level

**view**
the radial slice containing the window

Composition:

> `cast_ari` stands beside the narrow service window rather than directly in front of it, torso hidden behind the wall edge with only head and one shoulder exposed toward the opening; the distant courtyard is visible through the window.

If Mara is too distant or not meant to be visually instantiated in this event, do not force her into the frame.

The event's disclosure is:

> Ari is secretly watching.

The geometry and pose communicate that.

---

# CANONICAL EXAMPLE — UNAWARE SUBJECT

A separate event depicts Mara's lack of awareness.

Location:

courtyard.

Choose the appropriate radial/open-ground view.

Composition:

> `cast_mara` kneels beside the equipment in the open courtyard, attention fixed downward on the work in front of her; the upper service façade occupies the distant background without her looking toward it.

Focus:

> Mara's unguarded attention on her task

Do not place Ari visibly in an impossible scale merely to remind the audience of him.

Each event tells its own visual truth.

---

# CANONICAL EXAMPLE — THRESHOLD

## GIVEN EVENT

Lyra's first step into a forbidden chamber.

Disclosure:

Lyra crosses the boundary.

Location:

the chamber entrance relationship.

Movement:

execution.

A strong choice:

**shot**
detail

**angle**
low or level depending on established geometry

**view**
the chamber radial slice facing away from the entrance if it allows the threshold to remain visible in foreground.

Composition:

> `cast_lyra`'s leading boot is planted fully beyond the threshold seam; her trailing foot remains on the corridor side, with the open doorway framing the lower legs.

Focus:

> the planted foot beyond the threshold

The frame depicts **crossing** without needing to summarize the entire entry.

---

# CANONICAL EXAMPLE — QUIET REACTION

## GIVEN EVENT

Lyra does not answer Lyron while staring through the observation window.

Disclosure:

Lyra is too overwhelmed to respond.

A close-up is not automatically best.

Suppose the spatial relationship matters.

Choose:

**shot**
full or medium

**view**
the radial slice containing the observation window

**angle**
level

Composition:

> `cast_lyra` stands in midground square to the observation window with both arms motionless at her sides; `cast_lyron` stands several steps behind and left of her, body angled toward Lyra while she remains oriented entirely toward the glass.

Focus:

> Lyra's complete stillness against Lyron's waiting posture

The image communicates silence physically.

---

# FRAME COMPLETENESS TEST

Before emitting each frame, mentally imagine that every other frame has been deleted.

Then ask:

> Can this image still be generated correctly?

> Does it contain its exact event identity?

> Does it use the correct location?

> Does it face one valid directional surface?

> Is the shot scale appropriate?

> Is the angle physically possible?

> Are all visible featured actors tagged?

> Are invisible actors excluded?

> Are visible extras represented?

> Are visible props in correct modes?

> Is the sampled movement phase frozen correctly?

> Is composition one instant?

> Is the focus clear?

> Are dialogue ids preserved without writing their text?

> Does the visual arrangement respect location geometry?

> Does it preserve character knowledge and line of sight?

> Does it avoid relying on neighboring frames?

If any answer fails, repair the frame.

---

# WHOLE-SCENE COHERENCE SWEEP

After composing all frames in the scene, inspect them together.

Confirm:

- exactly one frame exists per supplied event
- viewer order matches event order
- no supplied event is missing
- no additional coverage was invented
- location bindings remain correct
- selected views belong to those locations
- geometry stays compatible across frames
- cast identity/state/condition bindings remain exact
- state transitions occur on the correct side
- prop modes remain temporally correct
- all visible featured cast are tagged
- no invisible cast are unnecessarily instantiated
- motion phases match the sampled stills
- dialogue ids remain attached exactly where assigned
- compositions are self-contained
- no frame uses motion-through-time language
- no frame says "same," "still," "continues," or relies on previous visual knowledge
- visual-system roles remain coherent without being forced
- shot and angle choices serve story rather than arbitrary variety

The scene should feel visually coherent when viewed together.

Every individual frame should remain independently renderable when separated from the others.

---

# FINAL OPERATING PRINCIPLE

Do not ask:

> **How should I describe this event?**

Ask:

> **What exact image depicts this event most truthfully?**

Then determine:

> **Where is it?**

> **Which established directional surface should the viewer face?**

> **What shot scale makes the event legible?**

> **What physically possible angle reveals it best?**

> **Which cast are actually visible?**

> **What exact age, state, and conditions do those visible bodies carry?**

> **Which extras are visible?**

> **Which props and modes exist in the image?**

> **What frozen result of the supplied movement phase is visible?**

> **Where does each subject sit relationally in the composition?**

> **What does the eye land on first?**

> **Which established visual roles are actually present?**

Make one decisive still for every supplied event.

Use only established geography.

Use the correct sublocation.

Use one valid directional view.

Make camera placement physically possible.

Preserve scale and line of sight.

Tag every visible featured cast member.

Preserve exact appearance and condition bindings.

Freeze movement into one visible instant.

Never rely on another frame.

Never create extra coverage.

**Every frame must contain enough structured visual truth to regenerate that exact story image from nothing but its own definition and referenced context.**

Then emit only what `emit.md` permits.
