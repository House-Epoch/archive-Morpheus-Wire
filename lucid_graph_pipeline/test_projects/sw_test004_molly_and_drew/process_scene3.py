# Stage D: Process Scene 3 — "The Great Escape"
# Frames f_053 through f_072 (20 frames)
# Dialogue d_055 through d_082
# graph, upsert_node, CastFrameState, FrameEnvironment, FrameLighting,
# FrameAtmosphere, FrameComposition, PropFrameState, Provenance, DialogueNode
# are pre-loaded by graph_run

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()

prov = lambda text, conf=1.0: {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf}

# ═══════════════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def build_env(lighting_dir, lighting_qual, color_temp, source, shadow,
              particles=None, weather=None, ambient=None, temp_feel=None,
              materials=None, fg=None, mg=None, bg=None):
    return FrameEnvironment(
        lighting=FrameLighting(
            direction=lighting_dir,
            quality=lighting_qual,
            color_temp=color_temp,
            motivated_source=source,
            shadow_behavior=shadow,
        ),
        atmosphere=FrameAtmosphere(
            particles=particles, weather=weather,
            ambient_motion=ambient, temperature_feel=temp_feel,
        ),
        materials_present=materials or [],
        foreground_objects=fg or [],
        midground_detail=mg,
        background_depth=bg,
    )

COMP_MAP = {
    "F01": ("medium_close_up", "eye_level", "75mm T2.0", "static", "character"),
    "F02": ("medium_two_shot", "eye_level", "50mm T2.8", "static", "character"),
    "F03": ("medium_wide", "eye_level", "35mm T2.8", "static", "character"),
    "F04": ("close_up", "eye_level", "85mm T1.8", "subtle_drift", "character"),
    "F05": ("over_shoulder", "eye_level", "65mm T2.5", "static", "character"),
    "F06": ("wide_dialogue", "eye_level", "35mm T4.0", "static", "character"),
    "F07": ("wide", "eye_level", "24mm T5.6", "slow_pan", "environment"),
    "F08": ("close_up_detail", "eye_level", "100mm T2.0", "static", "prop"),
    "F09": ("medium_wide", "eye_level", "35mm T4.0", "tracking", "character"),
    "F10": ("medium_shot", "eye_level", "50mm T2.0", "tracking", "character"),
    "F11": ("medium_close_up", "slight_high", "50mm T2.0", "push_into_detail", "prop"),
    "F12": ("varied_montage", "varied", "35mm T2.8", "varied", "character"),
    "F17": ("medium_shot", "eye_level", "50mm T2.8", "static", "environment"),
    "F18": ("dramatic", "eye_level", "50mm T2.0", "slow_push", "character"),
}

def build_comp(formula_tag, overrides=None):
    shot, angle, lens, move, focus = COMP_MAP.get(formula_tag, ("medium_shot", "eye_level", "50mm T2.8", "static", "character"))
    c = FrameComposition(shot=shot, angle=angle, lens=lens, movement=move, focus=focus)
    if overrides:
        for k, v in overrides.items():
            setattr(c, k, v)
    return c

# ═══════════════════════════════════════════════════════════════════════════════
# SCENE 3 FRAMES — "The Great Escape"
# 20 frames: f_053 through f_072
# ═══════════════════════════════════════════════════════════════════════════════

scene_id = "scene_03"
frames_data = []

# ─── BEAT 1: INT DREW'S BEDROOM - MORNING — Gray light, workout, phone rage ──

# f_053: Drew finishes bench press set, sweaty, gray morning light
frames_data.append({
    "frame_id": "f_053", "sequence_index": 53, "formula_tag": "F01",
    "narrative_beat": "Gray morning light seeps through slatted blinds into a spare bedroom. Bench press, dumbbells on the floor, wrestler and superhero posters on the walls. Drew finishes a set, arms trembling, sweat beading on his forehead. He sits up on the bench, breathing hard.",
    "source_text": "Gray light through blinds. Spare room with bench press, dumbbells, wrestler/superhero posters. Drew finishes a set, sweaty.",
    "location_id": "loc_014_drew_bedroom",
    "suggested_duration": 6,
    "action_summary": "Drew finishes a bench press set in gray morning light, arms trembling, sits up sweating and breathing hard",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("side_left", "diffused", "cool_gray_morning", "overcast_daylight_through_blinds", "horizontal_slat_shadows_across_room",
                     ambient="faint_traffic_hum", temp_feel="cool",
                     materials=["metal bench press", "rubber dumbbells", "poster paper", "blinds"],
                     fg=["Drew on bench, sweat on forehead"], mg="dumbbells on floor, bench press frame", bg="blinds with gray light, wrestler posters on walls"),
    "comp": build_comp("F01", {"shot": "medium_close_up", "movement": "static", "lens": "50mm T2.0"}),
})

# f_054: Drew grabs phone, texts, tries FaceTime — nothing
frames_data.append({
    "frame_id": "f_054", "sequence_index": 54, "formula_tag": "F08",
    "narrative_beat": "Drew grabs his phone from the bench. Types a text. Waits. Nothing. Tries FaceTime. Rings and rings. No answer. Tries again. His grip tightens around the phone, knuckles whitening.",
    "source_text": "Grabs phone, texts, tries FaceTime. Nothing. Tries again. Grip tightens.",
    "location_id": "loc_014_drew_bedroom",
    "suggested_duration": 7,
    "action_summary": "Drew grabs his phone, texts Molly, tries FaceTime twice with no answer — his grip tightens, knuckles whitening",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("side_left", "diffused", "cool_gray_morning_phone_glow", "blinds_and_phone_screen", "gray_flat_shadows_phone_blue_on_face",
                     temp_feel="cool",
                     materials=["phone screen", "metal bench", "skin"],
                     fg=["phone screen glowing in Drew's tightening grip"], mg="Drew's face lit by phone glow", bg="gray bedroom, blinds"),
    "comp": build_comp("F08", {"shot": "close_up_detail", "movement": "static", "lens": "100mm T2.0"}),
})

# f_055: Drew hurls phone at wall — crack, falls behind bed
frames_data.append({
    "frame_id": "f_055", "sequence_index": 55, "formula_tag": "F18",
    "narrative_beat": "Drew's arm whips forward. The phone rockets across the room, smacks the wall with a sharp crack, and tumbles behind the bed. Silence. Drew stands there, chest heaving, fist still clenched in the follow-through.",
    "source_text": "He throws the phone at the wall — it cracks and falls behind bed.",
    "location_id": "loc_014_drew_bedroom",
    "suggested_duration": 4,
    "action_summary": "Drew hurls the phone at the wall — it cracks on impact and tumbles behind the bed, leaving him standing with clenched fist",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("side_left", "diffused", "cool_gray_morning", "overcast_through_blinds", "flat_gray_shadows",
                     temp_feel="cool",
                     materials=["drywall", "phone glass", "bed frame", "carpet"],
                     fg=["Drew's arm in follow-through"], mg="phone impact point on wall", bg="bed where phone fell behind"),
    "comp": build_comp("F18", {"shot": "medium_wide", "movement": "handheld_reactive", "lens": "35mm T2.8"}),
})

# f_056: Drew sits on bench edge, motionless — then the idea hits
frames_data.append({
    "frame_id": "f_056", "sequence_index": 56, "formula_tag": "F04",
    "narrative_beat": "Drew sits on the edge of the bench press. Motionless. Hands between his knees. Camera pushes in slow. His jaw works. Eyes narrow. Then — BOOM. The idea hits. His head snaps up, eyes wide, a new fire behind them.",
    "source_text": "Drew sits on edge of bench. Motionless. Hands between knees. Camera pushes in slow. His jaw works, eyes narrow. BOOM — the idea hits. Head snaps up.",
    "location_id": "loc_014_drew_bedroom",
    "suggested_duration": 8,
    "action_summary": "Drew sits motionless on the bench, hands between knees — camera pushes in as his jaw works, then his head snaps up with a new fire in his eyes",
    "emotional_arc": "rising", "visual_flow_element": "reaction",
    "env": build_env("side_left", "diffused", "cool_gray_morning", "overcast_through_blinds", "slat_shadows_on_face",
                     temp_feel="cool",
                     materials=["bench press padding", "skin", "carpet"],
                     fg=["Drew's face, jaw working, eyes narrowing"], mg="bench press frame", bg="gray bedroom, blinds, posters"),
    "comp": build_comp("F04", {"shot": "medium_to_close_up", "movement": "slow_push", "lens": "85mm T1.8"}),
})

# ─── BEAT 2: EXT DRIVEWAY — Tyler waxing Charger, Drew kicks off ─────────────

# f_057: Tyler shirtless waxing the Dodge Charger in sunlight
frames_data.append({
    "frame_id": "f_057", "sequence_index": 57, "formula_tag": "F07",
    "narrative_beat": "Sunlight blasts the driveway. Music thumps from a portable speaker on the concrete. Tyler, shirtless, waxes the Dodge Charger with reverent circular strokes, treating every panel like sacred ground. Drew straddles his bike nearby, buckling his helmet.",
    "source_text": "Sunlight blasts. Music from portable speaker. Tyler shirtless, waxing the Dodge Charger reverently. Drew straddles bike, buckles helmet.",
    "location_id": "loc_015_drew_driveway",
    "suggested_duration": 6,
    "action_summary": "Tyler waxes the Charger shirtless in blasting sunlight while Drew straddles his bike and buckles his helmet",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("top", "harsh", "bright_midmorning_sun", "direct_overhead_sunlight", "hard_shadows_under_car_and_bodies",
                     ambient="music_from_portable_speaker", temp_feel="warm",
                     materials=["car paint", "wax", "concrete driveway", "bike metal", "speaker"],
                     fg=["Tyler shirtless, wax cloth on Charger hood"], mg="Drew on bike buckling helmet", bg="driveway, house exterior, bright sky"),
    "comp": build_comp("F07", {"shot": "wide_establishing", "movement": "static", "lens": "24mm T5.6"}),
})

# f_058: Tyler and Drew exchange — "I'm going to get my girl back!"
frames_data.append({
    "frame_id": "f_058", "sequence_index": 58, "formula_tag": "F02",
    "narrative_beat": "Tyler looks up from the hood, cloth in hand. 'Where are you going?' Drew on the bike, chin up, helmet buckled, determined: 'I'm going to get my girl back!' Tyler grins wide: 'It may take a miracle but you got this!' Drew: 'Peace out baby bro!' He kicks off, pedaling hard. Tyler shakes his head with a smirk and goes back to polishing.",
    "source_text": "Tyler: 'Where are you going?' Drew: 'I'm going to get my girl back!' Tyler: 'It may take a miracle but you got this!' Drew: 'Peace out baby bro!' Kicks off. Tyler shakes head, smirks, polishes.",
    "location_id": "loc_015_drew_driveway",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Tyler asks where Drew is going — Drew declares he is getting his girl back, Tyler encourages him, Drew kicks off on his bike with a farewell",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("top", "harsh", "bright_midmorning_sun", "direct_sunlight", "hard_shadows_on_driveway",
                     ambient="music_fading_as_drew_rides_away", temp_feel="warm",
                     materials=["car paint", "wax cloth", "bike", "helmet", "concrete"],
                     fg=["Drew on bike, chin up, determined"], mg="Tyler by Charger hood, cloth in hand", bg="driveway stretching to street, bright sky"),
    "comp": build_comp("F02", {"shot": "medium_two_shot", "movement": "static_to_tracking", "lens": "50mm T2.8"}),
})

# ─── BEAT 3: INT WHITE ROOM — Molly returns wedding dress, flash of longing ──

# f_059: Molly returns wedding dress to racks, passes bride in mirror
frames_data.append({
    "frame_id": "f_059", "sequence_index": 59, "formula_tag": "F10",
    "narrative_beat": "Bright fluorescent light fills the White Room bridal shop. Molly carries a wedding dress on a hanger, returning it to the racks. She passes a bride posing in front of a full-length mirror. A flash of longing crosses Molly's face.",
    "source_text": "Molly returns wedding dress to racks. Passes bride posing in mirror. Flash of longing on Molly's face.",
    "location_id": "loc_005_white_room",
    "suggested_duration": 5,
    "action_summary": "Molly carries a wedding dress back to the racks, passing a bride at the mirror — longing flashes across her face",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("ambient", "diffused", "bright_fluorescent_white", "overhead_fluorescents", "flat_even_lighting_mirror_reflections",
                     temp_feel="cool",
                     materials=["white fabric", "mirror glass", "clothing rack metal", "carpet"],
                     fg=["Molly carrying dress on hanger"], mg="bride posing at full-length mirror", bg="rows of white dresses, fluorescent ceiling"),
    "comp": build_comp("F10", {"shot": "medium_tracking", "movement": "tracking_right", "lens": "50mm T2.0"}),
})

# f_060: Molly compliments bride, winks, turns toward racks
frames_data.append({
    "frame_id": "f_060", "sequence_index": 60, "formula_tag": "F01",
    "narrative_beat": "Molly pauses beside the bride. 'I'd say yes to that dress!' The bride beams: 'Thank you!' Molly winks, her brave face holding, and turns toward the clothing racks.",
    "source_text": "Molly: 'I'd say yes to that dress!' Bride: 'Thank you!' Molly winks, turns toward racks.",
    "location_id": "loc_005_white_room",
    "is_dialogue": True,
    "suggested_duration": 5,
    "action_summary": "Molly compliments the bride's dress, receives a thank you, winks, and turns toward the clothing racks",
    "emotional_arc": "static", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "diffused", "bright_fluorescent_white", "overhead_fluorescents", "flat_even_mirror_bounce",
                     temp_feel="cool",
                     materials=["wedding dress fabric", "mirror glass", "carpet"],
                     fg=["Molly's face, wink, brave smile"], mg="bride beaming in mirror", bg="white dresses on racks"),
    "comp": build_comp("F01", {"shot": "medium_close_up", "movement": "static", "lens": "75mm T2.0"}),
})

# ─── BEAT 4: INT CLOTHING RACK AREA — Drew hidden, pulls Molly in ────────────

# f_061: Molly glides between dresses, faint voice, Drew crouched behind tulle
frames_data.append({
    "frame_id": "f_061", "sequence_index": 61, "formula_tag": "F09",
    "narrative_beat": "Molly glides between dense rows of wedding dresses. Fabric brushes her shoulders. A faint voice: 'Pssst... Molly.' She stops. Turns. Drew is crouched behind a rack, half-hidden by white tulle, eyes peeking through gowns. He reaches out and pulls her in.",
    "source_text": "Molly glides between dresses. Faint voice: 'Pssst... Molly.' Drew crouched behind rack, half-hidden by white tulle. Pulls her in.",
    "location_id": "loc_018_white_room_racks",
    "suggested_duration": 7,
    "action_summary": "Molly glides between wedding dresses — Drew's voice whispers from behind a rack where he crouches hidden in tulle, then pulls her in",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("ambient", "diffused", "warm_filtered_through_white_fabric", "fluorescents_filtered_through_dresses", "soft_diffused_fabric_filtered_light",
                     temp_feel="cool",
                     materials=["white tulle", "satin", "lace", "metal rack", "carpet"],
                     fg=["Molly's surprised face between dresses"], mg="Drew's eyes peeking through gowns", bg="dense rows of white dresses receding"),
    "comp": build_comp("F09", {"shot": "medium_wide", "movement": "slow_tracking_then_static", "lens": "35mm T2.8"}),
})

# f_062: Drew and Molly between racks — "Why didn't you return my messages?"
frames_data.append({
    "frame_id": "f_062", "sequence_index": 62, "formula_tag": "F02",
    "narrative_beat": "Drew and Molly face each other in a narrow corridor of wedding gowns. White fabric frames them on both sides. Drew: 'Why didn't you return my messages?' Molly, pained: 'My Papa took my phone away.' Drew, incredulous: 'He can't do that.' Molly: 'He said I'm not allowed to see you anymore.'",
    "source_text": "'Why didn't you return my messages?' / 'My Papa took my phone away.' / 'He can't do that.' / 'He said I'm not allowed to see you anymore.'",
    "location_id": "loc_018_white_room_racks",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Drew and Molly face each other between racks of gowns — she explains her phone was taken and she is forbidden to see him",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "diffused", "warm_filtered_through_white_fabric", "fluorescents_through_dresses", "soft_wrap_around_from_white_fabric",
                     temp_feel="cool",
                     materials=["white tulle", "satin gowns", "metal racks", "skin"],
                     fg=["Drew and Molly facing each other, inches apart"], mg="white gowns framing them on both sides", bg="rack corridor receding into white"),
    "comp": build_comp("F02", {"shot": "intimate_two_shot", "movement": "static", "lens": "50mm T2.0"}),
})

# f_063: Drew grabs her hands — "This is our life Molly, and I am in love with you!"
frames_data.append({
    "frame_id": "f_063", "sequence_index": 63, "formula_tag": "F04",
    "narrative_beat": "Close on Drew's face — fire in his eyes. He grabs Molly's hands. 'They also said we shouldn't have babies.' Beat. Then Drew, with everything he has: 'This is our life Molly, and I am in love with you! IN LOVE!!!' Molly's eyes fill: 'I'm in love with you too, Drew.'",
    "source_text": "'They also said we shouldn't have babies.' Drew grabs her hands: 'This is our life Molly, and I am in love with you! IN LOVE!!!' / 'I'm in love with you too, Drew.'",
    "location_id": "loc_018_white_room_racks",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Drew grabs Molly's hands and declares his love with full intensity — Molly's eyes fill as she says it back",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "diffused", "warm_filtered_through_white_fabric", "fluorescents_through_gowns", "soft_wraparound_white_glow",
                     temp_feel="warm",
                     materials=["skin", "white gown fabric", "tulle"],
                     fg=["Drew's face, fire in eyes, gripping Molly's hands"], mg="their clasped hands between gowns", bg="white fabric softening everything"),
    "comp": build_comp("F04", {"shot": "close_up_to_two_shot", "movement": "subtle_drift", "lens": "85mm T1.8"}),
})

# f_064: Drew thinks — "We run away together and get married"
frames_data.append({
    "frame_id": "f_064", "sequence_index": 64, "formula_tag": "F01",
    "narrative_beat": "Drew's eyes dart. Thinking hard. 'Think... Think... THINK! Ok. I got it!' His face lights up: 'We run away together and get married just like in the movies.' Molly, eyes wide with wonder: 'I just saw a movie about two lovers that got married in Las Vegas.'",
    "source_text": "'Think... Think... THINK! Ok. I got it!' / 'We run away together and get married just like in the movies.' / Molly: 'I just saw a movie about two lovers that got married in Las Vegas.'",
    "location_id": "loc_018_white_room_racks",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Drew thinks furiously then hatches the plan to run away and get married — Molly connects it to a Las Vegas movie she saw",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "diffused", "warm_filtered_through_white_fabric", "fluorescents_through_gowns", "soft_white_diffusion",
                     temp_feel="warm",
                     materials=["white gowns", "tulle", "skin"],
                     fg=["Drew's face, eyes darting, then lighting up"], mg="Molly's wide-eyed wonder", bg="white dress corridor"),
    "comp": build_comp("F01", {"shot": "medium_close_up", "movement": "static", "lens": "75mm T2.0"}),
})

# f_065: Drew promises to pick her up — staring into each other's eyes in gowns
frames_data.append({
    "frame_id": "f_065", "sequence_index": 65, "formula_tag": "F18",
    "narrative_beat": "Drew holds Molly's gaze, fierce and certain: 'I'll be here tomorrow to pick you up. No one is going to stop us from getting married! No one!' They stare into each other's eyes, hidden in a forest of wedding gowns. White fabric sways around them like a cocoon.",
    "source_text": "Drew: 'I'll be here tomorrow to pick you up. No one is going to stop us from getting married! No one!' They stare into each other's eyes, hidden in a forest of wedding gowns.",
    "location_id": "loc_018_white_room_racks",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Drew promises to return tomorrow — they stare into each other's eyes surrounded by wedding gowns swaying like a cocoon",
    "emotional_arc": "peak", "visual_flow_element": "weight",
    "env": build_env("ambient", "soft", "warm_white_fabric_glow", "fluorescents_through_swaying_gowns", "ethereal_diffusion_through_white",
                     ambient="faint_fabric_rustling", temp_feel="warm",
                     materials=["white tulle", "satin", "lace", "skin"],
                     fg=["Drew and Molly's faces, inches apart, locked eyes"], mg="white gowns swaying around them", bg="soft white fabric blur"),
    "comp": build_comp("F18", {"shot": "intimate_two_shot", "movement": "slow_push", "lens": "85mm T1.8"}),
})

# ─── BEAT 5: INT DREW'S BEDROOM — Early morning prep, Hawaiian shirt ─────────

# f_066: Drew stuffs duffel, puts on Hawaiian shirt, fanny pack, aviators
frames_data.append({
    "frame_id": "f_066", "sequence_index": 66, "formula_tag": "F12",
    "narrative_beat": "First light, blue-gray. Drew stuffs a duffel bag with clothes. Pulls on a loud bright yellow Hawaiian shirt with palm fronds. Straps the fanny pack on. Slides aviator sunglasses onto his face. Studies himself in the mirror — satisfied nod.",
    "source_text": "First light, blue-gray. Drew stuffs duffel with clothes. Hawaiian shirt goes on (loud bright yellow with palm fronds). Fanny pack strapped on. Aviator sunglasses. Studies himself in mirror.",
    "location_id": "loc_014_drew_bedroom",
    "suggested_duration": 8,
    "action_summary": "Drew stuffs a duffel, pulls on a yellow Hawaiian shirt, straps on fanny pack and aviators, studies himself in the mirror",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("side_left", "soft", "blue_gray_predawn", "first_light_through_blinds", "cool_blue_shadows_warm_shirt_contrast",
                     temp_feel="cool",
                     materials=["duffel bag", "Hawaiian shirt fabric", "fanny pack nylon", "aviator metal", "mirror glass"],
                     fg=["Drew in Hawaiian shirt, aviators, mirror reflection"], mg="duffel bag on bed, clothes scattered", bg="blue-gray bedroom, blinds, first light"),
    "comp": build_comp("F12", {"shot": "medium_montage", "movement": "quick_cuts", "lens": "35mm T2.8"}),
})

# f_067: Drew opens envelope, feeds bills into fanny pack, pats it twice
frames_data.append({
    "frame_id": "f_067", "sequence_index": 67, "formula_tag": "F08",
    "narrative_beat": "Drew opens an envelope labeled 'work money.' He feeds bills one by one into the fanny pack with care. Pats the fanny pack twice. Looks at the room one last time. Takes a breath. Tiptoes to the door, the latch clicks softly behind him.",
    "source_text": "Opens envelope labeled 'work money' — feeds bills into fanny pack, pats it twice. Looks at the room one last breath. Tiptoes to door, latch clicks.",
    "location_id": "loc_014_drew_bedroom",
    "suggested_duration": 7,
    "action_summary": "Drew feeds work money bills into the fanny pack, pats it twice, takes a last look at his room, and tiptoes out with a soft latch click",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("side_left", "soft", "blue_gray_predawn", "first_light_through_blinds", "cool_blue_on_hands_and_money",
                     temp_feel="cool",
                     materials=["paper envelope", "cash bills", "fanny pack nylon", "door latch metal"],
                     fg=["bills feeding into fanny pack, Drew's careful hands"], mg="envelope labeled work money", bg="bedroom doorway, dim hallway beyond"),
    "comp": build_comp("F08", {"shot": "close_up_detail", "movement": "static_to_slow_pull", "lens": "100mm T2.0"}),
})

# ─── BEAT 6: EXT DRIVEWAY — Drew takes the Charger ──────────────────────────

# f_068: Drew peels cover off Charger, engine fires, clips trash can
frames_data.append({
    "frame_id": "f_068", "sequence_index": 68, "formula_tag": "F09",
    "narrative_beat": "Soft morning light on the driveway. Drew peels the car cover off the Charger, revealing gleaming paint. Gets in. The engine fires — a deep, throaty rumble that shakes the frame. He eases out of the driveway, clips the trash can with a thud. 'Sorry baby bro!' The Charger rolls away down the street.",
    "source_text": "Peels cover off Charger. Gets in. Engine fires — deep throaty rumble. Eases out, clips trash can. 'Sorry baby bro!' Rolls away.",
    "location_id": "loc_015_drew_driveway",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Drew peels the cover off the Charger, fires the engine with a throaty rumble, clips the trash can backing out, and rolls away",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("side_left", "soft", "warm_early_morning_gold", "low_morning_sun", "long_morning_shadows_on_driveway",
                     ambient="engine_rumble", temp_feel="cool",
                     materials=["car cover fabric", "car paint", "trash can metal", "concrete driveway"],
                     fg=["Charger gleaming, cover sliding off"], mg="Drew getting in, trash can clipped", bg="quiet street, low morning sun"),
    "comp": build_comp("F09", {"shot": "medium_wide", "movement": "tracking_right", "lens": "35mm T4.0"}),
})

# ─── BEAT 7: INT KITCHEN — Tyler discovers missing keys ─────────────────────

# f_069: Tyler in mechanic uniform, reaches for keys — hook empty
frames_data.append({
    "frame_id": "f_069", "sequence_index": 69, "formula_tag": "F01",
    "narrative_beat": "Kitchen morning light. Tyler stands in a mechanic uniform, Pop-Tarts on the counter, coffee mug in hand. He reaches for the key hook by the door. Empty. His hand hovers. 'Mom! Seen my keys?' Serena's voice from offscreen: 'Have you checked your car?'",
    "source_text": "Tyler in mechanic uniform, Pop-Tarts, coffee. Reaches for keys — hook empty. 'Mom! Seen my keys?' Serena (offscreen): 'Have you checked your car?'",
    "location_id": "loc_017_drew_kitchen",
    "is_dialogue": True,
    "suggested_duration": 6,
    "action_summary": "Tyler in mechanic uniform reaches for the key hook and finds it empty — calls out to Serena who suggests checking his car",
    "emotional_arc": "static", "visual_flow_element": "dialogue",
    "env": build_env("side_right", "soft", "warm_kitchen_morning", "kitchen_window_morning_sun", "warm_fill_on_counter_and_face",
                     temp_feel="comfortable",
                     materials=["key hook", "counter top", "Pop-Tart foil", "coffee mug", "mechanic uniform"],
                     fg=["Tyler's hand hovering over empty hook"], mg="Pop-Tarts on counter, coffee mug", bg="kitchen window, morning light"),
    "comp": build_comp("F01", {"shot": "medium_close_up", "movement": "static", "lens": "75mm T2.0"}),
})

# f_070: EXT DRIVEWAY — Tyler finds empty driveway, Pop-Tart drops, NOOO!
frames_data.append({
    "frame_id": "f_070", "sequence_index": 70, "formula_tag": "F07",
    "narrative_beat": "Tyler strolls around the side of the house, Pop-Tart in hand. Freezes. The driveway is empty. Car cover crumpled on the concrete. Trash can tipped over. The Pop-Tart drops from his hand. 'No... NO! NOOOOO!' He scans the driveway like a crime scene. Bolts for the house: 'Mom!!!'",
    "source_text": "Tyler strolls around house, Pop-Tart in hand. Freezes. Driveway empty. Cover crumpled. Trash can tipped. Pop-Tart drops. 'No... NO! NOOOOO!' Scans like crime scene. Bolts for house: 'Mom!!!'",
    "location_id": "loc_015_drew_driveway",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Tyler rounds the house and freezes at the empty driveway — cover crumpled, trash can tipped, Pop-Tart drops as he screams and bolts for the house",
    "emotional_arc": "peak", "visual_flow_element": "reaction",
    "env": build_env("top", "harsh", "bright_morning_sun", "direct_sunlight", "hard_shadows_empty_driveway",
                     temp_feel="warm",
                     materials=["crumpled car cover", "tipped trash can", "concrete", "Pop-Tart on ground"],
                     fg=["Tyler frozen, Pop-Tart mid-drop"], mg="empty driveway, crumpled cover, tipped trash can", bg="house exterior, bright morning sky"),
    "comp": build_comp("F07", {"shot": "wide_revealing", "movement": "static", "lens": "24mm T5.6"}),
})

# ─── BEAT 8: EXT WHITE ROOM PARKING LOT — Drew posing against Charger ───────

# f_071: Drew leaning against Charger — Hawaiian shirt, aviators, toothpick
frames_data.append({
    "frame_id": "f_071", "sequence_index": 71, "formula_tag": "F03",
    "narrative_beat": "The Charger gleams in the parking lot, parked diagonally across two spaces. Drew leans against it — Hawaiian shirt blazing in the sun, aviator sunglasses reflecting the sky, a toothpick dangling from his lip. He looks like he is auditioning for a car commercial. Pure confidence radiating.",
    "source_text": "Charger gleaming, parked taking two spaces. Drew leans against it — Hawaiian shirt blazing, aviators reflecting sky, toothpick dangling. He looks like he's auditioning for a car commercial.",
    "location_id": "loc_016_white_room_parking",
    "suggested_duration": 5,
    "action_summary": "Drew leans against the gleaming Charger in full regalia — Hawaiian shirt blazing, aviators reflecting sky, toothpick dangling like a car commercial",
    "emotional_arc": "peak", "visual_flow_element": "establishment",
    "env": build_env("top", "harsh", "bright_midday_sun", "direct_overhead_sunlight", "sharp_shadow_under_charger_drew_silhouette",
                     temp_feel="warm",
                     materials=["car paint", "chrome", "Hawaiian shirt fabric", "aviator glass", "asphalt"],
                     fg=["Drew leaning on Charger, aviators, toothpick"], mg="Charger gleaming across two spaces", bg="parking lot, White Room building, bright sky"),
    "comp": build_comp("F03", {"shot": "medium_wide_hero", "angle": "slight_low", "movement": "static", "lens": "35mm T2.8"}),
})

# ─── BEAT 9: Molly emerges — greeting, posing, loading up ───────────────────

# f_072: Molly steps out with backpack and garment bag — "Hi baby!" / poses / Vegas Baby!!!
frames_data.append({
    "frame_id": "f_072", "sequence_index": 72, "formula_tag": "F02",
    "narrative_beat": "Side door opens. Molly steps out — backpack on, wedding dress in a garment bag over her arm. She sees Drew. Her face lights up: 'Hi baby!' Drew: 'Hi angel!' He struts toward her, striking poses. 'Hot, or not?' Molly: 'Oh, totally hot!' Drew: 'You ready to Rock 'n Roll my Lady?!' Molly: 'Rock 'n Roll!' Drew does an Elvis hip swivel: 'Vegas Baby!!!' He takes her backpack, lays the wedding dress gently in the back seat, opens her door with a flourish and bow. Molly beams and slides in. Drew jogs around, slides in. Through the windshield — one beat of silence, everything they have risked — then both grin. Key turns. The Charger ROARS.",
    "source_text": "'Hi baby!' / 'Hi angel!' / 'Hot, or not?' / 'Oh, totally hot!' / 'You ready to Rock n Roll my Lady?!' / 'Rock n Roll!' / Elvis hip swivel: 'Vegas Baby!!!' He loads the car. Opens her door. They slide in. Beat of silence. Both grin. Engine roars.",
    "location_id": "loc_016_white_room_parking",
    "is_dialogue": True,
    "suggested_duration": 15,
    "action_summary": "Molly emerges and they greet each other — Drew struts and poses, loads the car with a flourish, they slide in, share a silent beat, then the Charger roars to life",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("top", "harsh", "bright_midday_sun", "direct_sunlight", "sharp_shadows_on_asphalt",
                     ambient="engine_roar_at_end", temp_feel="warm",
                     materials=["garment bag", "backpack", "car paint", "car door handle", "leather seats"],
                     fg=["Drew and Molly face to face, then through windshield"], mg="Charger door open, garment bag in back seat", bg="parking lot, White Room exterior, bright sky"),
    "comp": build_comp("F02", {"shot": "medium_two_shot_to_windshield", "movement": "dynamic_coverage", "lens": "50mm T2.8"}),
})

# ═══════════════════════════════════════════════════════════════════════════════
# PROCESS FRAMES: Link, create FrameNodes, register in graph
# ═══════════════════════════════════════════════════════════════════════════════

for i, f in enumerate(frames_data):
    # Link to Scene 2 ending for first frame
    if i == 0:
        f["previous_frame_id"] = "f_052"
        # Update f_052's next pointer
        if "f_052" in graph.frames:
            graph.frames["f_052"].next_frame_id = "f_053"
    else:
        f["previous_frame_id"] = frames_data[i-1]["frame_id"]
        if frames_data[i-1].get("location_id") == f.get("location_id"):
            f["continuity_chain"] = True

    if i < len(frames_data) - 1:
        f["next_frame_id"] = frames_data[i+1]["frame_id"]

    fid = f["frame_id"]
    frame_node = FrameNode(
        frame_id=fid,
        scene_id=scene_id,
        sequence_index=f["sequence_index"],
        formula_tag=FormulaTag(f["formula_tag"]),
        narrative_beat=f["narrative_beat"],
        source_text=f["source_text"],
        location_id=f.get("location_id"),
        is_dialogue=f.get("is_dialogue", False),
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

print(f"Scene 3: {len(frames_data)} frames upserted (f_053-f_072)")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE NODES — d_055 through d_082
# ═══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    # f_058: Tyler and Drew driveway exchange
    {"dialogue_id": "d_055", "order": 55, "speaker": "Tyler", "cast_id": "cast_005_tyler",
     "start_frame": "f_058", "end_frame": "f_058", "primary_visual_frame": "f_058",
     "line": "[looking up from waxing, squinting in sun | ENV: outdoor, medium, normal] Where are you going?",
     "raw_line": "Where are you going?",
     "performance_direction": "looking up from waxing the hood, squinting in bright sun",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": "d_056", "order": 56, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_058", "end_frame": "f_058", "primary_visual_frame": "f_058",
     "line": "[on bike, chin up, determined fire | ENV: outdoor, medium, loud] I'm going to get my girl back!",
     "raw_line": "I'm going to get my girl back!",
     "performance_direction": "straddling bike, chin up, helmet buckled, determined fire in eyes",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "loud"},

    {"dialogue_id": "d_057", "order": 57, "speaker": "Tyler", "cast_id": "cast_005_tyler",
     "start_frame": "f_058", "end_frame": "f_058", "primary_visual_frame": "f_058",
     "line": "[grinning wide, encouraging | ENV: outdoor, medium, loud] It may take a miracle but you got this!",
     "raw_line": "It may take a miracle but you got this!",
     "performance_direction": "grinning wide, genuinely encouraging, wax cloth in hand",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "loud"},

    {"dialogue_id": "d_058", "order": 58, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_058", "end_frame": "f_058", "primary_visual_frame": "f_058",
     "line": "[kicking off on bike, waving back | ENV: outdoor, far, shouting] Peace out baby bro!",
     "raw_line": "Peace out baby bro!",
     "performance_direction": "kicking off on the bike, waving back over his shoulder",
     "env_location": "outdoor", "env_distance": "far", "env_intensity": "shouting"},

    # f_060: Molly compliments bride
    {"dialogue_id": "d_059", "order": 59, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_060", "end_frame": "f_060", "primary_visual_frame": "f_060",
     "line": "[warm, wistful, brave face | ENV: indoor, close, normal] I'd say yes to that dress!",
     "raw_line": "I'd say yes to that dress!",
     "performance_direction": "warm and wistful, maintaining her brave face",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    # f_062: Drew and Molly between racks
    {"dialogue_id": "d_060", "order": 60, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_062", "end_frame": "f_062", "primary_visual_frame": "f_062",
     "line": "[urgent, hurt, searching her face | ENV: indoor, intimate, whisper] Why didn't you return my messages?",
     "raw_line": "Why didn't you return my messages?",
     "performance_direction": "urgent and hurt, searching her face for answers",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_061", "order": 61, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_062", "end_frame": "f_062", "primary_visual_frame": "f_062",
     "line": "[pained, apologetic, eyes down | ENV: indoor, intimate, whisper] My Papa took my phone away.",
     "raw_line": "My Papa took my phone away.",
     "performance_direction": "pained, apologetic, eyes dropping",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_062", "order": 62, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_062", "end_frame": "f_062", "primary_visual_frame": "f_062",
     "line": "[incredulous, protective anger | ENV: indoor, intimate, tense] He can't do that.",
     "raw_line": "He can't do that.",
     "performance_direction": "incredulous, protective anger rising",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "tense"},

    {"dialogue_id": "d_063", "order": 63, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_062", "end_frame": "f_062", "primary_visual_frame": "f_062",
     "line": "[quiet, defeated, barely holding together | ENV: indoor, intimate, whisper] He said I'm not allowed to see you anymore.",
     "raw_line": "He said I'm not allowed to see you anymore.",
     "performance_direction": "quiet, defeated, barely holding together",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    # f_063: Drew's love declaration
    {"dialogue_id": "d_064", "order": 64, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_063", "end_frame": "f_063", "primary_visual_frame": "f_063",
     "line": "[bitter, shaking head | ENV: indoor, intimate, tense] They also said we shouldn't have babies.",
     "raw_line": "They also said we shouldn't have babies.",
     "performance_direction": "bitter, shaking his head at the injustice",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "tense"},

    {"dialogue_id": "d_065", "order": 65, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_063", "end_frame": "f_063", "primary_visual_frame": "f_063",
     "line": "[grabbing her hands, fire in eyes, everything he has | ENV: indoor, intimate, loud] This is our life Molly, and I am in love with you! IN LOVE!!!",
     "raw_line": "This is our life Molly, and I am in love with you! IN LOVE!!!",
     "performance_direction": "grabbing her hands, fire in his eyes, giving everything he has",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "loud"},

    {"dialogue_id": "d_066", "order": 66, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_063", "end_frame": "f_063", "primary_visual_frame": "f_063",
     "line": "[eyes filling with tears, voice trembling with certainty | ENV: indoor, intimate, soft] I'm in love with you too, Drew.",
     "raw_line": "I'm in love with you too, Drew.",
     "performance_direction": "eyes filling with tears, voice trembling with absolute certainty",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "soft"},

    # f_064: The plan
    {"dialogue_id": "d_067", "order": 67, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_064", "end_frame": "f_064", "primary_visual_frame": "f_064",
     "line": "[eyes darting, thinking hard, then eureka | ENV: indoor, intimate, normal] Think... Think... THINK! Ok. I got it!",
     "raw_line": "Think... Think... THINK! Ok. I got it!",
     "performance_direction": "eyes darting, thinking furiously, then eureka moment",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "normal"},

    {"dialogue_id": "d_068", "order": 68, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_064", "end_frame": "f_064", "primary_visual_frame": "f_064",
     "line": "[face lighting up, pure conviction | ENV: indoor, intimate, excited] We run away together and get married just like in the movies.",
     "raw_line": "We run away together and get married just like in the movies.",
     "performance_direction": "face lighting up with pure conviction, the plan crystallizing",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "excited"},

    {"dialogue_id": "d_069", "order": 69, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_064", "end_frame": "f_064", "primary_visual_frame": "f_064",
     "line": "[eyes wide with wonder, connecting dots | ENV: indoor, intimate, excited] I just saw a movie about two lovers that got married in Las Vegas.",
     "raw_line": "I just saw a movie about two lovers that got married in Las Vegas.",
     "performance_direction": "eyes wide with wonder, connecting the dots excitedly",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "excited"},

    # f_065: The promise
    {"dialogue_id": "d_070", "order": 70, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_065", "end_frame": "f_065", "primary_visual_frame": "f_065",
     "line": "[fierce, certain, holding her gaze | ENV: indoor, intimate, intense] I'll be here tomorrow to pick you up. No one is going to stop us from getting married! No one!",
     "raw_line": "I'll be here tomorrow to pick you up. No one is going to stop us from getting married! No one!",
     "performance_direction": "fierce and certain, holding her gaze with absolute conviction",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "intense"},

    # f_068: Drew clips trash can
    {"dialogue_id": "d_071", "order": 71, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_068", "end_frame": "f_068", "primary_visual_frame": "f_068",
     "line": "[wincing, apologetic, rolling away | ENV: outdoor, medium, normal] Sorry baby bro!",
     "raw_line": "Sorry baby bro!",
     "performance_direction": "wincing at the trash can hit, apologetic, rolling away in the Charger",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "normal"},

    # f_069: Tyler and Serena — keys
    {"dialogue_id": "d_072", "order": 72, "speaker": "Tyler", "cast_id": "cast_005_tyler",
     "start_frame": "f_069", "end_frame": "f_069", "primary_visual_frame": "f_069",
     "line": "[hand hovering over empty hook, confused | ENV: indoor, medium, normal] Mom! Seen my keys?",
     "raw_line": "Mom! Seen my keys?",
     "performance_direction": "hand hovering over empty key hook, confused and calling out",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": "d_073", "order": 73, "speaker": "Serena", "cast_id": "cast_006_serena",
     "start_frame": "f_069", "end_frame": "f_069", "primary_visual_frame": "f_069",
     "line": "[offscreen, casual, unsuspecting | ENV: indoor, far, normal] Have you checked your car?",
     "raw_line": "Have you checked your car?",
     "performance_direction": "offscreen voice, casual and unsuspecting",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "normal"},

    # f_070: Tyler discovers empty driveway
    {"dialogue_id": "d_074", "order": 74, "speaker": "Tyler", "cast_id": "cast_005_tyler",
     "start_frame": "f_070", "end_frame": "f_070", "primary_visual_frame": "f_070",
     "line": "[frozen, disbelief escalating to anguish | ENV: outdoor, far, shouting] No... NO! NOOOOO!",
     "raw_line": "No... NO! NOOOOO!",
     "performance_direction": "frozen in disbelief, escalating from whisper to full anguished scream",
     "env_location": "outdoor", "env_distance": "far", "env_intensity": "shouting"},

    {"dialogue_id": "d_075", "order": 75, "speaker": "Tyler", "cast_id": "cast_005_tyler",
     "start_frame": "f_070", "end_frame": "f_070", "primary_visual_frame": "f_070",
     "line": "[bolting for house, panicked | ENV: outdoor, far, shouting] Mom!!!",
     "raw_line": "Mom!!!",
     "performance_direction": "bolting for the house, full panic",
     "env_location": "outdoor", "env_distance": "far", "env_intensity": "shouting"},

    # f_072: Drew and Molly reunion — parking lot
    {"dialogue_id": "d_076", "order": 76, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_072", "end_frame": "f_072", "primary_visual_frame": "f_072",
     "line": "[face lighting up, pure joy | ENV: outdoor, medium, warm] Hi baby!",
     "raw_line": "Hi baby!",
     "performance_direction": "face lighting up with pure joy at seeing Drew",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "warm"},

    {"dialogue_id": "d_077", "order": 77, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_072", "end_frame": "f_072", "primary_visual_frame": "f_072",
     "line": "[cool as ice, aviators, leaning on car | ENV: outdoor, medium, warm] Hi angel!",
     "raw_line": "Hi angel!",
     "performance_direction": "cool as ice behind aviators, leaning against the Charger",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "warm"},

    {"dialogue_id": "d_078", "order": 78, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_072", "end_frame": "f_072", "primary_visual_frame": "f_072",
     "line": "[strutting, striking poses, hamming it up | ENV: outdoor, close, playful] Hot, or not?",
     "raw_line": "Hot, or not?",
     "performance_direction": "strutting toward her, striking poses, hamming it up completely",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "playful"},

    {"dialogue_id": "d_079", "order": 79, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_072", "end_frame": "f_072", "primary_visual_frame": "f_072",
     "line": "[laughing, clapping hands | ENV: outdoor, close, warm] Oh, totally hot!",
     "raw_line": "Oh, totally hot!",
     "performance_direction": "laughing, clapping her hands with delight",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "warm"},

    {"dialogue_id": "d_080", "order": 80, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_072", "end_frame": "f_072", "primary_visual_frame": "f_072",
     "line": "[arms wide, showman energy | ENV: outdoor, close, loud] You ready to Rock 'n Roll my Lady?!",
     "raw_line": "You ready to Rock 'n Roll my Lady?!",
     "performance_direction": "arms wide, full showman energy, beaming at her",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "loud"},

    {"dialogue_id": "d_081", "order": 81, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_072", "end_frame": "f_072", "primary_visual_frame": "f_072",
     "line": "[matching his energy, pumping fist | ENV: outdoor, close, loud] Rock 'n Roll!",
     "raw_line": "Rock 'n Roll!",
     "performance_direction": "matching his energy completely, pumping her fist",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "loud"},

    {"dialogue_id": "d_082", "order": 82, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_072", "end_frame": "f_072", "primary_visual_frame": "f_072",
     "line": "[Elvis hip swivel, full commitment | ENV: outdoor, close, shouting] Vegas Baby!!!",
     "raw_line": "Vegas Baby!!!",
     "performance_direction": "doing an Elvis hip swivel with full commitment, no irony",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "shouting"},
]

for dd in dialogue_data:
    node = DialogueNode(
        dialogue_id=dd["dialogue_id"],
        scene_id=scene_id,
        order=dd["order"],
        speaker=dd["speaker"],
        cast_id=dd["cast_id"],
        start_frame=dd["start_frame"],
        end_frame=dd["end_frame"],
        primary_visual_frame=dd["primary_visual_frame"],
        reaction_frame_ids=dd.get("reaction_frame_ids", []),
        line=dd["line"],
        raw_line=dd["raw_line"],
        performance_direction=dd.get("performance_direction", ""),
        env_tags=dd.get("env_tags", ""),
        env_location=dd.get("env_location"),
        env_distance=dd.get("env_distance"),
        env_medium=dd.get("env_medium"),
        env_intensity=dd.get("env_intensity"),
        env_atmosphere=dd.get("env_atmosphere", []),
        provenance=prov(dd["raw_line"]),
    )
    graph.dialogue[dd["dialogue_id"]] = node
    graph.dialogue_order.append(dd["dialogue_id"])

    # Link dialogue to frames
    for fid_str in [dd["start_frame"], dd["end_frame"], dd["primary_visual_frame"]]:
        if fid_str in graph.frames:
            if dd["dialogue_id"] not in graph.frames[fid_str].dialogue_ids:
                graph.frames[fid_str].dialogue_ids.append(dd["dialogue_id"])

print(f"  Dialogue: {len(dialogue_data)} lines (d_055-d_082)")

# ═══════════════════════════════════════════════════════════════════════════════
# CAST FRAME STATES
# ═══════════════════════════════════════════════════════════════════════════════

# --- Drew states ---

drew_states = [
    ("f_053", {"frame_role": "subject", "posture": "sitting", "emotion": "frustrated_desperation", "emotion_intensity": 0.6,
               "spatial_position": "center_frame_on_bench", "facing_direction": "forward",
               "eye_direction": "unfocused",
               "action": "finishes_bench_press_set_sits_up_sweating",
               "clothing_state": "workout_clothes",
               "props_interacted": ["prop_011_phone_drew"]}),
    ("f_054", {"frame_role": "subject", "posture": "sitting", "emotion": "rising_desperation", "emotion_intensity": 0.75,
               "action": "grabs_phone_texts_tries_facetime_no_answer_grip_tightens",
               "spatial_position": "on_bench", "facing_direction": "toward_phone",
               "eye_direction": "at_phone_screen",
               "props_held": ["prop_011_phone_drew"]}),
    ("f_055", {"frame_role": "subject", "posture": "standing", "emotion": "explosive_rage", "emotion_intensity": 1.0,
               "action": "hurls_phone_at_wall_phone_cracks_falls_behind_bed",
               "spatial_position": "center_frame", "facing_direction": "toward_wall",
               "eye_direction": "at_impact_point",
               "props_interacted": ["prop_011_phone_drew"]}),
    ("f_056", {"frame_role": "subject", "posture": "sitting", "emotion": "crushed_then_resolve", "emotion_intensity": 0.8,
               "action": "sits_motionless_hands_between_knees_jaw_works_head_snaps_up_with_idea",
               "spatial_position": "bench_edge", "facing_direction": "forward_then_up",
               "eye_direction": "downward_then_forward"}),
    ("f_057", {"frame_role": "subject", "posture": "sitting", "emotion": "determined_purpose", "emotion_intensity": 0.85,
               "action": "straddles_bike_buckles_helmet",
               "spatial_position": "right_of_frame_on_bike", "facing_direction": "toward_street",
               "props_interacted": ["prop_004_drews_bike"]}),
    ("f_058", {"frame_role": "subject", "posture": "sitting", "emotion": "fierce_determination", "emotion_intensity": 0.9,
               "action": "declares_getting_girl_back_kicks_off_on_bike",
               "spatial_position": "on_bike_foreground", "facing_direction": "toward_tyler_then_street",
               "eye_direction": "at_tyler_then_forward",
               "props_interacted": ["prop_004_drews_bike"]}),
    ("f_061", {"frame_role": "subject", "posture": "crouching", "emotion": "desperate_hope", "emotion_intensity": 0.8,
               "action": "crouches_behind_rack_half_hidden_by_tulle_whispers_pulls_molly_in",
               "spatial_position": "behind_rack", "facing_direction": "toward_molly",
               "eye_direction": "peeking_through_gowns"}),
    ("f_062", {"frame_role": "subject", "posture": "standing", "emotion": "hurt_confusion", "emotion_intensity": 0.7,
               "action": "faces_molly_between_gowns_asks_about_messages",
               "spatial_position": "rack_corridor", "facing_direction": "toward_molly",
               "eye_direction": "at_molly"}),
    ("f_063", {"frame_role": "subject", "posture": "standing", "emotion": "defiant_love", "emotion_intensity": 1.0,
               "action": "grabs_mollys_hands_declares_love_with_everything_he_has",
               "spatial_position": "rack_corridor", "facing_direction": "toward_molly",
               "eye_direction": "at_molly"}),
    ("f_064", {"frame_role": "subject", "posture": "standing", "emotion": "eureka_conviction", "emotion_intensity": 0.9,
               "action": "thinks_furiously_hatches_runaway_marriage_plan",
               "spatial_position": "rack_corridor", "facing_direction": "toward_molly",
               "eye_direction": "darting_then_at_molly"}),
    ("f_065", {"frame_role": "subject", "posture": "standing", "emotion": "fierce_promise", "emotion_intensity": 1.0,
               "action": "promises_to_pick_molly_up_tomorrow_stares_into_her_eyes",
               "spatial_position": "among_gowns", "facing_direction": "toward_molly",
               "eye_direction": "locked_on_molly"}),
    ("f_066", {"frame_role": "subject", "posture": "standing", "emotion": "mission_mode_excitement", "emotion_intensity": 0.85,
               "action": "stuffs_duffel_puts_on_hawaiian_shirt_fanny_pack_aviators_checks_mirror",
               "spatial_position": "moving_around_bedroom", "facing_direction": "toward_mirror",
               "clothing_state": "hawaiian_shirt_fanny_pack_aviators",
               "props_interacted": ["prop_002_fanny_pack"]}),
    ("f_067", {"frame_role": "subject", "posture": "standing", "emotion": "focused_resolve", "emotion_intensity": 0.8,
               "action": "feeds_work_money_into_fanny_pack_pats_twice_tiptoes_to_door",
               "spatial_position": "by_bed_then_door", "facing_direction": "toward_fanny_pack_then_door",
               "eye_direction": "at_money_then_room_then_door",
               "clothing_state": "hawaiian_shirt_fanny_pack_aviators",
               "props_held": ["prop_002_fanny_pack"],
               "props_interacted": ["prop_009_work_money"]}),
    ("f_068", {"frame_role": "subject", "posture": "sitting", "emotion": "thrilled_nervous_energy", "emotion_intensity": 0.9,
               "action": "peels_cover_off_charger_fires_engine_clips_trash_can_rolls_away",
               "spatial_position": "in_charger", "facing_direction": "backward_then_forward",
               "clothing_state": "hawaiian_shirt_fanny_pack_aviators",
               "props_interacted": ["prop_005_dodge_charger"]}),
    ("f_071", {"frame_role": "subject", "posture": "leaning", "emotion": "pure_confidence", "emotion_intensity": 0.95,
               "action": "leans_against_charger_aviators_toothpick_car_commercial_pose",
               "spatial_position": "leaning_on_charger", "facing_direction": "toward_camera",
               "eye_direction": "behind_aviators",
               "clothing_state": "hawaiian_shirt_fanny_pack_aviators",
               "props_interacted": ["prop_005_dodge_charger", "prop_002_fanny_pack"]}),
    ("f_072", {"frame_role": "subject", "posture": "standing", "emotion": "showman_joy", "emotion_intensity": 1.0,
               "action": "greets_molly_struts_poses_loads_car_opens_door_elvis_hip_swivel_slides_in_engine_roars",
               "spatial_position": "moving_around_charger", "facing_direction": "toward_molly",
               "eye_direction": "at_molly",
               "clothing_state": "hawaiian_shirt_fanny_pack_aviators",
               "props_interacted": ["prop_005_dodge_charger", "prop_002_fanny_pack"]}),
]

for fid, mutations in drew_states:
    state = CastFrameState(
        cast_id="cast_001_drew",
        frame_id=fid,
        frame_role=CastFrameRole(mutations.get("frame_role", "subject")),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        facing_direction=mutations.get("facing_direction"),
        spatial_position=mutations.get("spatial_position"),
        eye_direction=mutations.get("eye_direction"),
        emotion=mutations.get("emotion"),
        emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state=mutations.get("clothing_state", "base"),
        props_held=mutations.get("props_held", []),
        props_interacted=mutations.get("props_interacted", []),
        delta_fields=list(mutations.keys()),
        provenance=prov(f"Drew state at {fid}"),
    )
    key = f"cast_001_drew@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Drew: {len(drew_states)} frame states")

# --- Molly states ---

molly_states = [
    ("f_059", {"frame_role": "subject", "posture": "walking", "emotion": "wistful_longing", "emotion_intensity": 0.5,
               "spatial_position": "moving_through_shop", "facing_direction": "toward_racks",
               "eye_direction": "at_bride_in_mirror",
               "action": "carries_dress_to_racks_passes_bride_flash_of_longing",
               "clothing_state": "work_clothes",
               "props_interacted": ["prop_010_wedding_dress"]}),
    ("f_060", {"frame_role": "subject", "posture": "standing", "emotion": "brave_warmth", "emotion_intensity": 0.6,
               "action": "compliments_brides_dress_winks_turns_toward_racks",
               "spatial_position": "beside_mirror", "facing_direction": "toward_bride_then_racks",
               "eye_direction": "at_bride",
               "clothing_state": "work_clothes"}),
    ("f_061", {"frame_role": "subject", "posture": "walking", "emotion": "surprised_relief", "emotion_intensity": 0.8,
               "action": "glides_between_dresses_hears_voice_turns_gets_pulled_in_by_drew",
               "spatial_position": "between_racks", "facing_direction": "forward_then_toward_drew",
               "eye_direction": "searching_then_at_drew"}),
    ("f_062", {"frame_role": "subject", "posture": "standing", "emotion": "pained_honesty", "emotion_intensity": 0.7,
               "action": "faces_drew_explains_phone_taken_forbidden_to_see_him",
               "spatial_position": "rack_corridor", "facing_direction": "toward_drew",
               "eye_direction": "at_drew"}),
    ("f_063", {"frame_role": "subject", "posture": "standing", "emotion": "tearful_love", "emotion_intensity": 1.0,
               "action": "eyes_fill_with_tears_declares_love_back",
               "spatial_position": "rack_corridor", "facing_direction": "toward_drew",
               "eye_direction": "at_drew"}),
    ("f_064", {"frame_role": "subject", "posture": "standing", "emotion": "wide_eyed_wonder", "emotion_intensity": 0.85,
               "action": "eyes_widen_at_plan_connects_to_las_vegas_movie",
               "spatial_position": "rack_corridor", "facing_direction": "toward_drew",
               "eye_direction": "at_drew"}),
    ("f_065", {"frame_role": "subject", "posture": "standing", "emotion": "hopeful_devotion", "emotion_intensity": 0.95,
               "action": "stares_into_drews_eyes_hidden_among_wedding_gowns",
               "spatial_position": "among_gowns", "facing_direction": "toward_drew",
               "eye_direction": "locked_on_drew"}),
    ("f_072", {"frame_role": "subject", "posture": "standing", "emotion": "radiant_joy", "emotion_intensity": 1.0,
               "action": "emerges_with_backpack_garment_bag_greets_drew_laughs_at_poses_slides_into_charger",
               "spatial_position": "side_door_to_charger", "facing_direction": "toward_drew",
               "eye_direction": "at_drew",
               "clothing_state": "work_clothes_backpack",
               "props_interacted": ["prop_010_wedding_dress", "prop_005_dodge_charger"]}),
]

for fid, mutations in molly_states:
    state = CastFrameState(
        cast_id="cast_002_molly",
        frame_id=fid,
        frame_role=CastFrameRole(mutations.get("frame_role", "subject")),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        facing_direction=mutations.get("facing_direction"),
        spatial_position=mutations.get("spatial_position"),
        eye_direction=mutations.get("eye_direction"),
        emotion=mutations.get("emotion"),
        emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state=mutations.get("clothing_state", "base"),
        props_held=mutations.get("props_held", []),
        props_interacted=mutations.get("props_interacted", []),
        delta_fields=list(mutations.keys()),
        provenance=prov(f"Molly state at {fid}"),
    )
    key = f"cast_002_molly@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Molly: {len(molly_states)} frame states")

# --- Tyler states ---

tyler_states = [
    ("f_057", {"frame_role": "subject", "posture": "standing", "emotion": "reverent_focus", "emotion_intensity": 0.5,
               "spatial_position": "by_charger_hood", "facing_direction": "toward_charger",
               "eye_direction": "at_car_paint",
               "action": "waxes_charger_shirtless_with_reverent_circular_strokes",
               "clothing_state": "shirtless",
               "props_interacted": ["prop_005_dodge_charger"]}),
    ("f_058", {"frame_role": "subject", "posture": "standing", "emotion": "encouraging_warmth", "emotion_intensity": 0.75,
               "action": "asks_where_drew_going_grins_encourages_shakes_head_smirks_returns_to_polishing",
               "spatial_position": "by_charger", "facing_direction": "toward_drew_then_charger",
               "eye_direction": "at_drew",
               "clothing_state": "shirtless",
               "props_interacted": ["prop_005_dodge_charger"]}),
    ("f_069", {"frame_role": "subject", "posture": "standing", "emotion": "casual_confusion", "emotion_intensity": 0.3,
               "action": "reaches_for_empty_key_hook_calls_for_mom",
               "spatial_position": "by_key_hook", "facing_direction": "toward_hook",
               "eye_direction": "at_empty_hook",
               "clothing_state": "mechanic_uniform"}),
    ("f_070", {"frame_role": "subject", "posture": "standing", "emotion": "escalating_horror", "emotion_intensity": 1.0,
               "action": "freezes_at_empty_driveway_pop_tart_drops_screams_nooo_bolts_for_house",
               "spatial_position": "edge_of_driveway", "facing_direction": "at_empty_space_then_toward_house",
               "eye_direction": "scanning_driveway",
               "clothing_state": "mechanic_uniform"}),
]

for fid, mutations in tyler_states:
    state = CastFrameState(
        cast_id="cast_005_tyler",
        frame_id=fid,
        frame_role=CastFrameRole(mutations.get("frame_role", "subject")),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        facing_direction=mutations.get("facing_direction"),
        spatial_position=mutations.get("spatial_position"),
        eye_direction=mutations.get("eye_direction"),
        emotion=mutations.get("emotion"),
        emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state=mutations.get("clothing_state", "base"),
        props_held=mutations.get("props_held", []),
        props_interacted=mutations.get("props_interacted", []),
        delta_fields=list(mutations.keys()),
        provenance=prov(f"Tyler state at {fid}"),
    )
    key = f"cast_005_tyler@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Tyler: {len(tyler_states)} frame states")

# --- Serena states (voice only in this scene) ---

serena_states = [
    ("f_069", {"frame_role": "referenced", "posture": "standing", "emotion": "casual_unsuspecting", "emotion_intensity": 0.2,
               "action": "offscreen_voice_suggests_checking_car",
               "spatial_position": "offscreen", "facing_direction": "offscreen"}),
]

for fid, mutations in serena_states:
    state = CastFrameState(
        cast_id="cast_006_serena",
        frame_id=fid,
        frame_role=CastFrameRole(mutations.get("frame_role", "referenced")),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        facing_direction=mutations.get("facing_direction"),
        spatial_position=mutations.get("spatial_position"),
        eye_direction=mutations.get("eye_direction"),
        emotion=mutations.get("emotion"),
        emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state=mutations.get("clothing_state", "base"),
        props_held=mutations.get("props_held", []),
        props_interacted=mutations.get("props_interacted", []),
        delta_fields=list(mutations.keys()),
        provenance=prov(f"Serena state at {fid}"),
    )
    key = f"cast_006_serena@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Serena: {len(serena_states)} frame states")

# ═══════════════════════════════════════════════════════════════════════════════
# PROP FRAME STATES
# ═══════════════════════════════════════════════════════════════════════════════

# Phone — Drew texting
phone_text = PropFrameState(
    prop_id="prop_011_phone_drew", frame_id="f_054",
    condition="intact", condition_detail="Phone in Drew's tightening grip, screen glowing with unanswered FaceTime",
    holder_cast_id="cast_001_drew", spatial_position="in_drew_hand",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Grabs phone, texts, tries FaceTime", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_011_phone_drew@f_054"] = phone_text
if "f_054" in graph.frames: graph.frames["f_054"].prop_states.append(phone_text)

# Phone — hurled at wall, cracked
phone_smash = PropFrameState(
    prop_id="prop_011_phone_drew", frame_id="f_055",
    condition="damaged", condition_detail="Phone cracks against wall and tumbles behind bed",
    holder_cast_id=None, spatial_position="behind_bed",
    visibility="partially_visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="He throws the phone at the wall — it cracks and falls behind bed", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_011_phone_drew@f_055"] = phone_smash
if "f_055" in graph.frames: graph.frames["f_055"].prop_states.append(phone_smash)

# Bike — Drew straddles in driveway
bike_driveway = PropFrameState(
    prop_id="prop_004_drews_bike", frame_id="f_057",
    condition="intact", condition_detail="Drew straddles bike, buckling helmet, ready to ride",
    holder_cast_id="cast_001_drew", spatial_position="driveway_under_drew",
    visibility="visible",
    frame_role="active_held",
    provenance=Provenance(source_prose_chunk="Drew straddles bike, buckles helmet", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_004_drews_bike@f_057"] = bike_driveway
if "f_057" in graph.frames: graph.frames["f_057"].prop_states.append(bike_driveway)

# Bike — Drew kicks off
bike_kickoff = PropFrameState(
    prop_id="prop_004_drews_bike", frame_id="f_058",
    condition="intact", condition_detail="Drew kicks off on bike, pedaling hard toward street",
    holder_cast_id="cast_001_drew", spatial_position="being_ridden",
    visibility="visible",
    frame_role="active_held",
    provenance=Provenance(source_prose_chunk="Drew kicks off on bike", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_004_drews_bike@f_058"] = bike_kickoff
if "f_058" in graph.frames: graph.frames["f_058"].prop_states.append(bike_kickoff)

# Dodge Charger — Tyler waxing
charger_wax = PropFrameState(
    prop_id="prop_005_dodge_charger", frame_id="f_057",
    condition="pristine", condition_detail="Dodge Charger gleaming in sunlight as Tyler waxes reverently",
    holder_cast_id=None, spatial_position="driveway_center",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Tyler shirtless, waxing the Dodge Charger reverently", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_005_dodge_charger@f_057"] = charger_wax
if "f_057" in graph.frames: graph.frames["f_057"].prop_states.append(charger_wax)

# Fanny pack — Drew getting dressed
fanny_dress = PropFrameState(
    prop_id="prop_002_fanny_pack", frame_id="f_066",
    condition="intact", condition_detail="Fanny pack strapped on over Hawaiian shirt",
    holder_cast_id="cast_001_drew", spatial_position="on_drew_waist",
    visibility="visible",
    frame_role="active_held",
    provenance=Provenance(source_prose_chunk="Fanny pack strapped on", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_002_fanny_pack@f_066"] = fanny_dress
if "f_066" in graph.frames: graph.frames["f_066"].prop_states.append(fanny_dress)

# Work money — feeding into fanny pack
work_money = PropFrameState(
    prop_id="prop_009_work_money", frame_id="f_067",
    condition="intact", condition_detail="Bills fed one by one from envelope labeled work money into fanny pack",
    holder_cast_id="cast_001_drew", spatial_position="in_drew_hands_to_fanny_pack",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Opens envelope labeled work money — feeds bills into fanny pack", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_009_work_money@f_067"] = work_money
if "f_067" in graph.frames: graph.frames["f_067"].prop_states.append(work_money)

# Fanny pack — loaded with money, patted
fanny_loaded = PropFrameState(
    prop_id="prop_002_fanny_pack", frame_id="f_067",
    condition="intact", condition_detail="Fanny pack stuffed with bills, patted twice with satisfaction",
    holder_cast_id="cast_001_drew", spatial_position="on_drew_waist",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Feeds bills into fanny pack, pats it twice", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_002_fanny_pack@f_067"] = fanny_loaded
if "f_067" in graph.frames: graph.frames["f_067"].prop_states.append(fanny_loaded)

# Dodge Charger — Drew steals it
charger_stolen = PropFrameState(
    prop_id="prop_005_dodge_charger", frame_id="f_068",
    condition="intact", condition_detail="Charger engine fires with deep throaty rumble, backs out clipping trash can",
    holder_cast_id="cast_001_drew", spatial_position="driveway_backing_out",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Peels cover off Charger. Engine fires — deep throaty rumble", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_005_dodge_charger@f_068"] = charger_stolen
if "f_068" in graph.frames: graph.frames["f_068"].prop_states.append(charger_stolen)

# Dodge Charger — parked hero shot
charger_hero = PropFrameState(
    prop_id="prop_005_dodge_charger", frame_id="f_071",
    condition="pristine", condition_detail="Charger gleaming in parking lot, parked diagonally across two spaces",
    holder_cast_id=None, spatial_position="parking_lot_center",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Charger gleaming, parked taking two spaces", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_005_dodge_charger@f_071"] = charger_hero
if "f_071" in graph.frames: graph.frames["f_071"].prop_states.append(charger_hero)

# Wedding dress — Molly returning it
dress_return = PropFrameState(
    prop_id="prop_010_wedding_dress", frame_id="f_059",
    condition="intact", condition_detail="Wedding dress on hanger, being carried back to racks",
    holder_cast_id="cast_002_molly", spatial_position="on_hanger_in_molly_hand",
    visibility="visible",
    frame_role="active_held",
    provenance=Provenance(source_prose_chunk="Molly returns wedding dress to racks", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_010_wedding_dress@f_059"] = dress_return
if "f_059" in graph.frames: graph.frames["f_059"].prop_states.append(dress_return)

# Wedding dress — Molly carries it out in garment bag
dress_escape = PropFrameState(
    prop_id="prop_010_wedding_dress", frame_id="f_072",
    condition="intact", condition_detail="Wedding dress in garment bag over Molly's arm, laid gently in back seat",
    holder_cast_id="cast_002_molly", spatial_position="garment_bag_then_back_seat",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Molly steps out — backpack, wedding dress in garment bag", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_010_wedding_dress@f_072"] = dress_escape
if "f_072" in graph.frames: graph.frames["f_072"].prop_states.append(dress_escape)

# Dodge Charger — final departure
charger_depart = PropFrameState(
    prop_id="prop_005_dodge_charger", frame_id="f_072",
    condition="intact", condition_detail="Charger roars to life with both of them inside, ready to flee",
    holder_cast_id="cast_001_drew", spatial_position="parking_lot",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Key turns. Charger ROARS", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_005_dodge_charger@f_072"] = charger_depart
if "f_072" in graph.frames: graph.frames["f_072"].prop_states.append(charger_depart)

print(f"  Props: phone, bike, charger, fanny pack, work money, wedding dress states registered")
print(f"Scene 3 complete: 20 frames, 28 dialogue lines, {len(drew_states)} Drew states, {len(molly_states)} Molly states, {len(tyler_states)} Tyler states, {len(serena_states)} Serena states")
