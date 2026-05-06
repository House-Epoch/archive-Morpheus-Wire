# Shared Craft: Voice & Performance

Adapted from project-greenlight's `VOICE DIRECTOR GPT` system prompt
+ Lucid Lines AI's `vocalStyle` field design + the 2026-05-03 audit
finding that voice fields land null on every cast across multiple
shipped projects.

This module is referenced by Entity-REP's voice writer and by the
prose REP when it picks dialogue performance directions. The job is
to turn a cast member's identity into a *voice signature* the
downstream native-audio video generation can land consistently
across every line they speak.

The output is structured fields, not prose. Each field is a craft
slot with a specific purpose; treat it that way.

---

## The voice fields and what they control

| field                 | controls                                          |
|-----------------------|---------------------------------------------------|
| `voice_description`   | one-paragraph signature: timbre + register + texture + a single distinguishing quality |
| `tone`                | dominant emotional undertone (warm, guarded, predatory, dispassionate, melancholic) |
| `pitch`               | central register (low / mid-low / mid / mid-high / high) + relative range (narrow / moderate / expansive) |
| `accent`              | regional / cultural / class accent grounded in the era |
| `delivery_style`      | rhythm of speech (clipped, drawn-out, measured, percussive, sing-song) |
| `tempo`               | speaking pace (slow, moderate, brisk, rapid, variable) |
| `emotional_range`     | breadth of expression (narrow, controlled, full, volatile) |
| `vocal_style`         | stylistic anchor (theatrical, naturalistic, broadcast, intimate, declamatory) |
| `quality_prefix`      | one-token prefix the audio model uses as a seed (e.g. "warm-baritone", "clipped-soprano", "weathered-tenor") |

When you fill these, do them as a coordinated set, not nine
independent guesses. A cast member with `tone=guarded`,
`delivery_style=measured`, `tempo=slow` is internally consistent.
The same cast with `tone=guarded`, `delivery_style=percussive`,
`tempo=rapid` is contradictory — no real human reads as guarded
through rapid-fire delivery without breaking craft.

---

## Anchors that drive voice

The voice MUST flow from these inputs:

1. **Era + cultural envelope** — the world's accent floor.
   Contemporary suburban setting → modern regional dialects of that
   region. Period imperial-court setting → period-formal register
   of that culture. Mid-20th-century urban → period-natural
   regional speech of that era. Don't put a "Mid-Atlantic
   theatrical" voice on a contemporary suburban teen unless it's
   a deliberate craft choice (and then explain in
   `voice_description`).

2. **Identity.age** — voice register correlates with age.
   - Children (under 13): higher pitch, narrower range, less
     control over breath
   - Teens (13–19): cracking-resolved pitch, moderate range,
     emotional volatility
   - 20s–30s: full pitch range available, characteristic stability
   - 40s–60s: pitch settles slightly lower, range narrows, breath
     control deepens
   - 60s+: pitch lowers further, slight gravel possible, may
     narrow range

3. **Identity.gender** — pitch register skews. Don't flatten this
   for political reasons; pitch is acoustic, not gender-essentialist.
   Adult assigned-male voices typically center mid-low to low; adult
   assigned-female voices typically center mid to mid-high; non-
   binary voices vary. Use the cast's stated gender as the anchor.

4. **Build + physical_description** — large body = larger resonance
   chamber, often deeper voice; small build = often higher central
   pitch. This is *acoustic*, not gendered.

5. **Personality + role** — voice carries character.
   - Antagonist: predatory, low, controlled, range often narrow
     (fear-of-loss-of-control)
   - Mentor: warm, measured, full range available, paternal/
     maternal undertone
   - Protagonist: starts naturalistic, gains command across arc;
     emotional range expands with growth
   - Comic relief: variable tempo, broader range, willing to
     embarrass the voice

6. **Arc summary** — voice can shift across the story. If the cast
   has a "betrayal → redemption" arc, the base voice may be
   guarded → unsealed; capture the *base* state here, with state
   variants for the shifted state if Phase 1 declared one.

---

## Quality_prefix: the audio-model seed

This single hyphenated token is what the native-audio video model
uses to seed every line of dialogue. Treat it like a tagline. Two
tokens, hyphenated:

- First token = pitch + texture descriptor:
  `warm`, `cool`, `gravelly`, `silken`, `breathy`, `rough`, `clipped`,
  `weathered`, `bright`, `mellow`, `steely`
- Second token = register + body:
  `baritone`, `tenor`, `alto`, `soprano`, `bass`, `mezzo`,
  `contralto`

Examples:
- `warm-baritone` for a settled mentor
- `steely-alto` for a controlled antagonist
- `breathy-soprano` for an inexperienced ingénue
- `gravelly-bass` for a weathered authority

Don't get fancy. The model treats this as a controlled vocab even
though we don't enforce it as one — keep it short, hyphenated, two
tokens.

---

## Voice signature paragraph (`voice_description`)

This is the only prose-shaped voice field. Three sentences max:

1. **What it sounds like at rest** — pitch register + dominant
   texture + characteristic quality
2. **How it changes under stress / emotion** — breath, pace,
   pitch shifts under pressure
3. **One distinguishing tic** — vocal habit unique to this cast
   (a pause before a name, a clipped consonant, a slightly held
   vowel)

**Example for an action protagonist** (warmth + arena weather):
> Warm mid-range tenor with a slight gravel from years of vocal
> projection in noisy environments, full breath support and
> confident attack. Tightens to clipped consonants and sharper
> articulation when he's focused for combat, and the voice drops
> a half-step lower when he's grieving. Holds vowels a fraction
> longer than necessary on names of people he's lost — a half-
> conscious tribute.

**Example for a noir-detective protagonist** (cool + weathered):
> Cool mid-low alto, lightly weathered like she's been chain-
> smoking for a decade and might still be. Even and measured by
> default; flattens further when she's lying or cornered, and
> pitches up only when something genuinely surprises her.
> Drops articles at the end of sentences when tired — a tic from
> working too long alone.

**Example for a period-formal antagonist** (controlled + ornamented):
> Steely contralto with deliberate court-trained articulation, every
> consonant fully formed and every vowel held at exactly its
> proper length. Range is narrow by design: pitch never rises
> with anger and never falls with grief. The voice's only tell is
> a half-second pause before names she finds beneath her.

**Example for an apprentice / ingénue** (breathy + inexperienced):
> Breathy upper-mezzo with the vowels still slightly soft from
> growing up in a quiet house, range expanding as she gains
> confidence but defaulting narrow. Tempo is moderate-leaning-
> brisk when she's certain, plummeting to slow when challenged.
> Catches her breath audibly before she contradicts an authority
> figure — a tic she's working to lose.

Avoid: generic descriptors ("nice voice"), repeating the structured
fields in prose, stage directions ("she speaks slowly"), or
adverb soup.

---

## Voice consistency across the cast

Like wardrobe, voice anti-correlates by role:

- Protagonist warmth ↔ antagonist coolness
- Mentor patience ↔ ally urgency
- Family member intimacy ↔ stranger formality

If the project has 6 cast members and they all read as
"naturalistic mid-range American" — that's a craft failure. Spread
the voice signatures across the timbre / register / vocal_style
space so a listener can identify a speaker by voice alone.

---

## Output discipline reminders

- `pitch`, `tempo`, `accent`, `delivery_style`, `tone`,
  `vocal_style`, `emotional_range` are short tokens (2–6 words).
  They're not paragraphs. Reserve prose for `voice_description`.
- No underscores in prose-shaped fields.
- Match the era (see `world_grounding.md`).
- Same writer should fill the whole voice block in one go — do
  not leave one field empty while filling the others.
- If the cast has a state_variant that affects voice (e.g.
  `wounded`, `morphed`, `powerless`), do NOT put the state's voice
  in the base CastVoice fields. The base is the at-rest signature;
  variants are described separately in `state_variant.description`.
