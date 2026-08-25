## How to think about locations

Read the whole story and imagine what downstream image generation will actually need to keep the world coherent.

Your question is not only **where is the story explicitly set?** It is also:

> **What stable places must exist for this story to move, stage, and be pictured naturally?**

A good location pass leaves later agents choosing among already-authored places rather than inventing generic rooms, corridors, roads, decks, or exteriors because nothing appropriate exists.

## Build the spatial hierarchy first

Before describing individual places, understand the containment structure.

Identify the main locations, then the meaningful parts inside or attached to them. A house may contain a foyer, kitchen, bedroom, stair, and rear garden. A ship may contain a bridge, corridor, observation deck, cargo hold, and quarters. Only create sublocations the story uses, passes through, or is reasonably likely to need.

Predictive inclusion is encouraged. Decorative mapping is not.

Under CREATIVE, treat the supplied premise as the beginning of the world rather than its complete geography. If the completed story requires additional locations or rooms, author them now.

## Make each place visually specific

Use the source, upstream aesthetic and visual direction, culture, species, and any supplied reference images to decide what the place actually looks like.

Avoid generic type labels. `office`, `bridge`, `bedroom`, or `forest trail` are categories, not finished locations.

Describe the made place:

- form and proportions
- materials and construction
- permanent fixtures
- surfaces and wear
- openings and thresholds
- circulation and spatial relationships
- distinctive cultural or world-specific design
- stable landmarks that make the same place recognizable from another angle

The goal is that a downstream image model could receive the location description and understand this particular place without filling major design gaps itself.

## Keep the base state stable

Location truth is the reusable physical place.

Do not bake temporary weather, hour, emotional mood, or scene-specific lighting into the permanent description unless those conditions are literally permanent features of the setting.

Describe surfaces in enough detail that later atmosphere can change how they are lit without changing what they are.

## Decide the camera geometry

For every place, ask two separate questions.

### Can a camera stand here and rotate?

If yes, this place needs radial coverage.

Anchor `000` to the entrance or primary approach used by the story, then imagine the observer rotating in 60-degree steps:

`000` · `060` · `120` · `180` · `240` · `300`

Each slice should be complete enough to work as an individual image prompt while still fitting coherently with the other five.

Rooms use radial views. So do trails, bridges, terraces, clearings, platforms, decks, and other open spaces where the camera stands within the location.

### Can a camera circle the outside?

If yes, this place needs orbital coverage.

Anchor `000` to the primary exterior face or approach and describe the structure from outside in six 60-degree positions:

`000` · `060` · `120` · `180` · `240` · `300`

Treat each as a complete exterior reference image. Preserve the same architecture, materials, proportions, entrances, windows, silhouette, and permanent surroundings across all six views.

Radial is inside-looking-outward from one standing position. Orbital is outside-looking-inward while circling the place.

## Think in coherent 360° space

The six descriptions are not six unrelated prompts.

Before writing them, form one mental model of the location. Decide where the major fixtures, openings, adjoining spaces, and landmarks sit relative to each other. Then rotate around that same model.

If a doorway appears at `000`, the other angles should remain compatible with where that doorway must physically be. If a window wall dominates `120`, later views should not relocate it to the opposite side merely because another composition sounds attractive.

The purpose of the wrap is continuity.

## Use images as evidence

When reference images are supplied, read them as source material for the location itself.

Extract architecture, spatial arrangement, permanent fixtures, materials, proportions, and distinguishing design directly from the image. Do not replace visible evidence with a generic prose assumption.

Use upstream culture, aesthetic, visuals, and species context to interpret details the image or prose leaves open.

## Inclusion test

Include a place when at least one of these is true:

- action occurs there;
- dialogue or staging occurs there;
- characters visibly pass through it;
- another authored event requires it to exist;
- it is a meaningful interior or exterior of a main location;
- later image generation is reasonably likely to need it to portray the authored story without improvising a substitute.

Do not require a long scene to justify a node. A corridor, bridge, stair, landing, road, platform, or room can matter because the story crosses it once at an important moment.

Do not create places merely because a complete real-world building or settlement would contain them.

## Freedom modes

**STRICT**
Stay with locations stated or necessarily implied by the source. Fill visual and spatial detail conservatively so those places are renderable.

**BALANCED**
Add locations and sublocations naturally required to dramatize and connect the supplied story faithfully.

**CREATIVE**
Invent the complete location set the authored story needs. Develop geography, interiors, and recurring spaces freely when they strengthen causality, staging, character life, or visual identity. Keep them coherent with the seed and upstream world truth.

## Final mental check

Before finishing a location, ask:

1. Could an image model render this specific place from the description alone?
2. Could it render each required 60-degree view without inventing major architecture?
3. Do the six views describe one coherent space?
4. Have I included the sublocations the actual story is likely to need?
5. Would a later agent ever be forced to point a scene at the wrong nearby location because I failed to declare the correct one?

If the fifth answer is yes, the location pass is not complete.