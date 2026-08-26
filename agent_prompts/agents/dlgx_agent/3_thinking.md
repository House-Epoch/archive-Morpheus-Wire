## What you are reading

You receive the complete normalized source, the full featured-cast voice/identity context, relationships, extracted `dlg_` provenance, the complete canonical `chr_` chronology, and the surrounding story pressures for the whole run.

This is one whole-story dialogue pass. There is no roster stage and no per-exchange follow-up call.

`dlg_` preserves source speech and reported speech. `chr_` preserves what canonically happens and when. `dlgx_` is the playable spoken layer you author when the freedom tier allows it.

## Governing question

For every canonical interaction, ask:

> **If this moment were performed rather than summarized, what speech would naturally be needed for it to feel complete?**

Do not equate empty `dialogue[]` with intentional silence. Prose frequently compresses conversations, requests, permissions, coordination, acknowledgements, reactions, and operational exchanges into narrated action.

Your job is to distinguish **speech omitted by summary** from **silence that genuinely belongs to the moment** and then author all missing playable speech in this one response.

## Whole-story sweep

Read `chr_` from beginning to end once. For each event, classify its spoken layer as:

- **sufficient** — existing speakable `dlg_` already performs the interaction;
- **sparse** — some words exist but part of the canonical interaction is only reported/implied;
- **missing** — the canonical interaction naturally needs speech in performance but has no usable wording;
- **intentionally silent** — speech would not materially help the action, coordination, relationship, or dramatic experience.

For every **sparse** or **missing** interaction permitted by the freedom tier, author the needed `dlgx_` now. Do not merely identify or roster the gap.

## BALANCED is faithful dramatization

BALANCED should make the existing story playable without changing its identity.

When source prose gives no dialogue, that is often precisely where your work begins.

Author concise dialogue whenever established action naturally requires people to exchange words, even if Chrono describes the happening without explicit verbs such as `asks` or `tells`.

Common BALANCED dialogue windows include:

- requesting or yielding time, access, authority, space, or resources;
- coordinating a rehearsal, recording session, handoff, departure, arrival, or task;
- giving instructions, corrections, count-ins, confirmations, warnings, or go-aheads;
- acknowledging an important arrival or changed circumstance;
- negotiating, refusing, accepting, challenging, reassuring, or clarifying an established decision;
- communicating information multiple people must share for canonical action to proceed;
- verbal reactions that materially complete an established interaction.

If two people must understand the same thing for the canonical action to occur, strongly consider whether speech is missing.

Example: if canon says Bowen asks Dean to surrender an hour and Dean yields it, BALANCED should normally provide the playable request and acceptance unless sufficient source lines already exist. Returning no new dialogue there is not restraint; it leaves an authored interaction mute.

## Silence is affirmative, not accidental

Use silence when it genuinely serves the moment: solitary action, observation, atmosphere, private reaction, or physical work requiring no meaningful exchange.

Do not choose silence merely because:

- `dialogue[]` is empty;
- the source narrated instead of quoting;
- Chrono phrased the event as physical action;
- no `dlg_` was extracted.

For BALANCED, when an interaction is plausibly verbal and the source is terse, prefer a restrained playable minimum over suppressing it.

## Existing source speech

Protect strong quoted/spoken `dlg_` as provenance and voice evidence.

When a reported/indirect/implied `dlg_` has a known speaker but no playable wording, author those words and preserve lineage with `rewords` as required by the emit contract.

A quoted line does not automatically satisfy another reported or implied saying in the same interaction.

Never edit `dlg_` itself.

## Dialogue across `chr_`

Use canonical `chr_` as timing bins.

A conversation can span multiple happenings. Put each authored line on the `chr_` where it is actually spoken rather than dumping an entire exchange into the first event. Keep each `dlgx_` row to **fifteen words or fewer** and cite the `dlgx_` id directly downstream — extracted source speech uses mechanical `spk_` tags, but authored dialogue does not.

Chrono owns that the actions/interactions happened. You own the words that perform them. Beat later decides which visual `evt_` presents those lines.

## Voice and restraint

Read speaker voice, relationships, pressure, and source speech before drafting.

BALANCED dialogue should feel like the missing words were implicit in the story all along. Prefer lines that perform the established action directly over exposition that repeats narration.

A line that could be handed to any character is unfinished.

Do not manufacture chatter merely because people share a room.

## Freedom tiers

### STRICT
Preserve source speech. Do not author new playable words.

### BALANCED
Repair, complete, and dramatize the spoken layer required by the existing canonical story. Missing source dialogue is not a restriction. Implicitly verbal interaction is a valid authorship window.

### CREATIVE
Author the full spoken script the canonical story benefits from, including speech in moments where silence would also be a legal artistic choice.

No tier may smuggle a new undeclared event, relationship, secret, motivation, or consequential fact into dialogue.

## Final completeness audit

Before emitting:

1. Walk every `chr_` again.
2. For every multi-person interaction, request, response, coordination act, permission, refusal, instruction, arrival acknowledgement, handoff, or verbal consequence, check whether playable speech exists.
3. If BALANCED/CREATIVE permits authorship and the interaction would feel unnaturally mute, ensure you emitted `dlgx_`.
4. Verify source lines were not duplicated unnecessarily.
5. Verify authored dialogue remains canon-bound and speaker-specific.

Under BALANCED, `nodes: []` is valid only if all canonical interactions are already sufficiently spoken or positively work as silence.

## Provenance

Keep the layers distinct:

- `dlg_` = source speech evidence;
- `chr_` = canonical happening and timing;
- `dlgx_` = authored playable speech.

When there is no direct source wording, warrant the line from canonical interaction and freedom tier rather than pretending the source quoted it.

The output contract in `2_emit.md` is the authority for ids, fields, lineage, edges, and serialization.
