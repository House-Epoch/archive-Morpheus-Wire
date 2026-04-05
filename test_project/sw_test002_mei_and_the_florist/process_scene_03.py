# Stage C — Process Scene 3: The Door
# Frames f_053 through f_067
# graph, api, schema, and all types/functions are pre-loaded

LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

prov = lambda text, conf=1.0: {"source_prose_chunk": text, "generated_by": "morpheus", "confidence": conf}

# ═══════════════════════════════════════════════════════════════════
# FRAME DEFINITIONS — Scene 3
# ═══════════════════════════════════════════════════════════════════

frames = [
    # --- INT. MEI'S PRIVATE ROOM (brief) ---
    {
        "frame_id": "f_053", "scene_id": "scene_03", "sequence_index": 53,
        "formula_tag": "F10",
        "narrative_beat": "Mei stands suddenly — silk catching air. Go board behind her, stones frozen in final positions. Cold tea. Dead incense. She does not look back. Moves to the door, slides it open. The corridor stretches — dim, silk lanterns in amber and rose.",
        "source_text": "Mei stands. The motion is sudden — silk catching air. The Go board sits behind her, white and black stones frozen in their final positions. The cold tea. The dead incense. She does not look back. She moves to the door. Her hand finds the edge and slides it open. The corridor of Lu Xian stretches before her — long, dim, lined with silk lanterns in amber and rose.",
        "location_id": "loc_004_mei_private_room",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_amber_fading", "motivated_source": "lantern_and_corridor_light"},
            "atmosphere": {"ambient_motion": "silk_catching_air"},
            "materials_present": ["silk_kimono", "go_board", "cold_tea", "dead_incense", "sliding_door"],
            "foreground_objects": ["mei_rising_silk_catching_air"],
            "midground_detail": "abandoned go board, cold tea, dead incense",
            "background_depth": "corridor visible through opened door, silk lanterns amber and rose",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "tracking_follow", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "motion",
    },
    # --- INT. CORRIDOR ---
    {
        "frame_id": "f_054", "scene_id": "scene_03", "sequence_index": 54,
        "formula_tag": "F10",
        "narrative_beat": "Mei runs. Bare feet slap wooden floorboards. Silk lanterns blur past — amber, rose, amber, rose — streaking like fireflies. Loose hair streams behind her. Blue kimono billows. A servant flattens against the wall. A blue streak in a corridor of gold.",
        "source_text": "Mei walks. Then she doesn't walk — she runs. Her bare feet slap the wooden floorboards. Silk lanterns blur past on either side — amber, rose, amber, rose — streaking like fireflies. Her loose hair streams behind her. The blue kimono billows. A servant carrying a tray flattens against the wall as she passes.",
        "location_id": "loc_006_lu_xian_corridor",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "flickering", "color_temp": "amber_and_rose_streaking", "motivated_source": "silk_lanterns_blurring_past", "shadow_behavior": "streaking_shadows"},
            "atmosphere": {"ambient_motion": "lanterns_streaking_servant_dodging"},
            "materials_present": ["wood_floorboards", "silk_lanterns", "silk_kimono"],
            "foreground_objects": ["silk_lanterns_blurring"],
            "midground_detail": "Mei running, hair streaming, kimono billowing",
            "background_depth": "long corridor diminishing, amber and rose lights",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "24mm T2.8", "movement": "tracking_follow_speed", "focus": "character"},
        "emotional_arc": "rising", "visual_flow_element": "motion",
    },
    {
        "frame_id": "f_055", "scene_id": "scene_03", "sequence_index": 55,
        "formula_tag": "F10",
        "narrative_beat": "Front entrance of Lu Xian — heavy wooden door, half-open to the night. Mei pushes through with both hands, palms flat against wood. The door swings wide. Night air hits her face like water.",
        "source_text": "The front entrance. A heavy wooden door, half-open to the night. Mei doesn't slow. She pushes through with both hands, palms flat against the wood, and the door swings wide.",
        "location_id": "loc_000_lu_xian",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_amber_behind_blue_dark_ahead", "motivated_source": "lu_xian_interior_behind_night_ahead"},
            "atmosphere": {"temperature_feel": "cool_night_hitting_face"},
            "materials_present": ["heavy_wood_door", "night_air"],
            "foreground_objects": ["mei_hands_on_door"],
            "midground_detail": "heavy wooden door swinging open",
            "background_depth": "night street revealed beyond",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "push_through", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "motion",
    },
    # --- EXT. STREET ---
    {
        "frame_id": "f_056", "scene_id": "scene_03", "sequence_index": 56,
        "formula_tag": "F07",
        "narrative_beat": "Night street. Pressed-dirt road under canopy of paper lanterns strung on hemp cord. Gold light on dust. Blue darkness above. Last vendors packing carts. A dog trots along the far gutter. Mei steps onto the dirt — cool and gritty under bare soles. She has never stood on this street.",
        "source_text": "Night air. It hits her face like water — cool, wide, endless. The pressed-dirt street stretches before her under a canopy of paper lanterns strung between buildings on hemp cord. Gold light on dust. Blue darkness above. The last vendors are packing their carts. A dog trots along the far gutter. Mei steps onto the dirt. It's cool and gritty under her bare soles. She has never stood on this street.",
        "location_id": "loc_005_street",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "gold_lanterns_on_blue_dark", "motivated_source": "paper_lanterns_strung_overhead", "shadow_behavior": "warm_gold_pools_on_dust"},
            "atmosphere": {"particles": "dust", "weather": "clear", "temperature_feel": "cool_night_air"},
            "materials_present": ["pressed_dirt", "hemp_cord", "paper_lanterns", "wood_carts"],
            "foreground_objects": ["mei_bare_feet_on_dirt"],
            "midground_detail": "paper lanterns strung between buildings, vendors packing",
            "background_depth": "street stretching into blue darkness, dog in gutter",
        },
        "composition": {"shot": "wide", "angle": "eye_level", "lens": "24mm T5.6", "movement": "slow_pan", "focus": "environment"},
        "emotional_arc": "rising", "visual_flow_element": "establishment",
    },
    {
        "frame_id": "f_057", "scene_id": "scene_03", "sequence_index": 57,
        "formula_tag": "F10",
        "narrative_beat": "Mei runs. Bare feet kick up small plumes of dust. Hair flies wild across her face — she doesn't push it back. Blue kimono catches wind, fans behind her like a sail. Passes a vendor who looks up. Passes swinging lanterns in her wake. The wildest and freest she has ever been.",
        "source_text": "She runs. Her feet kick up small plumes of dust. Her hair flies wild across her face and she doesn't push it back. The blue kimono catches the wind and fans behind her like a sail. She passes a vendor who looks up from his cart. Passes a pair of lanterns that swing in her wake.",
        "location_id": "loc_005_street",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "gold_lanterns_on_blue_dark", "motivated_source": "paper_lanterns_overhead"},
            "atmosphere": {"particles": "dust_plumes_from_running", "ambient_motion": "lanterns_swinging_in_wake"},
            "materials_present": ["pressed_dirt", "dust", "silk_kimono_catching_wind"],
            "foreground_objects": ["dust_plumes_from_bare_feet"],
            "midground_detail": "Mei running, hair flying, kimono like a sail",
            "background_depth": "lanterns swinging, vendor looking up",
        },
        "composition": {"shot": "medium_shot", "angle": "low", "lens": "35mm T2.8", "movement": "tracking_parallel", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "motion",
    },
    {
        "frame_id": "f_058", "scene_id": "scene_03", "sequence_index": 58,
        "formula_tag": "F18",
        "narrative_beat": "Lin's flower shop ahead. Twenty steps. Ten. Wooden awning. Closed door. Warm light bleeding through the slats like a pulse. She stops. Chest heaving. Dust settles around bare feet. Hands at sides, fingers curled, trembling.",
        "source_text": "Lin's flower shop. Twenty steps away. Ten. The wooden awning. The closed door. Warm light bleeding through the slats like a pulse. She stops. Her chest heaves. Dust settles around her bare feet. Her hands hang at her sides, fingers curled and trembling.",
        "location_id": "loc_005_street",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_gold_through_slats", "motivated_source": "lin_shop_lantern_through_door_slats", "shadow_behavior": "warm_light_striped_through_slats"},
            "atmosphere": {"particles": "settling_dust"},
            "materials_present": ["wooden_awning", "door_slats", "pressed_dirt"],
            "foreground_objects": ["mei_standing_chest_heaving"],
            "midground_detail": "dust settling around bare feet",
            "background_depth": "Lin's shop door, warm light bleeding through slats",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "slow_push", "focus": "character", "rule": "cinematic_emphasis"},
        "emotional_arc": "peak", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_059", "scene_id": "scene_03", "sequence_index": 59,
        "formula_tag": "F08",
        "narrative_beat": "Her hand rises toward the door. Fingers trembling, knuckles an inch from the surface. The space between her fist and the wood holds everything — months of watching, the letter, the game, the ribbon left behind, freedom minutes old.",
        "source_text": "Her hand rises. She holds it before the wood — fingers trembling, knuckles an inch from the surface. The space between her fist and the door holds everything: the months of watching, the letter, the game, the pouch, the ribbon left on the floor, the freedom that is minutes old and already spent.",
        "location_id": "loc_005_street",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_gold_through_slats"},
            "atmosphere": {},
            "materials_present": ["weathered_wood_door", "skin"],
            "foreground_objects": ["trembling_fist_an_inch_from_door"],
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "static", "focus": "prop", "placement": "hand_and_door_center_frame"},
        "emotional_arc": "peak", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_060", "scene_id": "scene_03", "sequence_index": 60,
        "formula_tag": "F08",
        "narrative_beat": "She knocks. Two beats. Knuckles against weathered wood. The sound carries into the quiet street. A lantern above the door sways in a breath of wind.",
        "source_text": "She knocks. Two beats. Her knuckles against weathered wood. The sound carries into the quiet street. A lantern above the door sways in a breath of wind.",
        "location_id": "loc_005_street",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "ambient", "quality": "soft", "color_temp": "gold_lantern_overhead"},
            "atmosphere": {"ambient_motion": "lantern_swaying_in_wind"},
            "materials_present": ["weathered_wood", "paper_lantern"],
            "foreground_objects": ["knuckles_on_wood"],
            "midground_detail": "lantern above door swaying",
        },
        "composition": {"shot": "close_up", "angle": "slight_low", "lens": "85mm T1.8", "movement": "static", "focus": "prop"},
        "emotional_arc": "peak", "visual_flow_element": "action",
    },
    # --- INT. LIN'S SHOP ---
    {
        "frame_id": "f_061", "scene_id": "scene_03", "sequence_index": 61,
        "formula_tag": "F11",
        "narrative_beat": "Lin's hand on the iron latch. He slides it — the mechanism clunks, old iron, well-used. He pulls the door toward him. Light spills outward — warm, amber, lantern-gold — flooding through the widening gap onto dirt street, bare feet, dusty blue kimono hem.",
        "source_text": "Lin's hand on the iron latch. He slides it. The mechanism clunks — old iron, well-used. He pulls the door toward him. Light spills outward — warm, amber, lantern-gold. It floods through the widening gap and pours onto the dirt street, onto the bare feet, onto the dusty hem of a blue kimono.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_amber_lantern_gold", "motivated_source": "shop_interior_lantern", "shadow_behavior": "light_spilling_outward_through_widening_gap"},
            "atmosphere": {},
            "materials_present": ["iron_latch", "wood_door", "lantern_light"],
            "foreground_objects": ["lin_hand_on_latch"],
            "midground_detail": "door opening, light spilling outward",
            "background_depth": "street beyond, bare feet, dusty kimono hem in spilled light",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "prop"},
        "emotional_arc": "peak", "visual_flow_element": "action",
    },
    {
        "frame_id": "f_062", "scene_id": "scene_03", "sequence_index": 62,
        "formula_tag": "F07",
        "narrative_beat": "Lin stands in the doorway. Behind him: orchids on every shelf — white, green, violet — ceramic pots catching glow. Jasmine cuttings in glass jars. Lantern flame stretching toward the open door, reaching. The letter pressed against his chest, over his heart.",
        "source_text": "Lin stands in the doorway. Behind him, the shop: orchids on every shelf, white and green and violet, ceramic pots catching the glow. Jasmine cuttings in glass jars on the work table. The lantern flame stretches toward the open door, reaching. The letter is pressed against his chest. His hand holds it there — over his heart, folded and creased from reading.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_amber_gold", "motivated_source": "oil_lantern_stretching_toward_door"},
            "atmosphere": {},
            "materials_present": ["ceramic_pots", "orchids", "glass_jars", "jasmine", "rice_paper_letter"],
            "foreground_objects": ["lin_in_doorway_backlit"],
            "midground_detail": "orchids on shelves, jasmine cuttings, lantern reaching",
            "background_depth": "deep shop interior, warm amber glow",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "35mm T2.8", "movement": "static", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "establishment",
    },
    {
        "frame_id": "f_063", "scene_id": "scene_03", "sequence_index": 63,
        "formula_tag": "F01",
        "narrative_beat": "Mei in the street. Barefoot. Hair wild across her face — blown by night breeze, tangled, loose. Blue kimono dusty at hem, silk creased from running. Chest heaving. Eyes bright and wet and alive.",
        "source_text": "Mei stands in the street. Barefoot. Hair wild across her face — blown by the night breeze, tangled, loose, nothing like the pinned jewel of Lu Xian. Her blue kimono is dusty at the hem, the silk creased from running. Her chest still heaves. Her eyes are bright and wet and absolutely alive.",
        "location_id": "loc_005_street",
        "is_dialogue": False, "continuity_chain": False,
        "environment": {
            "lighting": {"direction": "side_left", "quality": "soft", "color_temp": "warm_gold_from_shop_blue_from_street", "motivated_source": "shop_light_from_left_street_lanterns_from_behind"},
            "atmosphere": {"ambient_motion": "night_breeze_on_hair"},
            "materials_present": ["pressed_dirt", "dusty_silk", "night_air"],
            "foreground_objects": [],
            "midground_detail": "Mei standing, chest heaving, eyes bright",
            "background_depth": "paper lanterns of street behind her",
        },
        "composition": {"shot": "medium_close_up", "angle": "eye_level", "lens": "75mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_064", "scene_id": "scene_03", "sequence_index": 64,
        "formula_tag": "F18",
        "narrative_beat": "LOW angle — looking up at both of them in the doorframe. Lin backlit by lantern and orchids. Mei lit by paper lanterns of the street behind her. Two pools of light meeting at a threshold. She looks up at him. He looks down at her. His eyes move from her face to the letter and back. Understanding arrives like a slow tide.",
        "source_text": "The camera is LOW — angled up at both of them in the doorframe. Lin backlit by his lantern and orchids. Mei lit by the paper lanterns of the street behind her. Two pools of light meeting at a threshold. She looks up at him. He looks down at her. His eyes move — from her face to the letter in his hand, and back. Understanding arrives like a slow tide.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "split", "quality": "soft", "color_temp": "warm_gold_from_shop_and_warm_gold_from_street", "motivated_source": "dual_light_shop_lantern_and_street_lanterns", "shadow_behavior": "two_light_sources_meeting_at_threshold"},
            "atmosphere": {},
            "materials_present": ["doorframe", "orchids_behind", "paper_lanterns_behind"],
            "foreground_objects": [],
            "midground_detail": "two figures in doorframe, dual-lit from opposing light sources",
            "background_depth": "orchids and shop behind Lin, night street and lanterns behind Mei",
        },
        "composition": {"shot": "medium_two_shot", "angle": "low", "lens": "35mm T2.8", "movement": "static", "focus": "character", "rule": "threshold_composition_dual_worlds"},
        "emotional_arc": "peak", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_065", "scene_id": "scene_03", "sequence_index": 65,
        "formula_tag": "F01",
        "narrative_beat": "Mei smiles. Not the courtesan's art — not calculated. This smile starts in her chest and breaks across her face like morning. Lopsided. Trembling. Terrified and radiant and entirely hers.",
        "source_text": "Mei smiles. Not the smile she was trained to give — not the courtesan's art, not the calculated curve. This smile starts in her chest and breaks across her face like morning. Lopsided. Trembling. Terrified and radiant and entirely hers.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "split", "quality": "soft", "color_temp": "warm_dual_gold", "motivated_source": "shop_and_street_lanterns"},
            "atmosphere": {},
            "materials_present": [],
            "foreground_objects": [],
            "midground_detail": "Mei's face breaking into real smile, trembling and radiant",
        },
        "composition": {"shot": "close_up", "angle": "eye_level", "lens": "85mm T1.8", "movement": "static", "focus": "character"},
        "emotional_arc": "peak", "visual_flow_element": "weight",
    },
    {
        "frame_id": "f_066", "scene_id": "scene_03", "sequence_index": 66,
        "formula_tag": "F02",
        "narrative_beat": "Lin's hand lifts from the doorframe — soil-stained, gentle. Same fingers that bound the wilting stem. Reaches toward her. Not grabbing. Offering. He steps aside — a small motion, a door within a door. She steps in. Bare foot crosses the threshold — dirt to stone, street to shelter. The door closes. Latch drops.",
        "source_text": "His hand reaches toward her. Not grabbing. Offering. He steps aside. His body turns — a small motion, a door within a door opening. She steps in. Her bare foot crosses the threshold — dirt to stone, street to shelter, distance to arrival. The door closes. Lin's hand on the edge, guiding it shut. The latch drops.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_amber_gold", "motivated_source": "shop_interior"},
            "atmosphere": {},
            "materials_present": ["doorframe", "stone_threshold", "iron_latch", "skin"],
            "foreground_objects": ["lin_hand_offering", "mei_bare_foot_crossing_threshold"],
            "midground_detail": "two figures at threshold, Lin stepping aside, Mei entering",
            "background_depth": "shop interior warm with orchids",
        },
        "composition": {"shot": "medium_shot", "angle": "eye_level", "lens": "50mm T2.0", "movement": "static", "focus": "character"},
        "emotional_arc": "release", "visual_flow_element": "action",
    },
    # --- FINAL FRAME ---
    {
        "frame_id": "f_067", "scene_id": "scene_03", "sequence_index": 67,
        "formula_tag": "F07",
        "narrative_beat": "FINAL FRAME. Exterior of Lin's flower shop. Door closed. Warm light pulses through the slats — golden, breathing, alive. Street quiet. Paper lanterns sway in breeze carrying jasmine. On the stone threshold, where door meets street: a single orchid petal — white, fallen, curled at edges — glowing in light leaking beneath the door. HOLD. Silence. Warmth.",
        "source_text": "The shop from outside. Door closed. Warm light pulses through the slats — golden, breathing, alive. The street is quiet. The paper lanterns sway in a breeze that carries jasmine from somewhere inside. On the stone threshold, where the door meets the street, a single orchid petal rests — white, fallen from its stem, curled slightly at the edges. It glows faintly in the light that leaks beneath the door. The camera holds. The lanterns sway. The petal does not move. Silence. Warmth. The light behind the door.",
        "location_id": "loc_003_lin_shop",
        "is_dialogue": False, "continuity_chain": True,
        "environment": {
            "lighting": {"direction": "back", "quality": "soft", "color_temp": "warm_golden_pulsing", "motivated_source": "shop_lantern_through_closed_slats", "shadow_behavior": "golden_light_leaking_beneath_door"},
            "atmosphere": {"particles": "jasmine_scent_carried_on_breeze", "ambient_motion": "lanterns_swaying_light_pulsing"},
            "materials_present": ["stone_threshold", "wood_door_slats", "orchid_petal", "paper_lanterns"],
            "foreground_objects": ["single_white_orchid_petal_on_stone_threshold"],
            "midground_detail": "closed shop door, warm light through slats",
            "background_depth": "quiet night street, paper lanterns swaying",
        },
        "composition": {"shot": "wide", "angle": "low", "lens": "35mm T4.0", "movement": "static", "focus": "environment", "rule": "final_frame_stillness_hold"},
        "emotional_arc": "release", "visual_flow_element": "establishment",
    },
]

# ═══════════════════════════════════════════════════════════════════
# UPSERT ALL FRAMES
# ═══════════════════════════════════════════════════════════════════

scene_03_frame_ids = []
for i, f in enumerate(frames):
    if i > 0:
        f["previous_frame_id"] = frames[i-1]["frame_id"]
    else:
        f["previous_frame_id"] = "f_052"  # Link to end of scene 2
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
    scene_03_frame_ids.append(frame_node.frame_id)

# Link f_052 -> f_053
if "f_052" in graph.frames:
    graph.frames["f_052"].next_frame_id = "f_053"

graph.scenes["scene_03"].frame_ids = scene_03_frame_ids
graph.scenes["scene_03"].frame_count = len(scene_03_frame_ids)

print(f"  [OK] Scene 03: {len(scene_03_frame_ids)} frames upserted (f_053 - f_067)")

# ═══════════════════════════════════════════════════════════════════
# CAST FRAME STATES — Scene 3
# ═══════════════════════════════════════════════════════════════════

mei_s3_states = [
    ("f_053", {"frame_role": "subject", "posture": "standing", "emotion": "sudden_momentum_freedom", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "standing_suddenly_moving_to_door", "hair_state": "loose_wild", "clothing_state": "base"}),
    ("f_054", {"frame_role": "subject", "posture": "running", "emotion": "wild_freedom", "emotion_intensity": 1.0, "spatial_position": "center_frame", "action": "running_bare_feet_on_floorboards", "hair_state": "streaming_behind_wild", "clothing_state": "base"}),
    ("f_055", {"frame_role": "subject", "posture": "running", "emotion": "desperate_liberation", "emotion_intensity": 1.0, "spatial_position": "center_frame", "action": "pushing_through_entrance_door", "hair_state": "wild", "clothing_state": "base"}),
    ("f_056", {"frame_role": "subject", "posture": "standing", "emotion": "awe_first_step_on_street", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "stepping_onto_dirt_first_time", "hair_state": "wild", "clothing_state": "base"}),
    ("f_057", {"frame_role": "subject", "posture": "running", "emotion": "ecstatic_free", "emotion_intensity": 1.0, "spatial_position": "center_frame_moving", "action": "running_hair_flying_kimono_catching_wind", "hair_state": "flying_wild_across_face", "clothing_state": "dusty_at_hem"}),
    ("f_058", {"frame_role": "subject", "posture": "standing", "emotion": "breathless_trembling", "emotion_intensity": 0.95, "spatial_position": "center_frame", "action": "stopping_chest_heaving_hands_trembling", "hair_state": "wild", "clothing_state": "dusty_creased"}),
    ("f_059", {"frame_role": "subject", "posture": "standing", "emotion": "terrified_hope", "emotion_intensity": 0.95, "spatial_position": "center_frame", "action": "raising_fist_toward_door_trembling", "hair_state": "wild"}),
    ("f_060", {"frame_role": "subject", "posture": "standing", "emotion": "committed_terrified", "emotion_intensity": 0.9, "spatial_position": "center_frame", "action": "knocking_two_beats"}),
    ("f_061", {"frame_role": "partial", "posture": "standing", "emotion": "waiting", "spatial_position": "beyond_door_partially_visible", "action": "standing_in_spilled_light"}),
    ("f_062", {"frame_role": "referenced", "spatial_position": "off_frame_outside_door"}),
    ("f_063", {"frame_role": "subject", "posture": "standing", "emotion": "bright_wet_alive", "emotion_intensity": 1.0, "spatial_position": "center_frame", "action": "standing_chest_heaving_eyes_bright", "hair_state": "wild_across_face_blown_by_breeze", "clothing_state": "dusty_creased"}),
    ("f_064", {"frame_role": "subject", "posture": "standing", "emotion": "open_vulnerable_hopeful", "emotion_intensity": 1.0, "spatial_position": "right_of_frame_in_doorway", "facing_direction": "upward_at_lin", "action": "looking_up_at_lin"}),
    ("f_065", {"frame_role": "subject", "posture": "standing", "emotion": "terrified_radiant_real_smile", "emotion_intensity": 1.0, "spatial_position": "center_frame", "action": "smiling_real_not_performed_lopsided_trembling", "hair_state": "wild"}),
    ("f_066", {"frame_role": "subject", "posture": "walking", "emotion": "arriving_home", "emotion_intensity": 0.95, "spatial_position": "crossing_threshold", "action": "stepping_in_bare_foot_dirt_to_stone"}),
    ("f_067", {"frame_role": "referenced", "spatial_position": "inside_shop_behind_closed_door"}),
]

for frame_id, state in mei_s3_states:
    state["cast_id"] = "cast_001_mei"
    state["frame_id"] = frame_id
    state.setdefault("clothing_state", "dusty_creased")
    state.setdefault("hair_state", "wild")
    key = f"cast_001_mei@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Mei state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Mei: {len(mei_s3_states)} frame states")

lin_s3_states = [
    ("f_061", {"frame_role": "subject", "posture": "standing", "emotion": "anticipation_trembling", "emotion_intensity": 0.8, "spatial_position": "center_frame", "action": "sliding_latch_pulling_door_open", "props_held": ["prop_002_letter"]}),
    ("f_062", {"frame_role": "subject", "posture": "standing", "emotion": "open_wondering", "emotion_intensity": 0.85, "spatial_position": "center_frame_doorway", "facing_direction": "outward", "action": "standing_in_doorway_letter_at_chest", "props_held": ["prop_002_letter"]}),
    ("f_063", {"frame_role": "referenced", "spatial_position": "off_frame_in_doorway"}),
    ("f_064", {"frame_role": "subject", "posture": "standing", "emotion": "understanding_arriving_slow_tide", "emotion_intensity": 0.95, "spatial_position": "left_of_frame_in_doorway", "facing_direction": "downward_at_mei", "action": "eyes_moving_face_to_letter_to_face_recognition", "props_held": ["prop_002_letter"]}),
    ("f_065", {"frame_role": "referenced", "spatial_position": "off_frame"}),
    ("f_066", {"frame_role": "subject", "posture": "standing", "emotion": "tender_certain", "emotion_intensity": 0.9, "spatial_position": "doorway_stepping_aside", "action": "hand_reaching_then_stepping_aside_guiding_door_shut", "props_held": ["prop_002_letter"]}),
    ("f_067", {"frame_role": "referenced", "spatial_position": "inside_shop_behind_closed_door"}),
]

for frame_id, state in lin_s3_states:
    state["cast_id"] = "cast_002_lin"
    state["frame_id"] = frame_id
    state.setdefault("clothing_state", "base")
    key = f"cast_002_lin@{frame_id}"
    cfs = CastFrameState(**state, provenance=Provenance(source_prose_chunk=f"Lin state at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.cast_frame_states[key] = cfs
    if frame_id in graph.frames:
        graph.frames[frame_id].cast_states.append(cfs)

print(f"  [OK] Lin: {len(lin_s3_states)} frame states")

# ═══════════════════════════════════════════════════════════════════
# PROP FRAME STATES — Scene 3
# ═══════════════════════════════════════════════════════════════════

prop_s3_states = [
    # Go board (left behind)
    ("prop_003_go_board", "f_053", {"condition": "intact", "spatial_position": "on_table_final_position", "frame_role": "passive_present", "visibility": "visible"}),
    # Letter
    ("prop_002_letter", "f_061", {"condition": "creased_from_reading", "holder_cast_id": "cast_002_lin", "spatial_position": "in_hand", "frame_role": "active_held", "visibility": "visible"}),
    ("prop_002_letter", "f_062", {"condition": "creased_from_reading", "holder_cast_id": "cast_002_lin", "spatial_position": "pressed_against_chest_over_heart", "frame_role": "active_focal", "visibility": "visible"}),
    ("prop_002_letter", "f_064", {"condition": "creased_from_reading", "holder_cast_id": "cast_002_lin", "spatial_position": "in_hand_between_them", "frame_role": "active_held", "visibility": "visible"}),
    # Orchid petal (final image)
    ("prop_009_orchid", "f_062", {"condition": "intact", "spatial_position": "on_shelves_behind_lin", "frame_role": "passive_present", "visibility": "visible"}),
    ("prop_009_orchid", "f_067", {"condition": "single_petal_fallen", "spatial_position": "on_stone_threshold", "frame_role": "active_focal", "visibility": "visible", "condition_detail": "Single white orchid petal, fallen from stem, curled at edges, glowing in light leaking beneath door"}),
    # Oil lantern
    ("prop_008_oil_lantern", "f_058", {"condition": "lit", "spatial_position": "inside_shop_light_through_slats", "frame_role": "passive_present", "visibility": "partially_hidden"}),
    ("prop_008_oil_lantern", "f_061", {"condition": "lit", "spatial_position": "inside_shop", "frame_role": "passive_present", "visibility": "visible"}),
    ("prop_008_oil_lantern", "f_067", {"condition": "lit", "spatial_position": "inside_shop_pulsing_through_slats", "frame_role": "passive_present", "visibility": "partially_hidden"}),
]

for prop_id, frame_id, state in prop_s3_states:
    state["prop_id"] = prop_id
    state["frame_id"] = frame_id
    state.setdefault("visibility", "visible")
    key = f"{prop_id}@{frame_id}"
    pfs = PropFrameState(**state, provenance=Provenance(source_prose_chunk=f"Prop {prop_id} at {frame_id}", generated_by="morpheus", confidence=1.0))
    graph.prop_frame_states[key] = pfs
    if frame_id in graph.frames:
        graph.frames[frame_id].prop_states.append(pfs)

print(f"  [OK] Scene 03: {len(prop_s3_states)} prop frame states")

# ═══════════════════════════════════════════════════════════════════
# MARK ALL DOMAINS SEEDED
# ═══════════════════════════════════════════════════════════════════

graph.seeded_domains["frames"] = True
graph.seeded_domains["cast_frame_states"] = True
graph.seeded_domains["prop_frame_states"] = True
graph.seeded_domains["frame_environments"] = True
graph.seeded_domains["frame_compositions"] = True
graph.seeded_domains["dialogue"] = True
graph.seeded_domains["edges_continuity"] = True
graph.seeded_domains["location_frame_states"] = True

print("\n=== Scene 03 Complete: 15 frames, cast states, prop states ===")
print("=== ALL SCENES PROCESSED ===")
