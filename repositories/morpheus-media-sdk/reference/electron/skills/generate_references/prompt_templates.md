# Reference plates: the prompt program

`pipeline/media/reference_prompts.py` is the program, ported from Morpheus Wire at the Sep 1 2026 merge of
PR #607 (`b1140986`, `reference_workflow.py::_node_prompt`): the release that ran with the Story Atom engine in
`skills/story_atom/engine` (`bdecc4c`). Every prompt is three lines:

```
<plate style sentence>
<lead instruction for the role>
<authored details from the graph node, "key: value" joined by ". ">[. Director note: <note>]
```

The **plate style sentence** comes from `PLATE_STYLE` (the Sep 1 media-style sentences, written for plates on a
plain background). The 3D sentence carries the power words `unreal video game asset render`. A director note from
`references/notes.json` is appended to its plate. Labels are stamped after rendering.

## People: base plate (`cast_<id>.png`)
Soul 2 (`text2image_soul_v2`), 3:4, text only; Z Image if it fails.
- Lead: `White gray gradient background fullbody image of this character in safe undergarments, neutral pose.`
- Details: the cast node's `name, label, description, appearance, physical_description, wardrobe, condition, color,
  build, face, hair, marks`, then `Species: <spc_ name>. <general>. <the field for this person's sex>`, then
  `Coloring: <color or phenotype>`.

## People: other ages (`age_<id>.png`)
GPT Image 2.5 edit of the base plate.
- Lead: the age-change preset with the age label (`pipeline/ensemble/edit_presets.py`). No body census: the base
  image is the person.

## People: wardrobe and condition states (`state_<id>.png`)
GPT Image 2.5 edit of the base plate.
- Lead: the outfit-change preset.
- Details: `name, label, wardrobe (garments flattened), condition, kind`, then `carried: <prop>: <look>`.

## Props: base plate (`prop_<id>.png`)
Z Image, 1:1.
- Lead: `One clear object identity reference, square composition, no people, plain background.`
- Details: `name, description, function`, then `modes: <mode>: <appearance>; …`.

## Props: modes (`mode_<id>.png`)
GPT Image 2.5 edit of the prop plate.
- Lead: `One clear object-state identity reference, square composition, no people, plain background.`
- Details: the mode's authored appearance.

## Places: establishing plate (`loc_<id>.png`) and sublocations (`subloc_<id>.png`)
Soul 2 (`text2image_soul_v2`), 16:9 (Z Image if it fails); a sublocation, or a place that names another place, is a GPT Image 2.5 edit of that plate.
- Lead: `One empty wide establishing identity reference, landscape 16:9, no people.`
- Details: `name, label, description`; a sublocation leads with `Main location: <name> — <description>`; a place
  sharing a landmark adds `Where <landmark> is in view it is exactly the <landmark> in the reference image`.

## Places: the tour (`loc_<id>_tour.png`, cut into `views/<loc>_<rad|orb>_<bearing>.png`)
GPT Image 2.5 edit of the place plate, 21:9, cut into six views. Story Atom authors each place as six 60° views:
`radial` (from the centre looking out) or `orbital` (from outside looking in); interior wins when both exist, unless
the place is exterior-only. No lead instruction; the details are the place's fields, then:
`Tour this place as the authored Story Atom <wrap> degree views on a 21:9 2x3 grid. Segment and label each cell.
[top left cell: orbital 000° (from outside looking in) — <authored view>], … [bottom right cell: … 300° …].
Preserve layout identity across the cells. No people`
