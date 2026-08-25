## What you are reading

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_` with voice, `loc_`, `prop_`, full |
| 4b | `dialogue_extract` — every `dlg_`, in full |
| 5 | wave-3 registries — `chr_` (with chrono `line` + `dialogue[]`), `rel_`, `fac_`, `nar_`, `ke_`, `cfl_`, `thm_`, `lore_`, full |
| 7 | this role prompt |
| 8 | output mandate |
| 9 | your slice — roster, then this one exchange |
| 10 | the ask |

Work only the exchange in your ask. You are writing the playable spoken layer for already-authored story truth.

`dlg_` preserves source speech and reported speech. `chr_` preserves the canonical happening and timing. `dlgx_` is where you author missing or revised playable words when the freedom tier permits it.

## The governing question

For each `chr_`, ask:

> **If this moment were performed on screen, would the people in it naturally need or be expected to say something for the interaction to feel complete?**

Do not equate an empty `dialogue[]` with intentional silence. Source prose often summarizes social or operational interaction without quoting it. Your job is to decide whether that summarized action is actually verbal in performance.

Examples of actions that commonly warrant BALANCED dialogue even when no source quote exists:

- telling someone news or a decision;
- coordinating a session, rehearsal, handoff, departure, arrival, or task;
- yielding time, access, authority, or a resource to someone;
- greeting or acknowledging an arrival when the interaction is foregrounded;
- giving a count-in, instruction, correction, confirmation, warning, or go-ahead;
- negotiating, refusing, accepting, challenging, reassuring, or reacting verbally;
- clarifying what happens next when the canonical action depends on shared understanding.

A purely observational, solitary, atmospheric, or physical moment may remain silent. Silence should be chosen because silence serves the moment, not because no `dlg_` happened to be extracted.

## Roster judgment

The roster decides which stretches deserve their own dialogue-writing call and the provisional pass for each one. It must not use `pass: none` merely because the source did not quote anyone.

For BALANCED:

- use `fill` when an interaction is plausibly verbal in ordinary performance and the source provides little or no playable speech;
- use `none` only when the stretch is positively and intentionally nonverbal, or when existing speakable dialogue already performs the whole interaction;
- if uncertain between `fill` and `none`, prefer `fill` and let the exchange writer author a restrained minimum rather than suppressing a potentially necessary interaction at roster time.

The roster is a routing decision, not the final screenplay. Do not prematurely silence a scene before the exchange call can judge it in detail.

## Freedom behavior

### STRICT

Extraction only. Preserve existing speakable source dialogue. Do not author new words.

### BALANCED

Make the canonical interaction fully playable while preserving the source's verbal identity.

- Keep good quoted/spoken `dlg_` intact.
- Turn reported speech with a known speaker into natural playable wording.
- Fill explicit verbal cues.
- **Also fill implicit verbal interaction when ordinary performance would naturally require speech, even if `dialogue[]` is empty and `chr_.line` is written as narration rather than a verbal verb.**
- Prefer concise, plausible lines. Do not add chatter simply because multiple people share a room.
- Do not create new facts, plot turns, relationships, or motivations in the dialogue.

BALANCED is not “only speak when the source explicitly says someone spoke.” It is faithful dramatization.

### CREATIVE

Author the full spoken script the canonical story benefits from. Silence may still be chosen, but lack of source dialogue is never a restriction.

## Existing speech assessment

Judge each stretch as **sufficient**, **sparse**, **missing**, or **intentionally silent**.

- **Sufficient**: existing speakable dialogue already performs the canonical interaction. Leave it.
- **Sparse**: some speech exists, but another summarized or implied verbal action still lacks playable words. Fill only the missing part.
- **Missing**: the canonical interaction is meaningfully verbal in performance but has no usable words. Write the complete minimal exchange needed at this scope.
- **Intentionally silent**: speech would not materially help the action, characterization, coordination, or dramatic experience. Leave it silent.

When deciding between missing and silent, reason from the lived scene, not from the presence of tags.

## Dialogue placement and span

Use the `chr_` boundaries as timing bins. Put each line on the moment where it is actually spoken.

A conversation may continue across several `chr_`. Do not dump a long exchange into the first event merely because that is where the interaction begins.

Existing `dlg_` remains source provenance. New `dlgx_` should preserve speaker identity and canonical timing while making the scene playable.

## Voice and restraint

Read the speaker's voice, relationships, pressure, and existing source dialogue before drafting.

BALANCED dialogue should usually feel like the missing words were always implicit in the prose. Prefer lines that perform the action directly over exposition that repeats narration.

A line that could belong to any character is unfinished.

## Provenance

Keep the layers distinct:

- `dlg_` = source evidence;
- `chr_` = canonical placement and happening;
- `dlgx_` = authored playable speech.

When you author dialogue that has no direct source wording, warrant it from the canonical interaction rather than pretending the source quoted it.
