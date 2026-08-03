# cast_reference_handler (Morpheuswire.io.md image_handlers)

## base_cast_build
White gray gradient background fullbody image of this character in safe undergarments, neutral pose. Style: {style_token_qualities}.
Subject: {cast.name} — {genotype fields}; {age}; {phenotype / physiological fields}.
World: {era}; {advancements}. Species anatomy from world.species when present.
Identity pass only — no wardrobe costume, injury dirt, carried props, or scene action.
Single subject, head to toe, front or slight three-quarter, must read clearly at small sizes.

## state build (img2img from approved base)
Character state reference conditioned on the base composite. Style: {style_token_qualities}.
Subject: {cast.name} — preserve identity from image_input[0].
Wardrobe state "{state.tag}": {wardrobe fields: headware/top/bottoms/footware or faction attire}.
Physiological / appearance deltas for this age state: {hair, stature, facial, appearance_delta}.
Neutral pose, full body, plain background. Must read clearly at small sizes.

## user_uploaded_base (any entity, any render kind off an operator upload)
An uploaded reference is the identity source of truth, so the render is an EDIT
of that image rather than a fresh interpretation. Lead with the edit instruction
and keep the FULL graph-derived prompt above underneath it — the graph data is
not cut down:
"Edit image: get a new image of this entity, maintain its identity but replace
background, outfit, pose and camera angle to set to a full body portrait head to
feet standing in front of a gradient grey background."
[insert rest of usual prompt]
