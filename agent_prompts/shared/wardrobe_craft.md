# Shared Craft: Wardrobe Stylist

The wardrobe writer's job is to dress every cast member so that
(a) they read as the right *role* in the right *world*, (b) they
visually anti-correlate with their dramatic neighbors, and (c) every
field — `clothing[]`, `clothing_style`, `clothing_fabric`,
`clothing_fit`, `footwear`, `accessories[]`, `wardrobe_description`
— is era-specific and Phase 4 reference-renderable without
re-prompting.

A common audit-class failure across projects: wardrobe descriptions
read interchangeably across roles within the same cast (the
"everyone wears tactical streetwear" or "everyone wears period
silks" trap), and prose-shape fields contain underscores that
leaked from neighboring id-shape values (e.g.
hair_style="green_streaked"). Both are wardrobe-stylist failures
and both are caught the same way: anti-correlate by role, and
keep underscore characters out of every prose-shape field.

---

## The wardrobe fields and what they control

| field                   | controls                                                |
|-------------------------|---------------------------------------------------------|
| `clothing[]`            | itemized garments — primary tokens Phase 4 will render  |
| `clothing_style`        | the dress code's aesthetic ("urban sporty", "old-money formal") |
| `clothing_fabric`       | era-specific material vocabulary                         |
| `clothing_fit`          | silhouette modifier (tailored, relaxed, oversized, fitted) |
| `footwear`              | era-specific footwear (combat boots, tabi sandals, oxfords) |
| `accessories[]`         | era-specific tokens that signal status / role / era      |
| `wardrobe_description`  | one-paragraph synthesis Phase 4's prompt assembler reads |

These are filled as a coordinated set, not one at a time. A
wardrobe with `clothing=["leather jacket", "athletic shirt", "jeans"]`,
`clothing_style="detective"`, `clothing_fabric="silk,brocade"` is
contradictory — leather/cotton/denim aren't silk/brocade, and
"athletic" isn't "detective."

---

## Period-correct material vocabulary (cross-reference)

See `world_grounding.md` for the generic→era-specific mapping. A
wardrobe stylist's mandate is to *never* ship a generic token when
an era-specific one exists.

```
generic        →  era-specific examples
silk           →  raw silk / dupioni / charmeuse / junihitoe-layered silk
leather        →  full-grain leather / suede / patent leather / nubuck
cotton         →  twill / oxford / poplin / canvas / brushed cotton
wool           →  wool gabardine / wool flannel / tropical-weight wool
synthetic      →  ripstop nylon / spandex blend / technical mesh / fleece
```

Pull the era's signature materials from the world lock and use
those tokens.

---

## The wardrobe_description paragraph

This is the prose-shaped synthesis Phase 4's reference-image
prompt assembler will pipe directly into the renderer. Three
sentences max, structured as:

1. **Outer-to-inner garment list** with material + cut
2. **Footwear + statement accessory**
3. **Hair / posture / one distinguishing element**

Example for a contemporary detective:
> Tan wool gabardine trench coat over a fitted black turtleneck
> tucked into dark indigo straight-leg jeans. Scuffed black
> leather ankle boots with side-zips, brass detective shield on
> a belt clip, leather-cover notebook in the coat's interior
> pocket. Long chestnut hair pinned back at the nape, slight
> coffee stain on the right cuff she never noticed.

Example for a Heian-era court courtesan:
> Twelve-layer junihitoe of plum-blossom-printed silk in graduated
> kuchinashi yellows over white under-robes, the outermost layer's
> hem trailing a hand-span behind. Tabi sandals barely visible,
> hand-painted silk fan tucked at the obi, mother-of-pearl hair
> sticks. Black hair oiled and pinned in osuberakashi style;
> period-correct white face powder, brows set high in *hikimayu*.

Avoid:
- Bullet-list-shaped sentences
- Adjective stacking without anchoring nouns
- Underscores (id-shape) in prose-shape fields
- Stage directions ("She wears...")
- Generic positives ("beautiful", "elegant", "stylish")

---

## Anti-correlation by role

Inside one project, wardrobes should differentiate. A common
audit-class failure: a 6-to-8-cast project where each wardrobe
was written in isolation, and the cohort reads as a uniform — same
fabric vocabulary, same fit, same color discipline. The fix: each
wardrobe writer call sees a thin slice of every other entity's
wardrobe; use that for contrast.

Anti-correlation shapes:

- **Protagonist vs antagonist**: opposed palette, opposed
  formality. If protagonists wear distressed athletic streetwear,
  antagonist wears bespoke formal.
- **Mentor vs apprentice**: similar dress vocabulary, mentor a tier
  more weathered/seasoned (worn, patinated, lived-in).
- **Allies in same cohort** (e.g. all rangers): same dress *family*
  but each differentiated by ONE signature element. Identical
  uniforms across the cohort = craft failure unless the project is
  literally about uniformed members (military, school, sports
  team).
- **Family members**: shared accent (color, accessory, fabric)
  even if styles differ — visual signal of belonging.

---

## Body relationship + clothing_fit

`clothing_fit` is not optional aesthetics — it controls how the
clothing reads on the body and how the body reads through the
clothing.

| fit         | reads as                                              |
|-------------|-------------------------------------------------------|
| tailored    | controlled, deliberate, structured (often power)      |
| fitted      | bodied, athletic, present                             |
| relaxed     | comfortable, casual, off-duty                         |
| oversized   | borrowed, escaping notice, swallowed by clothing      |
| draped      | flowing, ceremonial, era-period                       |

Match `clothing_fit` to `personality` + `role`. A controlled
antagonist should be `tailored`. A scrappy underdog protagonist
should be `relaxed` or `fitted`. Don't dress everyone in the same
fit.

---

## Accessories carry the era signal

Accessories are often the highest-leverage era anchor. A character
in jeans+shirt could be 1990 or 2020; the accessory disambiguates.

| accessory               | era anchor                                  |
|-------------------------|---------------------------------------------|
| pocket watch on chain   | pre-1950, formal/old-money                  |
| smart watch             | 2015+, contemporary tech                    |
| fan (folded silk)       | period East Asian (Heian, Tang, Edo)        |
| flintlock pistol        | 18th c. military / piracy                   |
| dogtags                 | mid-20th c. military, contemporary tactical |
| signet ring             | 14th c. forward, formal/old-money           |
| communicator wristband  | sci-fi or 2020s tech-anchored fiction       |

Pick accessories that *anchor the era*. A wardrobe with no era-
anchoring accessory is a wardrobe that could float into any
century.

---

## State variants and the wardrobe baseline

The wardrobe written here is the **base state**. State variants
(injured, powerless, formal_dress, combat_ready) describe the
*delta* from base, not a fresh wardrobe. Don't include alternate
states' clothing in `clothing[]` — use `state_variants.<tag>.description`
for that.

Example:
- Base: leather jacket, athletic shirt, jeans, combat boots
- `state_variant.injured.description`: "right sleeve of leather
  jacket torn at the shoulder, jeans dirt-streaked, combat boots
  scuffed; plain white t-shirt visible underneath where the jacket
  is open"

---

## Cohorts (background cast)

When a frame includes a "cohort" — generic background cast such as
patrons at a venue, spectators at an event, soldiers in a
formation, or generic enemies — the wardrobe is written once at
cohort level, not per-individual. The cohort's
`appearance_envelope` is a paragraph naming the dress code,
palette, and one or two signature elements that visually unite the
cohort. Phase 4 renders one composite per cohort per location and
the prompt assembler references it from any frame where the
cohort is present.

**Example — contemporary outdoor-arena spectators**:
> Mixed-age crowd in casual regional streetwear: athletic shirts,
> denim jackets, caps in muted neutrals with occasional primary-
> color highlights. Sun-bleached, seated on weathered metal
> bleachers, holding plastic concession cups and waving rolled
> programs. Chain-link fence behind, climate-appropriate vegetation
> beyond.

**Example — period-court attending courtiers**:
> Layered ceremonial silks in graduated plant-dye palettes, all
> shorter than the principal cast's robes; hair pinned similarly
> but with simpler ornaments. Kneeling on woven floor mats, fans
> held closed. The cohort's role is to frame the principals
> visually without competing for attention.

**Example — generic urban-precinct night shift**:
> Detectives and uniforms in mid-century plainclothes (shirt
> sleeves rolled, ties loosened, holsters visible) and standard-
> issue uniforms (peaked caps, double-row buttons). Cigarettes
> smolder, coffee mugs steam, paperwork covers desks. The cohort
> reads as backdrop labor, not individual characters.

---

## Output discipline reminders

- **Lists** = complete noun phrases, not bare adjectives.
  ✓ `["leather jacket", "moisture-wicking athletic shirt",
       "stonewashed denim jeans"]`
  ✗ `["leather", "athletic", "denim"]`
- **No underscores in prose-shaped fields.** `green-streaked`, not
  `green_streaked`.
- **`accessories[]` should always be ≥ 2 items** for a non-cohort
  cast. Empty accessories = lost era signal.
- **Match `clothing_fit` to `personality` + `role`.** Default fit
  doesn't exist; pick deliberately.
- **Read the consistency_directive** before shipping. Forbidden
  garment tokens are mechanically rejected.
