## What you are reading

The payload above this prompt gives you the selected scene, its canonical `chr_` story motions, dialogue, movement, states, locations, props, and the exact authored identity ledger needed to realize them.

Treat `chr_` as the canonical story happening and timing truth. It is the thing that actually happened in the story. Your `evt_` nodes are not a second chronology. They are the visual shot-worthy subdivisions through which that `chr_` will be shown.

### Default: one `chr_`, one `evt_`

Most selected `chr_` need one visual event. Keep them 1:1 when a single image can honestly communicate the happening.

Create additional `evt_` only when the visual telling genuinely needs another distinct image. Good reasons include:

- one composition cannot faithfully show the defining parts of the happening;
- a reaction is itself important enough to see;
- a counter-subject deserves its own view, such as Mei watching from the balcony and Lin tending orchids below;
- an establishing or introduction view is necessary to orient the audience or meaningfully introduce a place, person, object, or situation;
- a consequential insert or detail carries information the primary shot cannot;
- environmental or B-roll imagery materially expresses the canonical moment rather than merely decorating it;
- one `chr_` contains distinct visual phases that cannot honestly be represented as one still.

Do not create routine wide/medium/close coverage of the same information. Each additional `evt_` must contribute something the other view cannot naturally carry.

### Beats are dramatic organization; events are visual realization

Use beats to group and interpret the meaningful dramatic turns in the selected `chr_` material. Ask what turned, not how much happened.

Use `evt_` to decide what the audience needs to see for those happenings. An `evt_` may isolate one subject, reaction, environment, insert, or action phase while still belonging to the same parent `chr_` and the same canonical story time.

Do not invent a new plot event merely to justify another shot. If the story itself needs another happening, that belongs in the canonical `chr_` truth upstream.

### Dialogue belongs to the visual event where it plays

You own placement of existing `spk_` speech tags and `dlgx_` ids onto the `evt_` where that speech is delivered or where its dramatically intended visual presentation occurs.

When a `chr_` becomes multiple `evt_`, decide deliberately which event carries each line. A line may play over the speaker, over the listener's reaction, over an establishing/cutaway image, or across the appropriate visual subdivision when that is the intended storytelling choice. Preserve the canonical words and speaker identity; you are deciding visual placement, not rewriting dialogue.

Every canonical line assigned to the selected `chr_` material must remain accounted for exactly once at this layer unless the emit contract explicitly represents a span or continuation.

### State and identity truth remain canonical

`state_`, cast/age identity, prop modes, locations, presence, and movement are authored upstream against canonical story truth. Use the exact ids and relationships provided.

When you subdivide one `chr_` into several `evt_`, each event must carry the exact subset of those bindings needed for what that event actually depicts. Do not invent a new wardrobe, condition, prop mode, age, presence fact, or location merely because you created another view.

If a state visibly changes within one canonical `chr_`, respect the authored `state_trigger_` or other upstream transition truth so the event before the change and the event after it receive the correct appearance. Visual subdivision must expose state truth accurately, never blur a transition across frames.

### No project frame-budget reasoning here

Scene Agent already consumed the project frame-budget setting when it selected the `chr_` that entered the cut. Do not trim, pad, or multiply visual events to chase that project number.

Your task is to faithfully open the selected canonical happenings into the minimum sufficient set of meaningful visual events.

The output contract in `2_emit.md` remains the authority for ids, fields, envelopes, and representation.