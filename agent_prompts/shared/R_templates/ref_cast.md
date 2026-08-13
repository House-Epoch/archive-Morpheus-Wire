# cast_reference_handler (Morpheuswire.io.md image_handlers)

## base_cast_build
White gray gradient background fullbody image of this character in safe undergarments, neutral pose. Style: {style_token_qualities}.
Subject: {cast.name} — {genotype fields}; {age}; {phenotype / physiological fields}.
World: {era}; {advancements}. Species anatomy from world.species when present.
Identity pass only — no wardrobe costume, injury dirt, carried props, or scene action.
Single subject, head to toe, front or slight three-quarter, must read clearly at small sizes.

## age change (img2img from approved base)
Maintain identity of the reference image. Get a new image of a different age of life defined here [{age_of_life}]. Maintain identity and genotypes but make the age difference clear.

## state build (img2img from approved base)
Character state reference conditioned on the base composite. Style: {style_token_qualities}.
Subject: {cast.name} — preserve identity from image_input[0].
Wardrobe state "{state.tag}": {wardrobe fields: headware/top/bottoms/footware or faction attire}.
Physiological / appearance deltas for this age state: {hair, stature, facial, appearance_delta}.
Neutral pose, full body, plain background. Must read clearly at small sizes.

## user_uploaded_base (any entity, any render kind off an operator upload)
An uploaded reference is the identity source of truth, so the render is an EDIT
of that image rather than a fresh interpretation. Lead with the edit instruction:
"Edit image: get a new image of this entity, maintain its identity but replace
background, outfit, pose and camera angle to set to a full body portrait head to
feet standing in front of a gradient grey background."

For cast, the graph-derived PHYSICAL description is then dropped, not appended.
The uploaded image already answers what the genotype / phenotype / species /
appearance-delta blocks answer, and the editor model performs those descriptors
as edits — the render comes back as a different person wearing the right
clothes. So the body of an uploaded-cast prompt is:
- the edit instruction, then the style token
- "Subject: {cast.name} — exactly as pictured in the uploaded image."
- the identity lock (face, head shape, hair, fur/skin, eye colour, markings,
  species features, build, height are COPIED, never re-described)
- the age period only, as an ageing/de-ageing of the person pictured — the
  authored `physiological` fields for that age are NOT sent
- the wardrobe state, plus "wardrobe means garments only" so hair/body wording
  smuggled into a wardrobe field is ignored
- framing/background
Wardrobe and the age difference are the only things an upload may change.
