# Stage C: Process Scene 1 — Love in Motion
# Frames f_001 through f_022
# graph, api, schema, store, and all types/functions are pre-loaded

from datetime import datetime, timezone
now = datetime.now(timezone.utc).isoformat()

prov = lambda text, conf=1.0: Provenance(
    source_prose_chunk=text,
    generated_by="morpheus",
    confidence=conf,
    created_at=now,
)

LightingDirection = schema.LightingDirection
LightingQuality = schema.LightingQuality

# ═══════════════════════════════════════════════════════════════════════════════
# HELPER: Build FrameEnvironment
# ═══════════════════════════════════════════════════════════════════════════════

def build_env(lighting_dir, lighting_qual, color_temp, source, shadow,
              particles=None, weather=None, ambient=None, temp_feel=None,
              materials=None, fg=None, mg=None, bg=None):
    return FrameEnvironment(
        lighting=FrameLighting(
            direction=LightingDirection(lighting_dir) if lighting_dir else None,
            quality=LightingQuality(lighting_qual) if lighting_qual else None,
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

# ═══════════════════════════════════════════════════════════════════════════════
# HELPER: Build FrameComposition
# ═══════════════════════════════════════════════════════════════════════════════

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
# SCENE 1 FRAMES — "Love in Motion"
# 22 frames: f_001 through f_022
# ═══════════════════════════════════════════════════════════════════════════════

scene_id = "scene_01"
frames_data = []

# --- SNOW WHITE DRIVE-IN EXTERIOR (f_001) ---

frames_data.append({
    "frame_id": "f_001", "sequence_index": 1, "formula_tag": "F07",
    "narrative_beat": "Blazing afternoon sun pours across the parking lot of Snow White Drive-In. Red-and-white picnic tables crowd the patio. Families lean over paper-lined trays, kids chase each other between benches, milkshakes sweat in the heat. Americana in full bloom.",
    "source_text": "Sunlight pours across the parking lot of Snow White Drive-In. Red-and-white picnic tables crowd the patio. Families lean over paper-lined trays, kids chase each other between benches, milkshakes sweat in the heat.",
    "location_id": "loc_001_snow_white_ext",
    "suggested_duration": 6,
    "action_summary": "Sunlight floods the bustling Snow White Drive-In patio — families eating, kids chasing, milkshakes sweating in the heat",
    "emotional_arc": "rising", "visual_flow_element": "establishment",
    "env": build_env("top", "harsh", "warm_golden", "afternoon_sun", "sharp_picnic_table_shadows",
                     temp_feel="hot",
                     materials=["painted wood picnic tables", "paper tray liners", "concrete patio", "neon tubing"],
                     fg=["red-and-white picnic tables", "paper-lined trays"], mg="families eating, kids running", bg="Snow White Drive-In facade with neon sign"),
    "comp": build_comp("F07", {"shot": "wide_establishing", "movement": "slow_pan_right"}),
})

# --- SERVER THROUGH THE RESTAURANT (f_002) ---

frames_data.append({
    "frame_id": "f_002", "sequence_index": 2, "formula_tag": "F09",
    "narrative_beat": "A Server finishes scribbling an order at an outdoor table, tucks the pad in her apron. She turns for the entrance. Camera follows in one continuous motion — through the screen door, past the register, into the back-of-house corridor where the ticket rail is already thick with slips. She pins the order up and the rail swings.",
    "source_text": "A SERVER finishes scribbling an order at an outdoor table, tucks the pad in her apron. She turns for the entrance. The camera follows her in one continuous motion — through the screen door, past the register, into the back-of-house corridor where the ticket rail is already thick with slips. She pins the order up and the rail swings.",
    "location_id": "loc_002_snow_white_kitchen",
    "suggested_duration": 10,
    "action_summary": "Camera follows server in one continuous take from patio through screen door, past register, into kitchen corridor — she pins the order on the rail and it swings",
    "emotional_arc": "rising", "visual_flow_element": "motion",
    "env": build_env("side_right", "diffused", "warm_to_fluorescent", "sunlight_transitioning_to_overhead_fluorescents", "shifting_from_natural_to_hard_overhead",
                     temp_feel="hot_rising",
                     materials=["screen door mesh", "laminate counter", "metal ticket rail", "paper order slips"],
                     fg=["server's hand pinning order"], mg="ticket rail thick with fluttering slips", bg="back-of-house corridor, stainless steel"),
    "comp": build_comp("F09", {"shot": "medium_tracking_oner", "movement": "continuous_tracking", "lens": "28mm T2.8"}),
})

# --- DREW ON THE GRILL (f_003) ---

frames_data.append({
    "frame_id": "f_003", "sequence_index": 3, "formula_tag": "F01",
    "narrative_beat": "Smoke curls off the flat-top grill in lazy ropes. Overhead fluorescents turn it blue. Grease pops. Fryer baskets rattle. Tickets flutter on the rail like paper birds. Drew stands at the center — sweatband dark with effort, apron streaked from hours of battle. He works the flat-top like a machine, spatula in each hand, patties sizzling in tight rows.",
    "source_text": "Smoke curls off the flat-top grill in lazy ropes. The overhead fluorescents turn it blue. Grease pops. Fryer baskets rattle. Tickets flutter on the rail like paper birds. DREW stands at the center of it — sweatband dark with effort, apron streaked from hours of battle. He works the flat-top like a machine, spatula in each hand, patties sizzling in tight rows.",
    "location_id": "loc_002_snow_white_kitchen",
    "suggested_duration": 8,
    "action_summary": "Drew commands the flat-top grill amid blue smoke and popping grease — sweatband dark, apron streaked, dual spatulas working patties in tight rows",
    "emotional_arc": "rising", "visual_flow_element": "establishment",
    "env": build_env("top", "harsh", "cool_fluorescent_blue", "overhead_fluorescents_through_grill_smoke", "hard_overhead_with_smoke_diffusion",
                     particles="grill_smoke_blue_lazy_ropes", ambient="grease_popping_fryer_rattling", temp_feel="hot",
                     materials=["stainless steel flat-top grill", "cast iron", "chrome spatulas", "paper tickets", "metal fryer baskets"],
                     fg=["Drew's hands with dual spatulas", "sizzling patties"], mg="flat-top grill with smoke, ticket rail with fluttering slips", bg="commercial kitchen, fryer baskets"),
    "comp": build_comp("F01", {"shot": "medium_shot", "movement": "static", "lens": "50mm T2.0"}),
})

# --- DREW: "Seven smash burgers!" (f_004) ---

frames_data.append({
    "frame_id": "f_004", "sequence_index": 4, "formula_tag": "F06",
    "narrative_beat": "Drew shouts over the chaos, voice cutting through steam and clatter. He slaps cheese on each patty in rapid succession — slap, slap, slap — the cheese curling at edges before it even lands. He lines up buns with his free hand, slides the loaded tray toward the window.",
    "source_text": "DREW (shouting over the chaos — WIDE, tracking right): Seven smash burgers! Coming in hot! He slaps cheese on each patty in rapid succession — slap, slap, slap — the cheese curling at the edges before it even lands. He lines up buns with his free hand, slides the loaded tray toward the window.",
    "location_id": "loc_002_snow_white_kitchen",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Drew shouts his burger call, slaps cheese on patties in rapid succession, lines up buns, and slides the loaded tray toward the window",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("top", "harsh", "cool_fluorescent_blue", "overhead_fluorescents", "hard_overhead_on_steel",
                     particles="cheese_steam_rising", ambient="grease_sizzle_clatter", temp_feel="hot",
                     materials=["cheese slices", "burger buns", "metal tray", "stainless steel window ledge"],
                     fg=["Drew's hands slapping cheese", "curling cheese edges"], mg="loaded tray sliding toward window", bg="kitchen pass-through window"),
    "comp": build_comp("F06", {"shot": "wide", "movement": "tracking_right", "lens": "35mm T2.8"}),
})

# --- DREW: "Order up! Boom!" + fist bump (f_005) ---

frames_data.append({
    "frame_id": "f_005", "sequence_index": 5, "formula_tag": "F04",
    "narrative_beat": "Drew triumphant, fist raised in victory. His fist finds the Shift Supervisor's waiting knuckles. The bump is precise, practiced.",
    "source_text": "DREW (triumphant, fist raised — MS, static): Order up! Boom! I'm killing it bro! His fist finds the SHIFT SUPERVISOR's waiting knuckles. The bump is precise, practiced.",
    "location_id": "loc_002_snow_white_kitchen",
    "is_dialogue": True,
    "suggested_duration": 5,
    "action_summary": "Drew raises his fist in triumph shouting 'Order up!' and connects with the Shift Supervisor's waiting knuckles in a precise, practiced fist bump",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("top", "harsh", "cool_fluorescent_blue", "overhead_fluorescents", "hard_overhead",
                     particles="residual_grill_smoke", temp_feel="hot",
                     materials=["stainless steel counter", "skin on skin (fist bump)"],
                     fg=["fist bump connecting"], mg="Drew pumping fist", bg="kitchen ticket rail"),
    "comp": build_comp("F04", {"shot": "medium_shot", "movement": "static"}),
})

# --- SHIFT SUPERVISOR: directions + "Fries coming in hot" (f_006) ---

frames_data.append({
    "frame_id": "f_006", "sequence_index": 6, "formula_tag": "F05",
    "narrative_beat": "Shift Supervisor nods approval, moves past Drew. Dumps a fresh basket of fries into a metal bowl — golden steam rises. Grabs a ticket, reads it without breaking stride. Calls over his shoulder for five more cheesed-up smashers.",
    "source_text": "SHIFT SUPERVISOR (nodding, moving past him — OTS from Drew's side, tracking): I can see that. Nice pace, Drew. Keep it moving. The Supervisor dumps a fresh basket of fries into a metal bowl. Golden steam rises. He grabs a ticket, reads it without breaking stride. SHIFT SUPERVISOR (CONT'D) (calling over his shoulder — MS, handheld): Fries coming in hot. Give me five more cheesed-up smashers. Let's roll.",
    "location_id": "loc_002_snow_white_kitchen",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Shift Supervisor nods praise, dumps fries into a metal bowl with golden steam rising, grabs a ticket mid-stride, and calls for five more smashers",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("top", "harsh", "cool_fluorescent_blue", "overhead_fluorescents", "hard_overhead_on_stainless",
                     particles="golden_fry_steam", ambient="fryer_basket_rattle", temp_feel="hot",
                     materials=["metal fryer basket", "metal bowl", "golden fries", "paper ticket"],
                     fg=["fries tumbling into metal bowl", "golden steam"], mg="Supervisor reading ticket mid-stride", bg="kitchen line, grill in background"),
    "comp": build_comp("F05", {"movement": "tracking", "lens": "50mm T2.0"}),
})

# --- DREW: "Ten-four, Captain!" + HULK SMASH (f_007) ---

frames_data.append({
    "frame_id": "f_007", "sequence_index": 7, "formula_tag": "F18",
    "narrative_beat": "Drew salutes. Music ramps up. He yanks open the meat drawer — cold air visible for half a second — grabs five balled patties in one hand, slams them down on the grill with satisfying sizzles one after another. Smashes them flat with the press, leaning his whole body into each one. The grill screams. Arms wide: HULK SMASH!!!",
    "source_text": "DREW (saluting — CU, static): Ten-four, Captain! LET'S GO!!! Drew yanks open the meat drawer — the cold air visible for half a second — grabs five balled patties in one hand, and slams them down on the grill with satisfying sizzles, one after another. He smashes them flat with the press, leaning his whole body into each one. The grill screams. DREW (CONT'D) (roaring, arms wide — WIDE, slow push-in): HULK SMASH!!!",
    "location_id": "loc_002_snow_white_kitchen",
    "is_dialogue": True,
    "suggested_duration": 12,
    "action_summary": "Drew salutes, yanks open meat drawer with visible cold air, slams five patties onto the screaming grill, smashes them flat with full body weight, and roars HULK SMASH with arms wide",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("top", "harsh", "cool_fluorescent_blue", "overhead_fluorescents_and_grill_fire", "hard_overhead_with_steam_eruption",
                     particles="cold_drawer_mist_then_grill_steam_explosion", ambient="sizzle_crescendo_grill_screaming", temp_feel="hot",
                     materials=["cold metal drawer", "raw meat patties", "cast iron grill press", "flat-top grill surface"],
                     fg=["Drew's fist gripping patties", "grill press smashing"], mg="patties sizzling on flat-top, steam erupting", bg="kitchen in full chaos"),
    "comp": build_comp("F18", {"shot": "close_up_to_wide", "movement": "slow_push_in", "lens": "35mm T2.0"}),
})

# --- SHIFT SUPERVISOR: "Man's on a mission!" (f_008) ---

frames_data.append({
    "frame_id": "f_008", "sequence_index": 8, "formula_tag": "F04",
    "narrative_beat": "Shift Supervisor watches Drew's display, grinning wide, shaking his head in amused disbelief. The kitchen energy is electric.",
    "source_text": "SHIFT SUPERVISOR (grinning, shaking his head — CU, static): Man's on a mission tonight!",
    "location_id": "loc_002_snow_white_kitchen",
    "is_dialogue": True,
    "suggested_duration": 4,
    "action_summary": "Shift Supervisor grins wide and shakes his head at Drew's intensity, declaring him a man on a mission",
    "emotional_arc": "peak", "visual_flow_element": "reaction",
    "env": build_env("top", "harsh", "cool_fluorescent_blue", "overhead_fluorescents", "hard_overhead",
                     particles="grill_smoke_haze", temp_feel="hot",
                     materials=["stainless steel surfaces", "kitchen uniform fabric"],
                     fg=["Supervisor's grinning face"], mg="kitchen activity blur", bg="Drew at grill in background"),
    "comp": build_comp("F04", {"shot": "close_up", "movement": "static"}),
})

# --- BALLET STUDIO: MOLLY AT THE BARRE (f_009) ---

frames_data.append({
    "frame_id": "f_009", "sequence_index": 9, "formula_tag": "F07",
    "narrative_beat": "Hard cut to grace. Sunlight floods through floor-to-ceiling windows. Hardwood gleams. Brass barre runs the length of mirrored wall like a horizon. Molly moves through pliés alongside a line of dancers. Soft melodic piano carries the rhythm — each note precise, unhurried.",
    "source_text": "Sunlight floods through floor-to-ceiling windows. Hardwood gleams. The barre runs the length of the mirrored wall like a brass horizon. MOLLY moves through pliés at the barre alongside a line of dancers. A soft, melodic piano score carries the rhythm — each note precise, unhurried.",
    "location_id": "loc_004_ballet_studio",
    "suggested_duration": 8,
    "action_summary": "Sunlit ballet studio — Molly moves through pliés at the barre alongside dancers, soft piano carrying the rhythm through gleaming hardwood and mirrored walls",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("side_right", "soft", "warm_golden_daylight", "sunlight_through_floor_to_ceiling_windows", "long_soft_shadows_on_hardwood",
                     particles="dust_motes_in_sunbeams", temp_feel="warm",
                     materials=["hardwood floor", "brass barre", "mirror glass", "cotton leotards", "satin ballet shoes"],
                     fg=["Molly's hands on brass barre", "ballet shoes on hardwood"], mg="line of dancers in pliés", bg="floor-to-ceiling windows flooding sunlight, mirrored wall"),
    "comp": build_comp("F07", {"shot": "wide_establishing", "movement": "slow_dolly_right"}),
})

# --- MOLLY CENTER FLOOR: Pirouettes (f_010) ---

frames_data.append({
    "frame_id": "f_010", "sequence_index": 10, "formula_tag": "F10",
    "narrative_beat": "Class flows from barre to center floor. Molly follows, body finding each transition a half-beat behind the others but with a fullness that is entirely her own. Pirouettes across the floor — arms sweep wide. Movements lack technical perfection but are filled with heart. Every gesture reaching.",
    "source_text": "The class flows from barre work to the center floor — and Molly follows, her body finding each transition a half-beat behind the others but with a fullness that is entirely her own. Pirouettes across the floor. Molly's arms sweep wide. Her movements may lack the technical perfection of the dancers beside her, but they're filled with heart — every gesture reaching.",
    "location_id": "loc_004_ballet_studio",
    "suggested_duration": 10,
    "action_summary": "Molly transitions from barre to center floor, pirouettes with arms sweeping wide — a half-beat behind but filled with heart, every gesture reaching",
    "emotional_arc": "rising", "visual_flow_element": "motion",
    "env": build_env("side_right", "soft", "warm_golden_daylight", "sunlight_through_windows", "dancer_shadows_on_hardwood",
                     temp_feel="warm",
                     materials=["hardwood floor", "cotton leotard", "pointe shoes"],
                     fg=["Molly's sweeping arms"], mg="other dancers in motion", bg="mirrored wall reflecting pirouettes, sunlit windows"),
    "comp": build_comp("F10", {"shot": "medium_to_wide", "movement": "tracking_left", "lens": "50mm T2.0"}),
})

# --- MOLLY ON POINTE: Pride (f_011) ---

frames_data.append({
    "frame_id": "f_011", "sequence_index": 11, "formula_tag": "F18",
    "narrative_beat": "Instructor offers quiet encouragement with a nod. Molly rises on pointe with surprising elegance, arms lifted, chin high. She beams. The pride is incandescent. Camera lingers on her silhouette twirling before the mirror — form framed in warm light, spinning and spinning. A young woman fully alive in her own beauty and strength.",
    "source_text": "The instructor offers quiet encouragement with a nod. Molly rises on pointe with surprising elegance, arms lifted, chin high. She beams. The pride is incandescent. The camera lingers on her silhouette twirling before the mirror — her form framed in warm light, spinning and spinning, a young woman fully alive in her own beauty and strength.",
    "location_id": "loc_004_ballet_studio",
    "suggested_duration": 10,
    "action_summary": "Molly rises on pointe with arms lifted and chin high, beaming with incandescent pride — her silhouette spins before the mirror, framed in warm light, fully alive",
    "emotional_arc": "peak", "visual_flow_element": "weight",
    "env": build_env("back", "soft", "warm_golden_backlight", "sunlight_behind_silhouette", "rim_light_silhouette_on_mirror",
                     temp_feel="warm",
                     materials=["hardwood floor", "pointe shoes", "mirror glass", "cotton leotard"],
                     fg=["Molly's silhouette on pointe"], mg="twirling reflection in mirror", bg="warm golden light flooding through windows"),
    "comp": build_comp("F18", {"shot": "medium_to_silhouette_wide", "movement": "slow_push_lingering", "lens": "85mm T1.8"}),
})

# --- SNOW WHITE CLOSING: Neon sign dies (f_012) ---

frames_data.append({
    "frame_id": "f_012", "sequence_index": 12, "formula_tag": "F17",
    "narrative_beat": "Time passage. The neon sign flickers once and goes dark. Parking lot empty. Napkins tumble across the pavement in a night breeze. The day's energy has drained away.",
    "source_text": "The neon sign flickers once and goes dark. The parking lot is empty. Napkins tumble across the pavement in a night breeze.",
    "location_id": "loc_001_snow_white_ext",
    "suggested_duration": 5,
    "action_summary": "The Snow White neon sign flickers and dies — empty parking lot, napkins tumbling in the night breeze",
    "emotional_arc": "falling", "visual_flow_element": "establishment",
    "env": build_env("ambient", "soft", "cool_blue_night_with_dying_neon", "neon_sign_flickering_to_dark", "neon_glow_fading_to_moonlight",
                     ambient="night_breeze_napkins_tumbling", weather="clear_night", temp_feel="cool",
                     materials=["neon tubing going dark", "concrete pavement", "paper napkins", "metal sign frame"],
                     fg=["neon sign flickering"], mg="empty parking lot", bg="night sky over drive-in"),
    "comp": build_comp("F17", {"shot": "wide", "movement": "static"}),
})

# --- ARCADE: Drew at claw machine (f_013) ---

frames_data.append({
    "frame_id": "f_013", "sequence_index": 13, "formula_tag": "F01",
    "narrative_beat": "Dim light from vintage arcade cabinets paints the walls in shifting color. Claw machine hums in the corner, glass case glowing. Drew stands before it — vest off, fanny pack strapped across waist. Fingers work the joystick with surgical precision. The claw descends, grips, lifts. A capsule drops. Drew snatches it, cracks it open — a bouncy ball. Tosses it over his shoulder without looking.",
    "source_text": "Dim light from vintage arcade cabinets paints the walls in shifting color. A toy capsule claw machine hums in the corner, its glass case glowing. Drew stands before it — vest off, fanny pack strapped across his waist. His fingers work the joystick with surgical precision, eyes laser-focused through the glass. The claw descends. Grips. Lifts. A capsule drops into the chute. Drew snatches it, cracks it open. A bouncy ball.",
    "location_id": "loc_003_snow_white_arcade",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Drew works the arcade claw machine with surgical precision in shifting colored light — claw descends, grips, lifts — he cracks open the capsule to find a bouncy ball and tosses it over his shoulder",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("ambient", "soft", "shifting_arcade_colors", "vintage_arcade_cabinet_screens_and_claw_machine_glow", "multicolored_shifting_on_walls",
                     ambient="arcade_hum_electronic_bleeps", temp_feel="cool",
                     materials=["glass claw machine case", "plastic capsules", "metal joystick", "painted arcade cabinet wood", "worn carpet"],
                     fg=["Drew's fingers on joystick", "claw descending"], mg="claw machine glowing, capsule dropping into chute", bg="vintage arcade cabinets shifting color on walls"),
    "comp": build_comp("F01", {"shot": "medium_shot", "movement": "static", "lens": "50mm T2.0"}),
})

# --- DREW: "Still not it" + Shift Manager locking up (f_014) ---

frames_data.append({
    "frame_id": "f_014", "sequence_index": 14, "formula_tag": "F06",
    "narrative_beat": "Drew tosses the bouncy ball into the dark arcade. Places the empty capsule on a small pile of empties at his feet. The Shift Manager appears in the doorway, keys jangling, calling he's locking up in five. Drew doesn't turn from the machine — feeds quarters from his fanny pack.",
    "source_text": "DREW (tossing it over his shoulder without looking — MS, static): Still not it. Come on. Come on... The ball bounces away into the dark arcade. Drew places the empty capsule on a small pile of empties already gathered at his feet. The SHIFT MANAGER appears in the doorway, keys jangling. SHIFT MANAGER (calling across the room — WIDE, static): I'm locking up in 5. See you next week. DREW (not turning from the machine — CU on hands feeding quarters): Ten-four, Captain!",
    "location_id": "loc_003_snow_white_arcade",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Drew mutters encouragement, tosses bouncy ball, adds empty capsule to pile at his feet — Shift Manager announces lockup, Drew keeps feeding quarters without turning",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "soft", "shifting_arcade_colors", "arcade_cabinets_and_claw_glow", "shifting_colored_light_on_walls",
                     ambient="keys_jangling_machine_hum", temp_feel="cool",
                     materials=["plastic capsules (empty pile)", "metal quarters", "nylon fanny pack", "glass claw case"],
                     fg=["Drew's hands feeding quarters", "pile of empty capsules"], mg="claw machine glowing", bg="Shift Manager silhouette in doorway, keys jangling"),
    "comp": build_comp("F06", {"shot": "wide_to_close_up_hands", "movement": "static"}),
})

# --- DREW WINS THE RING (f_015) ---

frames_data.append({
    "frame_id": "f_015", "sequence_index": 15, "formula_tag": "F11",
    "narrative_beat": "The claw descends one more time. Rises with a capsule that catches the light differently. Drew cracks it open. A cheap plastic diamond ring sits in his palm. His face transforms — mouth open, eyes wide, grin breaking across his whole face. He stares at it like it's the Hope Diamond. He holds the ring up to the arcade light, turning it. Then carefully, reverently, places it in his fanny pack and zips it shut, patting the pouch twice.",
    "source_text": "This time it rises with a capsule that catches the light differently. Drew cracks it open. A cheap plastic diamond ring sits in his palm. His face transforms — mouth open, eyes wide, a grin breaking across his whole face. He stares at it like it's the Hope Diamond. DREW (CONT'D) (breathless, then exploding — ECU on ring in palm, then CU on face): Whoohooo!!! I got it. I GOT IT! He holds the ring up to the arcade light, turning it. Then carefully — reverently — he places it in his fanny pack and zips it shut, patting the pouch twice.",
    "location_id": "loc_003_snow_white_arcade",
    "is_dialogue": True,
    "suggested_duration": 12,
    "action_summary": "The claw rises with the prize — Drew cracks the capsule to reveal a plastic diamond ring, face transforming in pure joy, holds it to the light, then reverently zips it into his fanny pack with two pats",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("under", "soft", "shifting_arcade_colors_with_ring_sparkle", "claw_machine_glow_catching_plastic_diamond", "ring_catching_multicolored_light",
                     ambient="arcade_hum", temp_feel="cool",
                     materials=["clear plastic diamond ring", "chrome-painted band", "plastic capsule", "nylon fanny pack zipper"],
                     fg=["plastic ring in palm catching light", "Drew's transformed face"], mg="claw machine interior glow", bg="dark arcade fading to background"),
    "comp": build_comp("F11", {"shot": "ecu_ring_to_cu_face", "movement": "push_in", "lens": "100mm T2.0 to 85mm T1.8"}),
})

# --- THE WHITE ROOM: Molly at work (f_016) ---

frames_data.append({
    "frame_id": "f_016", "sequence_index": 16, "formula_tag": "F07",
    "narrative_beat": "Soft light through frosted windows. Glass cases of jewelry catch and scatter it. Wedding dresses hang in rows like a forest of white and ivory. Bell over the door jingles as Customers enter. Molly stands behind the front desk, humming softly as she sorts jewelry boxes. She looks up with warmth that fills the room.",
    "source_text": "Soft light through frosted windows. Glass cases of jewelry catch and scatter it. Wedding dresses hang in rows like a forest of white and ivory. A bell over the door jingles as CUSTOMERS enter. Molly stands behind the front desk, humming softly as she sorts jewelry boxes. She looks up with a warmth that fills the room.",
    "location_id": "loc_005_white_room",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "The White Room wedding shop glows with soft frosted light — Molly sorts jewelry boxes at the front desk, humming, then greets entering customers with genuine warmth",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("ambient", "soft", "warm_frosted_diffuse", "frosted_windows_diffusing_daylight", "soft_scattered_from_glass_jewelry_cases",
                     temp_feel="comfortable",
                     materials=["frosted glass windows", "glass jewelry cases", "white satin dresses", "ivory lace", "wood front desk", "jewelry boxes"],
                     fg=["Molly's hands sorting jewelry boxes"], mg="rows of wedding dresses like white forest", bg="frosted windows scattering soft light, door with bell"),
    "comp": build_comp("F07", {"shot": "wide_to_medium", "movement": "slow_dolly_in"}),
})

# --- DREW ARRIVES ON BIKE (f_017) ---

frames_data.append({
    "frame_id": "f_017", "sequence_index": 17, "formula_tag": "F10",
    "narrative_beat": "Exterior. Drew rolls up on his bike, slightly breathless. Wild bouquet of flowers — clearly hand-picked, stems uneven, a riot of color — sticks out from his grip on the handlebars. He leans the bike against the wall, steadies the bouquet. Hesitates at the glass door, peeking through. His breath fogs the glass.",
    "source_text": "Drew rolls up on his bike, slightly breathless. A wild bouquet of flowers — clearly hand-picked, stems uneven, a riot of color — sticks out from his grip on the handlebars. He leans the bike against the wall, steadies the bouquet. Hesitates at the glass door, peeking through. His breath fogs the glass.",
    "location_id": "loc_005_white_room",
    "suggested_duration": 8,
    "action_summary": "Drew arrives breathless on his bike with a wild hand-picked bouquet, leans the bike against the wall, and hesitates at the glass door — his breath fogging the glass as he peeks in",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("top", "harsh", "warm_golden_afternoon", "afternoon_sun", "sharp_shadows_on_sidewalk",
                     temp_feel="warm",
                     materials=["metal bike frame", "glass door", "wildflower stems", "brick wall"],
                     fg=["wild bouquet gripped in hand", "breath fogging glass"], mg="Drew leaning bike against wall", bg="The White Room storefront, frosted glass door"),
    "comp": build_comp("F10", {"shot": "medium_wide_to_medium", "movement": "tracking_to_static", "lens": "50mm T2.0"}),
})

# --- MOLLY PIROUETTING IN MIRROR / DREW WATCHING (f_018) ---

frames_data.append({
    "frame_id": "f_018", "sequence_index": 18, "formula_tag": "F02",
    "narrative_beat": "Interior. Molly spins slowly in front of a large mirror — tiny pirouettes, reflection multiplied in angled glass. Delicate and light, completely lost in her own daydream. One hand trails through the air. Drew stands in the doorway watching her, captivated. His grin grows — unconscious, wide, helpless. She finishes a spin, pauses, studies her reflection. Then her eyes catch movement in the mirror behind her. Drew. Standing there. Flowers clutched to his chest.",
    "source_text": "Molly is spinning slowly in front of a large mirror — tiny pirouettes, her reflection multiplied in the angled glass. Delicate and light, completely lost in her own daydream. One hand trails through the air. Drew stands in the doorway. He watches her, captivated. His grin grows — unconscious, wide, helpless. She finishes a spin and pauses, studying her reflection. Then her eyes catch movement in the mirror behind her. Drew. Standing there. Flowers clutched to his chest.",
    "location_id": "loc_005_white_room",
    "is_dialogue": True,
    "suggested_duration": 12,
    "action_summary": "Molly pirouettes dreamily before the mirror while Drew watches captivated from the doorway — she catches his reflection in the glass, flowers clutched to his chest",
    "emotional_arc": "rising", "visual_flow_element": "weight",
    "env": build_env("ambient", "soft", "warm_frosted_diffuse", "frosted_windows_and_mirror_reflections", "soft_multiple_reflections_in_angled_mirrors",
                     temp_feel="comfortable",
                     materials=["large mirror glass", "angled mirror panels", "white dress fabric surrounding", "wildflower bouquet"],
                     fg=["Molly's trailing hand", "her reflection multiplied"], mg="Drew in doorway with flowers at chest", bg="rows of white wedding dresses"),
    "comp": build_comp("F02", {"shot": "medium_two_shot_via_mirror", "movement": "slow_drift", "lens": "50mm T2.0"}),
})

# --- "Drew! You scared me!" + "You look like an Angel" (f_019) ---

frames_data.append({
    "frame_id": "f_019", "sequence_index": 19, "formula_tag": "F04",
    "narrative_beat": "Molly gasps, spinning to face him. Drew grins apologetically, steps closer. Tells her she looks like an Angel. Molly's expression softens instantly — shoulders drop, chin dips. Drew straightens, lifts the bouquet with both hands, executes a tiny formal bow. For you my lady.",
    "source_text": "MOLLY (gasping, spinning to face him — CU, handheld): Drew! You scared me! DREW (apologetic grin, stepping closer — MS, push-in): Sorry I couldn't help it. You look like an Angel. Drew straightens his back, lifts the bouquet with both hands, and executes a tiny formal bow. DREW (CONT'D) (presenting flowers, earnest — 2-SHOT, static): For you my lady.",
    "location_id": "loc_005_white_room",
    "is_dialogue": True,
    "suggested_duration": 12,
    "action_summary": "Molly gasps and spins — Drew steps closer calling her an angel, her expression softens, then he straightens for a tiny formal bow presenting the wild bouquet",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "soft", "warm_frosted_diffuse", "frosted_windows", "soft_diffused_on_faces",
                     temp_feel="comfortable",
                     materials=["wildflower bouquet", "mirror glass", "white dresses background"],
                     fg=["Molly's surprised face", "Drew's apologetic grin"], mg="bouquet presented with formal bow", bg="wedding dresses and soft light"),
    "comp": build_comp("F04", {"shot": "cu_to_two_shot", "movement": "handheld_to_static", "lens": "85mm T1.8"}),
})

# --- MOLLY: flowers + "You're not too bad lookin'" (f_020) ---

frames_data.append({
    "frame_id": "f_020", "sequence_index": 20, "formula_tag": "F02",
    "narrative_beat": "Molly takes the flowers. Buries her face in them, inhaling. Colors press against her cheeks. Emerges from the bouquet, eyes shining — 'Oh Drew, they're perfect!' Drew steps closer, voice dropping to reverence: 'Just like you.' Molly giggles — a burst she can't contain. Covers her mouth, drops her hand, lets the joy show. Teases him: not too bad lookin' yourself.",
    "source_text": "Molly takes the flowers. She buries her face in them, inhaling. Colors press against her cheeks. MOLLY (emerging from the bouquet, eyes shining — CU, static): Oh Drew...they're perfect! DREW (stepping closer, voice dropping to reverence — CU, slow push-in): Just like you Molly. The most perfect girl in the whole wide world. Molly giggles — a burst she can't contain. She covers her mouth, then drops her hand, letting the joy show. MOLLY (teasing, looking him up and down — MS, static): You're not too bad lookin' yourself you know.",
    "location_id": "loc_005_white_room",
    "is_dialogue": True,
    "suggested_duration": 15,
    "action_summary": "Molly buries her face in the flowers, emerges shining, they exchange words of adoration — she giggles uncontrollably and teases him back",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "soft", "warm_frosted_golden", "frosted_windows_warming", "soft_glow_on_faces",
                     temp_feel="comfortable",
                     materials=["wildflower petals", "skin (blushing cheeks)", "flower stems"],
                     fg=["Molly's face in flowers", "wildflower colors on cheeks"], mg="Drew stepping closer", bg="white dress forest soft-focused"),
    "comp": build_comp("F02", {"shot": "alternating_close_ups_to_two_shot", "movement": "slow_push_in", "lens": "85mm T1.8"}),
})

# --- THE PROPOSAL (f_021) ---

frames_data.append({
    "frame_id": "f_021", "sequence_index": 21, "formula_tag": "F18",
    "narrative_beat": "Drew fidgets. Fingers find his fanny pack zipper, run along it, let go. Weight shifts foot to foot. Voice catches — 'I won you something really special.' Molly leans in. Drew takes a deep breath, eyes close then open with total clarity. 'Here goes nothing...' Fingers fumble at zipper — it catches, he tugs, it opens. Pulls out the plastic capsule. Without ceremony, without hesitation — drops to one knee on the wedding shop floor. Molly's hand goes to her mouth. Eyes go wide. She realizes.",
    "source_text": "Drew fidgets. His fingers find his fanny pack zipper, run along it, let go. His weight shifts from foot to foot. DREW (nervous, voice catching — CU, static): I...ah...won you something really special Molly. MOLLY (leaning in — CU, push-in): What is it Drew? DREW (to himself, then to her — ECU, static): Here goes nothing... His fingers fumble at the fanny pack zipper. It catches. He tugs. It opens. He pulls out a plastic capsule. And then — without ceremony, without hesitation — he drops to one knee on the wedding shop floor. Molly's hand goes to her mouth. Her eyes go wide. She realizes what's happening.",
    "location_id": "loc_005_white_room",
    "is_dialogue": True,
    "suggested_duration": 20,
    "action_summary": "Drew nervously fidgets with his fanny pack, voice catching as he announces a surprise — fumbles the zipper, pulls out the capsule, and drops to one knee on the wedding shop floor as Molly's hand flies to her mouth",
    "emotional_arc": "peak", "visual_flow_element": "weight",
    "env": build_env("ambient", "soft", "warm_golden_ethereal", "frosted_windows_and_jewelry_case_light", "soft_dreamlike_on_faces",
                     temp_feel="comfortable",
                     materials=["nylon fanny pack", "plastic zipper", "plastic capsule", "shop floor", "jewelry case glass"],
                     fg=["Drew's fumbling fingers on zipper", "capsule emerging"], mg="Drew dropping to one knee", bg="wedding dresses surrounding like witnesses"),
    "comp": build_comp("F18", {"shot": "cu_intercuts_to_low_angle", "movement": "slow_push_in", "lens": "85mm T1.8"}),
})

# --- "Will you marry me forever?" + "Of course, you dummy!" (f_022) ---

frames_data.append({
    "frame_id": "f_022", "sequence_index": 22, "formula_tag": "F18",
    "narrative_beat": "Drew looks up at her from one knee, voice shaking with sincerity: 'Molly, I love you, and I wanna have babies with you and live happily ever after. Will you marry me forever?' He pops open the capsule. The cheap plastic diamond catches the shop light — held up like a priceless gem. His hand trembles. His grin doesn't. Molly's eyes fill. Lips press together. Then break open: 'Of course, you dummy!' She glows like the sun. Drew takes her hand — gentle, careful — slides the ring onto her finger. They embrace. She wraps arms around his neck. He lifts her half an inch. They share a kiss. Molly raises her left foot behind her. Staff and customers burst into applause. They hide in each other. Two kids in love, in a wedding shop, in their own little world.",
    "source_text": "DREW (CONT'D) (looking up at her, voice shaking with sincerity — LOW angle, slow push-in): Molly, I love you, and I wanna have babies with you and live happily ever after. Will you... Marry me forever? He pops open the capsule. The cheap plastic diamond ring catches the shop light — and he holds it up like it's a priceless gem. His hand trembles. His grin doesn't. MOLLY (tearing up, voice cracking with joy — CU, static): Of course, you dummy! Drew takes her hand — gentle, careful — and slides the ring onto her finger. They embrace. She wraps her arms around his neck. He lifts her half an inch off the ground. They share a kiss. Molly raises her left foot off the ground behind her. Staff and customers burst into applause.",
    "location_id": "loc_005_white_room",
    "is_dialogue": True,
    "suggested_duration": 25,
    "action_summary": "Drew proposes from one knee with trembling hands and unshakeable grin — Molly tearfully accepts, he slides the ring on, they embrace and kiss as staff and customers burst into applause",
    "emotional_arc": "peak", "visual_flow_element": "climax",
    "env": build_env("ambient", "soft", "warm_golden_radiant", "frosted_windows_and_jewelry_case_light_and_plastic_ring_sparkle", "warm_halo_around_couple",
                     temp_feel="warm",
                     materials=["plastic diamond ring", "capsule halves", "shop floor", "white dress fabric", "skin (tears on cheeks)"],
                     fg=["ring catching light in trembling hand", "Molly's tear-filled eyes"], mg="Drew on one knee looking up, then embrace", bg="staff applauding, wedding dresses as backdrop, Sales Lady hand on heart"),
    "comp": build_comp("F18", {"shot": "low_angle_to_two_shot_to_wide", "movement": "slow_push_in_to_pull_back", "lens": "85mm T1.8 to 35mm T2.8"}),
})

# ═══════════════════════════════════════════════════════════════════════════════
# PROCESS FRAMES: Link, create FrameNodes, register in graph
# ═══════════════════════════════════════════════════════════════════════════════

for i, f in enumerate(frames_data):
    if i > 0:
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

print(f"Scene 1: {len(frames_data)} frames upserted")

# ═══════════════════════════════════════════════════════════════════════════════
# CAST FRAME STATES
# ═══════════════════════════════════════════════════════════════════════════════

# --- Drew states (f_003 through f_022) ---

drew_states = [
    ("f_003", {"frame_role": "subject", "posture": "standing", "emotion": "focused_exhilaration", "emotion_intensity": 0.8,
               "spatial_position": "center_frame", "facing_direction": "toward_grill", "eye_direction": "at_grill_surface",
               "action": "works_flat_top_with_dual_spatulas_patties_sizzling",
               "clothing_state": "work_kitchen",
               "props_interacted": ["prop_grill_spatulas"]}),
    ("f_004", {"frame_role": "subject", "posture": "standing", "emotion": "kinetic_joy", "emotion_intensity": 0.85,
               "action": "shouts_order_slaps_cheese_lines_buns_slides_tray",
               "spatial_position": "center_frame", "facing_direction": "toward_window",
               "props_interacted": ["prop_grill_spatulas", "prop_cheese_buns_tray"]}),
    ("f_005", {"frame_role": "subject", "posture": "standing", "emotion": "triumphant_pride", "emotion_intensity": 0.9,
               "action": "raises_fist_connects_bump_with_supervisor",
               "spatial_position": "center_frame", "facing_direction": "toward_supervisor",
               "eye_direction": "at_supervisor"}),
    ("f_006", {"frame_role": "background", "posture": "standing", "emotion": "energized_ready", "emotion_intensity": 0.8,
               "action": "listens_to_supervisor_orders", "spatial_position": "background_at_grill"}),
    ("f_007", {"frame_role": "subject", "posture": "standing", "emotion": "explosive_power_joy", "emotion_intensity": 1.0,
               "action": "salutes_yanks_drawer_slams_patties_smashes_with_press_roars_hulk_smash_arms_wide",
               "spatial_position": "center_frame", "facing_direction": "toward_grill_then_camera",
               "props_interacted": ["prop_meat_drawer", "prop_grill_press"]}),
    ("f_008", {"frame_role": "background", "posture": "standing", "emotion": "peak_energy", "emotion_intensity": 0.9,
               "action": "working_grill_in_background", "spatial_position": "background"}),
    ("f_013", {"frame_role": "subject", "posture": "standing", "emotion": "focused_determination", "emotion_intensity": 0.7,
               "spatial_position": "center_frame", "facing_direction": "toward_claw_machine", "eye_direction": "through_glass",
               "action": "works_claw_machine_joystick_surgical_precision_cracks_capsule",
               "clothing_state": "casual_post_shift",
               "props_held": ["prop_008_plastic_capsule"],
               "props_interacted": ["prop_002_fanny_pack", "prop_claw_machine"]}),
    ("f_014", {"frame_role": "subject", "posture": "standing", "emotion": "stubborn_persistence", "emotion_intensity": 0.75,
               "action": "tosses_bouncy_ball_feeds_quarters_from_fanny_pack_ignores_manager",
               "spatial_position": "center_frame", "facing_direction": "toward_claw_machine",
               "props_interacted": ["prop_002_fanny_pack", "prop_claw_machine"]}),
    ("f_015", {"frame_role": "subject", "posture": "standing", "emotion": "disbelief_to_explosive_joy", "emotion_intensity": 1.0,
               "action": "cracks_capsule_sees_ring_face_transforms_holds_ring_to_light_zips_into_fanny_pack_pats_twice",
               "spatial_position": "center_frame", "facing_direction": "toward_camera",
               "eye_direction": "at_ring_in_palm",
               "props_held": ["prop_001_plastic_ring", "prop_008_plastic_capsule"],
               "props_interacted": ["prop_001_plastic_ring", "prop_002_fanny_pack", "prop_008_plastic_capsule"]}),
    ("f_017", {"frame_role": "subject", "posture": "standing", "emotion": "nervous_anticipation", "emotion_intensity": 0.8,
               "action": "rolls_up_on_bike_leans_it_steadies_bouquet_hesitates_at_door_breath_fogs_glass",
               "spatial_position": "foreground",
               "facing_direction": "toward_door", "eye_direction": "peeking_through_glass",
               "clothing_state": "casual_post_shift",
               "props_held": ["prop_003_bouquet"],
               "props_interacted": ["prop_004_drews_bike", "prop_003_bouquet"]}),
    ("f_018", {"frame_role": "subject", "posture": "standing", "emotion": "captivated_helpless_grin", "emotion_intensity": 0.85,
               "action": "stands_in_doorway_watching_molly_spin_grin_growing",
               "spatial_position": "doorway_background", "facing_direction": "toward_molly",
               "eye_direction": "at_molly_dancing",
               "props_held": ["prop_003_bouquet"]}),
    ("f_019", {"frame_role": "subject", "posture": "standing", "emotion": "apologetic_then_reverent", "emotion_intensity": 0.85,
               "action": "grins_apologetically_steps_closer_straightens_lifts_bouquet_formal_bow",
               "spatial_position": "center_approaching", "facing_direction": "toward_molly",
               "eye_direction": "at_molly",
               "props_held": ["prop_003_bouquet"]}),
    ("f_020", {"frame_role": "subject", "posture": "standing", "emotion": "reverent_adoration", "emotion_intensity": 0.9,
               "action": "steps_closer_voice_drops_to_reverence_tells_her_shes_perfect",
               "spatial_position": "close_to_molly", "facing_direction": "toward_molly",
               "eye_direction": "at_molly"}),
    ("f_021", {"frame_role": "subject", "posture": "kneeling", "emotion": "nervous_sincerity_total_clarity", "emotion_intensity": 1.0,
               "action": "fidgets_fumbles_fanny_pack_zipper_pulls_capsule_drops_to_one_knee",
               "spatial_position": "center_frame_low", "facing_direction": "upward_toward_molly",
               "eye_direction": "at_molly_above",
               "props_held": ["prop_008_plastic_capsule"],
               "props_interacted": ["prop_002_fanny_pack", "prop_008_plastic_capsule"]}),
    ("f_022", {"frame_role": "subject", "posture": "kneeling", "emotion": "shaking_sincerity_to_euphoria", "emotion_intensity": 1.0,
               "action": "proposes_voice_shaking_pops_capsule_holds_ring_trembling_slides_ring_on_finger_embraces_lifts_kisses",
               "spatial_position": "center_frame", "facing_direction": "toward_molly", "eye_direction": "at_molly",
               "props_held": ["prop_001_plastic_ring"],
               "props_interacted": ["prop_001_plastic_ring", "prop_008_plastic_capsule"]}),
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

print("  Drew: 15 frame states")

# --- Molly states (f_009 through f_022) ---

molly_states = [
    ("f_009", {"frame_role": "subject", "posture": "standing", "emotion": "focused_determination", "emotion_intensity": 0.6,
               "spatial_position": "center_frame_at_barre", "facing_direction": "toward_mirror",
               "eye_direction": "at_own_reflection",
               "action": "moves_through_plies_at_barre",
               "clothing_state": "ballet_attire"}),
    ("f_010", {"frame_role": "subject", "posture": "standing", "emotion": "focused_to_bright_joy", "emotion_intensity": 0.75,
               "action": "pirouettes_across_floor_arms_sweep_wide_half_beat_behind_but_full_of_heart",
               "spatial_position": "center_floor_moving", "facing_direction": "rotating",
               "clothing_state": "ballet_attire"}),
    ("f_011", {"frame_role": "subject", "posture": "standing", "emotion": "incandescent_pride", "emotion_intensity": 0.95,
               "action": "rises_on_pointe_arms_lifted_chin_high_beams_twirls_before_mirror",
               "spatial_position": "center_frame_silhouette", "facing_direction": "toward_mirror",
               "eye_direction": "forward_lifted",
               "clothing_state": "ballet_attire"}),
    ("f_016", {"frame_role": "subject", "posture": "standing", "emotion": "warm_contentment", "emotion_intensity": 0.6,
               "spatial_position": "behind_front_desk", "facing_direction": "toward_customers",
               "eye_direction": "at_entering_customers",
               "action": "sorts_jewelry_boxes_humming_looks_up_greets_customers",
               "clothing_state": "shop_work_clothes",
               "props_interacted": ["prop_jewelry_boxes"]}),
    ("f_018", {"frame_role": "subject", "posture": "standing", "emotion": "dreamy_lost_then_startled", "emotion_intensity": 0.7,
               "action": "tiny_pirouettes_before_mirror_lost_in_daydream_catches_drew_in_reflection",
               "spatial_position": "center_frame_at_mirror", "facing_direction": "toward_mirror",
               "eye_direction": "at_reflection_then_drew_in_mirror",
               "clothing_state": "shop_work_clothes"}),
    ("f_019", {"frame_role": "subject", "posture": "standing", "emotion": "startled_then_softening", "emotion_intensity": 0.75,
               "action": "gasps_spins_to_face_drew_expression_softens_shoulders_drop_chin_dips",
               "spatial_position": "center_frame", "facing_direction": "toward_drew",
               "eye_direction": "at_drew"}),
    ("f_020", {"frame_role": "subject", "posture": "standing", "emotion": "overflowing_joy", "emotion_intensity": 0.9,
               "action": "takes_flowers_buries_face_inhaling_emerges_shining_giggles_teases_drew",
               "spatial_position": "center_frame", "facing_direction": "toward_drew",
               "eye_direction": "at_drew",
               "props_held": ["prop_003_bouquet"],
               "props_interacted": ["prop_003_bouquet"]}),
    ("f_021", {"frame_role": "subject", "posture": "standing", "emotion": "curious_then_stunned_realization", "emotion_intensity": 0.95,
               "action": "leans_in_asking_then_hand_to_mouth_eyes_wide_realizes_proposal",
               "spatial_position": "center_frame", "facing_direction": "toward_drew_below",
               "eye_direction": "at_drew_kneeling",
               "props_held": ["prop_003_bouquet"]}),
    ("f_022", {"frame_role": "subject", "posture": "standing", "emotion": "tearful_joy_radiant", "emotion_intensity": 1.0,
               "action": "tears_up_voice_cracks_says_yes_ring_slid_on_finger_embraces_wraps_arms_kisses_lifts_foot",
               "spatial_position": "center_frame", "facing_direction": "toward_drew",
               "eye_direction": "at_drew",
               "props_held": ["prop_003_bouquet"],
               "props_interacted": ["prop_001_plastic_ring"]}),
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

print("  Molly: 9 frame states")

# --- Shift Supervisor states (f_005, f_006, f_007, f_008) ---

supervisor_states = [
    ("f_005", {"frame_role": "partial", "posture": "standing", "emotion": "approving_camaraderie", "emotion_intensity": 0.7,
               "spatial_position": "beside_drew", "facing_direction": "toward_drew",
               "action": "meets_drew_fist_bump_knuckles_waiting"}),
    ("f_006", {"frame_role": "subject", "posture": "standing", "emotion": "brisk_authority", "emotion_intensity": 0.6,
               "spatial_position": "center_frame", "facing_direction": "away_from_drew",
               "eye_direction": "at_ticket",
               "action": "nods_dumps_fries_grabs_ticket_reads_without_breaking_stride_calls_orders"}),
    ("f_007", {"frame_role": "background", "posture": "standing", "emotion": "amused_approval", "emotion_intensity": 0.6,
               "spatial_position": "background", "action": "working_kitchen_witnessing_drew_hulk_smash"}),
    ("f_008", {"frame_role": "subject", "posture": "standing", "emotion": "amused_admiration", "emotion_intensity": 0.7,
               "spatial_position": "center_frame", "facing_direction": "toward_camera",
               "action": "grins_wide_shakes_head_mans_on_a_mission"}),
]

for fid, mutations in supervisor_states:
    state = CastFrameState(
        cast_id="cast_008_shift_supervisor",
        frame_id=fid,
        frame_role=CastFrameRole(mutations.get("frame_role", "background")),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        facing_direction=mutations.get("facing_direction"),
        spatial_position=mutations.get("spatial_position"),
        eye_direction=mutations.get("eye_direction"),
        emotion=mutations.get("emotion"),
        emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state="base",
        props_held=mutations.get("props_held", []),
        props_interacted=mutations.get("props_interacted", []),
        delta_fields=list(mutations.keys()),
        provenance=prov(f"Shift Supervisor state at {fid}"),
    )
    key = f"cast_008_shift_supervisor@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print("  Shift Supervisor: 4 frame states")

# ═══════════════════════════════════════════════════════════════════════════════
# PROP FRAME STATES
# ═══════════════════════════════════════════════════════════════════════════════

# Plastic ring — introduction at f_015
ring_intro = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_015",
    condition="intact", condition_detail="Cheap plastic diamond ring in palm, catching arcade light",
    holder_cast_id="cast_001_drew", spatial_position="in_drew_palm",
    visibility="visible",
    frame_role=PropFrameRole.INTRODUCED,
    provenance=prov("A cheap plastic diamond ring sits in his palm. His face transforms."),
)
graph.prop_frame_states["prop_001_plastic_ring@f_015"] = ring_intro
if "f_015" in graph.frames: graph.frames["f_015"].prop_states.append(ring_intro)

# Plastic ring — in fanny pack at f_015 end (stored)
ring_stored = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_017",
    condition="intact", condition_detail="Ring zipped inside fanny pack, concealed",
    holder_cast_id="cast_001_drew", spatial_position="inside_fanny_pack",
    visibility="hidden",
    frame_role=PropFrameRole.PASSIVE_PRESENT,
    provenance=prov("He places it in his fanny pack and zips it shut, patting the pouch twice."),
)
graph.prop_frame_states["prop_001_plastic_ring@f_017"] = ring_stored

# Plastic ring — proposal reveal at f_021
ring_reveal = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_021",
    condition="intact", condition_detail="Ring inside capsule, about to be revealed",
    holder_cast_id="cast_001_drew", spatial_position="in_capsule_in_drew_hand",
    visibility="hidden_in_capsule",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("He pulls out a plastic capsule. He drops to one knee."),
)
graph.prop_frame_states["prop_001_plastic_ring@f_021"] = ring_reveal

# Plastic ring — on Molly's finger at f_022
ring_on_finger = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_022",
    condition="intact", condition_detail="Plastic diamond ring on Molly's finger catching shop light",
    holder_cast_id="cast_002_molly", spatial_position="on_molly_ring_finger",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("Drew takes her hand and slides the ring onto her finger. The plastic catches the light."),
)
graph.prop_frame_states["prop_001_plastic_ring@f_022"] = ring_on_finger
if "f_022" in graph.frames: graph.frames["f_022"].prop_states.append(ring_on_finger)

# Fanny pack states
fanny_arcade = PropFrameState(
    prop_id="prop_002_fanny_pack", frame_id="f_013",
    condition="intact", condition_detail="Fanny pack strapped at waist containing quarters",
    holder_cast_id="cast_001_drew", spatial_position="strapped_at_drew_waist",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("Fanny pack strapped across his waist."),
)
graph.prop_frame_states["prop_002_fanny_pack@f_013"] = fanny_arcade
if "f_013" in graph.frames: graph.frames["f_013"].prop_states.append(fanny_arcade)

fanny_ring = PropFrameState(
    prop_id="prop_002_fanny_pack", frame_id="f_015",
    condition="intact", condition_detail="Fanny pack now containing the plastic ring, zipped shut, patted twice",
    holder_cast_id="cast_001_drew", spatial_position="strapped_at_drew_waist",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("He places it in his fanny pack and zips it shut, patting the pouch twice."),
)
graph.prop_frame_states["prop_002_fanny_pack@f_015"] = fanny_ring

fanny_proposal = PropFrameState(
    prop_id="prop_002_fanny_pack", frame_id="f_021",
    condition="intact", condition_detail="Drew fumbles with the fanny pack zipper to retrieve the capsule",
    holder_cast_id="cast_001_drew", spatial_position="strapped_at_drew_waist",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("His fingers fumble at the fanny pack zipper. It catches. He tugs. It opens."),
)
graph.prop_frame_states["prop_002_fanny_pack@f_021"] = fanny_proposal
if "f_021" in graph.frames: graph.frames["f_021"].prop_states.append(fanny_proposal)

# Wild bouquet states
bouquet_arrive = PropFrameState(
    prop_id="prop_003_bouquet", frame_id="f_017",
    condition="intact", condition_detail="Wild hand-picked bouquet gripped at handlebars then steadied",
    holder_cast_id="cast_001_drew", spatial_position="in_drew_hands",
    visibility="visible",
    frame_role=PropFrameRole.INTRODUCED,
    provenance=prov("A wild bouquet of flowers — clearly hand-picked, stems uneven, a riot of color — sticks out from his grip."),
)
graph.prop_frame_states["prop_003_bouquet@f_017"] = bouquet_arrive
if "f_017" in graph.frames: graph.frames["f_017"].prop_states.append(bouquet_arrive)

bouquet_clutched = PropFrameState(
    prop_id="prop_003_bouquet", frame_id="f_018",
    condition="intact", condition_detail="Bouquet clutched to Drew's chest as he watches Molly",
    holder_cast_id="cast_001_drew", spatial_position="clutched_to_drew_chest",
    visibility="visible",
    frame_role=PropFrameRole.PASSIVE_PRESENT,
    provenance=prov("Drew. Standing there. Flowers clutched to his chest."),
)
graph.prop_frame_states["prop_003_bouquet@f_018"] = bouquet_clutched

bouquet_presented = PropFrameState(
    prop_id="prop_003_bouquet", frame_id="f_019",
    condition="intact", condition_detail="Bouquet presented with formal bow",
    holder_cast_id="cast_001_drew", spatial_position="presented_to_molly",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("Drew lifts the bouquet with both hands, and executes a tiny formal bow. For you my lady."),
)
graph.prop_frame_states["prop_003_bouquet@f_019"] = bouquet_presented

bouquet_molly = PropFrameState(
    prop_id="prop_003_bouquet", frame_id="f_020",
    condition="intact", condition_detail="Molly's face buried in flowers, colors pressing against cheeks",
    holder_cast_id="cast_002_molly", spatial_position="in_molly_hands_at_face",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("Molly takes the flowers. She buries her face in them, inhaling."),
)
graph.prop_frame_states["prop_003_bouquet@f_020"] = bouquet_molly
if "f_020" in graph.frames: graph.frames["f_020"].prop_states.append(bouquet_molly)

# Drew's bike
bike_arrive = PropFrameState(
    prop_id="prop_004_drews_bike", frame_id="f_017",
    condition="intact", condition_detail="Bike leaned against wall outside The White Room",
    holder_cast_id="cast_001_drew", spatial_position="leaned_against_wall",
    visibility="visible",
    frame_role=PropFrameRole.PASSIVE_PRESENT,
    provenance=prov("He leans the bike against the wall."),
)
graph.prop_frame_states["prop_004_drews_bike@f_017"] = bike_arrive

# Plastic capsule
capsule_won = PropFrameState(
    prop_id="prop_008_plastic_capsule", frame_id="f_015",
    condition="intact", condition_detail="Capsule cracked open to reveal ring",
    holder_cast_id="cast_001_drew", spatial_position="in_drew_hands",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("Drew cracks it open. A cheap plastic diamond ring sits in his palm."),
)
graph.prop_frame_states["prop_008_plastic_capsule@f_015"] = capsule_won
if "f_015" in graph.frames: graph.frames["f_015"].prop_states.append(capsule_won)

capsule_proposal = PropFrameState(
    prop_id="prop_008_plastic_capsule", frame_id="f_022",
    condition="opened", condition_detail="Capsule popped open during proposal, halves discarded",
    holder_cast_id="cast_001_drew", spatial_position="in_drew_hands",
    visibility="visible",
    frame_role=PropFrameRole.ACTIVE_FOCAL,
    provenance=prov("He pops open the capsule. The cheap plastic diamond ring catches the shop light."),
)
graph.prop_frame_states["prop_008_plastic_capsule@f_022"] = capsule_proposal

print(f"  Prop states: {len([k for k in graph.prop_frame_states if any(f in k for f in ['f_0' + str(i).zfill(2) for i in range(1,23)])])}")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE NODES
# ═══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    {"dialogue_id": "d_001", "order": 1, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_004", "end_frame": "f_004", "primary_visual_frame": "f_004",
     "line": "[shouting over chaos, kinetic | ENV: indoor, far, loud, sizzle] Seven smash burgers! Coming in hot!",
     "raw_line": "Seven smash burgers! Coming in hot!",
     "performance_direction": "shouting over the chaos",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "loud", "env_atmosphere": ["sizzle", "clatter"]},

    {"dialogue_id": "d_002", "order": 2, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_005", "end_frame": "f_005", "primary_visual_frame": "f_005",
     "line": "[triumphant, fist raised | ENV: indoor, close, loud] Order up! Boom! I'm killing it bro!",
     "raw_line": "Order up! Boom! I'm killing it bro!",
     "performance_direction": "triumphant, fist raised",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "loud"},

    {"dialogue_id": "d_003", "order": 3, "speaker": "Shift Supervisor", "cast_id": "cast_008_shift_supervisor",
     "start_frame": "f_006", "end_frame": "f_006", "primary_visual_frame": "f_006",
     "line": "[brisk, encouraging, moving past | ENV: indoor, medium, normal, sizzle] I can see that. Nice pace, Drew. Keep it moving.",
     "raw_line": "I can see that. Nice pace, Drew. Keep it moving.",
     "performance_direction": "nodding, moving past him",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal", "env_atmosphere": ["sizzle"]},

    {"dialogue_id": "d_004", "order": 4, "speaker": "Shift Supervisor", "cast_id": "cast_008_shift_supervisor",
     "start_frame": "f_006", "end_frame": "f_006", "primary_visual_frame": "f_006",
     "line": "[calling over shoulder, authoritative | ENV: indoor, medium, loud, sizzle] Fries coming in hot. Give me five more cheesed-up smashers. Let's roll.",
     "raw_line": "Fries coming in hot. Give me five more cheesed-up smashers. Let's roll.",
     "performance_direction": "calling over his shoulder",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "loud", "env_atmosphere": ["sizzle"]},

    {"dialogue_id": "d_005", "order": 5, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_007", "end_frame": "f_007", "primary_visual_frame": "f_007",
     "line": "[saluting, explosive energy | ENV: indoor, close, shouting] Ten-four, Captain! LET'S GO!!!",
     "raw_line": "Ten-four, Captain! LET'S GO!!!",
     "performance_direction": "saluting",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "shouting"},

    {"dialogue_id": "d_006", "order": 6, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_007", "end_frame": "f_007", "primary_visual_frame": "f_007",
     "line": "[roaring, arms wide, primal | ENV: indoor, far, shouting, sizzle] HULK SMASH!!!",
     "raw_line": "HULK SMASH!!!",
     "performance_direction": "roaring, arms wide",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "shouting", "env_atmosphere": ["grill_screaming"]},

    {"dialogue_id": "d_007", "order": 7, "speaker": "Shift Supervisor", "cast_id": "cast_008_shift_supervisor",
     "start_frame": "f_008", "end_frame": "f_008", "primary_visual_frame": "f_008",
     "line": "[grinning, shaking head, amused | ENV: indoor, medium, normal] Man's on a mission tonight!",
     "raw_line": "Man's on a mission tonight!",
     "performance_direction": "grinning, shaking his head",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": "d_008", "order": 8, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_013", "end_frame": "f_014", "primary_visual_frame": "f_014",
     "line": "[muttering to self, focused | ENV: indoor, close, quiet, hum] Still not it. Come on. Come on...",
     "raw_line": "Still not it. Come on. Come on...",
     "performance_direction": "tossing bouncy ball over shoulder without looking",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet", "env_atmosphere": ["arcade_hum"]},

    {"dialogue_id": "d_009", "order": 9, "speaker": "Shift Manager", "cast_id": "cast_008_shift_supervisor",
     "start_frame": "f_014", "end_frame": "f_014", "primary_visual_frame": "f_014",
     "line": "[calling across room, jangling keys | ENV: indoor, far, normal] I'm locking up in 5. See you next week.",
     "raw_line": "I'm locking up in 5. See you next week.",
     "performance_direction": "calling across the room, keys jangling",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "normal"},

    {"dialogue_id": "d_010", "order": 10, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_014", "end_frame": "f_014", "primary_visual_frame": "f_014",
     "line": "[not turning, focused on machine | ENV: indoor, close, quiet, hum] Ten-four, Captain!",
     "raw_line": "Ten-four, Captain!",
     "performance_direction": "not turning from the machine",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet", "env_atmosphere": ["arcade_hum"]},

    {"dialogue_id": "d_011", "order": 11, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_015", "end_frame": "f_015", "primary_visual_frame": "f_015",
     "line": "[breathless then exploding with joy | ENV: indoor, close, shouting] Whoohooo!!! I got it. I GOT IT!",
     "raw_line": "Whoohooo!!! I got it. I GOT IT!",
     "performance_direction": "breathless, then exploding",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "shouting"},

    {"dialogue_id": "d_012", "order": 12, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_016", "end_frame": "f_016", "primary_visual_frame": "f_016",
     "line": "[bright, genuine, warm | ENV: indoor, medium, normal] Hi ladies. Welcome to The White Room! Feel free to look around and let me know if I can help you with anything.",
     "raw_line": "Hi ladies. Welcome to The White Room! Feel free to look around and let me know if I can help you with anything.",
     "performance_direction": "bright, genuine",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "normal"},

    {"dialogue_id": "d_013", "order": 13, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_016", "end_frame": "f_016", "primary_visual_frame": "f_016",
     "line": "[with a little wave, sweet | ENV: indoor, close, normal] You're very welcome!",
     "raw_line": "You're very welcome!",
     "performance_direction": "with a little wave",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_014", "order": 14, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
     "line": "[gasping, spinning to face him | ENV: indoor, close, normal] Drew! You scared me!",
     "raw_line": "Drew! You scared me!",
     "performance_direction": "gasping, spinning to face him",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_015", "order": 15, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
     "line": "[apologetic grin, stepping closer | ENV: indoor, close, normal] Sorry I couldn't help it. You look like an Angel.",
     "raw_line": "Sorry I couldn't help it. You look like an Angel.",
     "performance_direction": "apologetic grin, stepping closer",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_016", "order": 16, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
     "line": "[presenting flowers, earnest, tiny bow | ENV: indoor, close, normal] For you my lady.",
     "raw_line": "For you my lady.",
     "performance_direction": "presenting flowers, earnest, formal bow",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_017", "order": 17, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_020", "end_frame": "f_020", "primary_visual_frame": "f_020",
     "line": "[emerging from bouquet, eyes shining | ENV: indoor, close, normal] Oh Drew...they're perfect!",
     "raw_line": "Oh Drew...they're perfect!",
     "performance_direction": "emerging from the bouquet, eyes shining",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_018", "order": 18, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_020", "end_frame": "f_020", "primary_visual_frame": "f_020",
     "line": "[stepping closer, voice dropping to reverence | ENV: indoor, close, quiet] Just like you Molly. The most perfect girl in the whole wide world.",
     "raw_line": "Just like you Molly. The most perfect girl in the whole wide world.",
     "performance_direction": "stepping closer, voice dropping to reverence",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_019", "order": 19, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_020", "end_frame": "f_020", "primary_visual_frame": "f_020",
     "line": "[teasing, looking him up and down, giggling | ENV: indoor, close, normal] You're not too bad lookin' yourself you know.",
     "raw_line": "You're not too bad lookin' yourself you know.",
     "performance_direction": "teasing, looking him up and down",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_020", "order": 20, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_021", "end_frame": "f_021", "primary_visual_frame": "f_021",
     "line": "[nervous, voice catching | ENV: indoor, close, quiet] I...ah...won you something really special Molly.",
     "raw_line": "I...ah...won you something really special Molly.",
     "performance_direction": "nervous, voice catching",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_021", "order": 21, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_021", "end_frame": "f_021", "primary_visual_frame": "f_021",
     "line": "[leaning in, curious | ENV: indoor, close, quiet] What is it Drew?",
     "raw_line": "What is it Drew?",
     "performance_direction": "leaning in",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_022", "order": 22, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_021", "end_frame": "f_021", "primary_visual_frame": "f_021",
     "line": "[to himself then to her, steeling | ENV: indoor, close, whisper] Here goes nothing...",
     "raw_line": "Here goes nothing...",
     "performance_direction": "to himself, then to her",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "whisper"},

    {"dialogue_id": "d_023", "order": 23, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_022", "end_frame": "f_022", "primary_visual_frame": "f_022",
     "line": "[looking up from one knee, voice shaking with sincerity | ENV: indoor, close, quiet] Molly, I love you, and I wanna have babies with you and live happily ever after. Will you... Marry me forever?",
     "raw_line": "Molly, I love you, and I wanna have babies with you and live happily ever after. Will you... Marry me forever?",
     "performance_direction": "looking up at her, voice shaking with sincerity",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_024", "order": 24, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_022", "end_frame": "f_022", "primary_visual_frame": "f_022",
     "line": "[tearing up, voice cracking with joy | ENV: indoor, close, normal] Of course, you dummy!",
     "raw_line": "Of course, you dummy!",
     "performance_direction": "tearing up, voice cracking with joy",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},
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

print(f"  Dialogue: {len(dialogue_data)} lines")

# ═══════════════════════════════════════════════════════════════════════════════
# EDGES — appears_in, at_location, belongs_to_scene, follows, uses_prop
# ═══════════════════════════════════════════════════════════════════════════════

edges_to_create = []

# belongs_to_scene: every frame -> scene_01
for f in frames_data:
    edges_to_create.append((f["frame_id"], "scene_01", "belongs_to_scene", f"Frame {f['frame_id']} belongs to Scene 1"))

# follows: sequential frame chain
for i in range(1, len(frames_data)):
    edges_to_create.append((frames_data[i-1]["frame_id"], frames_data[i]["frame_id"], "follows",
                           f"Frame {frames_data[i-1]['frame_id']} followed by {frames_data[i]['frame_id']}"))

# at_location: frame -> location
for f in frames_data:
    if f.get("location_id"):
        edges_to_create.append((f["frame_id"], f["location_id"], "at_location",
                               f"Frame {f['frame_id']} at {f['location_id']}"))

# appears_in: cast -> frame
drew_frames = ["f_003", "f_004", "f_005", "f_006", "f_007", "f_008", "f_013", "f_014", "f_015", "f_017", "f_018", "f_019", "f_020", "f_021", "f_022"]
for fid in drew_frames:
    edges_to_create.append(("cast_001_drew", fid, "appears_in", f"Drew appears in {fid}"))

molly_frames = ["f_009", "f_010", "f_011", "f_016", "f_018", "f_019", "f_020", "f_021", "f_022"]
for fid in molly_frames:
    edges_to_create.append(("cast_002_molly", fid, "appears_in", f"Molly appears in {fid}"))

supervisor_frames = ["f_005", "f_006", "f_007", "f_008"]
for fid in supervisor_frames:
    edges_to_create.append(("cast_008_shift_supervisor", fid, "appears_in", f"Shift Supervisor appears in {fid}"))

# uses_prop: cast -> prop (key moments)
edges_to_create.append(("cast_001_drew", "prop_002_fanny_pack", "uses_prop", "Drew uses fanny pack throughout arcade and proposal"))
edges_to_create.append(("cast_001_drew", "prop_001_plastic_ring", "uses_prop", "Drew wins and presents the plastic ring"))
edges_to_create.append(("cast_002_molly", "prop_001_plastic_ring", "uses_prop", "Molly receives the ring on her finger"))
edges_to_create.append(("cast_001_drew", "prop_003_bouquet", "uses_prop", "Drew brings and presents the wild bouquet"))
edges_to_create.append(("cast_002_molly", "prop_003_bouquet", "uses_prop", "Molly receives and buries face in bouquet"))
edges_to_create.append(("cast_001_drew", "prop_004_drews_bike", "uses_prop", "Drew arrives at White Room on bike"))
edges_to_create.append(("cast_001_drew", "prop_008_plastic_capsule", "uses_prop", "Drew wins capsule from claw machine and opens during proposal"))

for src, tgt, etype, desc in edges_to_create:
    edge = GraphEdge(
        source_id=src,
        target_id=tgt,
        edge_type=EdgeType(etype),
        weight=1.0,
        evidence=[desc],
        provenance=prov(desc),
    )
    graph.edges.append(edge)

print(f"  Edges: {len(edges_to_create)} created")

# ═══════════════════════════════════════════════════════════════════════════════
# MARK DOMAINS SEEDED
# ═══════════════════════════════════════════════════════════════════════════════

graph.seeded_domains["frames"] = True
graph.seeded_domains["dialogue"] = True
graph.seeded_domains["cast_frame_states"] = True
graph.seeded_domains["prop_frame_states"] = True
graph.seeded_domains["frame_environments"] = True
graph.seeded_domains["frame_compositions"] = True

print(f"\n=== Scene 1 Complete ===")
print(f"  Frames: {len(frames_data)}")
print(f"  Cast states: {len([k for k in graph.cast_frame_states if '@f_0' in k])}")
print(f"  Prop states: {len([k for k in graph.prop_frame_states if '@f_0' in k])}")
print(f"  Dialogue: {len(dialogue_data)}")
print(f"  Edges: {len(edges_to_create)}")
