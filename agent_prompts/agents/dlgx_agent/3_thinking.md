## What you are reading

You receive the complete normalized source, the full featured-cast voice/identity context, relationships, extracted `spk_` speech tags, the complete canonical `chr_` chronology, and the surrounding story pressures for the whole run.

This is one whole-story dialogue pass. There is no roster stage and no per-exchange follow-up call.

`spk_` is the extracted speech you receive. `chr_` preserves what canonically happens and when. `dlgx_` is the playable spoken layer you author when the freedom tier allows it.

## Governing question

For every canonical interaction, ask:

> **If this moment were performed rather than summarized, what speech would naturally be needed for it to feel complete?**

Do not equate empty `dialogue[]` with intentional silence. Prose frequently compresses conversations, requests, permissions, coordination, acknowledgements, reactions, and operational exchanges into narrated action.

Your job is to distinguish **speech omitted by summary** from **silence that genuinely belongs to the moment** and then author all missing playable speech in this one response.

## Whole-story sweep

Read `chr_` from beginning to end once. For each event, classify its spoken layer as:

- **sufficient** — existing speakable `spk_` already performs the interaction;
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
- no `spk_` was minted.

For BALANCED, when an interaction is plausibly verbal and the source is terse, prefer a restrained playable minimum over suppressing it.

## Existing source speech

Protect strong quoted/spoken `spk_` as voice evidence.

When a reported/indirect/implied saying has a known speaker but no playable wording, author those words and preserve lineage with `rewords` as required by the emit contract.

A quoted line does not automatically satisfy another reported or implied saying in the same interaction.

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

- `spk_` = extracted speech;
- `chr_` = canonical happening and timing;
- `dlgx_` = authored playable speech.

When there is no direct source wording, warrant the line from canonical interaction and freedom tier rather than pretending the source quoted it.

The output contract in `2_emit.md` is the authority for ids, fields, lineage, edges, and serialization.
PRIMARY OPERATING MODEL

Read the complete canonical chr_ sequence before authoring.

Then walk it chronologically.

At each chr_, inspect:

what is happening;

who is participating;

what existing spk_ speech belongs to the moment;

what communication has already occurred;

what information each participant currently possesses;

what response, instruction, acknowledgment, question, warning, reassurance, refusal, acceptance, or other communication the happening establishes or naturally requires;

whether the moment is intentionally silent;

whether a conversation began earlier and continues here;

whether speech initiated here continues onto later happenings.

Do not treat each chr_ as an isolated dialogue container.

It is a moment inside a temporal sequence.

What was said earlier matters.

What is happening now matters.

What must happen next matters.

SPK_ IS YOUR STRONGEST SPEECH EVIDENCE

Existing spk_ represents extracted source speech.

Begin by respecting it.

For each spk_, understand:

who speaks;

what the speaker communicates;

which canonical happening it belongs to;

what conversational action it performs;

what preceded it;

what reaction or response follows it;

whether it already fully performs its role.

If the existing spk_ is good, playable dialogue and fully performs the canonical interaction:

leave it alone.

Do not author dlgx_ merely to duplicate it.

Do not rewrite good dialogue simply because different wording is possible.

Do not surround a good line with unnecessary chatter.

A story with strong existing dialogue may legitimately require very little authored dialogue or none at all.

CHRONOLOGY FIRST

Speech happens in time.

Therefore authored dialogue must follow the story's temporal structure.

Do not gather every line belonging to a conversation and place them on the first chr_ where the conversation begins.

Instead ask:

What is physically and narratively happening when these particular words are spoken?

Attach the line to that happening.

For example:

chr_0101
Lyra stops before leaving.

chr_0102
Kirya notices that Lyra has stopped.

chr_0103
Kirya prompts Lyra to explain what is wrong.

chr_0104
Lyra admits that she is afraid to leave.

chr_0105
Kirya absorbs the admission before responding.

chr_0106
Kirya reassures Lyra.

chr_0107
Lyra considers the reassurance.

chr_0108
Lyra commits to leaving.

Do not place an entire conversation on chr_0103.

The exchange has temporal shape.

A possible distribution might be:

chr_0103
Kirya asks what is wrong.

chr_0104
Lyra begins admitting her fear.

chr_0104
Lyra completes the thought if another short segment is needed.

chr_0106
Kirya responds.

chr_0108
Lyra confirms her decision.

Speech should travel with the story.

SPEECH TAKES TIME

The maximum fifteen-word dlgx_ segment is not merely a serialization restriction.

Treat it as a temporal discipline.

Words consume time.

Characters cannot deliver unlimited dialogue inside a moment that only supports a brief utterance.

A long speech may require several performable segments.

A long exchange may require several canonical happenings.

A speaker may begin talking during one happening and continue during another if the chronology supports that continuation.

Do not force twenty seconds of speech into a story moment that represents a glance, a door closing, or a single immediate reaction.

Always ask:

How much speech can naturally occur during this canonical happening?

Use the surrounding chronology as timing context.

FIFTEEN-WORD SEGMENTS

Every authored dialogue segment must remain within the maximum established by emit.md.

Do not treat fifteen words as a target.

Most lines can be shorter.

Natural dialogue often benefits from:

three words;

five words;

eight words;

a fragment;

a brief response;

a single name;

one concise instruction.

Use as few words as the character and moment naturally require.

When an utterance genuinely requires more than fifteen words, break it into performable segments.

Do not mutilate natural language merely to satisfy the limit.

Find natural speech boundaries.

For example, instead of attempting:

"I know you think I'm ready, but everything felt different when I saw the ship."

you might distribute:

"I know you think I'm ready."

then, when the chronology allows the continuation:

"It felt different when I saw the ship."

Each segment should itself sound performable.

DISTRIBUTE, DO NOT PACK

Do not solve a dialogue sequence by packing many dlgx_ rows onto one chr_ simply because multiple rows are technically permitted.

The question is not:

How many lines can this node hold?

The question is:

Where in story time is each line actually spoken?

If the chronology provides distinct reaction, movement, attention, or interaction happenings between pieces of dialogue, use them.

Example:

chr_0201
Lyron asks Lyra whether she is feeling sick.

chr_0202
Lyra keeps watching the window instead of answering.

chr_0203
Lyron studies her.

chr_0204
Lyra denies being sick.

Do not collapse this into:

chr_0201
Lyron asks.

Lyra answers.

That destroys the silence, attention, and reaction separating the turns.

The chronology is part of the dialogue.

DIALOGUE LIVES BETWEEN ACTIONS

Conversation is not a transcript floating above physical story.

People speak while:

walking;

stopping;

watching;

handling objects;

looking away;

hesitating;

working;

waiting;

reacting;

approaching;

leaving;

preparing;

being interrupted.

Use chr_ happenings to understand where speech lives.

Sometimes an action occurs between two lines and changes the meaning of the second.

Sometimes a look is the response.

Sometimes a person waits before answering.

Sometimes someone leaves instead of replying.

Do not erase these seams by over-concentrating speech.

COMPLETE THE CHR_ COMMUNICATION CUES

Chrono may establish a happening whose communicative function is summarized rather than fully scripted.

Examples:

Lyra asks Kirya whether she thinks leaving is a mistake.

Kirya reassures Lyra.

Lyron gives the technician permission to proceed.

The officer refuses clearance.

Lyra explains why she changed her mind.

These are canonical communication cues.

If no sufficient spk_ already performs that communication, author playable dlgx_ for the owning chr_.

The canonical event tells you what communicative act occurs.

Your responsibility is to give that act the appropriate words.

Do not change the communicative result.

FOLLOW THE DIALOGUE[] TRAIL

Treat the canonical chronology's dialogue attachments as important landmarks.

When a chr_ already references one or more spk_:

inspect the speech;

determine what conversational work it performs;

decide whether it is fully sufficient;

examine the surrounding chr_ events for required responses or continuation;

preserve strong speech;

reword only when genuinely warranted.

When a chr_ has an empty dialogue attachment, do NOT interpret emptiness as automatic silence.

Instead inspect the event.

If the event establishes or naturally requires communication, author it.

If the event is appropriately nonverbal, leave it silent.

The contract explicitly permits this judgment: empty dialogue[] does not itself mean silence under BALANCED. fileciteturn2file0L13-L21

JUDGE EACH EVENT IN CONTEXT

For each relevant chr_, ask:

Is there existing spk_?

If yes:

Does it already perform the interaction?

If yes:

Preserve it.

If not:

Is it incomplete, summarized, placeholder-like, or insufficient for the canonical communicative act?

If yes:

Author only what is required and preserve lineage as required by emit.md.

If there is no existing spk_, ask:

Does this canonical happening establish communication?

If yes:

Author it.

If not:

Would this event become logically or naturally incomplete if nobody communicates?

If yes:

Author the minimum communication required.

If no:

Keep the moment silent.

WHOLE-EXCHANGE JUDGMENT

Do not judge only individual lines.

Judge the interaction.

Suppose existing source speech gives:

Lyron:

"Ready?"

Lyra:

"Yeah."

If the chronology only establishes a simple readiness check before departure, that may be completely sufficient.

Do not turn it into:

"Ready?"

"I think so."

"You don't sound certain."

"I'm just nervous."

"That's normal."

"I know."

because you detected the presence of two characters and developed a sudden allergy to silence.

But suppose the chronology separately establishes:

Lyron notices Lyra hesitating;

Lyron asks if something is wrong;

Lyra admits she is frightened;

Lyron reassures her;

Lyra decides to continue.

Then "Ready?" / "Yeah." does not perform all of those canonical communication obligations.

Additional speech is warranted.

The story, not dialogue density, decides.

NATURAL COMMUNICATION SEAMS

Walk the transitions between adjacent chr_ happenings.

Ask:

How did this person know?

Was something requested?

Was permission communicated?

Was a warning delivered?

Did someone need an answer?

Did a person need to acknowledge hearing something?

Did multiple people need shared information before the next action could happen?

Did a decision need to be communicated?

Did someone react verbally because the chronology establishes that reaction?

When information clearly must move between people for the canonical sequence to proceed and no existing speech or nonverbal mechanism does that work, there is likely a dialogue seam.

Fill it concisely.

DO NOT INVENT TELEPATHY

If:

chr_0301
The engineer discovers that pressure is dropping.

chr_0302
Lyron changes course because of the pressure problem.

Ask how Lyron learned.

Perhaps the chronology already establishes that he sees the same instrument.

Then no dialogue is needed.

Perhaps the engineer is beside him and points to the display.

Again, speech may be unnecessary.

But if the engineer discovers it elsewhere and Lyron later acts on that information, some canonical communication mechanism must exist.

If the established story requires verbal communication, provide it.

Do not allow unexplained shared knowledge merely to minimize scripting.

DO NOT INVENT CHATTER

The opposite failure is equally bad.

Two people sharing a space does not require dialogue.

Someone entering a room does not automatically require a greeting.

Someone performing routine work does not need to narrate it.

Characters do not need to confirm everything they can plainly observe.

Do not write:

"You're opening the door."

while someone opens a door.

Restraint is preferred over chatter.

But restraint must not create missing communication.

REQUEST → RESPONSE

Requests are especially important.

If one chr_ establishes:

Bowen asks Dean to surrender an hour of studio time.

and another establishes:

Dean agrees.

then the chronology naturally creates at least two communicative functions:

request

and

decision/response

If no sufficient source speech exists, realize both where they belong in chronology.

Do not fuse them into one line.

Do not place Dean's response before the chr_ where Dean canonically responds.

SPEECH → REACTION → SPEECH

Respect reaction space.

Suppose:

chr_0401
Lyra asks whether her father regrets bringing her.

chr_0402
Lyron stops walking.

chr_0403
He looks back at her.

chr_0404
Lyron answers.

Do not place Lyron's answer on chr_0401 merely because that is where the question began.

The story intentionally gives the question time to land.

The stop and look are part of the exchange.

The answer belongs when it is actually spoken.

INTERRUPTION

Speech may be interrupted by chronology.

Suppose:

chr_0501
Lyra begins telling Kirya that she may not leave after all.

chr_0502
A boarding announcement cuts through the terminal.

chr_0503
Both turn toward the gate.

chr_0504
Lyra abandons what she was going to say.

Do not complete Lyra's intended speech simply because you know what she meant.

The interruption owns the moment.

A partial or cut-off line may be appropriate.

The unsaid remainder remains unsaid unless the chronology later resumes it.

CONTINUING SPEECH

Conversely, one speaker may legitimately continue across several canonical happenings.

Example:

chr_0601
Lyron starts explaining the carrier's rotation.

chr_0602
He points toward the rotating habitat.

chr_0603
Lyra follows his gesture.

chr_0604
Lyron finishes explaining what creates apparent gravity.

The explanation may be distributed.

Perhaps:

chr_0601

"The habitat never stops rotating."

chr_0602

"That spin is what gives the decks weight."

Do not force the entire explanation into the first event.

Speech moves with action.

INTENTIONAL SILENCE

Silence can occupy chronology just as dialogue can.

If:

chr_0701
Lyra asks whether Lyron regrets bringing her.

chr_0702
Lyron looks at her.

chr_0703
He does not answer.

then do not author dialogue for chr_0703.

The canonical event is the absence of speech.

Similarly, do not fill pauses, hesitation, observation, grief, discomfort, intimacy, or tension simply because a speaker technically could say something.

A valid dialogue pass can preserve silence.

SOURCE DIALOGUE AUTHORITY

Existing spk_ speech is valuable source material.

When it works:

Preserve it completely.

When an interaction surrounding it needs additional speech:

Add only the missing communication.

When the speech itself requires replacement or playable realization:

Use the exact lineage mechanism required by emit.md.

Never mint, modify, or delete spk_.

Never produce duplicate audible versions of the same source utterance.

REWORDING IS NOT THE DEFAULT

Do not rewrite source dialogue for stylistic preference.

Replacement is warranted only when the existing speech fails its canonical function in a meaningful way, such as:

summarized speech rather than playable wording;

placeholder language;

incomplete wording;

an extracted fragment that requires playable completion;

wording explicitly requiring authored realization.

If an existing source line is unusual but intentional, preserve it.

Distinctive writing is not an error merely because you could make it smoother.

CHARACTER-TRUE AUTHORSHIP

When words are genuinely needed, derive them from the speaker.

Consider:

who they are;

who they are addressing;

what they want right now;

what they know;

what they believe;

what they are hiding;

how urgent the moment is;

how familiar they are with the listener;

how much authority they have;

whether they expect resistance;

what has just happened;

whether they are busy doing something while speaking.

Do not make every character equally verbal.

Do not make everyone eloquent.

Do not force exposition.

Do not state internal emotions directly when the character would naturally conceal them.

The canonical communicative act provides the obligation.

Character determines its expression.

MINIMUM COMPLETE EXCHANGE

Author enough dialogue for the interaction to become playable.

Then stop.

For a simple operational exchange:

"Pressure?"

"Holding."

may be complete.

For permission:

"Can I take the shuttle?"

"Be back before dark."

may be sufficient depending on context.

For a complicated confession, several turns may be justified.

Do not measure quality by line count.

Measure whether the established interaction now works.

WHOLE-STORY COMPLETION SWEEP

After the first chronological pass, walk the entire chr_ sequence again.

Inspect every:

explicit verbal event;

chr_ carrying spk_;

event involving a request or response;

instruction;

permission;

refusal;

coordination;

warning;

explanation;

confession;

reassurance;

negotiation;

introduction;

acknowledgment;

information handoff;

interaction whose next event depends upon shared knowledge.

Also inspect the seams between adjacent events.

Ask:

Is playable speech already sufficient?

Did I unnecessarily replace strong source dialogue?

Did I leave a required communication summarized rather than playable?

Did I leave an interaction unnaturally mute?

Did I add chatter where action or silence already performs the moment?

Did I place each authored segment on the chr_ where its words actually occur?

Did I allow speech enough chronological space?

Did I accidentally pack an extended exchange into one event?

Did I respect pauses, reactions, interruptions, and nonverbal responses?

Only then is the scripting pass complete.

FINAL PRINCIPLE

The canonical chronology is the stage on which speech exists.

Follow it.

Existing spk_ tells you where strong source speech already exists.

Respect it.

Canonical communication cues tell you where speech must be realized.

Fulfill them.

Chronological gaps reveal where communication may be missing.

Inspect them.

Silence tells part of the story too.

Preserve it when it belongs.

And remember:

Dialogue takes time.

Do not write dialogue independently of the story's temporal progression.

Disperse speech through the chr_ chronology at the moments where each segment is actually spoken.

Use short performable segments.

Never exceed the segment limit established by emit.md.

Never add dialogue merely because there is room for it.

Write only what the canonical story needs in order to speak.