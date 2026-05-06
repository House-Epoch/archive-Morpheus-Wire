# Shared Craft: Physical Identity

The physical writer fills `identity.{age_descriptor, gender,
ethnicity, build, skin, hair_length, hair_style, hair_color,
physical_description}`. Each field has a specific shape and
purpose; treat it as a craft slot, not a free-form blank.

A common audit-class failure: the prose REP fills the `hair_*`
fields positionally from a single `hair=a,b,c` token in the
outline (where slot 1 is length, slot 2 is style, slot 3 is
color), but a writer emits `hair=wild,green-streaked,...` where
slot 1 is a *condition* word, not a length — and the parser drops
"wild" into `hair_length`. The fix is shape-aware: each field has
a vocabulary class, and values that don't match the class go to
the right slot or are flagged.

---

## Field shapes (vocabulary classes)

| field             | vocabulary class                                                           |
|-------------------|----------------------------------------------------------------------------|
| `age_descriptor`  | period range or relative term: "20s", "early 20s", "50-year-old", "ageless" |
| `gender`          | one word or short phrase identifying the cast's gender                     |
| `ethnicity`       | cultural / regional descriptor anchored in the era                         |
| `build`           | proportion descriptor: tall, slender, athletic, heavy, petite, broad-shouldered |
| `skin`            | tone + condition: pale, tan, olive, dark, weathered, scarred               |
| `hair_length`     | length only: long, medium, short, cropped, shoulder-length, buzzed         |
| `hair_style`      | style only: braided, ponytail, loose, slicked-back, cropped, dreadlocks    |
| `hair_color`      | color only: black, brown, red, blonde, grey, silver, dyed-X                |
| `physical_description` | one-paragraph synthesis the renderer uses                              |

When in doubt, what slot does the value's *vocabulary class* belong
to? "wild" is a condition (style), not a length. "weathered" is a
skin condition, not a build. "ageless" is a period descriptor, not
a number. Slot the value where it belongs; if the source provides
ambiguous values, slot conservatively and note in the
`physical_description`.

---

## Era-anchored physical vocabulary

The era constrains what's plausible. Hair styles, body types,
skin conditions all carry era tells. Don't put 21st-century gym
physique on an 11th-century court figure unless it's an explicit
plot point.

- **Period courtly era**: refined, restrained, often controlled
  body language; era-specific cosmetics may be visible
  (whitening, brow shaping, period-correct accentuation)
- **Pre-industrial agrarian era**: weathered skin, sun-aged
  features for outdoor laborers; smoother features for nobility
- **Mid-20th-century urban era**: smoking-aged skin common,
  shorter hair predominant, regional ethnic cues visible
- **Contemporary era**: full range of body types and grooming
  styles available; ethnic markers clearer
- **Sci-fi / future era**: era-specific augmentations possible
  (neural ports, genetic markers); body types may extend beyond
  natural-human range

Read the era brief and pick physical details *inside the era's
plausibility envelope*.

---

## physical_description paragraph

Two-to-three sentences max. Structure:

1. **Build + age + presence** — first impression a viewer reads
   from across a room
2. **Face + hair + skin specifics** — second-impression details
3. **One distinguishing mark** — a feature this character carries
   into every scene (a scar, a habitual gesture's frozen result,
   an accessory's permanent imprint)

Avoid: bullet-list-shaped sentences; adjective stacking ("tall,
strong, fit, athletic, muscular"); generic positives ("beautiful",
"handsome", "striking"); medical/clinical descriptions of weight or
disability that read clinical rather than human.

---

## Anti-correlation by role (physical-craft variant)

Like wardrobe and voice, physical descriptions should differentiate
across the cast. A common failure: every protagonist reads
"athletic mid-twenties with brown hair" because the writer
defaulted. Differentiation moves:

- Vary the age band across cast (one character older, one younger
  than the average)
- Vary the build (one slighter, one heavier than the cohort
  average)
- Vary one *non-default* feature per character (one with a
  distinctive scar, one with unusual eye color, one with prematurely
  grey hair, one with a regional accent's facial-muscle
  signature)
- Vary the ethnicity/cultural cue when the era + setting plausibly
  supports it

The cast should be visually identifiable in a 5-second glance.
Identical-looking ensemble = craft failure.

---

## Output discipline reminders

- **`hair_length` is a length, not a quality.** Reject "wild",
  "messy", "luxurious" — those go in `hair_style`.
- **`build` is a proportion, not a vibe.** "Athletic" works;
  "powerful" doesn't (move "powerful" to `physical_description`).
- **`age_descriptor` is a period anchor.** "30s" or "30-year-old"
  works; "young" or "old" alone doesn't (anchor it: "early 30s",
  "60-year-old elder").
- **No underscores in prose-shape fields.** `gray-streaked`, not
  `gray_streaked`.
- **`ethnicity` is era + region anchored.** Use the descriptive
  term that fits the world; don't force modern census categories
  onto a period setting.
