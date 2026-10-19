# Stage C: Process Scene 3 — Courage in Crimson
# Frames f_036 through f_057
# graph, api, schema, store, and all types/functions are pre-loaded

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()
LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

prov = lambda text, conf=1.0: Provenance(
    source_prose_chunk=text, generated_by="morpheus", confidence=conf, created_at=now,
)

def build_env(ld, lq, ct, src, shd, particles=None, weather=None, ambient=None, temp=None, mat=None, fg=None, mg=None, bg=None):
    return FrameEnvironment(
        lighting=FrameLighting(direction=LightingDirection(ld) if ld else None, quality=LightingQuality(lq) if lq else None,
                               color_temp=ct, motivated_source=src, shadow_behavior=shd),
        atmosphere=FrameAtmosphere(particles=particles, weather=weather, ambient_motion=ambient, temperature_feel=temp),
        materials_present=mat or [], foreground_objects=fg or [], midground_detail=mg, background_depth=bg)

COMP_MAP = {
    "F01": ("medium_close_up", "eye_level", "75mm T2.0", "static", "character"),
    "F02": ("medium_two_shot", "eye_level", "50mm T2.8", "static", "character"),
    "F04": ("close_up", "eye_level", "85mm T1.8", "subtle_drift", "character"),
    "F05": ("over_shoulder", "eye_level", "65mm T2.5", "static", "character"),
    "F06": ("wide_dialogue", "eye_level", "35mm T4.0", "static", "character"),
    "F07": ("wide", "eye_level", "24mm T5.6", "slow_pan", "environment"),
    "F08": ("close_up_detail", "eye_level", "100mm T2.0", "static", "prop"),
    "F09": ("medium_wide", "eye_level", "35mm T4.0", "tracking", "character"),
    "F10": ("medium_shot", "eye_level", "50mm T2.0", "tracking", "character"),
    "F11": ("medium_close_up", "slight_high", "50mm T2.0", "push_into_detail", "prop"),
    "F17": ("medium_shot", "eye_level", "50mm T2.8", "static", "environment"),
    "F18": ("dramatic", "eye_level", "50mm T2.0", "slow_push", "character"),
}
def build_comp(tag, ov=None):
    s, a, l, m, f = COMP_MAP.get(tag, ("medium_shot", "eye_level", "50mm T2.8", "static", "character"))
    c = FrameComposition(shot=s, angle=a, lens=l, movement=m, focus=f)
    if ov:
        for k, v in ov.items(): setattr(c, k, v)
    return c

scene_id = "scene_03"
frames = []

# f_036 — Evening market establishing
frames.append({
    "frame_id": "f_036", "sequence_index": 36, "formula_tag": "F07",
    "narrative_beat": "Paper lanterns cast warm pools of golden light across narrow walkways. Old district transformed at dusk — vendors calling wares, grills sizzling, chatter filling air. Lavender and rose sky above traditional wooden rooftops. Petey and Lyra step out of shop into cool evening air. Lyra's four ears swivel constantly, eyes wide reflecting warm lantern glow.",
    "source_text": "Paper lanterns cast warm pools of golden light. The old district has transformed — vendors call their wares, grills sizzle.",
    "location_id": "loc_015_evening_market",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "rising", "visual_flow_element": "establishment",
    "action_summary": "Petey and Lyra step into the transformed evening market — paper lanterns casting golden pools, grills sizzling, her four ears swiveling to catch the symphony of sounds as dusk paints the sky lavender and rose",
    "env": build_env("ambient", "soft", "warm_golden_lantern", "paper_lanterns_and_grill_fire", "warm_golden_pools_on_stone",
                     particles="grill_smoke", ambient="sizzling_chatter_vendor_calls", temp="cool_evening",
                     mat=["paper lanterns", "wooden stalls", "stone walkways", "grill metal"],
                     fg=["Petey and Lyra stepping out"], mg="vendor stalls with golden lanterns", bg="lavender-rose dusk sky above wooden rooftops"),
    "comp": build_comp("F07"),
})

# f_037 — Market exploration, pottery
frames.append({
    "frame_id": "f_037", "sequence_index": 37, "formula_tag": "F08",
    "narrative_beat": "Lyra at market stalls — marveling at produce pyramids of oranges, glossy eggplants. Fingers hover, not quite touching. Handmade pottery display — fingertips trace the glaze: 'It's like frozen water. But warm.' Petey watches her sensory poetry applied to everything. His city through her eyes — a place he's never seen before.",
    "source_text": "She traces the glaze: 'It's like frozen water. But warm.' His city, through her eyes, is a place he has never seen before.",
    "location_id": "loc_015_evening_market",
    "is_dialogue": True,
    "suggested_duration": 6, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Lyra traces the glaze of handmade pottery — 'frozen water, but warm' — her fingertips hovering over produce pyramids while Petey watches his familiar city become new through her wondering eyes",
    "env": build_env("ambient", "soft", "warm_golden_lantern", "paper_lanterns", "warm_diffused_on_glazed_pottery",
                     mat=["ceramic pottery", "fruit skins", "wooden crates"],
                     fg=["Lyra's fingertips on pottery glaze"], mg="market stall displays", bg="lantern-lit walkway"),
    "comp": build_comp("F08", {"shot": "ECU_on_fingers_to_medium", "movement": "drift"}),
})

# f_038 — Takoyaki discovery
frames.append({
    "frame_id": "f_038", "sequence_index": 38, "formula_tag": "F08",
    "narrative_beat": "Lyra's nose twitches. All four ears snap forward simultaneously — locked on. Body tenses with focused attention. 'What is that smell?' Takoyaki stand: vendor flips golden spherical fritters, steam rising in fragrant curls. 'Octopus balls. A street food classic.' Small paper boats drizzled with sauce, bonito flakes dancing in steam.",
    "source_text": "Her nose twitches. All four ears snap forward simultaneously. 'What is that smell?' Takoyaki stand — golden spherical fritters, steam rising.",
    "location_id": "loc_015_evening_market",
    "is_dialogue": True,
    "suggested_duration": 5, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Lyra's nose twitches, all four ears snapping forward locked on the scent — the takoyaki vendor flips golden fritters as steam rises in fragrant curls, bonito flakes dancing",
    "env": build_env("ambient", "soft", "warm_golden_and_orange_grill", "grill_fire_and_lanterns", "warm_flickering_from_grill",
                     particles="grill_smoke_steam", ambient="sizzling_frying", temp="warm_from_grill",
                     mat=["metal grill pan", "paper boat", "sauce", "bonito flakes"],
                     fg=["takoyaki fritters in pan", "steam curling"], mg="vendor at grill", bg="lantern-lit market"),
    "comp": build_comp("F08", {"shot": "ECU_on_food_to_CU_on_face"}),
})

# f_039 — Takoyaki bite reaction
frames.append({
    "frame_id": "f_039", "sequence_index": 39, "formula_tag": "F01",
    "narrative_beat": "Lyra bites takoyaki. Eyes close. Tail goes rigid. For one moment — utterly, completely still. Every nerve processing. 'Lyra?' Eyes snap open blazing with delight. 'It's crispy outside, but inside it's like a cloud made of ocean!' Small blissful sound escapes her throat. Another bite, mouth half-full, ecstatic.",
    "source_text": "She bites. Her eyes close. Her tail goes rigid. 'It's crispy outside, but inside it's like a cloud made of ocean!'",
    "location_id": "loc_015_evening_market",
    "is_dialogue": True,
    "suggested_duration": 6, "emotional_arc": "peak", "visual_flow_element": "reaction",
    "action_summary": "Lyra bites the takoyaki — eyes close, tail goes rigid in total processing stillness — then eyes snap open blazing as she declares it 'a cloud made of ocean', taking another ecstatic bite",
    "env": build_env("ambient", "soft", "warm_golden", "lanterns_and_grill", "warm_on_fur",
                     mat=["takoyaki in paper boat", "sauce"],
                     fg=["Lyra's face in rapture", "takoyaki"], mg="market stall", bg="warm lantern glow"),
    "comp": build_comp("F01", {"shot": "close_up", "movement": "subtle_push"}),
})

# f_040 — More food montage + bench conversation
frames.append({
    "frame_id": "f_040", "sequence_index": 40, "formula_tag": "F02",
    "narrative_beat": "Continuing through market — yakitori (smoky char, tail swishes approval), mochi (soft glutinous confusion), taiyaki with red bean paste ('a warm hug made edible'). Then simple wooden bench beneath paper lanterns in quieter section. They sit. Lyra still holds half-eaten taiyaki. Tail curls contentedly. 'This is the first time I've felt welcomed.' Petey adjusts glasses, flustered by her gratitude.",
    "source_text": "Yakitori, mochi, taiyaki. 'Thank you for this. This is the first time I've felt welcomed. Not stared at. Just welcomed.'",
    "location_id": "loc_015_evening_market",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "action_summary": "Food montage through market — yakitori, mochi, taiyaki — then they sit on a bench under lanterns as Lyra thanks Petey for the first welcome she's felt on Earth, tail curling contentedly",
    "env": build_env("ambient", "soft", "warm_golden_deepening", "paper_lanterns_overhead", "soft_warm_pools_on_wooden_bench",
                     ambient="distant_market_sizzle_murmur", temp="cool_evening",
                     mat=["wooden bench", "paper lanterns", "taiyaki wrapper"],
                     fg=["Lyra holding taiyaki", "Petey adjusting glasses"], mg="bench under lanterns", bg="quieter market section, warm glow"),
    "comp": build_comp("F02"),
})

# f_041 — Lyra's vulnerable story
frames.append({
    "frame_id": "f_041", "sequence_index": 41, "formula_tag": "F04",
    "narrative_beat": "Lyra's ears droop slightly. Looks down at hands. Vulnerable, measured: 'I couldn't wait. My species, we're not built for confinement. Every instinct screaming to move, to escape, to breathe.' Tail twitches with memory. Shaky breath. 'But also liberating. The moment I broke atmosphere, I was alive.' Petey: 'That must have been terrifying.' Companionable silence. Market humming gently around them.",
    "source_text": "I couldn't wait. My species, we're not built for confinement. Every instinct screaming to escape. But also liberating.",
    "location_id": "loc_015_evening_market",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "static", "visual_flow_element": "dialogue",
    "action_summary": "Lyra's ears droop as she looks at her hands, sharing her story of confinement and escape — tail twitching with the memory, voice cracking — then steadying as she describes the liberation of breaking atmosphere",
    "env": build_env("ambient", "soft", "warm_golden_deepening", "paper_lanterns", "warm_soft_shadows",
                     ambient="distant_market_murmur", temp="cool_evening",
                     mat=["wooden bench", "paper lanterns"],
                     fg=["Lyra's hands in lap", "drooping ears"], mg="bench under lanterns", bg="evening market fading to quiet"),
    "comp": build_comp("F04"),
})

# f_042 — Magla Coalition exposition
frames.append({
    "frame_id": "f_042", "sequence_index": 42, "formula_tag": "F05",
    "narrative_beat": "Lyra brightens. Explains the Magla Coalition — ancient species seeded hundreds of thousands of worlds. Variations of themselves across the galaxy. All began to communicate. Coalition born. 'Distant cousins. Separated by time and space, but family nonetheless.' Petey absorbs this — eyes drift upward to stars emerging above market lanterns. Same stars from his park bench. New meaning.",
    "source_text": "Distant cousins. Separated by time and space, but family nonetheless. Petey's eyes drift to the stars above the lanterns.",
    "location_id": "loc_015_evening_market",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "action_summary": "Lyra brightens explaining the Magla Coalition's cosmic family tree — Petey absorbs the vastness, his eyes drifting upward to the same stars he watched from his park bench, now filled with new meaning",
    "env": build_env("top", "soft", "warm_golden_and_cool_starlight", "lanterns_below_stars_above", "dual_warm_below_cool_above",
                     mat=["wooden bench", "paper lanterns"],
                     fg=["Lyra gesturing upward"], mg="Petey gazing at emerging stars", bg="stars emerging above lanterns and rooftops"),
    "comp": build_comp("F05", {"movement": "slow_tilt_up"}),
})

# f_043 — Sushi restaurant entrance, fish tank
frames.append({
    "frame_id": "f_043", "sequence_index": 43, "formula_tag": "F07",
    "narrative_beat": "Small traditional sushi establishment. Low wooden counter, serene atmosphere. Polite host greets with bow. Petey slides onto cushioned stool. But Lyra has stopped mid-step. Four ears locked forward. Body rigid with focus. Pupils dilated. Tail swishing slowly — predator locked onto prey. Large fish tank built into wall, live fish swimming lazily, scales catching ambient light.",
    "source_text": "Petey slides onto the stool. But Lyra has stopped. Her four ears are locked forward. Body rigid. A large fish tank built into the wall.",
    "location_id": "loc_016_sushi_restaurant",
    "suggested_duration": 6, "emotional_arc": "rising", "visual_flow_element": "establishment",
    "action_summary": "Petey settles onto his stool but Lyra freezes mid-step — four ears locked, body rigid, pupils dilated as a predator, tail swishing slowly at the live fish tank built into the wall",
    "env": build_env("ambient", "soft", "warm_amber", "low_ambient_restaurant_lighting", "soft_reflections_on_polished_wood",
                     mat=["polished wood counter", "glass fish tank", "ceramic", "cushioned stool"],
                     fg=["fish tank with swimming fish"], mg="sushi counter, host bowing", bg="serene restaurant interior"),
    "comp": build_comp("F07", {"shot": "medium_wide"}),
})

# f_044 — Fish grab
frames.append({
    "frame_id": "f_044", "sequence_index": 44, "formula_tag": "F10",
    "narrative_beat": "In one fluid startlingly fast motion — Lyra plunges hand into tank. Grabs a fish. Brings to mouth. Sharp teeth sink in with satisfied crunch. Restaurant goes silent. Diners stare — chopsticks frozen mid-air. Host's eyes go wide. Lyra sits beside Petey, fish clamped in jaws, guileless satisfaction.",
    "source_text": "Lyra plunges her hand into the tank. Grabs a fish. Bites down. The restaurant goes silent.",
    "location_id": "loc_016_sushi_restaurant",
    "suggested_duration": 5, "emotional_arc": "peak", "visual_flow_element": "action",
    "action_summary": "Lyra's hand plunges into the fish tank in one startlingly fast motion — she grabs a fish and bites down with sharp teeth as the entire restaurant freezes in stunned silence",
    "env": build_env("ambient", "soft", "warm_amber", "restaurant_ambient", "frozen_moment_lighting",
                     mat=["glass tank", "fish scales", "water splash", "polished counter"],
                     fg=["Lyra's hand in tank", "fish"], mg="frozen diners", bg="restaurant interior"),
    "comp": build_comp("F10", {"shot": "wide_to_close", "movement": "fast_whip"}),
})

# f_045 — Petey laughs
frames.append({
    "frame_id": "f_045", "sequence_index": 45, "formula_tag": "F01",
    "narrative_beat": "Petey looks up. This elegant radiant being sitting primly at a sushi counter with a whole raw wiggling fish in her mouth. It breaks him. He bursts out laughing — deep, uncontrollable, shaking his whole body, bending forward on his stool. 'What?' she asks, muffled by fish. 'You don't just grab the fish. They prepare it for you!'",
    "source_text": "He bursts out laughing. A deep, uncontrollable laugh. 'Lyra — you don't just grab the fish.'",
    "location_id": "loc_016_sushi_restaurant",
    "is_dialogue": True,
    "suggested_duration": 6, "emotional_arc": "release", "visual_flow_element": "reaction",
    "action_summary": "Petey bursts into deep uncontrollable laughter bending forward on his stool — Lyra sits primly with a whole fish in her mouth asking 'What?' as the absurdity of the moment overwhelms him",
    "env": build_env("ambient", "soft", "warm_amber", "restaurant_ambient", "warm_on_laughing_face",
                     mat=["polished counter", "stools"],
                     fg=["Petey doubled over laughing"], mg="Lyra with fish in mouth, confused", bg="frozen diners beginning to smile"),
    "comp": build_comp("F01", {"shot": "medium_two_shot"}),
})

# f_046 — Chef embraces enthusiasm
frames.append({
    "frame_id": "f_046", "sequence_index": 46, "formula_tag": "F02",
    "narrative_beat": "Head chef emerges — silver hair, pristine white uniform, stern expression. Looks at Lyra. At the fish. Stern expression cracks. Wide delighted grin: 'You have passion. I like you.' Takes fish gently. 'Let me prepare this properly. Next time, please ask first.' Lyra's ears perk, hope returning.",
    "source_text": "The stern expression cracks. 'You have passion. I like you.' He takes the fish. 'Let me prepare this properly.'",
    "location_id": "loc_016_sushi_restaurant",
    "is_dialogue": True,
    "suggested_duration": 6, "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "action_summary": "The stern sushi chef emerges, looks at Lyra and the fish — his stern face cracks into a delighted grin as he takes the fish gently and promises to prepare it properly",
    "env": build_env("ambient", "soft", "warm_amber", "restaurant_and_prep_station", "warm_professional",
                     mat=["chef uniform white fabric", "fish scales", "polished counter"],
                     fg=["chef taking fish from Lyra's hands"], mg="Lyra with ears perking, Petey still grinning", bg="sushi prep station"),
    "comp": build_comp("F02"),
})

# f_047 — Culinary procession
frames.append({
    "frame_id": "f_047", "sequence_index": 47, "formula_tag": "F08",
    "narrative_beat": "Culinary procession. Toro — melting on tongue, Lyra's eyes close, tail goes limp with pleasure. Uni — briny sweetness, head tilts processing. Amaebi — ears flutter involuntarily. Unagi — hand pressed to chest, overwhelmed. 'How do you live here and not eat this every single day?' Other diners listening, smiling. Elderly couple — woman's eyes glistening.",
    "source_text": "Toro that melts. Uni — briny sweetness. Amaebi — ears flutter. Unagi — hand pressed to chest. 'How do you not eat this every day?'",
    "location_id": "loc_016_sushi_restaurant",
    "is_dialogue": True,
    "suggested_duration": 8, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "A culinary procession — Lyra's eyes close for toro, head tilts for uni, ears flutter for amaebi, hand presses to chest for unagi — other diners smiling, an elderly woman's eyes glistening at her unfiltered joy",
    "env": build_env("ambient", "soft", "warm_amber", "restaurant_ambient_and_prep_light", "warm_polished_wood_reflections",
                     mat=["ceramic sushi plates", "fish on rice", "polished wood counter", "chopsticks"],
                     fg=["sushi pieces on plates"], mg="Lyra reacting, Petey watching", bg="diners smiling, elderly couple"),
    "comp": build_comp("F08", {"shot": "ECU_food_to_CU_face_montage", "movement": "drift"}),
})

# f_048 — Otoro offering
frames.append({
    "frame_id": "f_048", "sequence_index": 48, "formula_tag": "F18",
    "narrative_beat": "Final piece: beautiful otoro glistening on rice. Chef places it with small bow. Lyra looks at it. Then at Petey. Ears tilt — that thoughtful gesture. Something shifts. Decision made with heart. She picks up the piece with chopsticks — practiced, improving. Holds it across the narrow space. 'You should have it.' 'Lyra, it's for you.' 'In my culture, offering the last piece is a sign of affection.' Air stills. Lanterns reflected in polished wood. Petey feels cheeks warm. Leans forward. Takes it from her chopsticks with his — two pairs meeting between two worlds. Intimate precision. He eats. 'Thank you, Lyra.' Her shy radiant smile. Tail's slow contented swish beneath counter.",
    "source_text": "In my culture, offering the last piece is a sign of affection. He takes the piece from her chopsticks with his own. 'Thank you, Lyra.'",
    "location_id": "loc_016_sushi_restaurant",
    "is_dialogue": True,
    "suggested_duration": 12, "emotional_arc": "peak", "visual_flow_element": "weight",
    "action_summary": "Lyra picks up the final otoro with practiced chopsticks and offers it across the space — 'a sign of affection' — Petey leans forward, takes it from her chopsticks with intimate precision, two pairs meeting between two worlds",
    "env": build_env("ambient", "soft", "warm_amber_intimate", "restaurant_low_light_lanterns_reflecting", "warm_reflections_on_polished_wood",
                     mat=["polished wood counter", "ceramic plate", "bamboo chopsticks", "rice"],
                     fg=["otoro on chopsticks bridging the gap", "two pairs of chopsticks meeting"], mg="Lyra and Petey's faces close", bg="paper lanterns reflected in counter, quiet restaurant"),
    "comp": build_comp("F18", {"shot": "ECU_chopsticks_to_CU_eyes", "movement": "slow_push", "lens": "85mm T1.4"}),
})

# f_049 — Walk to hotel
frames.append({
    "frame_id": "f_049", "sequence_index": 49, "formula_tag": "F09",
    "narrative_beat": "They leave the restaurant. Chef waves from doorway. Market quieter — vendors packing up, lanterns glowing softly in deepening night. Walking side by side. Connection shifted beyond professional — something deeper neither has words for. Footsteps falling into rhythm on stone walkway. Paper lanterns casting golden pools they move through, one after another.",
    "source_text": "They walk in comfortable silence. Their footsteps fall into rhythm on the stone walkway, paper lanterns casting golden light.",
    "location_id": "loc_015_evening_market",
    "suggested_duration": 7, "emotional_arc": "falling", "visual_flow_element": "motion",
    "action_summary": "Petey and Lyra walk side by side through the quieting market — footsteps falling into rhythm on stone, moving through pools of lantern light one after another in comfortable wordless connection",
    "env": build_env("ambient", "soft", "warm_golden_dimming", "paper_lanterns_fading", "soft_golden_pools_on_stone",
                     ambient="distant_packing_sounds", temp="cool_night",
                     mat=["stone walkway", "paper lanterns", "wooden shutters"],
                     fg=["two figures walking in rhythm"], mg="shuttered vendor stalls", bg="deepening night sky, dimming lanterns"),
    "comp": build_comp("F09", {"shot": "medium_wide_tracking", "movement": "slow_tracking"}),
})

# f_050 — Hotel goodbye
frames.append({
    "frame_id": "f_050", "sequence_index": 50, "formula_tag": "F04",
    "narrative_beat": "Modest building in quiet neighborhood. They stop at entrance. Lyra turns: 'Thank you, Petey. For everything. For tonight. For seeing me.' Petey adjusts glasses, genuine smile: 'It was my pleasure.' She opens the door.",
    "source_text": "Thank you, Petey. For everything. For seeing me. He adjusts his glasses: 'It was my pleasure.'",
    "location_id": "loc_012_hotel_room",
    "is_dialogue": True,
    "suggested_duration": 6, "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "action_summary": "Lyra turns at the hotel entrance — 'Thank you for seeing me' — Petey adjusts his glasses with a genuine smile as she opens the door, a moment suspended between them",
    "env": build_env("ambient", "soft", "cool_night_with_warm_entrance_light", "hotel_entrance_light", "warm_spill_from_doorway",
                     mat=["building facade", "door handle"],
                     fg=["Lyra turning to Petey"], mg="hotel entrance", bg="quiet night street"),
    "comp": build_comp("F04"),
})

# f_051 — Barren room glimpse
frames.append({
    "frame_id": "f_051", "sequence_index": 51, "formula_tag": "F08",
    "narrative_beat": "For one moment before the door closes, Petey catches a glimpse: stark white walls. Single bed. Small lamp. Nothing else. No personal items, no warmth. A sterile space for a stranger. The door clicks shut. Petey stands staring. The image of the empty room burns in his mind. She is truly alone.",
    "source_text": "Stark white walls. A single bed. A small lamp. Nothing else. The door clicks shut. She is truly alone.",
    "location_id": "loc_012_hotel_room",
    "suggested_duration": 5, "emotional_arc": "falling", "visual_flow_element": "weight",
    "action_summary": "Through the closing door Petey glimpses the barren room — stark white walls, single bed, nothing — the door clicks shut and he stands staring, the image of her aloneness burning into his mind",
    "env": build_env("side_right", "harsh", "cool_white_sterile", "small_lamp_and_overhead", "flat_clinical_shadows",
                     mat=["white walls", "single bed linen", "lamp metal", "bare floor"],
                     fg=["closing door gap revealing barren room"], mg="single bed, small lamp", bg="stark white walls, emptiness"),
    "comp": build_comp("F08", {"shot": "medium_through_doorway_to_CU_petey", "movement": "static_then_slow_push"}),
})

# f_052 — Petey walks back, determination
frames.append({
    "frame_id": "f_052", "sequence_index": 52, "formula_tag": "F09",
    "narrative_beat": "Petey walks back through quiet streets. Cardigan pulled tight. Market stalls shuttered, lanterns dimming. His reflection in dark shop windows. Mind racing — her story, the crash, the mockery, that barren room. A temporary cage for someone whose soul craves freedom. By the time his shop appears — warm wood, elegant window — fierce determination has settled.",
    "source_text": "He thinks of that barren hotel room. A fierce determination has settled in his chest. He unlocks the door.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 7, "emotional_arc": "rising", "visual_flow_element": "motion",
    "action_summary": "Petey walks back through shuttered streets with fierce determination building — reflecting on her story, the mockery, the barren room — until his shop appears and he unlocks the door with purpose",
    "env": build_env("ambient", "soft", "cool_night", "street_lights_and_shop_glow", "reflections_in_dark_glass",
                     ambient="quiet_night_sounds", temp="cool_night",
                     mat=["stone walkway", "dark glass windows", "wooden shop front", "brass lock"],
                     fg=["Petey's reflection in glass"], mg="shuttered market stalls", bg="warm glow of his shop in distance"),
    "comp": build_comp("F09", {"movement": "slow_tracking_then_static"}),
})

# f_053 — Pattern and cutting
frames.append({
    "frame_id": "f_053", "sequence_index": 53, "formula_tag": "F11",
    "narrative_beat": "Worklamp floods cutting table with warm yellow light. Pattern paper spread across scarred surface. Measurements translated into precise paper templates — ear apertures, tail gusset, bias cut. Charcoal pencil moves with quiet intensity. Hours compress. Dupioni silk unrolls — rich deep crimson like spilled sunset. Pattern pieces laid with surgical precision. Snip of shears — crisp, decisive — raw material becoming nascent forms.",
    "source_text": "Pattern paper across the table. The dupioni silk unrolls — a rich, deep crimson. The snip of his shears, crisp, decisive.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 8, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Petey spreads pattern paper, translating measurements into precise templates — the crimson dupioni silk unrolls like spilled sunset as his shears make crisp decisive cuts, each piece a puzzle fitting Lyra's unique form",
    "env": build_env("side_left", "soft", "warm_yellow_lamp", "worklamp_on_cutting_table", "warm_pool_on_scarred_wood_and_crimson_silk",
                     mat=["scarred wood table", "pattern paper", "crimson dupioni silk", "steel shears", "charcoal pencil"],
                     fg=["shears cutting crimson silk", "pattern pieces"], mg="cutting table under warm lamp", bg="dark shop interior, fabric bolts in shadow"),
    "comp": build_comp("F11", {"shot": "ECU_shears_to_medium", "movement": "drift"}),
})

# f_054 — Sewing montage
frames.append({
    "frame_id": "f_054", "sequence_index": 54, "formula_tag": "F11",
    "narrative_beat": "Sewing machine whirs — steady companion. Bodice taking shape, boning for structure without restriction. Hidden tail gusset — discreet marvel of engineering. Collar designed to frame four ears, multiple fittings on mannequin. Invisible zipper blending into clean lines. Dye bath — crimson and carmine pigments. Seams, darts, precise thread tension. He consults notes, sketches, memory of Lyra — her posture, gestures, ear tilt, expressive tail. Strong black tea growing cold beside machine.",
    "source_text": "Sewing machine whirs. Bodice, boning, hidden tail gusset, collar framing ears, invisible zipper. He pours it all into the fabric.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 10, "emotional_arc": "rising", "visual_flow_element": "action",
    "action_summary": "Sewing machine whirs as Petey shapes the bodice with boning, crafts the hidden tail gusset, designs the ear-framing collar — consulting sketches and memory, pouring love into every stitch as cold tea sits forgotten",
    "env": build_env("side_left", "soft", "warm_yellow_lamp", "worklamp_and_sewing_machine_light", "warm_focused_pool",
                     particles="fabric_dust", ambient="sewing_machine_whirring",
                     mat=["crimson silk", "thread", "boning", "mannequin form", "sewing machine metal", "ceramic tea cup"],
                     fg=["needle through crimson silk", "cold tea cup"], mg="Petey hunched over machine", bg="mannequin with dress taking shape"),
    "comp": build_comp("F11", {"shot": "ECU_needle_to_medium_montage", "movement": "varied_drift"}),
})

# f_055 — Dawn, dress complete
frames.append({
    "frame_id": "f_055", "sequence_index": 55, "formula_tag": "F07",
    "narrative_beat": "First hint of dawn through shop windows — soft mauves and greys. Warm lamplight mingles with new cool morning light. The dress hangs on padded hanger — vibrant crimson splash against muted workshop. Bias-cut flowing silk, hidden tail gusset, ear-framing collar, every line deliberate, every stitch a declaration. Complete.",
    "source_text": "The dress hangs on a padded hanger. A vibrant splash of crimson against the muted backdrop. Complete.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 8, "emotional_arc": "peak", "visual_flow_element": "weight",
    "action_summary": "Dawn light creeps through shop windows, mixing mauve and grey with warm lamplight — the completed crimson dress hangs on its hanger, a vibrant declaration against the muted workshop backdrop",
    "env": build_env("side_right", "soft", "mauve_grey_dawn_plus_warm_lamp", "dawn_through_windows_and_worklamp", "mixed_cool_dawn_warm_lamp",
                     particles="dust_motes_in_first_light", temp="cool_dawn",
                     mat=["crimson dupioni silk", "padded hanger", "warm wood", "glass windows"],
                     fg=["crimson dress on hanger catching dawn light"], mg="workshop surfaces", bg="windows with mauve-grey dawn sky"),
    "comp": build_comp("F07", {"shot": "medium_on_dress_widening", "movement": "slow_pull_back"}),
})

# f_056 — Petey asleep
frames.append({
    "frame_id": "f_056", "sequence_index": 56, "formula_tag": "F18",
    "narrative_beat": "Petey sits back. Muscles aching, eyes burning. Cleans glasses one last time — morning light on lenses. Quiet pride. Means to just rest his eyes. Exhaustion claims him. Slumps forward, head on arms atop cutting table. The dress hangs before him like a crimson guardian. Dawn light catches folds, turning silk to living flame. Cedar and lavender and crimson dye scent. Town stirs outside.",
    "source_text": "Exhaustion claims him. He slumps forward. The dress hangs like a crimson guardian. Dawn light catches its folds, turning the silk to living flame.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 10, "emotional_arc": "release", "visual_flow_element": "weight",
    "action_summary": "Petey cleans his glasses one last time, then exhaustion claims him — he slumps forward over the cutting table as the crimson dress hangs sentinel before him, dawn light turning silk to living flame",
    "env": build_env("side_right", "soft", "mauve_grey_dawn_warming", "dawn_light_strengthening", "soft_warm_growing_on_crimson",
                     particles="dust_motes", ambient="town_stirring_outside", temp="cool_dawn_warming",
                     mat=["scarred wood table", "crimson silk catching light", "cedar scent", "lavender", "glass lenses"],
                     fg=["Petey slumped on table, head on arms"], mg="crimson dress on hanger lit by dawn", bg="windows with strengthening dawn light"),
    "comp": build_comp("F18", {"shot": "medium_with_dress_in_background", "movement": "slow_pull_back_to_wide", "lens": "50mm T2.0"}),
})

# f_057 — Final poetic image
frames.append({
    "frame_id": "f_057", "sequence_index": 57, "formula_tag": "F07",
    "narrative_beat": "Wide: the shop breathes around him — cedar and lavender and crimson dye. Petey sleeps. The dress stands sentinel. Somewhere in a barren hotel room, Lyra sleeps too, unaware. Between a sleeping tailor and a crimson dress, something new has been stitched into being — fragile, luminous, waiting to be worn. Morning comes. The world turns.",
    "source_text": "Between a sleeping tailor and a crimson dress, something new has been stitched into being — fragile, luminous, and waiting to be worn.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 10, "emotional_arc": "release", "visual_flow_element": "establishment",
    "action_summary": "The camera pulls back to reveal the full tableau — sleeping tailor at his table, crimson dress catching strengthening dawn, the shop breathing cedar and lavender around them both as morning comes",
    "env": build_env("side_right", "soft", "warm_golden_dawn", "strengthening_dawn_through_windows", "golden_dawn_on_crimson_silk_and_sleeping_figure",
                     particles="dust_motes_in_golden_dawn", ambient="birds_beginning_town_waking", temp="warming_dawn",
                     mat=["warm wood", "crimson silk", "cedar", "lavender", "glass"],
                     fg=["Petey slumped sleeping"], mg="crimson dress on hanger, golden dawn light", bg="full shop interior — fabric bolts, arched windows, strengthening morning"),
    "comp": build_comp("F07", {"shot": "wide_tableau", "movement": "very_slow_pull_back", "lens": "24mm T4.0"}),
})

# ═══════════════════════════════════════════════════════════════════════════════
# UPSERT ALL FRAMES
# ═══════════════════════════════════════════════════════════════════════════════

for i, f in enumerate(frames):
    fid = f["frame_id"]
    if i == 0:
        f["previous_frame_id"] = "f_035"  # last frame of scene 2
        if "f_035" in graph.frames:
            graph.frames["f_035"].next_frame_id = fid
    else:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
        if frames[i-1].get("location_id") == f.get("location_id"):
            f["continuity_chain"] = True
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]

    frame_node = FrameNode(
        frame_id=fid, scene_id=scene_id, sequence_index=f["sequence_index"],
        formula_tag=FormulaTag(f["formula_tag"]),
        narrative_beat=f["narrative_beat"], source_text=f["source_text"],
        location_id=f.get("location_id"), is_dialogue=f.get("is_dialogue", False),
        environment=f.get("env", FrameEnvironment()),
        composition=f.get("comp", FrameComposition()),
        emotional_arc=EmotionalArc(f.get("emotional_arc", "static")),
        visual_flow_element=f.get("visual_flow_element"),
        suggested_duration=f.get("suggested_duration"),
        action_summary=f.get("action_summary", ""),
        continuity_chain=f.get("continuity_chain", False),
        previous_frame_id=f.get("previous_frame_id"),
        next_frame_id=f.get("next_frame_id"),
        provenance=prov(f["source_text"]),
    )
    graph.frames[fid] = frame_node
    graph.frame_order.append(fid)
    if scene_id in graph.scenes:
        if fid not in graph.scenes[scene_id].frame_ids:
            graph.scenes[scene_id].frame_ids.append(fid)
            graph.scenes[scene_id].frame_count = len(graph.scenes[scene_id].frame_ids)

print(f"Scene 3: {len(frames)} frames upserted")

# ═══════════════════════════════════════════════════════════════════════════════
# CAST FRAME STATES
# ═══════════════════════════════════════════════════════════════════════════════

# Lyra (f_036-f_051) — clothing persists as rumpled from Scene 2
lyra_s3 = [
    ("f_036", {"frame_role": "subject", "posture": "standing", "emotion": "breathless_awe", "emotion_intensity": 0.8,
               "spatial_position": "center_frame", "action": "steps_into_market_ears_swivel_eyes_wide_reflecting_lanterns",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_037", {"frame_role": "subject", "posture": "standing", "emotion": "sensory_wonder", "emotion_intensity": 0.7,
               "action": "traces_pottery_glaze_hovers_over_produce",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_038", {"frame_role": "subject", "posture": "standing", "emotion": "focused_predatory_curiosity", "emotion_intensity": 0.8,
               "action": "nose_twitches_all_four_ears_snap_forward_body_tenses",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_039", {"frame_role": "subject", "posture": "standing", "emotion": "pure_rapture", "emotion_intensity": 1.0,
               "action": "bites_takoyaki_eyes_close_tail_rigid_then_blazing_delight",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_040", {"frame_role": "subject", "posture": "sitting", "emotion": "grateful_warmth", "emotion_intensity": 0.7,
               "action": "sits_on_bench_holds_taiyaki_tail_curls_contentedly_thanks_petey",
               "spatial_position": "center_left",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_041", {"frame_role": "subject", "posture": "sitting", "emotion": "vulnerable_honesty", "emotion_intensity": 0.7,
               "action": "ears_droop_looks_at_hands_shares_story_tail_twitches_with_memory",
               "eye_direction": "downward_at_hands",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_042", {"frame_role": "subject", "posture": "sitting", "emotion": "bright_wonder", "emotion_intensity": 0.6,
               "action": "brightens_explains_coalition_gestures_upward",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_043", {"frame_role": "subject", "posture": "standing", "emotion": "predatory_focus", "emotion_intensity": 0.9,
               "action": "stops_mid_step_ears_locked_body_rigid_pupils_dilated_tail_slow_swish",
               "spatial_position": "foreground",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_044", {"frame_role": "subject", "posture": "sitting", "emotion": "instinctive_satisfaction", "emotion_intensity": 0.9,
               "action": "plunges_hand_into_tank_grabs_fish_bites_with_sharp_teeth_sits_with_guileless_satisfaction",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_045", {"frame_role": "subject", "posture": "sitting", "emotion": "confused_then_mortified", "emotion_intensity": 0.7,
               "action": "asks_what_muffled_by_fish_ears_flatten_in_mortification_removes_fish",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_046", {"frame_role": "subject", "posture": "sitting", "emotion": "hope_returning", "emotion_intensity": 0.6,
               "action": "ears_perk_as_chef_embraces_enthusiasm",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_047", {"frame_role": "subject", "posture": "sitting", "emotion": "ecstatic_food_rapture", "emotion_intensity": 0.9,
               "action": "eyes_close_for_toro_head_tilts_for_uni_ears_flutter_for_amaebi_hand_on_chest_for_unagi",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_048", {"frame_role": "subject", "posture": "sitting", "emotion": "tender_vulnerable_affection", "emotion_intensity": 1.0,
               "action": "picks_up_otoro_with_chopsticks_holds_across_gap_offers_to_petey",
               "facing_direction": "toward_petey", "eye_direction": "holding_petey_gaze",
               "props_interacted": ["prop_013_chopsticks"],
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_049", {"frame_role": "subject", "posture": "walking", "emotion": "quiet_deep_contentment", "emotion_intensity": 0.7,
               "action": "walks_beside_petey_footsteps_in_rhythm",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_050", {"frame_role": "subject", "posture": "standing", "emotion": "grateful_soft_love", "emotion_intensity": 0.9,
               "action": "turns_at_entrance_thanks_for_seeing_me_opens_door",
               "facing_direction": "toward_petey",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
    ("f_051", {"frame_role": "background", "posture": "standing", "emotion": "alone_but_warm", "emotion_intensity": 0.5,
               "spatial_position": "through_doorway",
               "clothing_state": "changed", "clothing_current": ["rumpled stained black shorts", "rumpled stained white crop t-shirt"]}),
]

for fid, m in lyra_s3:
    state = CastFrameState(
        cast_id="cast_003_lyra", frame_id=fid,
        frame_role=CastFrameRole(m.get("frame_role", "subject")),
        action=m.get("action"), posture=Posture(m["posture"]) if "posture" in m else None,
        facing_direction=m.get("facing_direction"), spatial_position=m.get("spatial_position"),
        eye_direction=m.get("eye_direction"), emotion=m.get("emotion"), emotion_intensity=m.get("emotion_intensity"),
        clothing_state=m.get("clothing_state", "base"), clothing_current=m.get("clothing_current", []),
        props_held=m.get("props_held", []), props_interacted=m.get("props_interacted", []),
        delta_fields=list(m.keys()), provenance=prov(f"Lyra state at {fid}"),
    )
    graph.cast_frame_states[f"cast_003_lyra@{fid}"] = state
    if fid in graph.frames: graph.frames[fid].cast_states.append(state)

print(f"  Lyra: {len(lyra_s3)} frame states")

# Petey (f_036-f_057)
petey_s3 = [
    ("f_036", {"frame_role": "subject", "posture": "walking", "emotion": "warm_anticipation", "emotion_intensity": 0.6,
               "spatial_position": "center_right", "action": "steps_out_with_lyra_watching_her_wonder",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_037", {"frame_role": "background", "posture": "walking", "emotion": "fascinated_discovery", "emotion_intensity": 0.6,
               "action": "watches_lyra_see_his_city_anew",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_038", {"frame_role": "background", "emotion": "amused_warmth", "emotion_intensity": 0.5, "action": "follows_lyras_gaze_to_takoyaki",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_039", {"frame_role": "object", "posture": "standing", "emotion": "concerned_then_delighted", "emotion_intensity": 0.7,
               "action": "asks_lyra_if_shes_ok_then_warmed_by_her_rapture",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_040", {"frame_role": "subject", "posture": "sitting", "emotion": "flustered_gratitude", "emotion_intensity": 0.6,
               "action": "adjusts_glasses_flustered_by_her_gratitude", "spatial_position": "center_right",
               "props_interacted": ["prop_014_petey_glasses"],
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_041", {"frame_role": "object", "posture": "sitting", "emotion": "thoughtful_kind", "emotion_intensity": 0.6,
               "action": "listens_intently_to_her_story",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_042", {"frame_role": "subject", "posture": "sitting", "emotion": "cosmic_awe", "emotion_intensity": 0.7,
               "action": "absorbs_coalition_story_eyes_drift_to_stars_above", "eye_direction": "upward_at_stars",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_043", {"frame_role": "background", "posture": "sitting", "emotion": "casual_then_alarm", "emotion_intensity": 0.5,
               "action": "slides_onto_stool_then_sees_lyra_frozen_stomach_drops",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_044", {"frame_role": "object", "posture": "sitting", "emotion": "shock", "emotion_intensity": 0.8,
               "action": "watches_lyra_grab_fish_in_disbelief",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_045", {"frame_role": "subject", "posture": "sitting", "emotion": "uncontrollable_mirth", "emotion_intensity": 1.0,
               "action": "bursts_laughing_deep_uncontrollable_bends_forward_shaking",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_046", {"frame_role": "background", "posture": "sitting", "emotion": "relieved_amused", "emotion_intensity": 0.6,
               "action": "still_grinning_watches_chef_embrace_lyra",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_047", {"frame_role": "object", "posture": "sitting", "emotion": "warm_chest_watching_joy", "emotion_intensity": 0.7,
               "action": "watches_her_food_rapture_warmth_spreading",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_048", {"frame_role": "subject", "posture": "sitting", "emotion": "moved_tender", "emotion_intensity": 0.9,
               "action": "cheeks_warm_leans_forward_takes_otoro_from_her_chopsticks_with_intimate_precision",
               "facing_direction": "toward_lyra", "eye_direction": "holding_lyra_gaze",
               "props_interacted": ["prop_013_chopsticks"],
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_049", {"frame_role": "subject", "posture": "walking", "emotion": "deep_quiet_connection", "emotion_intensity": 0.7,
               "action": "walks_beside_lyra_in_rhythm_comfortable_silence",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_050", {"frame_role": "subject", "posture": "standing", "emotion": "genuine_warmth", "emotion_intensity": 0.7,
               "action": "adjusts_glasses_genuine_smile_my_pleasure",
               "props_interacted": ["prop_014_petey_glasses"],
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_051", {"frame_role": "subject", "posture": "standing", "emotion": "heartbreak", "emotion_intensity": 0.9,
               "action": "glimpses_barren_room_stares_at_closed_door_image_burning",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_052", {"frame_role": "subject", "posture": "walking", "emotion": "fierce_determination", "emotion_intensity": 0.9,
               "action": "walks_back_mind_racing_cardigan_tight_determination_settling",
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest", "trousers", "cardigan"]}),
    ("f_053", {"frame_role": "subject", "posture": "standing", "emotion": "focused_intensity", "emotion_intensity": 0.8,
               "action": "spreads_pattern_paper_cuts_crimson_silk_with_precision",
               "props_interacted": ["prop_011_crimson_silk"],
               "clothing_state": "changed", "clothing_current": ["button-down shirt", "vest (removed)", "trousers", "rolled sleeves"]}),
    ("f_054", {"frame_role": "subject", "posture": "hunched", "emotion": "devoted_concentration", "emotion_intensity": 0.9,
               "action": "hunched_over_sewing_machine_stitching_bodice_gusset_collar",
               "props_interacted": ["prop_011_crimson_silk"],
               "clothing_state": "changed", "clothing_current": ["button-down shirt rolled sleeves", "trousers"]}),
    ("f_055", {"frame_role": "background", "posture": "sitting", "emotion": "quiet_pride", "emotion_intensity": 0.7,
               "action": "sits_back_surveys_completed_dress", "eye_direction": "at_dress",
               "clothing_state": "changed", "clothing_current": ["button-down shirt rolled sleeves", "trousers"]}),
    ("f_056", {"frame_role": "subject", "posture": "hunched", "emotion": "exhausted_peace", "emotion_intensity": 0.5,
               "action": "cleans_glasses_slumps_forward_head_on_arms_asleep",
               "props_interacted": ["prop_014_petey_glasses"],
               "clothing_state": "changed", "clothing_current": ["button-down shirt rolled sleeves", "trousers"]}),
    ("f_057", {"frame_role": "subject", "posture": "hunched", "emotion": "sleeping_devotion", "emotion_intensity": 0.3,
               "action": "sleeping_slumped_over_cutting_table",
               "clothing_state": "changed", "clothing_current": ["button-down shirt rolled sleeves", "trousers"]}),
]

for fid, m in petey_s3:
    state = CastFrameState(
        cast_id="cast_002_petey", frame_id=fid,
        frame_role=CastFrameRole(m.get("frame_role", "subject")),
        action=m.get("action"), posture=Posture(m["posture"]) if "posture" in m else None,
        facing_direction=m.get("facing_direction"), spatial_position=m.get("spatial_position"),
        eye_direction=m.get("eye_direction"), emotion=m.get("emotion"), emotion_intensity=m.get("emotion_intensity"),
        clothing_state=m.get("clothing_state", "base"), clothing_current=m.get("clothing_current", []),
        props_held=m.get("props_held", []), props_interacted=m.get("props_interacted", []),
        delta_fields=list(m.keys()), provenance=prov(f"Petey state at {fid}"),
    )
    graph.cast_frame_states[f"cast_002_petey@{fid}"] = state
    if fid in graph.frames: graph.frames[fid].cast_states.append(state)

print(f"  Petey: {len(petey_s3)} frame states")

# Sushi Chef (f_046-f_047)
for fid, m in [
    ("f_046", {"frame_role": "subject", "posture": "standing", "emotion": "stern_then_delighted", "emotion_intensity": 0.7,
               "spatial_position": "behind_counter", "action": "emerges_stern_face_cracks_to_grin_takes_fish_prepares"}),
    ("f_047", {"frame_role": "background", "posture": "standing", "emotion": "passionate_pride", "emotion_intensity": 0.6,
               "action": "prepares_dish_after_dish_energized_by_enthusiasm"}),
    ("f_048", {"frame_role": "background", "posture": "standing", "emotion": "warm_respect", "emotion_intensity": 0.5,
               "action": "places_final_otoro_with_small_bow"}),
]:
    state = CastFrameState(
        cast_id="cast_007_sushi_chef", frame_id=fid,
        frame_role=CastFrameRole(m["frame_role"]),
        action=m.get("action"), posture=Posture(m["posture"]) if "posture" in m else None,
        spatial_position=m.get("spatial_position"), emotion=m.get("emotion"), emotion_intensity=m.get("emotion_intensity"),
        clothing_state="base", delta_fields=list(m.keys()), provenance=prov(f"Chef state at {fid}"),
    )
    graph.cast_frame_states[f"cast_007_sushi_chef@{fid}"] = state
    if fid in graph.frames: graph.frames[fid].cast_states.append(state)

print("  Sushi Chef: 3 frame states")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE
# ═══════════════════════════════════════════════════════════════════════════════

dlg_s3 = [
    {"dialogue_id": "d_035", "order": 35, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_036", "end_frame": "f_036", "primary_visual_frame": "f_036",
     "line": "[breathless, awe | ENV: outdoor, medium, normal, chatter] It's so much. So many scents, so many voices. It's like a symphony.",
     "raw_line": "It's so much. So many scents, so many voices. It's like a symphony.",
     "performance_direction": "breathless, awe", "env_location": "outdoor", "env_distance": "medium"},

    {"dialogue_id": "d_036", "order": 36, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_037", "end_frame": "f_037", "primary_visual_frame": "f_037",
     "line": "[murmuring wonder | ENV: outdoor, intimate, whisper] It's like frozen water. But warm.",
     "raw_line": "It's like frozen water. But warm.",
     "performance_direction": "murmuring wonder", "env_location": "outdoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_037", "order": 37, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_038", "end_frame": "f_038", "primary_visual_frame": "f_038",
     "line": "[almost reverent | ENV: outdoor, close, normal] What is that smell? It's savory, and sweet, and oceanic?",
     "raw_line": "What is that smell? It's savory, and sweet, and oceanic?",
     "performance_direction": "almost reverent", "env_location": "outdoor", "env_distance": "close"},

    {"dialogue_id": "d_038", "order": 38, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_039", "end_frame": "f_039", "primary_visual_frame": "f_039",
     "line": "[rapturous | ENV: outdoor, close, loud] It's crispy outside, but inside it's like a cloud made of ocean!",
     "raw_line": "It's crispy outside, but inside it's like a cloud made of ocean!",
     "performance_direction": "rapturous", "env_location": "outdoor", "env_distance": "close", "env_intensity": "loud"},

    {"dialogue_id": "d_039", "order": 39, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_040", "end_frame": "f_040", "primary_visual_frame": "f_040",
     "line": "[soft, grateful | ENV: outdoor, close, quiet] Thank you for this. This is the first time I've felt welcomed.",
     "raw_line": "Thank you for this. This is the first time I've felt welcomed.",
     "performance_direction": "soft, grateful", "env_location": "outdoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_040", "order": 40, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_041", "end_frame": "f_041", "primary_visual_frame": "f_041",
     "line": "[vulnerable, measured | ENV: outdoor, close, quiet] I couldn't wait. My species, we're not built for confinement. Every instinct screaming to escape. To breathe.",
     "raw_line": "I couldn't wait. My species, we're not built for confinement. Every instinct screaming to escape. To breathe.",
     "performance_direction": "vulnerable, measured", "env_location": "outdoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_041", "order": 41, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_042", "end_frame": "f_042", "primary_visual_frame": "f_042",
     "line": "[quiet wonder, warmth | ENV: outdoor, close, quiet] Distant cousins. Separated by time and space, but family nonetheless.",
     "raw_line": "Distant cousins. Separated by time and space, but family nonetheless.",
     "performance_direction": "quiet wonder, warmth", "env_location": "outdoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_042", "order": 42, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_045", "end_frame": "f_045", "primary_visual_frame": "f_045",
     "line": "[confused, muffled by fish | ENV: indoor, close, normal] What?",
     "raw_line": "What?",
     "performance_direction": "confused, muffled by fish", "env_location": "indoor", "env_distance": "close"},

    {"dialogue_id": "d_043", "order": 43, "speaker": "Petey", "cast_id": "cast_002_petey",
     "start_frame": "f_045", "end_frame": "f_045", "primary_visual_frame": "f_045",
     "line": "[gasping between laughs | ENV: indoor, close, loud] Lyra — you don't just grab the fish! They prepare it for you!",
     "raw_line": "Lyra — you don't just grab the fish! They prepare it for you!",
     "performance_direction": "gasping between laughs", "env_location": "indoor", "env_distance": "close", "env_intensity": "loud"},

    {"dialogue_id": "d_044", "order": 44, "speaker": "Sushi Chef", "cast_id": "cast_007_sushi_chef",
     "start_frame": "f_046", "end_frame": "f_046", "primary_visual_frame": "f_046",
     "line": "[stern then delighted | ENV: indoor, close, normal] You have passion. I like you. Let me prepare this properly.",
     "raw_line": "You have passion. I like you. Let me prepare this properly.",
     "performance_direction": "stern then delighted", "env_location": "indoor", "env_distance": "close"},

    {"dialogue_id": "d_045", "order": 45, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_047", "end_frame": "f_047", "primary_visual_frame": "f_047",
     "line": "[between bites, amazed | ENV: indoor, close, normal] How do you live here and not eat this every single day?",
     "raw_line": "How do you live here and not eat this every single day?",
     "performance_direction": "between bites, amazed", "env_location": "indoor", "env_distance": "close"},

    {"dialogue_id": "d_046", "order": 46, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_048", "end_frame": "f_048", "primary_visual_frame": "f_048",
     "line": "[barely above whisper, soft vulnerable | ENV: indoor, intimate, whisper] In my culture, offering the last piece is a sign of affection.",
     "raw_line": "In my culture, offering the last piece is a sign of affection.",
     "performance_direction": "barely above whisper, soft vulnerable", "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_047", "order": 47, "speaker": "Petey", "cast_id": "cast_002_petey",
     "start_frame": "f_048", "end_frame": "f_048", "primary_visual_frame": "f_048",
     "line": "[quietly, moved | ENV: indoor, intimate, whisper] Thank you, Lyra.",
     "raw_line": "Thank you, Lyra.",
     "performance_direction": "quietly, moved", "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_048", "order": 48, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_050", "end_frame": "f_050", "primary_visual_frame": "f_050",
     "line": "[soft, carrying everything | ENV: outdoor, close, quiet] Thank you, Petey. For everything. For seeing me.",
     "raw_line": "Thank you, Petey. For everything. For seeing me.",
     "performance_direction": "soft, carrying everything", "env_location": "outdoor", "env_distance": "close", "env_intensity": "quiet"},
]

for dd in dlg_s3:
    node = DialogueNode(
        dialogue_id=dd["dialogue_id"], scene_id=scene_id, order=dd["order"],
        speaker=dd["speaker"], cast_id=dd["cast_id"],
        start_frame=dd["start_frame"], end_frame=dd["end_frame"],
        primary_visual_frame=dd["primary_visual_frame"],
        line=dd["line"], raw_line=dd["raw_line"],
        performance_direction=dd.get("performance_direction", ""),
        env_location=dd.get("env_location"), env_distance=dd.get("env_distance"),
        env_intensity=dd.get("env_intensity"), env_atmosphere=dd.get("env_atmosphere", []),
        provenance=prov(dd["raw_line"]),
    )
    graph.dialogue[dd["dialogue_id"]] = node
    graph.dialogue_order.append(dd["dialogue_id"])
    for fid_str in [dd["start_frame"], dd["end_frame"], dd["primary_visual_frame"]]:
        if fid_str in graph.frames:
            if dd["dialogue_id"] not in graph.frames[fid_str].dialogue_ids:
                graph.frames[fid_str].dialogue_ids.append(dd["dialogue_id"])

print(f"  Dialogue: {len(dlg_s3)} lines")

# Mark prop states for crimson dress introduction
dress_state = PropFrameState(
    prop_id="prop_012_crimson_dress", frame_id="f_055",
    condition="intact", condition_detail="Completed crimson dupioni silk dress on padded hanger",
    spatial_position="hanging_on_hanger", visibility="visible",
    frame_role=PropFrameRole.INTRODUCED,
    provenance=prov("The dress hangs on a padded hanger. Complete."),
)
graph.prop_frame_states["prop_012_crimson_dress@f_055"] = dress_state
if "f_055" in graph.frames: graph.frames["f_055"].prop_states.append(dress_state)

# Crimson silk bolt state changes
silk_cutting = PropFrameState(
    prop_id="prop_011_crimson_silk", frame_id="f_053",
    condition="opened", condition_detail="Unrolled and being cut into pattern pieces",
    holder_cast_id="cast_002_petey", visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("The dupioni silk unrolls — rich, deep crimson. The snip of shears."),
)
graph.prop_frame_states["prop_011_crimson_silk@f_053"] = silk_cutting

print(f"\n=== Scene 3 Complete ===")
print(f"  Frames: {len(frames)}, Lyra states: {len(lyra_s3)}, Petey states: {len(petey_s3)}, Dialogue: {len(dlg_s3)}")
