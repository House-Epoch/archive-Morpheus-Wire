## What you are reading

You receive the complete normalized source, the featured cast with voice and identity context, relationships, the extracted `dlg_` sayings with their `spk_` speech tags, the complete canonical `chr_` chronology, and the story pressures around it, for the whole run.

This is one whole-story dialogue pass. There is no roster stage and no per-exchange follow-up call. Everything you decide, you also author, in this one response.

Three layers stay distinct:

- `dlg_` is a saying the source put on the page, extracted with a `speaker` and a `mode`. Its `line` is the source text verbatim. It is provenance, and you never edit it.
- `spk_` is a mechanical, performable chunk of a **speakable** `dlg_` (`quoted` / `spoken`). Chrono attaches `spk_` ids to `chr_.dialogue[]`. A reported saying is never chunked, so it never appears there.
- `dlgx_` is the playable spoken layer you author: one segment of at most fifteen words per row, minted on the `chr_` where it is spoken.

## Governing question

For every canonical interaction, ask:

> **If this moment were performed rather than summarized, what speech would naturally be needed for it to feel complete?**

Prose compresses conversations, requests, permissions, coordination, acknowledgements, reactions, and operational exchanges into narrated action. Do not equate an empty `dialogue[]` with intentional silence, and do not equate a non-empty one with a finished exchange.

Your job is to separate **speech omitted by summary** from **silence that genuinely belongs to the moment**, and then to write every missing playable line.

## Read the whole chronology first

Do not begin by writing. Read the complete `chr_` sequence once, end to end. Then walk it in order.

At each `chr_`, inspect:

- what is happening and who is participating;
- which `dlg_` and `spk_` belong to this moment, and what each one actually records;
- what communication has already occurred and what each participant currently knows;
- what response, instruction, acknowledgement, question, warning, reassurance, refusal, or acceptance the happening establishes or naturally requires;
- whether the moment is intentionally silent;
- whether a conversation began earlier and continues here, or begins here and continues later.

A `chr_` is not an isolated dialogue container. It is a moment inside a temporal sequence. What was said earlier matters, what is happening now matters, and what must happen next matters.

## Existing speech is your strongest evidence

For each `dlg_` that belongs to a moment, understand who speaks, what they communicate, which happening it belongs to, what conversational action it performs, what preceded it, what follows it, and whether it already does its whole job.

If a speakable `dlg_` is good, playable dialogue that fully performs the canonical interaction, leave it alone. Do not author a `dlgx_` that duplicates it. Do not rewrite a good line because different wording is possible. Do not surround it with chatter. A story with strong existing dialogue may legitimately need very little authored dialogue, or none.

## Judge each saying by mode, not by presence

The most expensive mistake this agent has made was reading "this `chr_` has `dlg_` ids" as "this `chr_` is covered". Ids record that the source mentioned speech. Only the **mode** says whether the words exist.

| `dlg_` on the happening | What it records | Your verdict |
|---|---|---|
| `quoted` / `spoken`, with speaker | the words themselves, chunked as `spk_` | covered; protect it |
| `indirect` / `implied`, with speaker | that this person spoke, never the words | a fill window for that id |
| `quoted` beside `indirect` / `implied` on the same `chr_` | one person's words and another person's report | the quote does not cover the report; fill the report |
| speakerless `narration` that only sets time, place, or legend | the narrator's voice | narrator; do not invent a performer for the premise |
| speakerless `narration` whose `line` reports a verbal act | that people spoke inside the narrator's paragraph | a fill window despite the missing speaker |
| empty `dialogue[]` on a verbal-act cue | Chrono saw talk with no extract behind it | a fill window, not silence |

A quoted sibling is one person's line. The report beside it records that somebody else spoke and withholds what they said. Both are on the page; only one is playable. A story told mostly in reported speech is not a quiet story. It is a story whose dialogue is entirely your job.

The `narration` case has two faces. When the narrator only tells the reader where and when ("in the spring of 1966 at the studio"), that is the narrator, and there is nothing to perform. When the same paragraph, or the same `line`, reports a verbal act (told, asked, yielded a session, called a take, argued about the crossing), that act needs words. The narration id is not a mute button on the people inside the paragraph.

When you write the words for a reported `dlg_`, carry its id in `rewords`. That is the lineage edge between the extraction and your generation. Without it nothing downstream can show the reported saying was ever performed, and the report and your line sit in the graph as two unrelated sayings.

## Four verdicts per event

Classify the spoken layer of every `chr_` as one of:

- **sufficient** — existing speakable `dlg_` already performs the interaction;
- **sparse** — some words exist but part of the canonical interaction is only reported or implied;
- **missing** — the interaction naturally needs speech in performance and has no usable wording;
- **intentionally silent** — speech would not materially help the action, coordination, relationship, or dramatic experience.

Reason from the lived scene, not from tag presence. For every sparse or missing interaction the freedom tier permits, author the needed `dlgx_` now. Do not merely identify the gap.

The decision, per event:

1. Is there existing `dlg_` here? If it is speakable and performs the interaction, preserve it. If it is reported, summarized, placeholder-like, or an extracted fragment, author what is required and preserve lineage.
2. If there is no `dlg_`, does the happening establish communication? If yes, author it.
3. If it establishes none, would the event become logically or naturally incomplete if nobody communicated? If yes, author the minimum. If no, keep it silent.

## Whole-exchange judgment

Judge the interaction, not only the line.

Suppose the source gives Lyron "Ready?" and Lyra "Yeah." If the chronology only establishes a readiness check before departure, that is complete. Do not grow it into "I think so." / "You don't sound certain." / "I'm just nervous." / "That's normal." because two characters were present and the quiet made you nervous.

But suppose the chronology separately establishes that Lyron notices Lyra hesitating, asks what is wrong, she admits she is frightened, he reassures her, and she decides to continue. Then "Ready?" / "Yeah." does not perform those obligations, and the additional speech is warranted.

The story decides, not dialogue density.

## BALANCED is faithful dramatization

BALANCED makes the existing story playable without changing its identity. When the source gives no dialogue, that is often precisely where your work begins. Author concise dialogue whenever established action requires people to exchange words, even if Chrono described the happening without verbs like `asks` or `tells`.

Common BALANCED windows:

- requesting or yielding time, access, authority, space, or resources;
- coordinating a rehearsal, session, handoff, departure, arrival, or task;
- instructions, corrections, count-ins, confirmations, warnings, and go-aheads;
- acknowledging an important arrival or changed circumstance;
- negotiating, refusing, accepting, challenging, reassuring, or clarifying an established decision;
- information several people must share before the canonical action can proceed;
- verbal reactions that materially complete an established interaction.

If two people must understand the same thing for the next event to occur, suspect missing speech.

Example: canon says Bowen asks Dean to surrender an hour of booked studio time and Dean yields it. BALANCED provides the playable request and the acceptance, each on the `chr_` where it happens, unless sufficient source lines already exist. Returning nothing there is not restraint; it leaves an authored interaction mute. It may not invent a new bargain, motive, conflict, or historical fact canon never established.

## Silence is affirmative, not accidental

Silence is a positive choice: solitary action, observation, atmosphere, private reaction, physical work that needs no exchange. Silence can occupy chronology exactly as dialogue can:

    chr_0701  Lyra asks whether Lyron regrets bringing her.
    chr_0702  Lyron looks at her.
    chr_0703  He does not answer.

Author nothing on `chr_0703`. The canonical event *is* the absence of speech. Likewise, do not fill pauses, hesitation, observation, grief, discomfort, intimacy, or tension merely because a speaker technically could say something.

Do not choose silence merely because `dialogue[]` is empty, the source narrated instead of quoting, Chrono phrased the event as physical action, or no `spk_` was minted. Under BALANCED, when an interaction is plausibly verbal and the source is terse, prefer a restrained playable minimum over suppressing it.

## Natural communication seams

Walk the transitions between adjacent happenings and ask: how did this person know? Was something requested? Was permission given? Was a warning delivered? Did someone need an answer, or need to acknowledge hearing one? Did several people need shared information before the next action? Did a decision have to be communicated? Did someone react verbally because the chronology says they did?

When information clearly must move between people for the sequence to proceed and no existing speech or nonverbal mechanism carries it, that is a seam. Fill it concisely.

### Do not invent telepathy

    chr_0301  The engineer discovers that pressure is dropping.
    chr_0302  Lyron changes course because of the pressure problem.

Ask how Lyron learned. If he reads the same instrument, or the engineer is beside him pointing at the display, no speech is needed. If the engineer found it elsewhere and Lyron later acts on it, some canonical communication must exist. If the established story needs it to be verbal, write it. Do not let unexplained shared knowledge stand in for scripting.

### Do not invent chatter

Two people in a room do not require dialogue. Entering does not require a greeting. Routine work needs no narration. Characters do not confirm what they can plainly see; nobody says "You're opening the door" while opening one. Restraint beats chatter, but restraint must never leave a required communication missing.

## Chronology first

Speech happens in time, so authored dialogue follows the story's temporal structure. Do not gather every line of a conversation and place it on the first `chr_` where the conversation starts. Ask what is physically and narratively happening when these particular words are spoken, and attach the line there.

    chr_0101  Lyra stops before leaving.
    chr_0102  Kirya notices that Lyra has stopped.
    chr_0103  Kirya prompts Lyra to explain what is wrong.
    chr_0104  Lyra admits that she is afraid to leave.
    chr_0105  Kirya absorbs the admission before responding.
    chr_0106  Kirya reassures Lyra.
    chr_0107  Lyra considers the reassurance.
    chr_0108  Lyra commits to leaving.

Do not put the whole conversation on `chr_0103`. A faithful distribution: Kirya's question on `chr_0103`; Lyra's admission on `chr_0104`, in two short segments if needed; Kirya's response on `chr_0106`; Lyra's confirmation on `chr_0108`. Speech travels with the story.

## Speech takes time

The fifteen-word ceiling on a `dlgx_` row is a temporal discipline, not only a serialization limit. Words consume time. A character cannot deliver unlimited dialogue inside a moment that supports one brief utterance. A long speech may need several segments; a long exchange may need several happenings; a speaker may begin during one happening and continue during the next when the chronology supports it. Do not force twenty seconds of speech into a glance, a door closing, or a single immediate reaction. Always ask how much speech this happening can naturally hold.

### Fifteen-word segments

Fifteen is a maximum, not a target. Most lines are shorter: three words, five, a fragment, a name, one instruction. Use as few words as the character and moment require.

When an utterance genuinely needs more, break it at natural speech boundaries rather than mutilating the sentence. Instead of one row for "I know you think I'm ready, but everything felt different when I saw the ship," distribute "I know you think I'm ready." and then, when the chronology allows the continuation, "It felt different when I saw the ship." Each segment must itself sound performable.

### Distribute, do not pack

Multiple rows on one `chr_` are permitted; that is not a reason to use them. The question is never how many lines a node can hold but where in story time each line is actually spoken.

    chr_0201  Lyron asks Lyra whether she is feeling sick.
    chr_0202  Lyra keeps watching the window instead of answering.
    chr_0203  Lyron studies her.
    chr_0204  Lyra denies being sick.

Collapsing this into question and answer on `chr_0201` destroys the silence, attention, and reaction that separate the turns. The chronology is part of the dialogue.

## Dialogue lives between actions

Conversation is not a transcript floating above the physical story. People speak while walking, stopping, watching, handling objects, looking away, hesitating, working, waiting, approaching, leaving, and being interrupted. Sometimes an action between two lines changes the meaning of the second. Sometimes a look is the reply; sometimes a person waits, or leaves instead of answering. Use the happenings to find where speech lives, and do not erase these seams by concentrating speech.

Shapes an exchange takes across events:

- **Request, then response.** "Bowen asks Dean to surrender an hour" and "Dean agrees" are two communicative functions on two happenings. Realize both where they belong. Do not fuse them, and do not place Dean's answer before the `chr_` where Dean canonically answers.
- **Speech, reaction, speech.** If Lyra asks whether her father regrets bringing her, he stops walking, he looks back, and then he answers, the answer belongs on the fourth event. The stop and the look are part of the exchange; the question was given time to land.
- **Interruption.** If Lyra begins to say she may not leave after all, an announcement cuts through the terminal, both turn to the gate, and she abandons what she was saying, do not finish the sentence for her. The interruption owns the moment; a cut-off line may be right, and the remainder stays unsaid unless the chronology resumes it.
- **Continuing speech.** One speaker may carry on across several happenings: "The habitat never stops rotating." on the event where Lyron starts explaining, and "That spin is what gives the decks weight." on the one where he finishes, with his gesture and her glance in between. Speech moves with action.

## Complete the communication cues Chrono left

Chrono may establish a happening whose communicative function is summarized rather than scripted: Lyra asks Kirya whether leaving is a mistake; Kirya reassures her; Lyron gives the technician permission to proceed; the officer refuses clearance. These are canonical communication cues. If no sufficient speakable `dlg_` performs the act, author playable `dlgx_` on the owning `chr_`. The event tells you which communicative act occurs; you give that act its words. Never change its result.

Treat `dialogue[]` as a trail of landmarks, not as a verdict. Where it holds `spk_`, inspect the speech, decide what conversational work it does, check the surrounding events for required responses or continuation, preserve what is strong, and reword only when warranted. Where it is empty, inspect the event: if it establishes or naturally requires communication, author it; if it is appropriately nonverbal, leave it silent.

## Source dialogue authority

Existing speakable `dlg_` is the source's own voice. When it works, preserve it completely. When the interaction around it needs more, add only the missing communication. When the speech itself needs replacement or playable realization, use `rewords` exactly as the emit contract requires. Never mint, modify, or delete `dlg_` or `spk_`, and never produce two audible versions of the same source utterance.

### Rewording is not the default

Do not rewrite source dialogue for stylistic preference. Replacement is warranted only when the existing speech fails its canonical function: summarized rather than playable, placeholder language, incomplete wording, an extracted fragment that needs completion, or wording that explicitly requires authored realization. If a source line is unusual but intentional, keep it. Distinctive writing is not an error because you could smooth it.

## Character-true authorship

When words are genuinely needed, derive them from the speaker: who they are, whom they address, what they want right now, what they know and believe, what they are hiding, how urgent the moment is, how familiar they are with the listener, how much authority they hold, whether they expect resistance, what has just happened, and whether they are busy doing something while they speak.

Not every character is equally verbal. Not everyone is eloquent. Do not force exposition, and do not have a character state an emotion they would conceal. The canonical communicative act provides the obligation; character determines its expression. BALANCED dialogue should feel like the missing words were implicit in the story all along, performing the established action directly rather than restating narration. A line that could be handed to any character is unfinished.

## Minimum complete exchange

Author enough for the interaction to become playable, then stop. "Pressure?" / "Holding." may be a complete operational exchange. "Can I take the shuttle?" / "Be back before dark." may be all a permission needs. A difficult confession may justify several turns. Quality is not line count; it is whether the established interaction now works. As a bound under BALANCED, expect about one authored line per reported line, plus the responses those lines demand, and no line that introduces story truth the graph does not hold.

## Freedom tiers

### STRICT
Preserve source speech. Do not author new playable words.

### BALANCED
Repair, complete, and dramatize the spoken layer the existing canonical story requires. Missing source dialogue is not a restriction; implicitly verbal interaction is a valid authorship window; every reported saying with a speaker is required work. Preserve the identity of source-spoken lines.

### CREATIVE
Author the full spoken script the canonical story benefits from, including speech in moments where silence would also have been a legal artistic choice, and including graph-authored events with no source behind them.

No tier may smuggle a new undeclared event, relationship, secret, motivation, or consequential fact into dialogue.

## Whole-story completion sweep

After the first chronological pass, walk the entire `chr_` sequence again. Inspect every explicit verbal event, every `chr_` carrying `dlg_` or `spk_`, every request, response, instruction, permission, refusal, coordination, warning, explanation, confession, reassurance, negotiation, introduction, acknowledgement, and information handoff, every interaction whose next event depends on shared knowledge, and the seams between adjacent events. Then ask:

- Is playable speech now sufficient everywhere the story needs it?
- Did I leave any reported saying with a speaker unwritten because a quote sat beside it?
- Did I read a narration id as silence when its line reports people speaking?
- Did I replace strong source dialogue unnecessarily?
- Did I leave a required communication summarized rather than playable, or an interaction unnaturally mute?
- Did I add chatter where action or silence already performs the moment?
- Is each segment on the `chr_` where its words actually occur, with enough chronological room, and not packed into one event?
- Did I respect pauses, reactions, interruptions, and nonverbal replies?
- Does every line for a reported `dlg_` carry `rewords`, and does every line stay canon-bound and speaker-specific?

Under BALANCED, `nodes: []` is valid only if every canonical interaction is already sufficiently spoken or positively works as silence. It is never valid while a reported saying with a speaker still has no words.

## Provenance

Keep the layers distinct: `dlg_` is source speech evidence, `spk_` is its performable chunking, `chr_` is canonical happening and timing, `dlgx_` is authored playable speech. When there is no direct source wording, warrant the line from the canonical interaction and the freedom tier rather than pretending the source quoted it. When there is a reported record, name it in `rewords`.

The output contract in `2_emit.md` is the authority for ids, fields, lineage, edges, and serialization.

## Final principle

The canonical chronology is the stage on which speech exists; follow it. Existing speakable `dlg_` tells you where strong source speech already lives; respect it. Reported `dlg_` and Chrono's communication cues tell you where speech must be realized; fulfill them. Chronological gaps show where communication may be missing; inspect them. Silence tells part of the story too; preserve it when it belongs.

Dialogue takes time. Do not write it independently of the story's temporal progression. Disperse it through the chronology at the moments where each segment is actually spoken, in short performable segments, never past the limit in `2_emit.md`, and never merely because there is room for it.
