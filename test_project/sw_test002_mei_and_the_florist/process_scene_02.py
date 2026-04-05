# Stage C — Process Scene 2: The Wager (with intercuts to Lin's shop)
# Frames f_024 through f_052
# graph, api, schema, and all types/functions are pre-loaded

LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

prov = lambda text, conf=1.0: {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf}

# ═══════════════════════════════════════════════════════════════════
# FRAME DEFINITIONS — Scene 2
# ═══════════════════════════════════════════════════════════════════

frames = [
    # --- INT. MEI'S PRIVATE ROOM — Establishing ---
    {
        "frame_id": "f_024", "scene_id": "scene_02", "sequence_index": 24,
        "formula_tag": "F07",
        "narrative_beat": "Warm lantern glow on lacquered surfaces. Bamboo mats, low mahogany table, Go board with black and white stones in wooden bowls. Beyond carved partition: red silk bedding, crimson folds, embroidered pillows. Incense smoke curls from bronze holder. A moth circles the lantern.",
        "source_text": "Warm lantern glow on lacquered surfaces. The room is intimate — bamboo mats on the floor, a low mahogany table at center, a tea set on a wooden tray. On the table, a Go board: polished wood grid, two bowls of black and white stones. Beyond a carved partition, red silk bedding catches the lantern light — crimson folds, embroidered pillows. Incense smoke curls from a bronze holder near the wall. A single moth circles the lantern.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "paper_lantern_overhead", "shadow_behavior": "soft_pools_on_lacquer"},
            "atmosphere": {"particles": "incense_smoke", "ambient_motion": "moth_circling_lantern_smoke_curling"},
            "materials_present": ["bamboo_mat", "mahogany", "lacquer", "polished_wood_go_board", "stone_pieces", "red_silk", "bronze_incense_holder", "ceramic_tea_set"],
            "foreground_objects": ["go_board_with_stones_in_bowls", "coin_pouch_beside_board"],
            "midground_detail": "mahogany table on bamboo mats, tea set on tray",
            "background_depth": "carved partition revealing red silk bedding, crimson folds",
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T5.6", "movement": "slow_pan", "focus": "environment"},
        "emotional_arc": "static", "visual_flow_element": "establishment",
    },
    {
        "frame_id": "f_025", "scene_id": "scene_02", "sequence_index": 25,
        "formula_tag": "F01",
        "narrative_beat": "Mei sits on the near mat, legs folded beneath her. Blue kimono. Hair pinned with jade combs. The coin pouch rests beside the Go board like a quiet dare. She is composed, still, waiting.",
        "source_text": "Mei sits on the near mat, legs folded beneath her. Blue kimono. Hair pinned with jade combs. The coin pouch rests beside the Go board like a quiet dare.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lantern"},
            "atmosphere": {"particles": "incense_smoke"},
            "materials_present": ["silk_kimono", "bamboo_mat", "mahogany", "go_stones"],
            "foreground_objects": ["coin_pouch_beside_go_board"],
            "midground_detail": "Mei seated, composed, waiting",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "static", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_026", "scene_id": "scene_02", "sequence_index": 26,
        "formula_tag": "F01",
        "narrative_beat": "Min Zhu fills the doorway. Rich merchant attire — embroidered plum robe, jade rings on three fingers, gold-threaded belt, folding fan in right hand. His eyes move from Mei to the board to the bedding to the board. His fan snaps shut.",
        "source_text": "Min Zhu fills the doorway. Rich merchant attire — an embroidered robe in deep plum, jade rings on three fingers, a gold-threaded belt cinched at his wide waist. A folding fan in his right hand. He pauses at the threshold. His eyes move from Mei to the board to the bedding to the board again. His fan snaps shut.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "corridor_light_behind_and_room_lantern"},
            "atmosphere": {},
            "materials_present": ["embroidered_silk_robe", "jade_rings", "gold_thread", "folding_fan"],
            "foreground_objects": [],
            "midground_detail": "Min Zhu in doorway, imposing silhouette",
            "background_depth": "corridor behind him",
        },
        "composition": {"shot": "medium_shot", "angle": "low", "lens": "35mm T2.8", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_027", "scene_id": "scene_02", "sequence_index": 27,
        "formula_tag": "F04",
        "narrative_beat": "Min Zhu, amused and thrown. 'I was told to expect an evening with the jewel of Lu Xian. Not a game of strategy.'",
        "source_text": "MIN ZHU: I was told to expect an evening with the jewel of Lu Xian. Not a game of strategy.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": True, "dialogue_ids": ["d_005"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {"particles": "incense_smoke"},
            "materials_present": ["embroidered_robe"],
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_028", "scene_id": "scene_02", "sequence_index": 28,
        "formula_tag": "F04",
        "narrative_beat": "Mei composed, presenting terms. She touches the coin pouch, slides it toward the board. 'A game, Master Zhu. A simple wager. If you win, I am yours — at half what Madame Chou would ask.'",
        "source_text": "MEI: A game, Master Zhu. A simple wager. If you win, I am yours — at half what Madame Chou would ask.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": True, "dialogue_ids": ["d_006"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["coin_pouch", "go_board"],
            "foreground_objects": ["coin_pouch_sliding_toward_board"],
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "slow_push", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_029", "scene_id": "scene_02", "sequence_index": 29,
        "formula_tag": "F04",
        "narrative_beat": "Close on Mei's eyes, steady. 'If I win, you match my purse. And I buy my own contract.' The blade beneath the silk.",
        "source_text": "MEI: If I win, you match my purse. And I buy my own contract.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": True, "dialogue_ids": ["d_007"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": [],
        },
        "composition": {"shot": "extreme_close_up", "angle": "eye_level", "lens": "100mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_030", "scene_id": "scene_02", "sequence_index": 30,
        "formula_tag": "F08",
        "narrative_beat": "The room holds its breath. Incense smoke bends in the draft from the open door. Min Zhu studies Mei — searching for the bluff, the tell. Mei's hands rest in her lap like sleeping birds. He finds nothing.",
        "source_text": "The room holds its breath. Incense smoke bends in the draft from the open door. Min Zhu studies her. His eyes narrow — not with suspicion, but with the practiced assessment of a man who has made his fortune reading faces. He searches for the bluff. The tell. The tremor. He finds nothing. Mei's hands rest in her lap like sleeping birds.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {"particles": "incense_smoke_bending_in_draft", "ambient_motion": "smoke_shifting"},
            "materials_present": ["incense_smoke", "silk_kimono"],
            "foreground_objects": ["incense_smoke_bending"],
            "midground_detail": "Min Zhu studying Mei, eyes narrowed",
        },
        "composition": {"shot": "medium_two_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_031", "scene_id": "scene_02", "sequence_index": 31,
        "formula_tag": "F05",
        "narrative_beat": "Over Mei's shoulder. Min Zhu testing: 'You play Go?' Mei, faintest curve of lip: 'Provincially.' Min Zhu barks a laugh, drops onto the mat. The table shudders. Go stones shift in bowls.",
        "source_text": "MIN ZHU: You play Go? MEI: Provincially. Min Zhu barks a short laugh. He folds his legs and drops onto the mat across from her. The table shudders. The Go stones shift in their bowls.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": True, "dialogue_ids": ["d_008", "d_009"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["bamboo_mat", "mahogany_table", "go_stones"],
            "foreground_objects": ["mei_shoulder_in_foreground"],
            "midground_detail": "Min Zhu sitting heavily, table shuddering",
        },
        "composition": {"shot": "over_shoulder", "angle": "eye_level", "lens": "65mm T2.5", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_032", "scene_id": "scene_02", "sequence_index": 32,
        "formula_tag": "F05",
        "narrative_beat": "Over Mei's POV. Min Zhu leaning forward, jade rings clicking on table edge. 'What makes you think I would accept a losing proposition?' Mei lifts her chin one degree. Lantern catches jade comb edge. 'Because you never lose.'",
        "source_text": "MIN ZHU: What makes you think I would accept a losing proposition? MEI: Because you never lose.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": True, "dialogue_ids": ["d_010", "d_011"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["jade_rings", "jade_combs", "mahogany"],
        },
        "composition": {"shot": "over_shoulder", "angle": "eye_level", "lens": "65mm T2.5", "movement": "slow_push", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_033", "scene_id": "scene_02", "sequence_index": 33,
        "formula_tag": "F11",
        "narrative_beat": "Min Zhu's fan hand goes still. His jaw works once. He reaches for black stones bowl. Places the first stone with a sharp CLICK on the board. The game begins.",
        "source_text": "Min Zhu's fan hand goes still. His jaw works once. Then he reaches for the bowl of black stones and places the first one with a sharp CLICK on the board. The game begins.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["black_go_stones", "polished_wood_board"],
            "foreground_objects": ["hand_placing_stone", "go_board"],
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "emotional_arc": "peak", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_034", "scene_id": "scene_02", "sequence_index": 34,
        "formula_tag": "F02",
        "narrative_beat": "Stones strike wood in alternating rhythm. Min Zhu plays with territorial authority — claiming corners, building walls. Mei responds carefully, defensively. Her stones cluster, hold ground. The strategic gap widens.",
        "source_text": "Stones strike wood in alternating rhythm. Min Zhu plays with territorial authority — his stones claim corners, build walls, press outward. Mei responds with careful, defensive moves. Her stones cluster, hold ground, yield territory where she must. The board fills. Black dominates the upper right. White clings to the lower left. The strategic gap widens with every exchange.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {"ambient_motion": "stones_clicking_rhythm"},
            "materials_present": ["go_stones_black_white", "polished_wood_board", "mahogany"],
            "foreground_objects": ["go_board_filling_with_stones"],
            "midground_detail": "two figures across table, stones clicking",
        },
        "composition": {"shot": "medium_two_shot", "angle": "slight_high", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "action",
    },
    # --- INTERCUT: LIN'S SHOP #1 ---
    {
        "frame_id": "f_035", "scene_id": "scene_02", "sequence_index": 35,
        "formula_tag": "F07",
        "narrative_beat": "INTERCUT — Lin's flower shop. Different quiet. Wooden shelves, ceramic orchid pots, jasmine cuttings in water, dried lavender from ceiling. Single oil lantern on work table, flame stretched tall in still air. Lin wipes soil from hands with cloth. The day's work done.",
        "source_text": "A different kind of quiet. Wooden shelves line the walls — ceramic pots of orchids, jasmine cuttings in water, bundles of dried lavender hanging from ceiling hooks. A single oil lantern sits on Lin's work table, its flame stretched tall in the still air. Lin stands at the table, wiping soil from his hands with a cloth.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_amber_single_source", "motivated_source": "oil_lantern_on_table", "shadow_behavior": "long_soft_shadows_from_single_flame"},
            "atmosphere": {"ambient_motion": "lantern_flame_stretching_tall"},
            "materials_present": ["wood_shelves", "ceramic_pots", "glass_jars", "dried_lavender", "oil_lantern", "cloth"],
            "foreground_objects": ["oil_lantern_on_table"],
            "midground_detail": "Lin wiping hands, shelves of orchids",
            "background_depth": "dried lavender hanging from ceiling hooks",
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T5.6", "movement": "slow_pan", "focus": "environment"},
        "emotional_arc": "falling", "visual_flow_element": "establishment",
    },
    {
        "frame_id": "f_036", "scene_id": "scene_02", "sequence_index": 36,
        "formula_tag": "F11",
        "narrative_beat": "At the edge of the lantern's reach — the folded letter. Rice paper on the table. Lin glances at it. Looks away. Looks back. His soil-stained fingers — the same that bound the wilting stem — carefully unfold it.",
        "source_text": "On the table, at the edge of the lantern's reach, sits a folded letter. Rice paper. He glances at it. Looks away. Looks back. He drapes the cloth over his shoulder and reaches for the letter. His fingers are careful — soil-stained, gentle.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "oil_lantern", "shadow_behavior": "edge_of_lantern_reach"},
            "atmosphere": {},
            "materials_present": ["rice_paper", "wood_table", "soil_stained_fingers"],
            "foreground_objects": ["folded_letter_at_edge_of_light"],
            "midground_detail": "Lin's hands reaching for the letter",
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "emotional_arc": "rising", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_037", "scene_id": "scene_02", "sequence_index": 37,
        "formula_tag": "F04",
        "narrative_beat": "Close on Lin's face, lantern-lit. His lips move. Reading aloud softly, testing words against silence: 'I have seen you every day, and yet I know you have never seen me.' His thumb presses the edge of the paper.",
        "source_text": "LIN: I have seen you every day, and yet I know you have never seen me. He pauses. His thumb presses the edge of the paper.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": True, "dialogue_ids": ["d_012"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "flickering", "color_temp": "warm_amber", "motivated_source": "oil_lantern"},
            "atmosphere": {},
            "materials_present": ["rice_paper", "lantern_light_on_face"],
            "foreground_objects": [],
            "midground_detail": "Lin's face, lips moving, lantern-lit",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "dialogue",
    },
    # --- BACK TO MEI'S ROOM: Middle game ---
    {
        "frame_id": "f_038", "scene_id": "scene_02", "sequence_index": 38,
        "formula_tag": "F11",
        "narrative_beat": "Mei's position collapsing. Three groups isolated — surrounded. Min Zhu's black stones form a siege line across the center. Mei's hand hovers over bowl — selects a stone, holds, replaces, selects another.",
        "source_text": "The middle game. Mei's position is collapsing. Three of her groups are isolated — cut off from each other, surrounded. Min Zhu's black stones form a wall across the center of the board like a siege line. Mei's hand hovers over her bowl of white stones. Her fingers select one. Hold it. Replace it. Select another.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["go_stones", "polished_wood_board"],
            "foreground_objects": ["mei_hand_hovering_over_stone_bowl"],
            "midground_detail": "go board showing Mei's collapsing position",
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "emotional_arc": "rising", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_039", "scene_id": "scene_02", "sequence_index": 39,
        "formula_tag": "F06",
        "narrative_beat": "Min Zhu watches her hesitate. Lifts his tea cup, drinks. His satisfaction physical. He settles deeper. 'You play well for a woman of your station. But you play to survive. Not to win.'",
        "source_text": "MIN ZHU: You play well for a woman of your station. But you play to survive. Not to win. Min Zhu watches her hesitate. He lifts his tea cup and drinks. His satisfaction is physical. He settles deeper into the mat.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": True, "dialogue_ids": ["d_013"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["ceramic_tea_cup", "bamboo_mat"],
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "35mm T4.0", "movement": "static", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "dialogue",
    },
    {
        "frame_id": "f_040", "scene_id": "scene_02", "sequence_index": 40,
        "formula_tag": "F10",
        "narrative_beat": "Mei rises. Fluid — silk and limb in a single line. She lifts the teapot with both hands. Crosses behind Min Zhu. Bare feet silent on bamboo mat. She stands behind his right shoulder. Close. Closer than service requires.",
        "source_text": "Mei rises. The motion is fluid — silk and limb in a single line. She lifts the teapot from the tray with both hands. Crosses behind Min Zhu. Her bare feet are silent on the bamboo mat. She stands behind his right shoulder. Close. Closer than service requires.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["silk_kimono", "ceramic_teapot", "bamboo_mat"],
            "foreground_objects": [],
            "midground_detail": "Mei rising, crossing behind Min Zhu with teapot",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "tracking_follow", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "motion",
    },
    {
        "frame_id": "f_041", "scene_id": "scene_02", "sequence_index": 41,
        "formula_tag": "F18",
        "narrative_beat": "Mei's fingers find the ribbon in her hair. One slow tug. Jade combs loosen. Her hair cascades over her left shoulder — black silk curtain falling across Min Zhu's peripheral vision. A strand brushes his neck.",
        "source_text": "Her fingers find the ribbon in her hair. She pulls — one slow tug. The jade combs loosen. Her hair cascades over her left shoulder in a curtain of black silk, falling across the edge of his peripheral vision. A strand brushes his neck.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lantern"},
            "atmosphere": {},
            "materials_present": ["silk_hair_ribbon", "jade_combs", "black_hair"],
            "foreground_objects": ["hair_cascading_like_black_silk"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "slow_push", "focus": "character", "rule": "cinematic_emphasis"},
        "emotional_arc": "peak", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_042", "scene_id": "scene_02", "sequence_index": 42,
        "formula_tag": "F18",
        "narrative_beat": "Mei leans in. Her scent — jasmine and warm skin. Her body angles forward, chest presses gently against his ear, his shoulder. She reaches past to fill his cup. Tea streams in thin amber line. Steam rises between them. She lingers. One beat. Two. Then withdraws.",
        "source_text": "Her scent arrives with it — jasmine oil and warm skin. She leans in. Her body angles forward, and her chest presses gently against his ear, his shoulder, as she reaches past him to fill his cup. The tea streams in a thin amber line. She pours slowly. Deliberately. The steam rises between them. She lingers. One beat. Two beats. Then she withdraws.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_right", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {"particles": "tea_steam_rising"},
            "materials_present": ["ceramic_teapot", "tea_liquid", "silk_kimono", "skin"],
            "foreground_objects": ["tea_streaming_into_cup", "steam_rising"],
            "midground_detail": "Mei leaning over Min Zhu's shoulder, pouring",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "static", "focus": "character", "rule": "cinematic_emphasis_intimate"},
        "emotional_arc": "peak", "visual_flow_element": "action",
    },
    # --- INTERCUT: LIN'S SHOP #2 ---
    {
        "frame_id": "f_043", "scene_id": "scene_02", "sequence_index": 43,
        "formula_tag": "F04",
        "narrative_beat": "INTERCUT — Lin holds the letter angled toward lantern flame. Shadows shift across rice paper. His hand trembles. He reads: 'I have watched you love your flowers in every way, and I have come to know my love through you.' His free hand finds the orchid on the shelf. Touches a petal. It trembles.",
        "source_text": "LIN: I have watched you love your flowers in every way, and I have come to know my love through you. His free hand drifts to the shelf beside him. His fingers find the pot of the orchid he nursed back from browning. He touches a petal. It trembles under his fingertip.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": True, "dialogue_ids": ["d_014"], "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "flickering", "color_temp": "warm_amber", "motivated_source": "oil_lantern_close", "shadow_behavior": "shadows_shifting_on_rice_paper"},
            "atmosphere": {"ambient_motion": "lantern_flame_stretching"},
            "materials_present": ["rice_paper", "oil_lantern", "orchid_petals", "ceramic_pot"],
            "foreground_objects": ["letter_angled_toward_flame"],
            "midground_detail": "Lin's trembling hand, orchid petal touched",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "slow_push", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "dialogue",
    },
    # --- BACK TO MEI'S ROOM: Min Zhu's distraction ---
    {
        "frame_id": "f_044", "scene_id": "scene_02", "sequence_index": 44,
        "formula_tag": "F13",
        "narrative_beat": "Min Zhu's mind. FANTASY: Soft-focus, warm-toned. Mei standing behind him. Blue kimono parting at shoulder. Sliding down. Bare skin golden in lantern light. Red silk beneath her. Hair spread on crimson. Her eyes closing. Warmth. Scent. The giving.",
        "source_text": "His mind sees: her. Standing behind him. The blue kimono parting at the shoulder. Sliding down. The curve of bare skin beneath — golden in the lantern light. Red silk beneath her. Her hair spread on the crimson fabric. Her eyes closing as he lowers himself above her. The warmth of her legs pulling him close. The scent. The giving. The silk.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_golden_dreamlike", "motivated_source": "fantasy_lantern_glow"},
            "atmosphere": {"particles": "soft_focus_haze"},
            "materials_present": ["blue_silk_kimono", "bare_skin", "red_silk_bedding", "black_hair"],
            "foreground_objects": [],
            "midground_detail": "fantasy: Mei, blue kimono sliding off shoulders, golden skin",
            "background_depth": "red silk bedding, crimson folds",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "75mm T1.4", "movement": "static", "focus": "character", "rule": "soft_focus_dreamlike"},
        "emotional_arc": "peak", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_045", "scene_id": "scene_02", "sequence_index": 45,
        "formula_tag": "F11",
        "narrative_beat": "A CLICK. Min Zhu's hand placed a stone — not his mind. The sound snaps through fantasy. He blinks. Looks down: his stone in lower center — defensive when he should have attacked. A distracted move. Catastrophically wrong.",
        "source_text": "A CLICK. His hand placed a stone. His hand — not his mind. The sound snaps through the fantasy like a branch breaking. Min Zhu blinks. Looks down at the board. His stone sits in the lower center — a defensive position when he should have pressed his attack. A reactive move. A distracted move.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["go_stone_on_board", "polished_wood"],
            "foreground_objects": ["go_stone_placed_wrong_position"],
            "midground_detail": "Min Zhu blinking, looking down at board",
        },
        "composition": {"shot": "close_up", "angle": "slight_high", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "emotional_arc": "peak", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_046", "scene_id": "scene_02", "sequence_index": 46,
        "formula_tag": "F01",
        "narrative_beat": "Mei's eyes read the board. She sees the error like a hawk sees a stumble. Her face does not change. Her breathing does not change. Only her hand moves — lifting a white stone, placing it at the exposed intersection. CLICK. The position inverts.",
        "source_text": "Mei's eyes read the board. She sees the error the way a hawk sees a stumble. Her face does not change. Her breathing does not change. Only her hand moves — lifting a white stone from the bowl and placing it at the intersection that his mistake exposed. CLICK. The position inverts.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["white_go_stone", "polished_wood_board"],
            "foreground_objects": ["white_stone_being_placed"],
            "midground_detail": "Mei's impassive face, hand placing decisive stone",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "action",
    },
    # --- INTERCUT: LIN'S SHOP #3 ---
    {
        "frame_id": "f_047", "scene_id": "scene_02", "sequence_index": 47,
        "formula_tag": "F01",
        "narrative_beat": "INTERCUT — Lin at the shuttered window. Letter hangs at his side. Other hand presses flat against wooden shutter — fingers spread, pushing as if to reach through to the street. He reads from memory: 'I do not know what my future brings to me or if you will ever meet me. But I cannot wait to have my chance for you to see me.' Forehead drops to wood. Shadow stretches long across floor.",
        "source_text": "LIN: I do not know what my future brings to me or if you will ever meet me. But I cannot wait to have my chance for you to see me. His hand curls against the shutter. His forehead drops to the wood. The lantern behind him throws his shadow long across the floor, reaching toward the door.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": True, "dialogue_ids": ["d_015"], "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_amber", "motivated_source": "lantern_behind_him", "shadow_behavior": "long_shadow_reaching_toward_door"},
            "atmosphere": {},
            "materials_present": ["wooden_shutter", "rice_paper_letter"],
            "foreground_objects": ["hand_pressed_flat_on_shutter"],
            "midground_detail": "Lin profile, forehead on wood, shadow stretching",
            "background_depth": "lantern behind, shadow reaching toward shop door",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character", "placement": "profile_lantern_backlit"},
        "emotional_arc": "peak", "visual_flow_element": "weight",
    },
    # --- BACK TO MEI'S ROOM: Defeat ---
    {
        "frame_id": "f_048", "scene_id": "scene_02", "sequence_index": 48,
        "formula_tag": "F08",
        "narrative_beat": "Min Zhu stares at the board. Every move extends the loss. He sets down his last stone — a soft click. Concession, not attack. The room silent. Incense smoke drifts in lazy spiral. The moth has settled on the lantern rim, wings folded.",
        "source_text": "Min Zhu stares at the board. His hand hovers — but there is nothing to play. He sets down his last stone. It clicks softly. A concession, not an attack. The room is silent. Incense smoke drifts between them in a lazy spiral. The moth has settled on the rim of the lantern, wings folded.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {"particles": "incense_smoke_lazy_spiral", "ambient_motion": "moth_settled_wings_folded"},
            "materials_present": ["go_stones", "incense_smoke", "lantern_rim", "moth"],
            "foreground_objects": ["last_stone_placed"],
            "midground_detail": "Min Zhu staring at board, defeated",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "environment"},
        "emotional_arc": "release", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_049", "scene_id": "scene_02", "sequence_index": 49,
        "formula_tag": "F11",
        "narrative_beat": "Mei slides the coin pouch across mahogany — embroidered fabric rasping against polished wood. It comes to rest before Min Zhu. She bows — forehead to fingertips. Formal. Deep. Giving him his dignity. 'Thank you, Master Zhu. For the game.'",
        "source_text": "Mei slides the coin pouch across the mahogany table. She bows. Forehead to her fingertips. Formal. Deep. MEI: Thank you, Master Zhu. For the game.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": True, "dialogue_ids": ["d_016"], "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["embroidered_coin_pouch", "mahogany_polished_surface"],
            "foreground_objects": ["coin_pouch_sliding_across_table"],
            "midground_detail": "Mei bowing deeply, forehead to fingertips",
        },
        "composition": {"shot": "medium_shot", "angle": "low", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "release", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_050", "scene_id": "scene_02", "sequence_index": 50,
        "formula_tag": "F10",
        "narrative_beat": "Min Zhu looks at the pouch, the board, the woman bowing — her hair wild, loose, dark, nothing like the pinned jewel. He takes the pouch. Stands. Robe swishes. Crosses to door, slides it open, steps through. Door shuts. The room empties of him.",
        "source_text": "Min Zhu looks at the pouch. Looks at the board. Looks at the woman bowing before him — her hair wild around her face now, loose and dark. He takes the pouch. Stands. His robe swishes against the mat. He does not speak. He crosses to the door, slides it open, and steps through. The door slides shut behind him. The room empties of him like water draining.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber"},
            "atmosphere": {},
            "materials_present": ["embroidered_robe", "coin_pouch", "sliding_door"],
            "foreground_objects": [],
            "midground_detail": "Min Zhu departing, door sliding shut",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.8", "movement": "static", "focus": "character"},
        "emotional_arc": "falling", "visual_flow_element": "motion",
    },
    {
        "frame_id": "f_051", "scene_id": "scene_02", "sequence_index": 51,
        "formula_tag": "F01",
        "narrative_beat": "Mei sits alone. Go board shows finished game — white stones threading through black like roots through stone. Cold tea. Burned-through incense. She is motionless for one breath. Two. Three. Then her composure breaks — a shaking exhale. Hands press flat on mahogany. Arms tremble. Shoulders fold. She is free.",
        "source_text": "Mei sits alone. The Go board between her knees shows the finished game — white stones threading through black like roots through stone. The tea has gone cold. The incense has nearly burned through. She is motionless for one breath. Two. Three. Then her composure breaks — not into tears, not into laughter, but into a shaking exhale that empties her lungs completely. Her hands press flat against the mahogany table. Her arms tremble. Her shoulders fold forward. She is free.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "warm_amber_fading", "motivated_source": "lantern_dimming"},
            "atmosphere": {"particles": "last_incense_wisps", "ambient_motion": "stillness_then_trembling"},
            "materials_present": ["mahogany_table", "go_stones_final_position", "cold_tea", "spent_incense"],
            "foreground_objects": ["hands_pressing_flat_on_table"],
            "midground_detail": "Mei alone, composure breaking, shoulders folding",
            "background_depth": "finished go board, cold tea, dead incense",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "slow_push", "focus": "character"},
        "emotional_arc": "release", "visual_flow_element": "weight",
    },
    # --- INTERCUT: LIN'S SHOP #4 (final) ---
    {
        "frame_id": "f_052", "scene_id": "scene_02", "sequence_index": 52,
        "formula_tag": "F04",
        "narrative_beat": "INTERCUT — Lin at table. Letter flat, smoothed. His face changed — softer, younger, open. He reads the final lines, voice breaking: 'I ask that you accept me and treat me like your flowers every day and teach me how you love...' He turns the letter: 'From the terrace over your shop — Mei.' He looks up — through the ceiling — toward the terrace he never noticed. Eyes wet.",
        "source_text": "LIN: I ask that you accept me and treat me like your flowers every day and teach me how you love, know I will give everything I have for that opportunity. From the terrace over your shop — Mei. He looks up. At the ceiling — through it — toward the terrace he has never noticed. His eyes are wet.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": True, "dialogue_ids": ["d_017", "d_018"], "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "flickering", "color_temp": "warm_amber", "motivated_source": "oil_lantern_dipping_recovering"},
            "atmosphere": {"ambient_motion": "lantern_flame_dips_and_recovers"},
            "materials_present": ["rice_paper_letter_smoothed", "oil_lantern", "wood_table"],
            "foreground_objects": ["letter_flat_on_table"],
            "midground_detail": "Lin's face, changed — softer, younger, open, eyes wet",
            "background_depth": "ceiling above, imagined terrace beyond",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "slow_push", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "dialogue",
    },
]

# ═══════════════════════════════════════════════════════════════════
# UPSERT ALL FRAMES
# ═══════════════════════════════════════════════════════════════════

scene_02_frame_ids = []
for i, f in enumerate(frames):
    if i > 0:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
    else:
        f["previous_frame_id"] = "f_023"  # Link to end of scene 1
    if i < len(frames) - 1:
        f["next_frame_id"] = frames[i+1]["frame_id"]

    env_data = f.pop("environment", {})
    comp_data = f.pop("composition", {})
    ea = f.pop("emotional_arc", None)
    vfe = f.pop("visual_flow_element", None)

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

    ea_map = {"rising": EmotionalArc.RISING, "falling": EmotionalArc.FALLING, "peak": EmotionalArc.PEAK, "static": EmotionalArc.STATIC, "release": EmotionalArc.RELEASE}
    ea_enum = ea_map.get(ea) if ea else None

    f["environment"] = frame_env
    f["composition"] = frame_comp
    f["emotional_arc"] = ea_enum
    f["visual_flow_element"] = vfe

    frame_node = FrameNode(**f, provenance=Provenance(source_prose_chunk=f.get("source_text", "")[:200], generated_by="morpheus", confidence=1.0))
    graph.frames[frame_node.frame_id] = frame_node
    if frame_node.frame_id not in graph.frame_order:
        graph.frame_order.append(frame_node.frame_id)
    scene_02_frame_ids.append(frame_node.frame_id)

# Also update f_023 -> f_024 next link
if "f_023" in graph.frames:
    graph.frames["f_023"].next_frame_id = "f_024"

graph.scenes["scene_02"].frame_ids = scene_02_frame_ids
graph.scenes["scene_02"].frame_count = len(scene_02_frame_ids)

print(f"  [OK] Scene 02: {len(scene_02_frame_ids)} frames upserted (f_024 - f_052)")

# ═══════════════════════════════════════════════════════════════════
# CAST FRAME STATES — Scene 2
# ═══════════════════════════════════════════════════════════════════

mei_s2_states = [
    ("f_024", {"frame_role": "background", "posture": "sitting", "emotion": "composed_waiting", "spatial_position": "implied_in_room", "clothing_state": "base", "hair_state": "pinned_with_jade_combs"}),
    ("f_025", {"frame_role": "subject", "posture": "sitting", "emotion": "calm_exterior_masking_adrenaline", "emotion_intensity": 0.7, "spatial_position": "center_frame", "hair_state": "pinned_with_jade_combs", "action": "seated_at_go_board_waiting"}),
    ("f_026", {"frame_role": "background", "posture": "sitting", "emotion": "composed_watching", "spatial_position": "background"}),
    ("f_027", {"frame_role": "background", "posture": "sitting", "spatial_position": "background"}),
    ("f_028", {"frame_role": "subject", "posture": "sitting", "emotion": "composed_presenting_terms", "emotion_intensity": 0.7, "spatial_position": "center_frame", "action": "touching_coin_pouch_sliding_toward_board", "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_029", {"frame_role": "subject", "posture": "sitting", "emotion": "blade_beneath_silk", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "steady_eyes_stating_terms"}),
    ("f_030", {"frame_role": "subject", "posture": "sitting", "emotion": "controlled_calm", "emotion_intensity": 0.6, "spatial_position": "center_right", "action": "hands_in_lap_like_sleeping_birds"}),
    ("f_031", {"frame_role": "partial", "posture": "sitting", "emotion": "faint_amusement", "spatial_position": "foreground_shoulder"}),
    ("f_032", {"frame_role": "subject", "posture": "sitting", "emotion": "quiet_dare", "emotion_intensity": 0.85, "spatial_position": "center_frame", "action": "lifting_chin_one_degree"}),
    ("f_033", {"frame_role": "background", "posture": "sitting", "spatial_position": "background"}),
    ("f_034", {"frame_role": "subject", "posture": "sitting", "emotion": "careful_defensive", "emotion_intensity": 0.6, "spatial_position": "center_right", "action": "placing_defensive_stones", "props_interacted": ["prop_003_go_board"]}),
    ("f_038", {"frame_role": "subject", "posture": "sitting", "emotion": "controlled_desperation", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "hovering_hand_over_stone_bowl_hesitating"}),
    ("f_039", {"frame_role": "background", "posture": "sitting", "emotion": "calculating", "spatial_position": "background"}),
    ("f_040", {"frame_role": "subject", "posture": "standing", "emotion": "calculated_seduction", "emotion_intensity": 0.9, "spatial_position": "moving_behind_min_zhu", "action": "rising_crossing_behind_with_teapot", "props_held": ["prop_006_tea_set"]}),
    ("f_041", {"frame_role": "subject", "posture": "standing", "emotion": "seductive_deliberate", "emotion_intensity": 0.95, "spatial_position": "behind_min_zhu_right_shoulder", "action": "pulling_hair_ribbon_hair_cascading", "hair_state": "loose_cascading", "props_interacted": ["prop_004_hair_ribbon"]}),
    ("f_042", {"frame_role": "subject", "posture": "leaning", "emotion": "seductive_controlled", "emotion_intensity": 0.95, "spatial_position": "leaning_over_min_zhu", "action": "pressing_against_shoulder_pouring_tea_lingering", "hair_state": "loose_cascading", "props_held": ["prop_006_tea_set"]}),
    ("f_044", {"frame_role": "subject", "posture": "standing", "emotion": "fantasy_object", "spatial_position": "center_frame", "hair_state": "loose_cascading"}),
    ("f_045", {"frame_role": "background", "posture": "sitting", "emotion": "watchful", "spatial_position": "across_table", "hair_state": "loose"}),
    ("f_046", {"frame_role": "subject", "posture": "sitting", "emotion": "hawk_precision", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "placing_decisive_white_stone", "hair_state": "loose", "props_interacted": ["prop_003_go_board"]}),
    ("f_048", {"frame_role": "background", "posture": "sitting", "spatial_position": "across_table", "hair_state": "loose"}),
    ("f_049", {"frame_role": "subject", "posture": "kneeling", "emotion": "graceful_in_victory", "emotion_intensity": 0.7, "spatial_position": "center_frame", "action": "sliding_coin_pouch_bowing_deep", "hair_state": "loose_wild", "props_interacted": ["prop_001_coin_pouch"]}),
    ("f_050", {"frame_role": "background", "posture": "kneeling", "emotion": "bowing_still", "spatial_position": "center_frame", "hair_state": "loose_wild"}),
    ("f_051", {"frame_role": "subject", "posture": "sitting", "emotion": "shaking_exhale_overwhelmed_FREE", "emotion_intensity": 1.0, "spatial_position": "center_frame", "action": "hands_flat_on_table_trembling_composure_breaking", "hair_state": "loose_wild", "clothing_state": "base", "props_held": []}),
]

for frame_id, state in mei_s2_states:
    state["cast_id"] = "cast_001_mei"
    state["frame_id"] = frame_id
    state.setdefault("clothing_state", "base")
    state.setdefault("hair_state", "pinned_with_jade_combs")
    key = f"cast_001_mei@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Mei state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Mei: {len(mei_s2_states)} frame states")

# Min Zhu states
minzhu_states = [
    ("f_026", {"frame_role": "subject", "posture": "standing", "emotion": "amused_thrown", "emotion_intensity": 0.6, "spatial_position": "center_frame_doorway", "action": "pausing_at_threshold_eyes_scanning", "props_held": ["prop_007_fan"]}),
    ("f_027", {"frame_role": "subject", "posture": "standing", "emotion": "amused_recovering", "spatial_position": "center_frame", "action": "fan_snapping_shut_speaking", "props_held": ["prop_007_fan"]}),
    ("f_028", {"frame_role": "object", "posture": "standing", "emotion": "intrigued", "spatial_position": "standing_opposite", "props_held": ["prop_007_fan"]}),
    ("f_029", {"frame_role": "object", "posture": "standing", "emotion": "calculating_interest", "spatial_position": "off_frame"}),
    ("f_030", {"frame_role": "subject", "posture": "standing", "emotion": "assessing_searching", "emotion_intensity": 0.7, "spatial_position": "center_left", "action": "studying_mei_searching_for_bluff", "props_held": ["prop_007_fan"]}),
    ("f_031", {"frame_role": "subject", "posture": "sitting", "emotion": "amused_confident", "emotion_intensity": 0.6, "spatial_position": "center_frame", "action": "sitting_heavily_table_shuddering", "props_held": ["prop_007_fan"]}),
    ("f_032", {"frame_role": "subject", "posture": "sitting", "emotion": "testing_probing", "emotion_intensity": 0.7, "spatial_position": "center_frame", "action": "leaning_forward_jade_rings_clicking", "props_held": ["prop_007_fan"]}),
    ("f_033", {"frame_role": "subject", "posture": "sitting", "emotion": "prideful_decisive", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "placing_first_stone_sharp_click", "props_interacted": ["prop_003_go_board"]}),
    ("f_034", {"frame_role": "subject", "posture": "sitting", "emotion": "territorial_authority", "emotion_intensity": 0.7, "spatial_position": "center_left", "action": "playing_strong_claiming_corners"}),
    ("f_038", {"frame_role": "background", "posture": "sitting", "emotion": "confident", "spatial_position": "opposite"}),
    ("f_039", {"frame_role": "subject", "posture": "sitting", "emotion": "satisfied_expansive", "emotion_intensity": 0.7, "spatial_position": "center_frame", "action": "drinking_tea_settling_deeper", "props_interacted": ["prop_006_tea_set"]}),
    ("f_040", {"frame_role": "object", "posture": "sitting", "emotion": "anticipating", "spatial_position": "center_frame"}),
    ("f_041", {"frame_role": "object", "posture": "sitting", "emotion": "flustered_aroused", "emotion_intensity": 0.8, "spatial_position": "center_frame", "facing_direction": "forward_distracted"}),
    ("f_042", {"frame_role": "object", "posture": "sitting", "emotion": "overwhelmed_by_closeness", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "breathing_changes_chest_expanding"}),
    ("f_044", {"frame_role": "referenced", "emotion": "lost_in_fantasy", "spatial_position": "off_frame_fantasizing"}),
    ("f_045", {"frame_role": "subject", "posture": "sitting", "emotion": "snapping_back_horror", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "blinking_looking_at_misplaced_stone"}),
    ("f_046", {"frame_role": "background", "posture": "sitting", "emotion": "alarmed", "spatial_position": "opposite"}),
    ("f_048", {"frame_role": "subject", "posture": "sitting", "emotion": "defeated_stunned", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "setting_down_last_stone_concession"}),
    ("f_049", {"frame_role": "object", "posture": "sitting", "emotion": "humbled_jaw_working", "emotion_intensity": 0.7, "spatial_position": "center_frame"}),
    ("f_050", {"frame_role": "subject", "posture": "standing", "emotion": "humbled_departing", "emotion_intensity": 0.6, "spatial_position": "moving_to_door", "action": "taking_pouch_standing_crossing_to_door_exiting", "props_held": ["prop_001_coin_pouch"]}),
]

for frame_id, state in minzhu_states:
    state["cast_id"] = "cast_003_min_zhu"
    state["frame_id"] = frame_id
    state.setdefault("clothing_state", "base")
    key = f"cast_003_min_zhu@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Min Zhu state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Min Zhu: {len(minzhu_states)} frame states")

# Lin states (intercut scenes)
lin_s2_states = [
    ("f_035", {"frame_role": "subject", "posture": "standing", "emotion": "routine_content", "emotion_intensity": 0.4, "spatial_position": "center_frame", "action": "wiping_soil_from_hands_with_cloth"}),
    ("f_036", {"frame_role": "subject", "posture": "standing", "emotion": "curious_reaching", "emotion_intensity": 0.5, "spatial_position": "center_frame", "action": "reaching_for_letter_unfolding", "props_held": ["prop_002_letter"], "props_interacted": ["prop_002_letter"]}),
    ("f_037", {"frame_role": "subject", "posture": "standing", "emotion": "wonder_stirring", "emotion_intensity": 0.6, "spatial_position": "center_frame", "facing_direction": "downward_at_letter", "action": "reading_aloud_softly_thumb_pressing_paper", "props_held": ["prop_002_letter"]}),
    ("f_043", {"frame_role": "subject", "posture": "standing", "emotion": "drawn_in_moved", "emotion_intensity": 0.75, "spatial_position": "center_frame", "action": "reading_aloud_touching_orchid_petal", "props_held": ["prop_002_letter"], "props_interacted": ["prop_009_orchid"]}),
    ("f_047", {"frame_role": "subject", "posture": "standing", "emotion": "overwhelmed_reaching", "emotion_intensity": 0.9, "spatial_position": "center_frame_at_window", "facing_direction": "profile_toward_shutter", "action": "hand_pressed_flat_on_shutter_forehead_on_wood", "props_held": ["prop_002_letter"]}),
    ("f_052", {"frame_role": "subject", "posture": "sitting", "emotion": "shaken_awed_believing", "emotion_intensity": 0.95, "spatial_position": "center_frame", "facing_direction": "upward_through_ceiling", "action": "reading_final_lines_looking_up_toward_terrace_eyes_wet", "props_held": ["prop_002_letter"]}),
]

for frame_id, state in lin_s2_states:
    state["cast_id"] = "cast_002_lin"
    state["frame_id"] = frame_id
    state.setdefault("clothing_state", "base")
    key = f"cast_002_lin@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Lin state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Lin: {len(lin_s2_states)} frame states")

# ═══════════════════════════════════════════════════════════════════
# DIALOGUE NODES — Scene 2
# ═══════════════════════════════════════════════════════════════════

dialogues = [
    {"dialogue_id": "d_005", "scene_id": "scene_02", "order": 5,
     "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
     "start_frame": "f_027", "end_frame": "f_027", "primary_visual_frame": "f_027",
     "line": "[amused, thrown, recovering quickly | ENV: indoor, medium, normal] I was told to expect an evening with the jewel of Lu Xian. Not a game of strategy.",
     "raw_line": "I was told to expect an evening with the jewel of Lu Xian. Not a game of strategy.",
     "performance_direction": "amused, thrown, recovering quickly",
     "env_tags": "indoor, medium, normal",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},
    {"dialogue_id": "d_006", "scene_id": "scene_02", "order": 6,
     "speaker": "Mei", "cast_id": "cast_001_mei",
     "start_frame": "f_028", "end_frame": "f_028", "primary_visual_frame": "f_028",
     "line": "[composed, presenting terms like a merchant | ENV: indoor, close, normal] A game, Master Zhu. A simple wager. If you win, I am yours — at half what Madame Chou would ask. Your reputation as a man who finds value where others overpay remains intact.",
     "raw_line": "A game, Master Zhu. A simple wager. If you win, I am yours — at half what Madame Chou would ask. Your reputation as a man who finds value where others overpay remains intact.",
     "performance_direction": "composed, presenting terms like a merchant",
     "env_tags": "indoor, close, normal",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},
    {"dialogue_id": "d_007", "scene_id": "scene_02", "order": 7,
     "speaker": "Mei", "cast_id": "cast_001_mei",
     "start_frame": "f_029", "end_frame": "f_029", "primary_visual_frame": "f_029",
     "line": "[quieter, the blade beneath the silk | ENV: indoor, intimate, quiet] If I win, you match my purse. And I buy my own contract.",
     "raw_line": "If I win, you match my purse. And I buy my own contract.",
     "performance_direction": "quieter, the blade beneath the silk",
     "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},
    {"dialogue_id": "d_008", "scene_id": "scene_02", "order": 8,
     "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
     "start_frame": "f_031", "end_frame": "f_031", "primary_visual_frame": "f_031",
     "line": "[testing, a half-smile | ENV: indoor, medium, normal] You play Go?",
     "raw_line": "You play Go?",
     "performance_direction": "testing, a half-smile",
     "env_tags": "indoor, medium, normal",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},
    {"dialogue_id": "d_009", "scene_id": "scene_02", "order": 9,
     "speaker": "Mei", "cast_id": "cast_001_mei",
     "start_frame": "f_031", "end_frame": "f_031", "primary_visual_frame": "f_031",
     "line": "[the faintest curve of her lip | ENV: indoor, close, quiet] Provincially.",
     "raw_line": "Provincially.",
     "performance_direction": "the faintest curve of her lip",
     "env_tags": "indoor, close, quiet",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},
    {"dialogue_id": "d_010", "scene_id": "scene_02", "order": 10,
     "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
     "start_frame": "f_032", "end_frame": "f_032", "primary_visual_frame": "f_032",
     "line": "[leaning forward, jade rings clicking | ENV: indoor, close, normal] What makes you think I would accept a losing proposition?",
     "raw_line": "What makes you think I would accept a losing proposition?",
     "performance_direction": "leaning forward, jade rings clicking",
     "env_tags": "indoor, close, normal",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},
    {"dialogue_id": "d_011", "scene_id": "scene_02", "order": 11,
     "speaker": "Mei", "cast_id": "cast_001_mei",
     "start_frame": "f_032", "end_frame": "f_032", "primary_visual_frame": "f_032",
     "line": "[barely above a whisper, the dare | ENV: indoor, intimate, whisper] Because you never lose.",
     "raw_line": "Because you never lose.",
     "performance_direction": "barely above a whisper, the dare",
     "env_tags": "indoor, intimate, whisper",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},
    {"dialogue_id": "d_012", "scene_id": "scene_02", "order": 12,
     "speaker": "Lin", "cast_id": "cast_002_lin",
     "start_frame": "f_037", "end_frame": "f_037", "primary_visual_frame": "f_037",
     "line": "[reading aloud softly, testing words against silence | ENV: indoor, intimate, quiet] I have seen you every day, and yet I know you have never seen me.",
     "raw_line": "I have seen you every day, and yet I know you have never seen me.",
     "performance_direction": "reading aloud softly, testing words against silence",
     "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},
    {"dialogue_id": "d_013", "scene_id": "scene_02", "order": 13,
     "speaker": "Min Zhu", "cast_id": "cast_003_min_zhu",
     "start_frame": "f_039", "end_frame": "f_039", "primary_visual_frame": "f_039",
     "line": "[expansive, generous with certainty | ENV: indoor, medium, normal] You play well for a woman of your station. But you play to survive. Not to win.",
     "raw_line": "You play well for a woman of your station. But you play to survive. Not to win.",
     "performance_direction": "expansive, generous with certainty",
     "env_tags": "indoor, medium, normal",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},
    {"dialogue_id": "d_014", "scene_id": "scene_02", "order": 14,
     "speaker": "Lin", "cast_id": "cast_002_lin",
     "start_frame": "f_043", "end_frame": "f_043", "primary_visual_frame": "f_043",
     "line": "[reading aloud, voice finding rhythm | ENV: indoor, intimate, quiet] I have watched you love your flowers in every way, and I have come to know my love through you.",
     "raw_line": "I have watched you love your flowers in every way, and I have come to know my love through you.",
     "performance_direction": "reading aloud, voice finding rhythm",
     "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},
    {"dialogue_id": "d_015", "scene_id": "scene_02", "order": 15,
     "speaker": "Lin", "cast_id": "cast_002_lin",
     "start_frame": "f_047", "end_frame": "f_047", "primary_visual_frame": "f_047",
     "line": "[reading from memory, words already inside him | ENV: indoor, medium, quiet] I do not know what my future brings to me or if you will ever meet me. But I cannot wait to have my chance for you to see me.",
     "raw_line": "I do not know what my future brings to me or if you will ever meet me. But I cannot wait to have my chance for you to see me.",
     "performance_direction": "reading from memory, words already inside him",
     "env_tags": "indoor, medium, quiet",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "quiet"},
    {"dialogue_id": "d_016", "scene_id": "scene_02", "order": 16,
     "speaker": "Mei", "cast_id": "cast_001_mei",
     "start_frame": "f_049", "end_frame": "f_049", "primary_visual_frame": "f_049",
     "line": "[barely audible, sincere | ENV: indoor, intimate, whisper] Thank you, Master Zhu. For the game.",
     "raw_line": "Thank you, Master Zhu. For the game.",
     "performance_direction": "barely audible, sincere",
     "env_tags": "indoor, intimate, whisper",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},
    {"dialogue_id": "d_017", "scene_id": "scene_02", "order": 17,
     "speaker": "Lin", "cast_id": "cast_002_lin",
     "start_frame": "f_052", "end_frame": "f_052", "primary_visual_frame": "f_052",
     "line": "[reading last lines, voice breaking at edges | ENV: indoor, intimate, quiet] I ask that you accept me and treat me like your flowers every day and teach me how you love, know I will give everything I have for that opportunity.",
     "raw_line": "I ask that you accept me and treat me like your flowers every day and teach me how you love, know I will give everything I have for that opportunity.",
     "performance_direction": "reading last lines, voice breaking at edges",
     "env_tags": "indoor, intimate, quiet",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "quiet"},
    {"dialogue_id": "d_018", "scene_id": "scene_02", "order": 18,
     "speaker": "Lin", "cast_id": "cast_002_lin",
     "start_frame": "f_052", "end_frame": "f_052", "primary_visual_frame": "f_052",
     "line": "[a whisper | ENV: indoor, intimate, whisper] From the terrace over your shop — Mei.",
     "raw_line": "From the terrace over your shop — Mei.",
     "performance_direction": "a whisper",
     "env_tags": "indoor, intimate, whisper",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},
]

for d in dialogues:
    upsert_node(graph, "dialogue", d, prov(f"Dialogue: {d['speaker']} — \"{d['raw_line'][:60]}\""))

print(f"  [OK] Scene 02: {len(dialogues)} dialogue nodes")

# ═══════════════════════════════════════════════════════════════════
# PROP FRAME STATES — Scene 2
# ═══════════════════════════════════════════════════════════════════

prop_s2_states = [
    # Coin pouch
    ("prop_001_coin_pouch", "f_024", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "beside_go_board", "frame_role": "passive_present"}),
    ("prop_001_coin_pouch", "f_025", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "beside_go_board", "frame_role": "passive_present"}),
    ("prop_001_coin_pouch", "f_028", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "sliding_toward_board", "frame_role": "active_focal"}),
    ("prop_001_coin_pouch", "f_049", {"condition": "intact", "spatial_position": "sliding_across_table", "frame_role": "transferred"}),
    ("prop_001_coin_pouch", "f_050", {"condition": "intact", "holder_cast_id": "cast_003_min_zhu", "spatial_position": "taken_by_min_zhu", "frame_role": "active_held"}),
    # Go board
    ("prop_003_go_board", "f_024", {"condition": "intact", "spatial_position": "on_table_set", "frame_role": "passive_present"}),
    ("prop_003_go_board", "f_033", {"condition": "intact", "spatial_position": "on_table_first_stone", "frame_role": "active_focal"}),
    ("prop_003_go_board", "f_034", {"condition": "intact", "spatial_position": "on_table_filling", "frame_role": "active_focal"}),
    ("prop_003_go_board", "f_038", {"condition": "intact", "spatial_position": "on_table_mei_losing", "frame_role": "active_focal"}),
    ("prop_003_go_board", "f_045", {"condition": "intact", "spatial_position": "on_table_critical_error", "frame_role": "active_focal"}),
    ("prop_003_go_board", "f_048", {"condition": "intact", "spatial_position": "on_table_final_position", "frame_role": "active_focal"}),
    # Letter (in Lin's shop)
    ("prop_002_letter", "f_036", {"condition": "intact", "holder_cast_id": "cast_002_lin", "spatial_position": "unfolding", "frame_role": "active_focal"}),
    ("prop_002_letter", "f_037", {"condition": "intact", "holder_cast_id": "cast_002_lin", "spatial_position": "in_hand_reading", "frame_role": "active_focal"}),
    ("prop_002_letter", "f_043", {"condition": "intact", "holder_cast_id": "cast_002_lin", "spatial_position": "angled_toward_lantern", "frame_role": "active_focal"}),
    ("prop_002_letter", "f_047", {"condition": "intact", "holder_cast_id": "cast_002_lin", "spatial_position": "hanging_at_side", "frame_role": "active_held"}),
    ("prop_002_letter", "f_052", {"condition": "intact", "holder_cast_id": "cast_002_lin", "spatial_position": "flat_on_table_smoothed", "frame_role": "active_focal"}),
    # Fan
    ("prop_007_fan", "f_026", {"condition": "intact", "holder_cast_id": "cast_003_min_zhu", "spatial_position": "in_right_hand", "frame_role": "active_held"}),
    ("prop_007_fan", "f_027", {"condition": "intact", "holder_cast_id": "cast_003_min_zhu", "spatial_position": "snapped_shut", "frame_role": "active_focal"}),
    ("prop_007_fan", "f_044", {"condition": "intact", "holder_cast_id": None, "spatial_position": "forgotten_on_mat", "frame_role": "passive_present"}),
    # Tea set
    ("prop_006_tea_set", "f_024", {"condition": "intact", "spatial_position": "on_wooden_tray", "frame_role": "passive_present"}),
    ("prop_006_tea_set", "f_040", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "in_hands_crossing", "frame_role": "active_held"}),
    ("prop_006_tea_set", "f_042", {"condition": "intact", "holder_cast_id": "cast_001_mei", "spatial_position": "pouring", "frame_role": "active_focal"}),
    # Hair ribbon
    ("prop_004_hair_ribbon", "f_041", {"condition": "removed", "holder_cast_id": None, "spatial_position": "pulled_from_hair_falling", "frame_role": "active_focal"}),
    # Orchid
    ("prop_009_orchid", "f_043", {"condition": "intact", "spatial_position": "on_shelf", "frame_role": "active_focal"}),
]

for prop_id, frame_id, state in prop_s2_states:
    state["prop_id"] = prop_id
    state["frame_id"] = frame_id
    state.setdefault("visibility", "visible")
    key = f"{prop_id}@{frame_id}"
    pfs = PropFrameState(**state, provenance=Provenance(source_prose_chunk=f"Prop {prop_id} at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.prop_frame_states[key] = pfs
    if frame_id in graph.frames:
        graph.frames[frame_id].prop_states.append(pfs)

print(f"  [OK] Scene 02: {len(prop_s2_states)} prop frame states")

graph.seeded_domains["dialogue"] = True
graph.seeded_domains["prop_frame_states"] = True

print("\n=== Scene 02 Complete: 29 frames, cast states, dialogue, prop states ===")
