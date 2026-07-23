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
[if user_uploaded_base] Match the identity of the pictured person in the provided base reference exactly; apply only the described wardrobe/age state.
