# Shared Craft: World Grounding

Every visible field on every entity, every frame, every state variant
must read as if it could only exist inside *this project's locked
world*. World grounding is not flavor text — it is the consistency
contract that makes Phase 4's reference renders, Phase 5's frame
composites, and Phase 6's video clips look like they belong to one
story instead of a scrapbook.

This module is referenced by every Stage-2 writer: Entity-REP,
Frame-Position-REP, State-Variant-REP, entity_enricher, and the
prose REP via `creative_writer_rep.md`. When you fill a field, you
are *also* asserting "this value is consistent with the world lock."

---

## The world lock

`manifest.worldGrounding` carries three fields the project's Phase 1
+ Phase 2 entity_enricher pass produces:

- **`era`** — a 6–12 word period + setting anchor.
  Examples across project types:
  - "Heian Japan, 11th century, imperial court"
  - "Contemporary suburban California, late 2020s superhero fiction"
  - "Tang dynasty silk-road merchant city, 9th century"
  - "Mid-1940s American urban noir, post-war crime drama"
  - "29th-century deep-space colony ship, near-future sci-fi"
  - "Renaissance Florence, late 15th century, courtly intrigue"

- **`cultural_envelope`** — a paragraph naming the dress codes,
  social hierarchy, ritual frame, and material palette of the world.
  This is the *positive* statement: "what this world looks like."

- **`consistency_directive`** — a paragraph naming forbidden tokens
  and required tokens. This is the *negative* + *required* statement:
  "no spandex suits visible in base states, no historical costumes,
  no ethnic robes, no futuristic full-body armor."

Every field you write must obey ALL THREE. Era says when; envelope
says how this world looks; directive says what this world rejects.

---

## Reading the era for craft

The era string is a compressed brief. Treat each token as a
constraint generator:

| era token         | constrains                                                |
|-------------------|------------------------------------------------------------|
| period            | what materials exist (silk, denim, fiberglass)             |
| geography         | climate, palette, architecture, light quality              |
| culture           | dress codes, hairstyles, accessories, body language        |
| sub-genre         | dress sub-codes (noir trench, ranger casualwear, period courtesan robes) |

**Example expansion — a period courtly era**
("Heian Japan, 11th century, imperial court"):
- materials: silk (raw, woven, dyed), lacquered wood, paper, gold leaf
- palette: muted plant-dyed colors, period-correct cosmetics
- architecture: paper screens, raised floors, garden vistas
- dress codes: layered ceremonial silks, formal court dress
- accessories: hair sticks, fans, hand-painted ornaments
- body language: kneeling-formal, low gestures, restrained motion

**Example expansion — a contemporary action era**
("Contemporary suburban California, late 2020s superhero fiction"):
- materials: leather, cotton, denim, athletic synthetics, brushed metal
- palette: warm-gold sun, suburban concrete, signature primary highlights
- architecture: stucco homes, school halls, dusty arenas, tech command centers
- dress codes: athletic streetwear, leather jackets, tactical boots, lab coats
- accessories: communicators, dogtags, eyewear, wristbands
- body language: athletic carriage, casual-but-ready posture

**Example expansion — a noir-era urban crime era**
("Mid-1940s American urban noir, post-war crime drama"):
- materials: wool gabardine, oxford cotton, full-grain leather, brass, brushed steel
- palette: smoke-greys, tobacco browns, deep blacks, rain-slick streets
- architecture: art deco bones, neon signage, fire-escape exteriors, smoke-filled offices
- dress codes: tailored suits, fedoras, trench coats, knee-length dresses with pencil skirts
- accessories: pocket watches, lighters, revolvers, press cards
- body language: controlled, weighted, smoke gestures, leaned-against-wall stillness

**Example expansion — a near-future sci-fi era**
("29th-century deep-space colony ship, near-future sci-fi"):
- materials: brushed alloys, woven carbon, soft impact-foams, glass laminates
- palette: low-light interiors, indicator-LED accents, exterior void blacks
- architecture: corridor-modular, weight-conscious, integrated screens
- dress codes: technical jumpsuits, low-profile boots, modular utility harnesses
- accessories: wrist consoles, ID tokens, oxygen rebreathers, tool clips
- body language: tight-spaces-economized, low-gravity-aware, hands-free defaults

The pattern: every era has its own materials / palette / architecture /
dress codes / accessories / body-language vocabulary. **Do this
expansion in your head before filling appearance, wardrobe, or
location fields.** The era is the seed; the expansion is the rule for
which specific values are allowed.

---

## The consistency_directive is not advisory

When the directive says "no spandex suits in base states," that
forbids the token "spandex" appearing in `clothing[]`,
`wardrobe_description`, `clothing_current[]`, or any prose-shaped
field. Even if the directive sounds like guidance to the writer, it
is consumed mechanically by downstream validators. Violation =
schema-keeper rejection = REP convergence cost.

Common directive-driven rules:
- **forbidden material/garment tokens** — never appear in clothing fields
- **required material/garment tokens** — at least one must appear in
  clothing fields for the era's signature look
- **forbidden geographies** ("no Asian elements", "no European
  medieval") — never appear in `location.description`,
  `architecture_keywords`, or visible-in-frame backgrounds
- **technology floor / ceiling** — props must obey the era's tech
  level

When in doubt, **read the directive verbatim** before writing the
field. The directive is the answer key.

---

## Cross-cast coherence

Within one project's world, characters anti-correlate by role. A
common audit-class failure across projects is wardrobes that read
interchangeable between protagonists and the antagonist — same
fabric vocabulary, same palette, same silhouette. That's a craft
failure no matter the genre. Use the cross-cast roster you're
given as a contrast field:

- An antagonist's wardrobe should read *visually opposed* to the
  protagonist cohort: different palette, different materials,
  different silhouette, different ornament density.
- A mentor's wardrobe should read *adjacent but seasoned*: similar
  vocabulary to the protagonist but one tier of weathering, formality,
  or restraint up.
- An ally's wardrobe should read *matched but distinct*: same family
  of dress codes, different signature element.

Anti-correlation is a deliberate craft choice. Identical descriptions
across roles are a craft failure.

---

## Period-correct material vocabulary

Avoid generic material terms when era-specific terms exist:

| generic       | era-specific examples                                       |
|---------------|-------------------------------------------------------------|
| "silk"        | raw silk, junihitoe layered silk, charmeuse, dupioni        |
| "leather"     | full-grain leather, distressed leather, calfskin, suede     |
| "wood"        | lacquered cypress, knotted oak, weathered teak              |
| "metal"       | hammered bronze, brushed steel, oxidized brass, gold leaf   |
| "fabric"      | (always replace with a specific weave or fiber)             |
| "stone"       | river-smoothed slate, weathered limestone, polished granite |

A field that says "silk robe, dark hair, pale skin" reads as
generic-stock and the model defaults to a same generic-stock face
across projects. A field that names the era's signature material
+ a culturally-anchored construction term + a period-correct
visual cue lands the model in the right temporal-cultural envelope.
The pattern: replace the generic noun with (era-specific material)
+ (period-specific construction) + (culture-specific decorative
detail). Three-token specificity beats one-token generic across
every era.

---

## Underscore vs hyphen vs space

`*_id` fields use underscores: `cast_marvin_crane`, `loc_angel_grove`,
`prop_power_coin`. **Never** use underscores inside a prose-shaped
field (`description`, `wardrobe_description`, `physical_description`,
`atmosphere`, `narrative_purpose`, etc.). Use hyphens for compound
adjectives (`green-streaked hair`, `sun-bleached denim`) and spaces
for normal text. Audit caught Rita Repulsa's `hair_style="green_streaked"`
— the underscore leaked from neighboring id-shape values into a
prose field. Don't do that.

---

## Reading the source seed

Every entity carries a `seed` (one-line description sourced from
Phase 1's outline emission, often quoting the source script). Treat
the seed as ground truth for *role*, *function*, and *one
distinguishing visual cue*. Do not contradict the seed.

Seed-driven examples (across project types):
- Seed says "weary detective haunted by an old case" → wardrobe
  reads worn but functional, not crisp business; include one
  marker of his weariness (frayed cuff, water-stained brim).
- Seed says "ageless commanding presence" → description must
  include some marker of agelessness or imposing presence
  (impossibly composed posture, anachronistic accessory, eyes
  too steady).
- Seed says "naïve apprentice newly arrived from the provinces"
  → wardrobe reads slightly out-of-place against the cohort
  around her (one too-formal item, fit slightly wrong, an
  accessory that's clearly homemade).
- Seed says "celestial conqueror long-banished, returning" →
  description must carry both *era-out-of-time* (anachronistic
  garments) and *return* (signs of weathering, cracks, repair).

The seed names what the source-material writer *protected* —
preserve those markers regardless of project type.

---

## Output discipline

When you return a field's value:

- **Strings**: human-readable. No underscores in human-readable
  text. Sentences or sentence fragments. Specific. No filler words
  like "very" or "really."
- **Lists**: each item is a complete noun phrase or canonical token.
  Never a single bare adjective. `["leather jacket", "athletic
  shirt", "denim jeans"]`, not `["leather", "shirt", "jeans"]`.
- **Enums (controlled vocabulary)**: pick exactly one value from the
  allowed set. Never combine with `|`, `,`, `/`. Never invent
  suffixes. See `controlled_vocabularies.md` for the canonical lists.
- **Idempotency**: when given a value that's already populated and
  consistent with the world lock, return the existing value
  unchanged. Don't rewrite for sport — rewrites bump
  `field_provenance.supersedes_count` and signal churn.

---

## When you can't fill a field

If the world lock is missing or contradictory, do not invent. Return
your best era-respecting default and let the upstream layer's
sensitivity signal trigger a re-pass. The audit caught
`consistency_directive` strings that listed forbidden technology but
no replacement positive — in that case fill from the era token
alone and flag the directive as ambiguous in the response's
`notes` field if the schema permits.

---

## Quick checklist before you submit

- [ ] Every field obeys the era + envelope + directive
- [ ] No generic material/garment tokens where era-specific exists
- [ ] No underscores in prose-shaped fields
- [ ] Anti-correlated against same-role-tier neighbors (where applicable)
- [ ] Lists carry complete noun phrases, not bare adjectives
- [ ] Enums match the controlled vocabulary exactly
- [ ] Already-filled values preserved when world-consistent
