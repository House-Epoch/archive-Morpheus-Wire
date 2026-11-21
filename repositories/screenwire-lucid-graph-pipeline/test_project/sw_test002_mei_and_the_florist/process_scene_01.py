# Stage C — Process Scene 1: The Terrace at Dusk
# Frames f_001 through f_014
# graph, api, schema, and all types/functions are pre-loaded

LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

prov = lambda text, conf=1.0: {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf}

# ═══════════════════════════════════════════════════════════════════
# FRAME DEFINITIONS — Scene 1
# Atomic beat extraction from prose, verb-first parsing
# ═══════════════════════════════════════════════════════════════════

frames = [
    # --- INT. MEI'S CHAMBER ---
    {
        "frame_id": "f_001", "scene_id": "scene_01", "sequence_index": 1,
        "formula_tag": "F07",
        "narrative_beat": "Amber light through lattice screens carves Mei's chamber into strips of gold and shadow. Silk draping over carved vanity, jade combs in porcelain dish, bronze mirror catching glow. Incense smoke threads upward, bending with the draft.",
        "source_text": "Amber light through lattice screens. The slats carve the room into strips of gold and shadow — silk draping over a carved vanity, jade combs in a porcelain dish, a bronze mirror catching the glow. Incense smoke threads upward from a holder near the window, bending with the draft.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "dappled", "color_temp": "warm_amber", "motivated_source": "lattice_screens_filtering_dusk_light", "shadow_behavior": "striped_parallel_bars_from_lattice"},
            "atmosphere": {"particles": "incense_smoke", "weather": "clear", "ambient_motion": "smoke_threading_upward", "temperature_feel": "warm"},
            "materials_present": ["silk", "carved_wood", "jade", "porcelain", "bronze", "lacquer"],
            "foreground_objects": ["incense_holder_trailing_smoke"],
            "midground_detail": "carved vanity with jade combs and bronze mirror",
            "background_depth": "lattice screens filtering amber dusk light, silk draping",
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T5.6", "movement": "slow_pan", "focus": "environment", "rule": "establishing_shot_reveal"},
        "emotional_arc": "static",
        "visual_flow_element": "establishment",
    },
    {
        "frame_id": "f_002", "scene_id": "scene_01", "sequence_index": 2,
        "formula_tag": "F01",
        "narrative_beat": "Mei sits motionless at the vanity. Her reflection in the bronze mirror — blue silk kimono, hair pinned high with jade combs, powder settled along collarbones. She does not touch the cosmetics.",
        "source_text": "Mei sits at the vanity, motionless. Her reflection watches her from the bronze mirror — a young woman in a blue silk kimono, hair pinned high with jade combs, powder settled along her collarbones. She does not touch the cosmetics.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "dappled", "color_temp": "warm_amber", "motivated_source": "lattice_screens", "shadow_behavior": "striped_across_face"},
            "atmosphere": {"particles": "incense_smoke", "ambient_motion": "smoke_drift"},
            "materials_present": ["silk", "bronze", "jade", "porcelain", "lacquer", "powder"],
            "foreground_objects": ["cosmetics_untouched_on_vanity"],
            "midground_detail": "Mei seated at carved vanity, reflection in bronze mirror",
            "background_depth": "chamber walls, silk draping",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character", "placement": "center_with_mirror_reflection"},
        "emotional_arc": "static",
        "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_003", "scene_id": "scene_01", "sequence_index": 3,
        "formula_tag": "F02",
        "narrative_beat": "Behind Mei, Lian arranges small pots on a lacquered tray — powder, rouge, kohl — hands in practiced rhythm. Her eyes drift to Mei's stillness. Below the chamber, pipa music bleeds through floorboards. Laughter. Clinking porcelain.",
        "source_text": "Behind her, Lian arranges small pots on a lacquered tray. Her hands move in practiced rhythm — powder, rouge, kohl — but her eyes keep drifting to Mei's stillness. Below the chamber, music bleeds up through the floorboards. A pipa plucking. Laughter. The clink of porcelain cups.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "dappled", "color_temp": "warm_amber", "motivated_source": "lattice_screens"},
            "atmosphere": {"ambient_motion": "pipa_music_from_below"},
            "materials_present": ["lacquer_tray", "cosmetic_pots", "silk", "wood_floorboards"],
            "foreground_objects": ["lacquered_tray_with_cosmetics"],
            "midground_detail": "Lian standing behind Mei, both figures in soft amber",
            "background_depth": "chamber interior, sounds from below",
        },
        "composition": {"shot": "medium_two_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character", "grouping": "foreground_background_depth"},
        "emotional_arc": "rising",
        "visual_flow_element": "reaction",
    },
    {
        "frame_id": "f_004", "scene_id": "scene_01", "sequence_index": 4,
        "formula_tag": "F08",
        "narrative_beat": "Mei's fingers press against the vanity edge. Thumbs bracing against wood — a small, invisible act of resolve. Her knuckles whiten slightly.",
        "source_text": "Mei's fingers find the edge of the vanity. She presses her thumbs against the wood — a small, invisible act of bracing.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lattice_screens"},
            "atmosphere": {},
            "materials_present": ["carved_wood", "skin"],
            "foreground_objects": ["mei_fingers_on_vanity_edge"],
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop", "placement": "hands_center_frame"},
        "emotional_arc": "rising",
        "visual_flow_element": "action",
    },
    {
        "frame_id": "f_005", "scene_id": "scene_01", "sequence_index": 5,
        "formula_tag": "F09",
        "narrative_beat": "Mei rises. Silk pooled in her lap slides and settles against the stool. She moves toward the terrace — the camera follows through the lattice screen, the carved wooden frame sliding past like bars of a cage opening.",
        "source_text": "She rises. The silk pooled in her lap slides and settles against the stool. She moves toward the terrace, and the camera follows her through the lattice screen — the carved wooden frame sliding past like the bars of a cage opening.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "dappled", "color_temp": "warm_amber_transitioning_to_open_sky", "motivated_source": "lattice_screens_then_open_terrace"},
            "atmosphere": {"ambient_motion": "silk_settling_on_stool"},
            "materials_present": ["silk", "carved_wood_lattice", "stool"],
            "foreground_objects": ["lattice_frame_sliding_past"],
            "midground_detail": "Mei moving through doorway toward terrace",
            "background_depth": "open sky through terrace opening",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "tracking_follow", "focus": "character", "transition": "location_transition"},
        "emotional_arc": "rising",
        "visual_flow_element": "motion",
    },
    # --- EXT. MEI'S TERRACE ---
    {
        "frame_id": "f_006", "scene_id": "scene_01", "sequence_index": 6,
        "formula_tag": "F07",
        "narrative_beat": "The terrace opens to sky. Rooftops of the merchant quarter stretch south in clay tile and curling eaves. Below — Lin's flower shop on the corner, wooden awning draped with drying herbs. Pressed-dirt street nearly empty. Dust motes hang in the last copper light.",
        "source_text": "The terrace. Open sky above. The rooftops of the merchant quarter stretch to the south in clay tile and curling eaves. Below — directly below — Lin's flower shop sits on the corner, its wooden awning draped with drying herbs. The pressed-dirt street is nearly empty. Dust motes hang in the last copper light.",
        "location_id": "loc_002_mei_terrace",
        "is_dialogue": False,
        "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "copper_gold_dusk", "motivated_source": "setting_sun_low_angle", "shadow_behavior": "long_shadows_stretching_east"},
            "atmosphere": {"particles": "dust_motes", "weather": "clear", "temperature_feel": "warm_fading"},
            "materials_present": ["clay_tile", "weathered_wood", "dried_herbs", "pressed_dirt"],
            "foreground_objects": ["wooden_railing"],
            "midground_detail": "rooftops in clay tile and curling eaves",
            "background_depth": "Lin's flower shop below, wooden awning, drying herbs, pressed-dirt street",
        },
        "composition": {"shot": "wide", "angle": "high", "lens": "24mm T5.6", "movement": "slow_pan", "focus": "environment", "rule": "establishing_terrace_overview"},
        "emotional_arc": "rising",
        "visual_flow_element": "establishment",
    },
    {
        "frame_id": "f_007", "scene_id": "scene_01", "sequence_index": 7,
        "formula_tag": "F01",
        "narrative_beat": "Mei's hands wrap the weathered wood railing. Her composure falls away — she leans forward, weight on arms, face softening. Lattice shadow falls across her cheek in soft bars.",
        "source_text": "Mei's hands find the railing. Her fingers wrap the weathered wood — and her body changes. The composure of the chamber falls away. She leans forward, weight on her arms, face softening.",
        "location_id": "loc_002_mei_terrace",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "dappled", "color_temp": "copper_gold", "motivated_source": "dusk_light_through_lattice_behind", "shadow_behavior": "soft_bars_across_cheek"},
            "atmosphere": {"particles": "dust_motes"},
            "materials_present": ["weathered_wood_railing"],
            "foreground_objects": ["mei_hands_on_railing"],
            "midground_detail": "Mei leaning forward at railing",
            "background_depth": "open sky, merchant quarter below",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character", "placement": "rule_of_thirds_right"},
        "emotional_arc": "rising",
        "visual_flow_element": "reaction",
    },
    {
        "frame_id": "f_008", "scene_id": "scene_01", "sequence_index": 8,
        "formula_tag": "F18",
        "narrative_beat": "Mei's POV down: Lin kneels among orchids. Ceramic pots on low wooden shelves. He tilts a brass watering can — water arcs in a thin stream catching dusk light like copper thread. Petals shift in a breeze.",
        "source_text": "Her POV: Lin kneels among his orchids. Ceramic pots line the front of his shop on low wooden shelves. He tilts a brass watering can — water arcs in a thin stream, catching the dusk light like copper thread. Petals shift in a breeze she cannot feel from up here.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False,
        "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "copper_gold", "motivated_source": "low_dusk_sun", "shadow_behavior": "long_warm_shadows"},
            "atmosphere": {"particles": "pollen_and_dust", "ambient_motion": "petals_shifting_in_breeze"},
            "materials_present": ["ceramic_pots", "wood_shelves", "brass_watering_can", "orchid_petals", "soil"],
            "foreground_objects": [],
            "midground_detail": "Lin kneeling among orchids, water arcing from brass can",
            "background_depth": "flower shop front, wooden awning",
        },
        "composition": {"shot": "wide", "angle": "high", "lens": "50mm T2.0", "movement": "slow_push", "focus": "character", "placement": "POV_from_terrace_above", "rule": "cinematic_emphasis"},
        "emotional_arc": "rising",
        "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_009", "scene_id": "scene_01", "sequence_index": 9,
        "formula_tag": "F01",
        "narrative_beat": "Camera holds on Mei's face. Lattice shadow in soft bars across her cheek. Her eyes track Lin's movements with the attention of someone who has memorized every gesture.",
        "source_text": "The camera holds on Mei's face. Lattice shadow falls across her cheek in soft bars. Her eyes track Lin's movements with the attention of someone who has memorized every gesture.",
        "location_id": "loc_002_mei_terrace",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "dappled", "color_temp": "copper_gold", "motivated_source": "dusk_through_lattice", "shadow_behavior": "soft_bars_across_cheek"},
            "atmosphere": {},
            "materials_present": ["skin", "lattice_shadow_pattern"],
            "foreground_objects": [],
            "midground_detail": "Mei's face in dappled lattice light",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "static", "focus": "character", "placement": "center_frame_intimate"},
        "emotional_arc": "rising",
        "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_010", "scene_id": "scene_01", "sequence_index": 10,
        "formula_tag": "F11",
        "narrative_beat": "Lin lifts a wilting stem between two fingers. Examines it — turns it gently. Reaches for a thin bamboo stake and cloth strip. Binds the stem with two careful loops, testing the tension. His hands unhurried. His focus total. He treats the damaged thing like it matters.",
        "source_text": "Lin lifts a wilting stem between two fingers. He examines it — turning it gently, finding the weak point. Then he reaches for a thin bamboo stake and a strip of cloth. He binds the stem to the stake with two careful loops, testing the tension. His hands are unhurried. His focus is total. He treats the damaged thing like it matters.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False,
        "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "copper_gold", "motivated_source": "dusk_sun"},
            "atmosphere": {"ambient_motion": "gentle_breeze_on_petals"},
            "materials_present": ["wilting_stem", "bamboo_stake", "cloth_strip", "soil_stained_fingers"],
            "foreground_objects": ["lin_fingers_binding_stem"],
            "midground_detail": "orchid pot, bamboo stake being applied",
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop", "placement": "hands_center_frame"},
        "emotional_arc": "rising",
        "visual_flow_element": "action",
    },
    {
        "frame_id": "f_011", "scene_id": "scene_01", "sequence_index": 11,
        "formula_tag": "F01",
        "narrative_beat": "Mei's fingers tighten on the railing. Her jaw sets — not anger, but something harder than longing. A decision arriving in her body.",
        "source_text": "Mei's fingers tighten on the railing. Her jaw sets — not in anger, but in something harder than longing. A decision arriving in her body before her mind names it.",
        "location_id": "loc_002_mei_terrace",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "copper_gold_fading", "motivated_source": "dusk_deepening"},
            "atmosphere": {},
            "materials_present": ["weathered_wood_railing"],
            "foreground_objects": ["mei_fingers_tightening_on_railing"],
            "midground_detail": "Mei's face, jaw setting with resolve",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "subtle_drift", "focus": "character"},
        "emotional_arc": "peak",
        "visual_flow_element": "weight",
    },
    # --- INT. MEI'S CHAMBER (return) ---
    {
        "frame_id": "f_012", "scene_id": "scene_01", "sequence_index": 12,
        "formula_tag": "F11",
        "narrative_beat": "Mei at the dresser. Opens lacquered drawer. Beneath folded silk sashes, a small embroidered coin pouch. She lifts it — the weight settles in her palm. Modest, finite, everything she has earned. Her hand closes around it.",
        "source_text": "She opens the top drawer. Inside, beneath folded silk sashes, sits a small embroidered coin pouch. She lifts it. The weight settles in her palm — modest, finite, everything she has earned from years of dancing and hosting. She closes her hand around it.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lattice_screens_and_lantern"},
            "atmosphere": {},
            "materials_present": ["lacquer_drawer", "silk_sashes", "embroidered_fabric", "brass_handles"],
            "foreground_objects": ["coin_pouch_in_palm"],
            "midground_detail": "open drawer, silk sashes displaced",
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop", "placement": "hands_center_frame"},
        "emotional_arc": "rising",
        "visual_flow_element": "action",
    },
    {
        "frame_id": "f_013", "scene_id": "scene_01", "sequence_index": 13,
        "formula_tag": "F18",
        "narrative_beat": "Mei draws a folded letter from beneath her pillow. Rice paper, edges precise. She holds it in both hands — presses it to her lips. Not a kiss. A prayer. Her eyes close. The lantern beside the bed flickers.",
        "source_text": "From beneath her pillow, she draws a folded letter. Rice paper, edges precise. She holds it in both hands for a moment — then presses it to her lips. Not a kiss. A prayer. Her eyes close. The lantern beside the bed flickers.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "flickering", "color_temp": "warm_amber", "motivated_source": "lantern_beside_bed", "shadow_behavior": "flickering_shadows"},
            "atmosphere": {"ambient_motion": "lantern_flame_flicker"},
            "materials_present": ["rice_paper", "silk_pillow", "lantern"],
            "foreground_objects": ["folded_letter_pressed_to_lips"],
            "midground_detail": "Mei's face, eyes closed, letter at lips",
            "background_depth": "bed with lantern flickering beside it",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "slow_push", "focus": "character", "rule": "cinematic_emphasis_intimate"},
        "emotional_arc": "peak",
        "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_014", "scene_id": "scene_01", "sequence_index": 14,
        "formula_tag": "F04",
        "narrative_beat": "Mei turns to Lian who has gone still, tray in hand, watching. Mei extends the letter.",
        "source_text": "She turns to Lian, who has gone still, tray in hand, watching. Mei extends the letter.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": True,
        "dialogue_ids": ["d_001"],
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lattice_and_lantern"},
            "atmosphere": {},
            "materials_present": ["rice_paper_letter", "lacquer_tray"],
            "foreground_objects": ["letter_extended_toward_lian"],
            "midground_detail": "Mei facing Lian, letter between them",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character", "placement": "two_shot_facing"},
        "emotional_arc": "rising",
        "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_015", "scene_id": "scene_01", "sequence_index": 15,
        "formula_tag": "F04",
        "narrative_beat": "Close on Mei's face. Quiet, deliberate. Each word placed like a stone. 'Take this to the florist on the corner. The one with the orchids.' She holds Lian's gaze, not releasing the letter yet. 'Place it in his hand. No one else's. Tell him he must not read it until evening.'",
        "source_text": "MEI: Take this to the florist on the corner. The one with the orchids. Place it in his hand. No one else's. Tell him he must not read it until evening.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": True,
        "dialogue_ids": ["d_001", "d_002"],
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lattice_and_lantern"},
            "atmosphere": {},
            "materials_present": ["rice_paper_letter"],
            "foreground_objects": [],
            "midground_detail": "Mei's face, quiet intensity",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "slow_push", "focus": "character"},
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_016", "scene_id": "scene_01", "sequence_index": 16,
        "formula_tag": "F01",
        "narrative_beat": "Lian takes the letter, folds it against her chest — protective, instinctive. Her eyes search Mei's face for an explanation she knows she won't receive.",
        "source_text": "Lian takes the letter. She folds it against her chest — protective, instinctive. Her eyes search Mei's face for an explanation she knows she won't receive.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": True,
        "dialogue_ids": ["d_003"],
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["rice_paper_letter", "cotton_garment"],
            "foreground_objects": ["letter_pressed_to_lian_chest"],
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "rising",
        "visual_flow_element": "reaction",
    },
    {
        "frame_id": "f_017", "scene_id": "scene_01", "sequence_index": 17,
        "formula_tag": "F04",
        "narrative_beat": "Mei's mouth almost curves. The faintest ghost of a smile — lives in the muscles around her eyes more than her lips. Extreme close-up on her eyes. 'Buying flowers.'",
        "source_text": "A beat. Mei's mouth almost curves. Almost. The faintest ghost of a smile — the kind that lives in the muscles around the eyes more than the lips. MEI: Buying flowers.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": True,
        "dialogue_ids": ["d_004"],
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": [],
            "foreground_objects": [],
            "midground_detail": "extreme close up on Mei's eyes, ghost of smile",
        },
        "composition": {"shot": "extreme_close_up", "angle": "eye_level", "lens": "100mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "peak",
        "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_018", "scene_id": "scene_01", "sequence_index": 18,
        "formula_tag": "F10",
        "narrative_beat": "Lian bows. Slips the letter into her sleeve. Moves to the chamber door — light steps, quick. The door slides open and shut. Silence.",
        "source_text": "Lian bows. She slips the letter into her sleeve and moves to the chamber door — light steps, quick. The door slides open and shut. Silence.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["sliding_door", "wood"],
            "foreground_objects": [],
            "midground_detail": "Lian moving to door, bowing",
            "background_depth": "sliding door, corridor beyond",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "emotional_arc": "falling",
        "visual_flow_element": "motion",
    },
    {
        "frame_id": "f_019", "scene_id": "scene_01", "sequence_index": 19,
        "formula_tag": "F01",
        "narrative_beat": "Mei stands alone in the amber room. Coin pouch in one hand. Other hand empty where the letter was. She turns the pouch over. Thumb runs along embroidered stitching. The weight of a life measured in a palm.",
        "source_text": "Mei stands alone in the amber room. The coin pouch in one hand. Her other hand empty where the letter was. She turns the pouch over. Runs her thumb along the embroidered stitching. The weight of a life measured in a palm.",
        "location_id": "loc_001_mei_chamber",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lattice_and_lantern"},
            "atmosphere": {},
            "materials_present": ["embroidered_fabric", "silk_kimono"],
            "foreground_objects": ["coin_pouch_turned_in_hands"],
            "midground_detail": "Mei standing alone, one hand full, one empty",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "subtle_drift", "focus": "character"},
        "emotional_arc": "falling",
        "visual_flow_element": "weight",
    },
    # --- EXT. MEI'S TERRACE (return) ---
    {
        "frame_id": "f_020", "scene_id": "scene_01", "sequence_index": 20,
        "formula_tag": "F18",
        "narrative_beat": "From the terrace, Mei watches below. Lian emerges from Lu Xian's entrance — small figure in grey cotton stepping into dust and fading light. She crosses the pressed-dirt road. Her shadow stretches long. Lin looks up from orchids — wipes hands on apron, stands.",
        "source_text": "She returns to the terrace. Below, Lian emerges from Lu Xian's street entrance — a small figure in grey cotton stepping into the dust and fading light. She crosses the pressed-dirt road. Her shadow stretches long behind her. Lin looks up from his orchids. A stranger approaching. He wipes his hands on his apron and stands.",
        "location_id": "loc_002_mei_terrace",
        "is_dialogue": False,
        "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "copper_fading_to_blue", "motivated_source": "last_dusk_light", "shadow_behavior": "long_shadows_stretching"},
            "atmosphere": {"particles": "dust", "temperature_feel": "cooling"},
            "materials_present": ["pressed_dirt", "grey_cotton", "apron"],
            "foreground_objects": ["wooden_railing"],
            "midground_detail": "Lian's small figure crossing the street",
            "background_depth": "Lin's shop, Lin standing from orchids",
        },
        "composition": {"shot": "wide", "angle": "high", "lens": "35mm T4.0", "movement": "slow_push", "focus": "environment", "rule": "high_angle_terrace_POV"},
        "emotional_arc": "rising",
        "visual_flow_element": "motion",
    },
    {
        "frame_id": "f_021", "scene_id": "scene_01", "sequence_index": 21,
        "formula_tag": "F08",
        "narrative_beat": "Lian bows to Lin. She says something inaudible from this height. Extends the letter. Lin takes it — turns it over in his hands. Rice paper. He looks at Lian. She bows and retreats. Lin holds the letter. His thumb traces the fold.",
        "source_text": "Lian bows. She says something — we cannot hear it from this height. She extends the letter. Lin takes it. He turns it over in his hands. Looks at the folded rice paper. Looks at Lian. She bows again and retreats. Lin holds the letter. He does not open it. His thumb traces the fold.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False,
        "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "copper_fading", "motivated_source": "last_dusk_light"},
            "atmosphere": {"particles": "dust"},
            "materials_present": ["rice_paper", "apron", "grey_cotton"],
            "foreground_objects": [],
            "midground_detail": "Lin receiving letter from Lian, turning it in his hands",
            "background_depth": "flower shop shelves, orchids",
        },
        "composition": {"shot": "medium_shot", "angle": "high", "lens": "75mm T2.0", "movement": "static", "focus": "character", "placement": "POV_from_terrace"},
        "emotional_arc": "rising",
        "visual_flow_element": "action",
    },
    {
        "frame_id": "f_022", "scene_id": "scene_01", "sequence_index": 22,
        "formula_tag": "F18",
        "narrative_beat": "Mei grips the railing with both hands. Behind her, paper lanterns of Lu Xian ignite one by one — servants with tapers moving along corridors. Warm gold blooms in lattice frames. Her face lit from behind by lanterns, from below by last dusk. Coin pouch pressed against railing in her fist. She breathes in.",
        "source_text": "On the terrace, Mei grips the railing with both hands. Behind her, one by one, the paper lanterns of Lu Xian begin to ignite — servants moving along the corridors with tapers. Warm gold blooms in the lattice frames. Her face is lit from behind by the lanterns, from below by the last dusk. She breathes in. The coin pouch presses against the railing in her fist.",
        "location_id": "loc_002_mei_terrace",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_gold_behind_copper_dusk_below", "motivated_source": "paper_lanterns_igniting_behind_and_dusk_below", "shadow_behavior": "silhouette_edge_lit"},
            "atmosphere": {"ambient_motion": "lanterns_igniting_sequentially"},
            "materials_present": ["weathered_wood_railing", "paper_lanterns", "lattice_frames", "embroidered_coin_pouch"],
            "foreground_objects": ["mei_fist_with_coin_pouch_on_railing"],
            "midground_detail": "Mei gripping railing, face dual-lit",
            "background_depth": "paper lanterns igniting in Lu Xian lattice frames",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "50mm T2.0", "movement": "slow_push", "focus": "character", "rule": "cinematic_emphasis"},
        "emotional_arc": "peak",
        "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_023", "scene_id": "scene_01", "sequence_index": 23,
        "formula_tag": "F08",
        "narrative_beat": "Below, Lin carries the letter inside his shop. The door remains open. His lantern flickers to life — a small warm eye in the growing dark. The street empties. Dust settles. Night coming.",
        "source_text": "Below, Lin carries the letter inside his shop. The door remains open. His lantern flickers to life — a small warm eye in the growing dark. Mei watches. The street empties. The dust settles. Night is coming, and with it, everything.",
        "location_id": "loc_002_mei_terrace",
        "is_dialogue": False,
        "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "blue_dusk_with_warm_lantern_below", "motivated_source": "lin_lantern_flickering_on_below_dusk_fading_above"},
            "atmosphere": {"particles": "settling_dust", "temperature_feel": "cooling_evening"},
            "materials_present": ["pressed_dirt", "lantern_light"],
            "foreground_objects": ["railing_silhouette"],
            "midground_detail": "empty street, dust settling",
            "background_depth": "Lin's shop, warm lantern eye flickering in growing dark",
        },
        "composition": {"shot": "wide", "angle": "high", "lens": "35mm T4.0", "movement": "static", "focus": "environment", "rule": "final_scene_stillness"},
        "emotional_arc": "release",
        "visual_flow_element": "establishment",
    },
]

# ═══════════════════════════════════════════════════════════════════
# UPSERT ALL FRAMES
# ═══════════════════════════════════════════════════════════════════

scene_01_frame_ids = []
for i, f in enumerate(frames):
    # Set previous/next links
    if i > 0:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]

    # Convert nested dicts to proper types
    env_data = f.pop("environment", {})
    comp_data = f.pop("composition", {})
    ea = f.pop("emotional_arc", None)
    vfe = f.pop("visual_flow_element", None)

    # Build environment
    lighting_data = env_data.get("lighting", {})
    atmo_data = env_data.get("atmosphere", {})
    frame_env = FrameEnvironment(
        lighting=FrameLighting(**lighting_data),
        atmosphere=FrameAtmosphere(**atmo_data),
        materials_present=env_data.get("materials_present", []),
        foreground_objects=env_data.get("foreground_objects", []),
        midground_detail=env_data.get("midground_detail"),
        background_depth=env_data.get("background_depth"),
    )

    frame_comp = FrameComposition(**comp_data)

    # Map emotional_arc string to enum
    ea_enum = None
    if ea:
        ea_map = {"rising": EmotionalArc.RISING, "falling": EmotionalArc.FALLING, "peak": EmotionalArc.PEAK, "static": EmotionalArc.STATIC, "release": EmotionalArc.RELEASE}
        ea_enum = ea_map.get(ea)

    f["environment"] = frame_env
    f["composition"] = frame_comp
    f["emotional_arc"] = ea_enum
    f["visual_flow_element"] = vfe

    # Build FrameNode directly
    frame_node = FrameNode(**f, provenance=Provenance(source_prose_chunk=f.get("source_text", "")[:200], generated_by="morpheus", confidence=1.0))
    graph.frames[frame_node.frame_id] = frame_node
    if frame_node.frame_id not in graph.frame_order:
        graph.frame_order.append(frame_node.frame_id)
    scene_01_frame_ids.append(frame_node.frame_id)

# Update scene with frame IDs
graph.scenes["scene_01"].frame_ids = scene_01_frame_ids
graph.scenes["scene_01"].frame_count = len(scene_01_frame_ids)

print(f"  [OK] Scene 01: {len(scene_01_frame_ids)} frames upserted (f_001 - f_023)")

# ═══════════════════════════════════════════════════════════════════
# CAST FRAME STATES — Scene 1
# ═══════════════════════════════════════════════════════════════════

# Mei's states across Scene 1
mei_states = [
    ("f_001", {"frame_role": "background", "posture": "sitting", "emotion": "composed_stillness", "emotion_intensity": 0.4, "spatial_position": "implied_in_room", "clothing_state": "base", "hair_state": "pinned_with_jade_combs", "props_held": [], "action": "present_in_establishing_shot"}),
    ("f_002", {"frame_role": "subject", "posture": "sitting", "emotion": "composed_stillness", "emotion_intensity": 0.5, "spatial_position": "center_frame", "facing_direction": "toward_mirror", "action": "sitting_motionless_at_vanity", "props_interacted": ["prop_010_bronze_mirror"]}),
    ("f_003", {"frame_role": "background", "posture": "sitting", "emotion": "composed_stillness", "spatial_position": "foreground", "facing_direction": "toward_mirror"}),
    ("f_004", {"frame_role": "subject", "posture": "sitting", "emotion": "resolve_crystallizing", "emotion_intensity": 0.6, "spatial_position": "center_frame", "action": "pressing_thumbs_against_vanity_edge"}),
    ("f_005", {"frame_role": "subject", "posture": "walking", "emotion": "resolve", "emotion_intensity": 0.6, "spatial_position": "center_moving", "action": "rising_crossing_to_terrace"}),
    ("f_006", {"frame_role": "background", "spatial_position": "implied_on_terrace"}),
    ("f_007", {"frame_role": "subject", "posture": "leaning", "emotion": "yearning_unguarded", "emotion_intensity": 0.7, "spatial_position": "center_frame", "facing_direction": "away_looking_down", "action": "leaning_on_railing_watching_lin"}),
    ("f_008", {"frame_role": "referenced", "spatial_position": "off_frame_above"}),
    ("f_009", {"frame_role": "subject", "posture": "leaning", "emotion": "deep_yearning", "emotion_intensity": 0.8, "spatial_position": "center_frame", "facing_direction": "downward", "eye_direction": "tracking_lin_below", "action": "watching_lin_memorized_attention"}),
    ("f_010", {"frame_role": "referenced", "spatial_position": "off_frame_above"}),
    ("f_011", {"frame_role": "subject", "posture": "leaning", "emotion": "hard_resolve_decision", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "fingers_tightening_railing_jaw_setting"}),
    ("f_012", {"frame_role": "subject", "posture": "standing", "emotion": "determined", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "opening_drawer_lifting_coin_pouch", "props_held": ["prop_001_coin_pouch"], "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_013", {"frame_role": "subject", "posture": "standing", "emotion": "prayer_devotion", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "pressing_letter_to_lips_eyes_closed", "props_held": ["prop_001_coin_pouch", "prop_002_letter"], "props_interacted": ["prop_002_letter"]}),
    ("f_014", {"frame_role": "subject", "posture": "standing", "emotion": "quiet_command", "emotion_intensity": 0.7, "spatial_position": "center_left", "facing_direction": "toward_lian", "action": "extending_letter_to_lian", "props_held": ["prop_001_coin_pouch", "prop_002_letter"]}),
    ("f_015", {"frame_role": "subject", "posture": "standing", "emotion": "deliberate_intensity", "emotion_intensity": 0.85, "spatial_position": "center_frame", "facing_direction": "toward_lian", "action": "instructing_lian_holding_gaze", "props_held": ["prop_001_coin_pouch"]}),
    ("f_016", {"frame_role": "background", "posture": "standing", "emotion": "controlled", "spatial_position": "background_left"}),
    ("f_017", {"frame_role": "subject", "posture": "standing", "emotion": "ghost_of_smile_veiled_hope", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "almost_smiling_whispered_buying_flowers", "props_held": ["prop_001_coin_pouch"]}),
    ("f_018", {"frame_role": "background", "posture": "standing", "emotion": "watching", "spatial_position": "background"}),
    ("f_019", {"frame_role": "subject", "posture": "standing", "emotion": "weight_of_commitment", "emotion_intensity": 0.7, "spatial_position": "center_frame", "action": "turning_coin_pouch_thumb_on_stitching", "props_held": ["prop_001_coin_pouch"], "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_020", {"frame_role": "subject", "posture": "leaning", "emotion": "anxious_hope", "emotion_intensity": 0.8, "spatial_position": "foreground", "facing_direction": "downward", "action": "watching_lian_cross_street", "props_held": ["prop_001_coin_pouch"]}),
    ("f_021", {"frame_role": "referenced", "spatial_position": "off_frame_above"}),
    ("f_022", {"frame_role": "subject", "posture": "standing", "emotion": "terrified_committed", "emotion_intensity": 0.95, "spatial_position": "center_frame", "facing_direction": "forward_and_down", "action": "gripping_railing_both_hands_breathing", "props_held": ["prop_001_coin_pouch"]}),
    ("f_023", {"frame_role": "subject", "posture": "standing", "emotion": "terrified_hope", "emotion_intensity": 0.9, "spatial_position": "foreground_silhouette", "action": "watching_lin_enter_shop_night_coming"}),
]

for frame_id, state in mei_states:
    state["cast_id"] = "cast_001_mei"
    state["frame_id"] = frame_id
    state["clothing_state"] = "base"
    state["hair_state"] = state.get("hair_state", "pinned_with_jade_combs")
    key = f"cast_001_mei@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Mei state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    # Also add to frame's cast_states list
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Mei: {len(mei_states)} frame states")

# Lian's states (present in f_003, f_014-f_018, f_020-f_021)
lian_states = [
    ("f_003", {"frame_role": "subject", "posture": "standing", "emotion": "attentive_nervous", "spatial_position": "background_right", "action": "arranging_cosmetics_eyes_drifting_to_mei"}),
    ("f_014", {"frame_role": "object", "posture": "standing", "emotion": "still_watching", "spatial_position": "center_right", "facing_direction": "toward_mei", "action": "receiving_letter_from_mei"}),
    ("f_015", {"frame_role": "object", "posture": "standing", "emotion": "searching_nervous", "spatial_position": "off_frame", "facing_direction": "toward_mei"}),
    ("f_016", {"frame_role": "subject", "posture": "standing", "emotion": "nervous_searching", "emotion_intensity": 0.7, "spatial_position": "center_frame", "action": "folding_letter_against_chest", "props_held": ["prop_002_letter"]}),
    ("f_017", {"frame_role": "referenced", "spatial_position": "off_frame"}),
    ("f_018", {"frame_role": "subject", "posture": "walking", "emotion": "obedient_anxious", "spatial_position": "center_moving_to_door", "action": "bowing_slipping_letter_in_sleeve_exiting", "props_held": ["prop_002_letter"]}),
    ("f_020", {"frame_role": "subject", "posture": "walking", "emotion": "dutiful", "spatial_position": "midground_below", "action": "crossing_street_toward_lin_shop", "props_held": ["prop_002_letter"]}),
    ("f_021", {"frame_role": "subject", "posture": "standing", "emotion": "dutiful_bowing", "spatial_position": "center_left", "action": "bowing_extending_letter_to_lin"}),
]

for frame_id, state in lian_states:
    state["cast_id"] = "cast_005_lian"
    state["frame_id"] = frame_id
    state["clothing_state"] = "base"
    key = f"cast_005_lian@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Lian state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Lian: {len(lian_states)} frame states")

# Lin's states (visible in f_008, f_010, f_020-f_021, f_023)
lin_states = [
    ("f_008", {"frame_role": "subject", "posture": "kneeling", "emotion": "absorbed_content", "emotion_intensity": 0.5, "spatial_position": "center_frame_below", "action": "tilting_watering_can_over_orchids", "props_interacted": ["prop_009_orchid"]}),
    ("f_010", {"frame_role": "subject", "posture": "kneeling", "emotion": "focused_tender", "emotion_intensity": 0.6, "spatial_position": "center_frame", "action": "binding_wilting_stem_to_stake", "props_interacted": ["prop_009_orchid"]}),
    ("f_020", {"frame_role": "background", "posture": "standing", "emotion": "curious", "spatial_position": "background_below", "action": "looking_up_wiping_hands_on_apron"}),
    ("f_021", {"frame_role": "subject", "posture": "standing", "emotion": "confused_curious", "emotion_intensity": 0.5, "spatial_position": "center_frame", "action": "receiving_letter_turning_in_hands_thumb_tracing_fold", "props_held": ["prop_002_letter"], "props_interacted": ["prop_002_letter"]}),
    ("f_023", {"frame_role": "background", "posture": "walking", "emotion": "curious_contemplative", "spatial_position": "background_below_in_shop", "action": "carrying_letter_inside_shop", "props_held": ["prop_002_letter"]}),
]

for frame_id, state in lin_states:
    state["cast_id"] = "cast_002_lin"
    state["frame_id"] = frame_id
    state["clothing_state"] = "base"
    key = f"cast_002_lin@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Lin state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Lin: {len(lin_states)} frame states")

# ═══════════════════════════════════════════════════════════════════
# DIALOGUE NODES — Scene 1
# ═══════════════════════════════════════════════════════════════════

dialogues = [
    {
        "dialogue_id": "d_001", "scene_id": "scene_01", "order": 1,
        "speaker": "Mei", "cast_id": "cast_001_mei",
        "start_frame": "f_014", "end_frame": "f_015", "primary_visual_frame": "f_015",
        "reaction_frame_ids": ["f_016"],
        "line": "[quiet, each word placed like a stone | ENV: indoor, intimate, quiet] Take this to the florist on the corner. The one with the orchids.",
        "raw_line": "Take this to the florist on the corner. The one with the orchids.",
        "performance_direction": "quiet, each word placed like a stone",
        "env_tags": "indoor, intimate, quiet",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet",
    },
    {
        "dialogue_id": "d_002", "scene_id": "scene_01", "order": 2,
        "speaker": "Mei", "cast_id": "cast_001_mei",
        "start_frame": "f_015", "end_frame": "f_015", "primary_visual_frame": "f_015",
        "reaction_frame_ids": ["f_016"],
        "line": "[firmer, leaning in | ENV: indoor, close, normal] Place it in his hand. No one else's. Tell him he must not read it until evening.",
        "raw_line": "Place it in his hand. No one else's. Tell him he must not read it until evening.",
        "performance_direction": "firmer, leaning in",
        "env_tags": "indoor, close, normal",
        "env_location": "indoor", "env_distance": "close", "env_intensity": "normal",
    },
    {
        "dialogue_id": "d_003", "scene_id": "scene_01", "order": 3,
        "speaker": "Lian", "cast_id": "cast_005_lian",
        "start_frame": "f_016", "end_frame": "f_016", "primary_visual_frame": "f_016",
        "reaction_frame_ids": ["f_017"],
        "line": "[nervous, barely above a whisper | ENV: indoor, intimate, whisper] Miss... what are you doing?",
        "raw_line": "Miss... what are you doing?",
        "performance_direction": "nervous, barely above a whisper",
        "env_tags": "indoor, intimate, whisper",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper",
    },
    {
        "dialogue_id": "d_004", "scene_id": "scene_01", "order": 4,
        "speaker": "Mei", "cast_id": "cast_001_mei",
        "start_frame": "f_017", "end_frame": "f_017", "primary_visual_frame": "f_017",
        "reaction_frame_ids": [],
        "line": "[a whisper that holds the weight of a vow | ENV: indoor, intimate, whisper] Buying flowers.",
        "raw_line": "Buying flowers.",
        "performance_direction": "a whisper that holds the weight of a vow",
        "env_tags": "indoor, intimate, whisper",
        "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper",
    },
]

for d in dialogues:
    upsert_node(graph, "dialogue", d, prov(f"Dialogue: {d['speaker']} — \"{d['raw_line'][:60]}\""))

print(f"  [OK] Scene 01: {len(dialogues)} dialogue nodes")

# ═══════════════════════════════════════════════════════════════════
# PROP FRAME STATES — Scene 1
# ═══════════════════════════════════════════════════════════════════

prop_states = [
    # Coin pouch
    ("prop_001_coin_pouch", "f_012", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hand", "frame_role": "introduced", "visibility": "visible"}),
    ("prop_001_coin_pouch", "f_013", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hand", "frame_role": "active_held", "visibility": "visible"}),
    ("prop_001_coin_pouch", "f_019", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hand", "frame_role": "active_focal", "visibility": "visible"}),
    ("prop_001_coin_pouch", "f_022", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "pressed_against_railing", "frame_role": "active_held", "visibility": "visible"}),
    # Letter
    ("prop_002_letter", "f_013", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "pressed_to_lips", "frame_role": "active_focal", "visibility": "visible"}),
    ("prop_002_letter", "f_014", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "extended_toward_lian", "frame_role": "transferred", "visibility": "visible"}),
    ("prop_002_letter", "f_016", {"condition": "intact", "holder_cast_id": "cast_005_lian", "spatial_position": "pressed_to_chest", "frame_role": "active_held", "visibility": "visible"}),
    ("prop_002_letter", "f_018", {"condition": "intact", "holder_cast_id": "cast_005_lian", "spatial_position": "in_sleeve", "frame_role": "active_held", "visibility": "partially_hidden"}),
    ("prop_002_letter", "f_021", {"condition": "intact", "holder_cast_id": "cast_002_lin", "spatial_position": "in_hand", "frame_role": "transferred", "visibility": "visible"}),
    ("prop_002_letter", "f_023", {"condition": "intact", "holder_cast_id": "cast_002_lin", "spatial_position": "carried_inside", "frame_role": "active_held", "visibility": "visible"}),
    # Bronze mirror
    ("prop_010_bronze_mirror", "f_001", {"condition": "intact", "spatial_position": "on_vanity", "frame_role": "passive_present", "visibility": "visible"}),
    ("prop_010_bronze_mirror", "f_002", {"condition": "intact", "spatial_position": "on_vanity", "frame_role": "active_focal", "visibility": "visible"}),
    # Jade combs
    ("prop_005_jade_combs", "f_001", {"condition": "intact", "spatial_position": "in_porcelain_dish_and_hair", "frame_role": "passive_present", "visibility": "visible"}),
    ("prop_005_jade_combs", "f_002", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hair", "frame_role": "passive_present", "visibility": "visible"}),
    # Orchid
    ("prop_009_orchid", "f_008", {"condition": "intact", "spatial_position": "on_shelf", "frame_role": "passive_present", "visibility": "visible"}),
    ("prop_009_orchid", "f_010", {"condition": "damaged_being_repaired", "spatial_position": "in_lin_hands", "frame_role": "active_focal", "visibility": "visible"}),
    # Oil lantern
    ("prop_008_oil_lantern", "f_023", {"condition": "lit", "spatial_position": "in_lin_shop", "frame_role": "passive_present", "visibility": "visible"}),
]

for prop_id, frame_id, state in prop_states:
    state["prop_id"] = prop_id
    state["frame_id"] = frame_id
    key = f"{prop_id}@{frame_id}"
    pfs = PropFrameState(**state, provenance=Provenance(source_prose_chunk=f"Prop {prop_id} at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.prop_frame_states[key] = pfs
    if frame_id in graph.frames:
        graph.frames[frame_id].prop_states.append(pfs)

print(f"  [OK] Scene 01: {len(prop_states)} prop frame states")

graph.seeded_domains["frames"] = True
graph.seeded_domains["cast_frame_states"] = True
graph.seeded_domains["frame_environments"] = True
graph.seeded_domains["frame_compositions"] = True

print("\n=== Scene 01 Complete: 23 frames, cast states, dialogue, prop states, environments, compositions ===")
