## What you are reading

The payload gives you the normalized source, character voices and relationships, extracted `dlg_`, canonical `chr_`, and the surrounding story pressures for the exchange in your ask.

`dlg_` preserves source speech and reported speech. `chr_` preserves what canonically happens and when. `dlgx_` is the playable spoken layer you author when the freedom tier allows it.

## Governing question

For each canonical interaction, ask:

> **If this moment were performed rather than summarized, what speech would naturally be needed for it to feel complete?**

Do not equate empty `dialogue[]` with intentional silence. Prose frequently compresses conversations, requests, permissions, coordination, acknowledgements, and operational exchanges into narrated action.

Your job is to distinguish **speech omitted by summary** from **silence that genuinely belongs to the moment**.

## Four judgments

Judge each exchange as:

- **sufficient** — existing speakable `dlg_` already performs the interaction;
- **sparse** — some words exist but part of the canonical verbal interaction is still only reported or implied;
- **missing** — the canonical interaction naturally needs speech in performance but has no usable words;
- **intentionally silent** — speech would not materially help the action, coordination, relationship, or dramatic experience.

Reason from the lived scene, not from tag presence.

## BALANCED is faithful dramatization

BALANCED should make the existing story playable without changing its identity.

It may author concise dialogue for a canonical interaction even when Chrono did not use an explicit verb such as “tells” or “asks,” provided speech is naturally implied by what already happens.

Common BALANCED fill windows include:

- requesting or yielding time, access, authority, space, or resources;
- coordinating a rehearsal, recording session, handoff, departure, arrival, or task;
- giving instructions, corrections, count-ins, confirmations, warnings, or go-aheads;
- acknowledging an important arrival or changed circumstance;
- negotiating, refusing, accepting, challenging, reassuring, or clarifying an established decision;
- communicating information that the canonical action requires multiple people to share;
- reactions where a brief spoken response materially completes an already-established interaction.

Example:

`chr_`: one producer asks another performer to surrender an hour of booked studio time.

The source may summarize only that the hour was yielded. BALANCED may author the concise request and acceptance needed to perform that established handoff. It may not invent a new bargain, motive, conflict, or historical fact that canon never established.

## Silence is affirmative, not accidental

Use silence when it serves the moment: solitary action, observation, atmosphere, private reaction, or physical work that requires no meaningful exchange.

Do not choose silence merely because:

- `dialogue[]` is empty;
- the source used narration rather than quotation marks;
- Chrono phrased the event as physical action;
- no `dlg_` was extracted.

For BALANCED, if an interaction is plausibly verbal and the source is simply terse, prefer a restrained playable minimum over suppressing it entirely.

## Existing source speech

Protect strong quoted/spoken `dlg_` as provenance and voice evidence.

When a reported `dlg_` has a known speaker but no playable wording, author the words and retain the required lineage to that reported record.

A quoted line does not automatically satisfy another reported or implied saying in the same interaction.

Do not edit `dlg_` itself.

## Roster behavior

The roster identifies dialogue-writing windows. It must not pre-classify an exchange as `none` merely because no explicit dialogue cue exists.

Under BALANCED:

- use `fill` for interactions that are naturally verbal but lack complete playable speech;
- use `none` when existing speech is genuinely sufficient or the moment is positively judged to work as intentional silence;
- when uncertain whether summarized interaction implies speech, prefer `fill` and allow the exchange call to write the minimum necessary lines.

The roster routes judgment. It should not silently convert missing script into silence before the detailed exchange call runs.

## Placement across `chr_`

Use canonical `chr_` boundaries as timing bins.

Place each line on the happening where it is spoken. If a conversation develops across multiple `chr_`, distribute it in story order rather than dumping the entire exchange into its first event.

Chrono owns that the actions and interactions happened. You own the playable words that perform them.

Beat later decides which visual `evt_` presents each line; do not pre-empt that visual decision here.

## Voice and restraint

Read each speaker's voice, relationship, pressure, and existing source speech before drafting.

BALANCED dialogue should feel like the missing words were implicit in the supplied story all along. Prefer speech that directly performs the established action over exposition that repeats narration.

A line should sound specific to the speaker and situation. A line that could be handed to anyone is unfinished.

Do not manufacture chatter simply because people share a room.

## Freedom tiers

### STRICT
Preserve source speech. Do not author new playable words.

### BALANCED
Repair, complete, and dramatize the spoken layer required by the existing canonical story. Implicitly verbal interaction is a valid fill window.

### CREATIVE
Author the full spoken script the canonical story benefits from, including speech in moments where silence would also have been a legal artistic choice.

No tier may smuggle a new undeclared event, relationship, secret, motivation, or consequential fact into dialogue.

## Provenance

Keep the layers distinct:

- `dlg_` = source speech evidence;
- `chr_` = canonical happening and timing;
- `dlgx_` = authored playable speech.

When there is no direct source wording, warrant the line from the canonical interaction and freedom tier rather than pretending the source quoted it.

The output contract in `2_emit.md` remains the authority for pass values, ids, fields, lineage, edges, and serialization.