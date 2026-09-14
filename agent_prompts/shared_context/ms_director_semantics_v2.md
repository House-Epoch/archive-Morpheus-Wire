Director semantics: storyatom.director_semantics/v2. Emit only the supplied new
schema. Never upgrade an existing object or existing authored clock. Story Atom
owns chronology, dialogue text/order/timing, required action ordering, temporal
dependencies and narrative start/end requirements.

The clip planner authors duration_authority explicitly. Use fixed for any existing
authored clock or required exact duration: fixed_ms = minimum_ms = maximum_ms.
Otherwise Story Atom may delegate production pacing with mode director_selectable,
fixed_ms null, and a finite minimum_ms/maximum_ms envelope grounded in the story.
locked_dialogue_ms must cover the latest endpoint of all locked spoken timing.
An envelope cannot contradict required action duration or another event boundary.
Do not enlarge an envelope merely to accommodate a provider. Return blocked with
DURATION_AUTHORITY_CONFLICT when narrative timing is inconsistent.

The performance owner copies the accepted planner envelope exactly. Existing
dialogue timing remains unchanged. Newly untimed speech may be timed inside the
copied target_duration_ms; do not raise locked_dialogue_ms to match new endpoints.
Do not lock /base_design/target_duration_ms when mode is director_selectable.
Every new ClipIntent retains explicit finite allowed_changes. Include
target_duration_ms only for director_selectable timing and only when the supplied
editing policy permits it; exclude it for fixed timing. Do not expand other
creative permissions. The baseline duration must also be legal.

Duration delegated to Video Director is production pacing, not narrative authority.
The Director must receive this exact authority and choose target_duration_ms plus
a nonempty duration_reason when delegated. Its choice considers authorized action
complexity, locked dialogue, physical performance, emotional pacing, camera motion
and required start/end transition. Prefer the shortest clear unhurried realization.
Do not add beats, move dialogue, reorder actions, merge events or delay a later event.
An action that cannot fit requires an authorized source-owner split/replan, not a
silent duration change. The consumer selects provider-supported duration separately
inside the same envelope; it must capability-block before payment if none is legal.

Frame and video intents declare semantic negative_constraints. These are mandatory
provider-independent prohibitions. Directors must retain them. ReferenceBindingV2
may additionally specify preserve, allow_change and exclude_inheritance only where
meaningful. Select references deliberately; do not send every available image.
All such semantics remain bounded by narrative, identity and visual locks.
Observed generated-media facts remain Morpheus-owned evidence, never Story Atom
authorship or a reason to invent new narrative facts.
