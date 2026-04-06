# Stage C: Process Scene 2 — "The Fallout"
# Frames f_029 through f_052 (24 frames)
# Dialogue d_025 through d_056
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
# SCENE 2 FRAMES — "The Fallout"
# 24 frames: f_029 through f_052
# ═══════════════════════════════════════════════════════════════════════════════

scene_id = "scene_02"
frames_data = []

# ─── BEAT 1: EXT NEIGHBORHOOD STREET — Drew rides home screaming joy ─────────

# f_029: Drew pedaling wildly down neighborhood street
frames_data.append({
    "frame_id": "f_029", "sequence_index": 29, "formula_tag": "F10",
    "narrative_beat": "Golden dusk light rakes across a quiet suburban street. Sprinklers hiss on lawns. Then Drew tears into frame on his bike, pedaling like his life depends on it, shouting at the sky: 'She said YES! I'm getting married!' A dog barks from behind a fence. A neighbor looks up from a garden hose.",
    "source_text": "Drew pedals wildly down the street shouting 'She said YES! I'm getting married!' A dog barks. A neighbor looks up.",
    "location_id": "loc_006_neighborhood_street",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Drew tears down the suburban street on his bike, pedaling wildly, shouting his engagement news at the sky — a dog barks, a neighbor stares",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("side_raking", "soft", "warm_golden_dusk", "setting_sun_raking_across_street", "long_golden_shadows_on_asphalt",
                     ambient="sprinklers_hissing_dog_barking", temp_feel="warm",
                     materials=["asphalt road", "green lawns", "chain-link fence", "garden hose"],
                     fg=["Drew on bike, mouth open screaming"], mg="suburban houses, sprinklers", bg="golden dusk sky, tree-lined street"),
    "comp": build_comp("F10", {"shot": "medium_wide_tracking", "movement": "tracking_right", "lens": "35mm T2.8"}),
})

# f_030: Drew skids into driveway
frames_data.append({
    "frame_id": "f_030", "sequence_index": 30, "formula_tag": "F09",
    "narrative_beat": "Drew skids into the driveway, bike tires screeching on concrete. He leaps off before the bike fully stops, letting it clatter against the garage. Runs for the front door, still buzzing with energy.",
    "source_text": "Drew skids into the driveway. Leaps off the bike. Runs for the front door.",
    "location_id": "loc_006_neighborhood_street",
    "suggested_duration": 5,
    "action_summary": "Drew skids his bike into the driveway, leaps off mid-roll letting it clatter, and sprints for the front door",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("side_raking", "soft", "warm_golden_dusk", "setting_sun_on_driveway", "long_bike_shadow_on_concrete",
                     temp_feel="warm",
                     materials=["concrete driveway", "metal bike frame", "garage door"],
                     fg=["bike clattering against garage"], mg="Drew sprinting to door", bg="house exterior in dusk light"),
    "comp": build_comp("F09", {"shot": "medium_wide", "movement": "tracking_to_static", "lens": "35mm T2.8"}),
})

# ─── BEAT 2: INT DREW'S LIVING ROOM — Tyler and Katie, Drew bursts in ────────

# f_031: Tyler and Katie on couch, Drew bursts in
frames_data.append({
    "frame_id": "f_031", "sequence_index": 31, "formula_tag": "F07",
    "narrative_beat": "Warm lamp light fills Drew's living room. Tyler and Katie are mid-makeout on the couch, tangled together. BANG — the front door flies open. Drew stands in the doorway, backlit by dusk, arms thrown wide.",
    "source_text": "Tyler and Katie mid-makeout on the couch. Drew bursts in: 'She said YES!!!'",
    "location_id": "loc_007_drew_house_living",
    "is_dialogue": True,
    "suggested_duration": 6,
    "action_summary": "Tyler and Katie tangled on the couch snap apart as Drew bursts through the front door, arms thrown wide, backlit by dusk",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("ambient", "soft", "warm_lamp_orange", "living_room_table_lamps", "warm_pool_on_couch_area",
                     temp_feel="comfortable",
                     materials=["fabric couch", "throw pillows", "table lamp", "wood floor"],
                     fg=["Tyler and Katie startled on couch"], mg="Drew in doorway arms wide", bg="dusk light pouring through open door"),
    "comp": build_comp("F07", {"shot": "wide_establishing", "movement": "static"}),
})

# f_032: Drew explains, Tyler bro-hugs
frames_data.append({
    "frame_id": "f_032", "sequence_index": 32, "formula_tag": "F02",
    "narrative_beat": "Tyler scrambles upright, shirt crooked. 'Slow down! Say it slow.' Drew vibrates in place, explains the ring, the proposal. Tyler's face goes from confusion to disbelief to pure joy. He launches off the couch into a full bro hug, lifting Drew off the ground. Katie watches from the couch, grinning, straightening her hair.",
    "source_text": "Tyler: 'Slow down! Say it slow.' Drew explains. Tyler launches into bro hug lifting Drew. Katie watches warmly.",
    "location_id": "loc_007_drew_house_living",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Tyler demands Drew slow down, then his face transforms from confusion to joy — he launches into a full bro hug lifting Drew off the ground while Katie watches warmly from the couch",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "soft", "warm_lamp_orange", "living_room_lamps", "warm_fill_on_faces",
                     temp_feel="comfortable",
                     materials=["couch fabric", "t-shirts", "wood floor"],
                     fg=["Tyler and Drew in bro hug"], mg="Katie on couch grinning", bg="living room lamps, doorway"),
    "comp": build_comp("F02", {"shot": "medium_two_shot_to_three", "movement": "handheld_drift"}),
})

# ─── BEAT 3: Serena enters — group hug — conflicted face ─────────────────────

# f_033: Serena appears from hallway in scrubs
frames_data.append({
    "frame_id": "f_033", "sequence_index": 33, "formula_tag": "F01",
    "narrative_beat": "Serena appears from the hallway in nurse scrubs, towel wrapped around her head, still damp from a shower. Tyler turns: 'Big brother's gettin' hitched!' Drew is glowing, bouncing on his toes. Katie clasps her hands: 'That is so sweet!' Serena freezes mid-step. Her smile comes half a beat too late.",
    "source_text": "Serena enters in nurse scrubs, towel on head. Tyler: 'Big brother's gettin' hitched.' Katie: 'That is so sweet!' Serena struggles to react.",
    "location_id": "loc_007_drew_house_living",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Serena appears from the hallway in scrubs and wet towel — Tyler announces the engagement, Katie gushes, while Serena's smile arrives half a beat too late",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "soft", "warm_lamp_orange", "living_room_lamps_hallway_spill", "warm_on_faces_hallway_shadow_behind_serena",
                     temp_feel="comfortable",
                     materials=["nurse scrubs", "damp towel", "hallway carpet", "living room furniture"],
                     fg=["Serena mid-step, towel on head"], mg="Drew bouncing, Tyler grinning, Katie clasping hands", bg="hallway behind Serena, living room lamps"),
    "comp": build_comp("F01", {"shot": "medium_group", "movement": "static"}),
})

# f_034: Serena's challenge and Drew's group hug
frames_data.append({
    "frame_id": "f_034", "sequence_index": 34, "formula_tag": "F04",
    "narrative_beat": "Close on Serena's face — trying to compose herself. 'Do Molly's parents know about this?!' Drew barrels past the question: 'I'M GETTING MARRIED! GROUP HUG!!!' He grabs everyone. Semi-awkward group hug. Tyler squeezes. Katie laughs. Camera drifts over Drew's shoulder to find Serena's face — eyes open, jaw tight, conflicted, looking past them all.",
    "source_text": "Serena: 'Do Molly's parents know about this?!' Drew: 'I'M GETTING MARRIED! GROUP HUG!!!' Semi-awkward group hug. Camera finds Serena's conflicted face over Drew's shoulder.",
    "location_id": "loc_007_drew_house_living",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Serena questions if Molly's parents know — Drew steamrolls into a group hug, camera drifts to find Serena's conflicted face over his shoulder, eyes open and jaw tight",
    "emotional_arc": "falling", "visual_flow_element": "reaction",
    "env": build_env("ambient", "soft", "warm_lamp_orange", "living_room_lamps", "warm_fill_with_shadows_on_serena_face",
                     temp_feel="comfortable",
                     materials=["nurse scrubs", "t-shirts", "skin"],
                     fg=["Serena's conflicted face over Drew's shoulder"], mg="group hug cluster", bg="living room soft focus"),
    "comp": build_comp("F04", {"shot": "medium_group_to_cu_serena", "movement": "slow_drift_over_shoulder", "lens": "85mm T1.8"}),
})

# ─── BEAT 4: INT MOLLY'S ROOM — Night, rom-com, ping on window ───────────────

# f_035: Molly in her room watching rom-com
frames_data.append({
    "frame_id": "f_035", "sequence_index": 35, "formula_tag": "F01",
    "narrative_beat": "Blue-white glow of a TV screen fills Molly's bedroom. Posters on the walls, stuffed animals on the shelf. Molly sits cross-legged on her bed eating popcorn, watching a rom-com. She mouths dialogue along with the movie, lost in it. Then — a small ping on the window glass. She pauses, popcorn halfway to her mouth.",
    "source_text": "Molly eating popcorn, watching rom-com. Ping on the window.",
    "location_id": "loc_008_molly_room",
    "suggested_duration": 7,
    "action_summary": "Molly sits cross-legged on her bed eating popcorn and mouthing along to a rom-com — a ping on the window freezes her mid-bite",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("ambient", "soft", "cool_blue_tv_glow", "tv_screen_illumination", "blue_flicker_on_face_and_bedding",
                     temp_feel="comfortable",
                     materials=["bedspread", "popcorn bowl", "stuffed animals", "window glass", "TV screen"],
                     fg=["Molly's face in TV glow", "popcorn in hand"], mg="bed with pillows and stuffed animals", bg="bedroom walls with posters, window"),
    "comp": build_comp("F01", {"shot": "medium_close_up", "movement": "static", "lens": "50mm T2.0"}),
})

# ─── BEAT 5: EXT BACKYARD — Drew in moonlight, Romeo and Juliet ──────────────

# f_036: Drew in moonlight below window
frames_data.append({
    "frame_id": "f_036", "sequence_index": 36, "formula_tag": "F07",
    "narrative_beat": "Exterior. Cool blue moonlight floods the backyard. Drew stands below Molly's second-floor window, arms spread wide, quoting Romeo — his voice carrying in the still night air. Molly pushes the window open, leaning out. Her face breaks into a grin.",
    "source_text": "Drew in moonlight quoting Romeo and Juliet. Molly opens window.",
    "location_id": "loc_013_molly_backyard",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Drew stands in blue moonlight below Molly's window, arms spread, quoting Romeo — Molly pushes the window open and leans out grinning",
    "emotional_arc": "rising", "visual_flow_element": "establishment",
    "env": build_env("top", "soft", "cool_blue_moonlight", "full_moon_overhead", "sharp_moonlight_shadows_on_grass",
                     weather="clear_night", ambient="crickets_still_air", temp_feel="cool",
                     materials=["grass", "house siding", "window frame", "moonlit air"],
                     fg=["Drew arms spread in moonlight"], mg="house wall, Molly's lit window above", bg="night sky, moon, trees in silhouette"),
    "comp": build_comp("F07", {"shot": "wide_low_angle", "angle": "low", "movement": "static", "lens": "24mm T2.8"}),
})

# f_037: Drew offers turkey sandwich, Molly invites him up
frames_data.append({
    "frame_id": "f_037", "sequence_index": 37, "formula_tag": "F05",
    "narrative_beat": "Two-shot split by height — Drew below looking up, Molly leaning out above. Drew: 'I couldn't sleep. I can't stop thinking about you.' He holds up a turkey sandwich wrapped in foil like a sacred offering. Molly laughs: 'Get your cute little face up here Romeo.' Drew spots the Christmas-light ladder against the house: 'Awesome! I love Christmas!'",
    "source_text": "Drew: 'I couldn't sleep. I can't stop thinking about you.' He offers a turkey sandwich. Molly: 'Get your cute little face up here Romeo.' Drew: 'Awesome! I love Christmas!'",
    "location_id": "loc_013_molly_backyard",
    "is_dialogue": True,
    "suggested_duration": 12,
    "action_summary": "Drew holds up a foil-wrapped turkey sandwich like a sacred offering — Molly laughs and invites him up, Drew spots the ladder and celebrates Christmas",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("top", "soft", "cool_blue_moonlight_warm_window_spill", "moon_above_warm_bedroom_light_from_window", "blue_on_drew_warm_on_molly",
                     weather="clear_night", ambient="crickets", temp_feel="cool",
                     materials=["aluminum foil", "turkey sandwich", "ladder", "window frame"],
                     fg=["turkey sandwich held up in moonlight"], mg="Drew looking up, Molly leaning out", bg="house wall, moon overhead, ladder against siding"),
    "comp": build_comp("F05", {"shot": "split_two_shot_vertical", "angle": "low_to_high", "movement": "static", "lens": "35mm T2.8"}),
})

# ─── BEAT 6: INT GREG/JULIE BEDROOM — Greg hears thump ──────────────────────

# f_038: Greg at laptop, faint thump
frames_data.append({
    "frame_id": "f_038", "sequence_index": 38, "formula_tag": "F01",
    "narrative_beat": "Warm bedside lamp spills across Greg's face. He sits propped against pillows, laptop open on his thighs, glasses low on his nose, typing. A faint thump from above. Greg pauses typing. Listens. Silence. He shakes it off and returns to the screen.",
    "source_text": "Greg typing on laptop. Faint thump from above. He dismisses it.",
    "location_id": "loc_009_greg_julie_bedroom",
    "suggested_duration": 6,
    "action_summary": "Greg types on his laptop in bed — a faint thump from above makes him pause and listen, then he shakes it off and returns to the screen",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("side_left", "soft", "warm_bedside_amber", "bedside_lamp", "warm_pool_on_face_laptop_blue_fill",
                     temp_feel="comfortable",
                     materials=["pillows", "bedding", "laptop screen", "reading glasses", "bedside lamp"],
                     fg=["Greg's face half in lamplight half in laptop glow"], mg="laptop on lap, glasses on nose", bg="dark bedroom, ceiling above"),
    "comp": build_comp("F01", {"shot": "medium_close_up", "movement": "static"}),
})

# ─── BEAT 7: INT PRINCESS TENT — Drew and Molly huddled, babies talk ─────────

# f_039: Inside the princess tent
frames_data.append({
    "frame_id": "f_039", "sequence_index": 39, "formula_tag": "F02",
    "narrative_beat": "Warm golden flashlight glow illuminates the inside of a pink princess tent. Fabric walls glow translucent. Drew and Molly sit huddled together inside, knees touching, flashlight between them casting upward shadows on their faces. They look like two kids at a sleepover. Drew whispers about babies. 'Maybe two!' Power Rangers names.",
    "source_text": "Flashlight glow, princess tent. Drew and Molly huddled inside. Drew asks about babies. 'Maybe two!' Power Rangers names.",
    "location_id": "loc_008_molly_room",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Drew and Molly huddle inside the princess tent by flashlight, whispering about babies and Power Rangers names — faces lit from below like kids at a sleepover",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("under", "soft", "warm_golden_flashlight", "flashlight_pointed_upward", "upward_shadows_on_faces_tent_walls_glowing",
                     temp_feel="warm",
                     materials=["pink tent fabric", "flashlight", "carpet", "pillows"],
                     fg=["Drew and Molly's faces lit from below"], mg="flashlight between them, knees touching", bg="tent fabric walls glowing translucent pink-gold"),
    "comp": build_comp("F02", {"shot": "intimate_two_shot", "angle": "slight_high", "movement": "static", "lens": "35mm T2.0"}),
})

# f_040: Molly asks about Elvis
frames_data.append({
    "frame_id": "f_040", "sequence_index": 40, "formula_tag": "F04",
    "narrative_beat": "Close on Molly's face in the flashlight glow. She tilts her head, curious and dreamy. Asks Drew about Elvis — would he sing at their wedding? Drew's eyes go wide with the possibility, grin spreading.",
    "source_text": "Molly asks about Elvis. Drew considers it with wonder.",
    "location_id": "loc_008_molly_room",
    "is_dialogue": True,
    "suggested_duration": 6,
    "action_summary": "Molly tilts her head dreamily and asks about Elvis — Drew's eyes go wide with delighted possibility",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("under", "soft", "warm_golden_flashlight", "flashlight_glow", "warm_uplight_on_faces",
                     temp_feel="warm",
                     materials=["tent fabric", "flashlight", "skin"],
                     fg=["Molly's face, eyes dreamy"], mg="Drew's widening grin", bg="tent walls warm glow"),
    "comp": build_comp("F04", {"shot": "close_up", "movement": "subtle_drift"}),
})

# ─── BEAT 8: INT GREG BEDROOM — Another sound ────────────────────────────────

# f_041: Greg hears another clink, gets up
frames_data.append({
    "frame_id": "f_041", "sequence_index": 41, "formula_tag": "F01",
    "narrative_beat": "Greg's bedroom. Another clink from above — sharper this time. Greg shuts the laptop. The blue glow vanishes, leaving just the bedside lamp. He swings his legs off the bed, bare feet finding the floor. His expression has shifted from dismissal to suspicion.",
    "source_text": "Another clink. Greg shuts laptop. Gets up.",
    "location_id": "loc_009_greg_julie_bedroom",
    "suggested_duration": 5,
    "action_summary": "A sharper clink from above — Greg shuts the laptop, blue glow vanishing, and swings his bare feet to the floor with growing suspicion",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("side_left", "soft", "warm_bedside_amber", "bedside_lamp_only_laptop_now_closed", "single_warm_pool_deepening_shadows",
                     temp_feel="comfortable",
                     materials=["laptop closed", "bedding", "hardwood floor", "bare feet"],
                     fg=["Greg's bare feet touching floor"], mg="closed laptop, rumpled bed", bg="dark bedroom, lamplight pooling"),
    "comp": build_comp("F01", {"shot": "medium_shot", "movement": "static"}),
})

# ─── BEAT 9: INT HALLWAY — Greg walks upstairs ───────────────────────────────

# f_042: Greg ascending hallway stairs
frames_data.append({
    "frame_id": "f_042", "sequence_index": 42, "formula_tag": "F09",
    "narrative_beat": "Dark hallway. Greg pads upstairs barefoot, each step deliberate and quiet. Muffled giggling seeps through the walls. Faint Elvis music — tinny, distorted through a toy speaker — grows louder as he nears Molly's door. A ribbon of warm light bleeds from under it.",
    "source_text": "Greg walks upstairs barefoot. Giggling + Elvis music through Molly's door.",
    "location_id": "loc_010_molly_house_hallway",
    "suggested_duration": 8,
    "action_summary": "Greg pads barefoot up the dark stairs, each step deliberate — muffled giggling and tinny Elvis music grow louder as warm light bleeds from under Molly's door",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("ambient", "soft", "cool_dark_hallway_with_warm_door_light", "stairway_darkness_warm_light_under_door", "deep_shadows_warm_ribbon_from_door",
                     ambient="muffled_giggling_tinny_elvis_music", temp_feel="cool",
                     materials=["hardwood stairs", "bare feet", "hallway walls", "door frame"],
                     fg=["Greg's bare feet on stairs"], mg="dark stairway ascending", bg="Molly's door with warm light bleeding underneath"),
    "comp": build_comp("F09", {"shot": "low_angle_tracking", "angle": "low", "movement": "slow_tracking_up", "lens": "28mm T2.8"}),
})

# ─── BEAT 10: INT TENT — Drew singing Elvis with karaoke mic ─────────────────

# f_043: Drew singing Elvis, Molly mouthing along
frames_data.append({
    "frame_id": "f_043", "sequence_index": 43, "formula_tag": "F02",
    "narrative_beat": "Inside the tent. Drew holds the toy karaoke mic to his lips, eyes closed, singing 'Can't Help Falling In Love' with total sincerity. His voice is off-key but every note is felt. Molly mouths the words alongside him, eyes glistening. The flashlight catches the plastic ring on her finger — it sparkles like a real diamond in this light.",
    "source_text": "Drew singing 'Can't Help Falling In Love' with toy karaoke mic. Molly mouths along, flashlight catching the ring on her finger.",
    "location_id": "loc_008_molly_room",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Drew sings Elvis into the toy karaoke mic with eyes closed and total sincerity — Molly mouths along, flashlight catching the plastic ring sparkling on her finger",
    "emotional_arc": "peak", "visual_flow_element": "weight",
    "env": build_env("under", "soft", "warm_golden_flashlight", "flashlight_on_faces_and_ring", "uplight_catching_plastic_ring_sparkle",
                     temp_feel="warm",
                     materials=["toy karaoke mic", "plastic ring", "tent fabric", "flashlight"],
                     fg=["Drew's face singing into karaoke mic", "plastic ring sparkling on Molly's finger"], mg="Molly mouthing words, eyes glistening", bg="tent fabric aglow"),
    "comp": build_comp("F02", {"shot": "intimate_two_shot", "movement": "slow_drift", "lens": "50mm T2.0"}),
})

# ─── BEAT 11: BUSTED — Greg opens the door ───────────────────────────────────

# f_044: Door flies open, lights blaze
frames_data.append({
    "frame_id": "f_044", "sequence_index": 44, "formula_tag": "F18",
    "narrative_beat": "BAM. The bedroom door flies open. Overhead lights BLAZE on, obliterating the tent's cozy glow. Drew and Molly freeze mid-song, eyes wide, caught. The tent fabric sags. Greg stands in the doorway — silhouette against the hallway, hand on the light switch. His face is unreadable. 'Oh my God.'",
    "source_text": "BAM! Door flies open. Lights blaze on. Drew and Molly freeze. Greg in doorway: 'Oh my God!'",
    "location_id": "loc_008_molly_room",
    "is_dialogue": True,
    "suggested_duration": 6,
    "action_summary": "The door SLAMS open, overhead lights obliterate the tent glow — Drew and Molly freeze mid-song as Greg stands in the doorway, hand on light switch: 'Oh my God'",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("top", "harsh", "cool_white_overhead", "bedroom_overhead_light_blazing", "hard_overhead_obliterating_tent_warmth",
                     temp_feel="cold_shock",
                     materials=["door frame", "light switch", "tent fabric sagging", "overhead bulb"],
                     fg=["Drew and Molly frozen, eyes wide"], mg="princess tent sagging under harsh light", bg="Greg silhouetted in doorway"),
    "comp": build_comp("F18", {"shot": "wide_from_inside_tent", "angle": "low", "movement": "static", "lens": "24mm T2.8"}),
})

# ─── BEAT 12: EXT DRIVEWAY — Serena's car pulls in ──────────────────────────

# f_045: Serena's car in driveway
frames_data.append({
    "frame_id": "f_045", "sequence_index": 45, "formula_tag": "F17",
    "narrative_beat": "Exterior. Night. Serena's car pulls into a driveway and stops. Engine ticks. Headlights cut. Heavy silence. The house looms dark except for one upstairs window.",
    "source_text": "Serena's car pulls into driveway. Heavy silence.",
    "location_id": "loc_006_neighborhood_street",
    "suggested_duration": 5,
    "action_summary": "Serena's car pulls into the dark driveway and stops — headlights cut, engine ticks in heavy silence, one upstairs window lit",
    "emotional_arc": "falling", "visual_flow_element": "establishment",
    "env": build_env("ambient", "soft", "cool_blue_night_streetlamp", "streetlamp_and_headlights_dying", "pool_of_streetlight_on_car_roof",
                     weather="clear_night", ambient="engine_ticking", temp_feel="cool",
                     materials=["car metal", "driveway concrete", "house siding"],
                     fg=["Serena's car, headlights cutting"], mg="dark driveway", bg="house looming, one lit upstairs window"),
    "comp": build_comp("F17", {"shot": "wide", "movement": "static", "lens": "35mm T4.0"}),
})

# ─── BEAT 13: INT SERENA'S CAR — Drew and Serena ─────────────────────────────

# f_046: Drew and Serena in the car
frames_data.append({
    "frame_id": "f_046", "sequence_index": 46, "formula_tag": "F02",
    "narrative_beat": "Interior of Serena's car. Streetlamp light falls through the windshield in cold stripes. Drew sits in the passenger seat, arms crossed tight, chin down. Serena grips the steering wheel, knuckles white. 'Drew... why?' Drew: 'We were just playing a game.' Serena turns to him: 'You don't get it, do you.' She gets out. Slams the door. Drew sits alone in the dark car, the slam still ringing.",
    "source_text": "Drew in passenger seat, arms crossed. Serena: 'Drew... why?' Drew: 'We were just playing a game.' Serena: 'You don't get it do you.' She slams door. Drew alone in dark car.",
    "location_id": "loc_011_serena_car",
    "is_dialogue": True,
    "suggested_duration": 12,
    "action_summary": "Serena grips the wheel asking why — Drew insists it was just a game — Serena says he doesn't get it, slams out of the car, leaving Drew alone in the dark",
    "emotional_arc": "falling", "visual_flow_element": "dialogue",
    "env": build_env("side_left", "harsh", "cool_blue_streetlamp_stripes", "streetlamp_through_windshield", "cold_stripes_across_faces",
                     temp_feel="cold",
                     materials=["steering wheel", "car seats", "windshield glass", "seatbelt"],
                     fg=["Drew's crossed arms, chin down"], mg="Serena gripping wheel, knuckles white", bg="dark windshield, streetlamp stripes"),
    "comp": build_comp("F02", {"shot": "two_shot_through_windshield", "movement": "static", "lens": "50mm T2.0"}),
})

# ─── BEAT 14: INT MOLLY'S ROOM — Molly sobbing ──────────────────────────────

# f_047: Molly face-down sobbing
frames_data.append({
    "frame_id": "f_047", "sequence_index": 47, "formula_tag": "F04",
    "narrative_beat": "Molly's room. The overhead light is off again — just the TV glow, unwatched. Molly lies face-down on the bed, pillow pulled over her head, shoulders heaving with sobs. Muffled shouting rises from below — Greg's voice, indistinct but fierce. Each shout makes Molly flinch under the pillow.",
    "source_text": "Molly face-down, pillow over head, sobbing. Father's muffled shouting below.",
    "location_id": "loc_008_molly_room",
    "suggested_duration": 7,
    "action_summary": "Molly lies face-down on her bed with a pillow over her head, shoulders heaving — muffled shouting from below makes her flinch with each outburst",
    "emotional_arc": "falling", "visual_flow_element": "weight",
    "env": build_env("ambient", "soft", "cool_blue_tv_unwatched", "tv_screen_flickering_unwatched", "blue_glow_on_heaving_shoulders",
                     ambient="muffled_shouting_from_below", temp_feel="cold",
                     materials=["bedspread", "pillow", "stuffed animals knocked aside", "TV glow"],
                     fg=["Molly's heaving shoulders, pillow over head"], mg="rumpled bed, stuffed animals displaced", bg="TV flickering unwatched, dark room"),
    "comp": build_comp("F04", {"shot": "close_up_overhead", "angle": "slight_high", "movement": "static", "lens": "50mm T2.0"}),
})

# ─── BEAT 15: INT LIVING ROOM — Greg and Julie argument ──────────────────────

# f_048: Greg pacing, Julie seated — the argument begins
frames_data.append({
    "frame_id": "f_048", "sequence_index": 48, "formula_tag": "F06",
    "narrative_beat": "Living room. Single lamp. Greg paces the carpet, hand in hair. Julie sits on the couch edge, hands clasped between her knees, watching him. 'She's never seeing that boy again.' Julie pushes back — calm, measured. The argument escalates. Greg gestures wildly about pregnancy fears, caretakers, financial burden. 'He gave her a TOY RING.'",
    "source_text": "Greg paces. 'She's never seeing that boy again.' Julie argues back. Greg: 'He gave her a TOY RING.' Extended argument about fears.",
    "location_id": "loc_012_molly_house_living",
    "is_dialogue": True,
    "suggested_duration": 12,
    "action_summary": "Greg paces the living room in fury while Julie sits firm on the couch — he gestures wildly about pregnancy and finances, she counters with calm force",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("side_left", "soft", "warm_single_lamp", "single_living_room_lamp", "pool_of_warm_with_deep_shadows_beyond",
                     temp_feel="tense",
                     materials=["carpet", "couch fabric", "lamp shade", "picture frames on wall"],
                     fg=["Greg's hand in hair, pacing"], mg="Julie on couch edge, hands clasped", bg="dark living room corners, single lamp pool"),
    "comp": build_comp("F06", {"shot": "wide_dialogue_tracking", "movement": "slow_pan_following_greg", "lens": "35mm T2.8"}),
})

# f_049: Julie's response — "You're talking like a scared man"
frames_data.append({
    "frame_id": "f_049", "sequence_index": 49, "formula_tag": "F04",
    "narrative_beat": "Close on Julie. Her eyes are steady, unflinching. 'You're not talking like her father. You're talking like a man who's scared.' Beat. 'She's twenty-seven years old.' Greg stops pacing. Julie: 'I think he's capable of loving her.' Greg, sharp: 'What he is capable of is climbing through her damn window and getting our daughter pregnant.'",
    "source_text": "Julie: 'You're not talking like her father. You're talking like a man who's scared.' 'She's twenty seven years old.' Greg: 'He gave her a TOY RING.' Julie: 'I think he's capable of loving her.' Greg: 'What he is capable of is climbing through her damn window and getting our daughter pregnant.'",
    "location_id": "loc_012_molly_house_living",
    "is_dialogue": True,
    "suggested_duration": 15,
    "action_summary": "Julie holds Greg's gaze and calls out his fear — Greg stops pacing, cracks back about the window and pregnancy, the argument reaching its rawest point",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("side_left", "soft", "warm_single_lamp", "single_lamp", "warm_on_julies_steady_face_shadow_on_gregs",
                     temp_feel="tense",
                     materials=["couch", "lamp", "skin (tear tracks forming)"],
                     fg=["Julie's steady unflinching eyes"], mg="Greg frozen mid-pace", bg="dark room, single warm pool"),
    "comp": build_comp("F04", {"shot": "alternating_close_ups", "movement": "slow_push_on_each_speaker", "lens": "85mm T1.8"}),
})

# f_050: Greg cracks — "There's a day coming"
frames_data.append({
    "frame_id": "f_050", "sequence_index": 50, "formula_tag": "F18",
    "narrative_beat": "Greg's composure fractures. His voice drops, raw: 'There's a day coming when we won't be here...' He can't finish. The anger has burned through to the terror underneath. His hand covers his face. Julie's eyes fill. The room is very quiet.",
    "source_text": "Greg cracks: 'There's a day coming when we won't be here...' Julie's eyes fill.",
    "location_id": "loc_012_molly_house_living",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Greg's composure shatters — his voice drops to raw terror about the future, hand covering his face as Julie's eyes fill with tears in the quiet room",
    "emotional_arc": "peak", "visual_flow_element": "weight",
    "env": build_env("side_left", "soft", "warm_single_lamp", "single_lamp_dying_intensity", "deep_warm_shadows_enclosing",
                     temp_feel="heavy",
                     materials=["skin", "tears", "lamp light"],
                     fg=["Greg's hand covering face"], mg="Julie's eyes filling with tears", bg="dark living room closing in"),
    "comp": build_comp("F18", {"shot": "close_up", "movement": "slow_push_in", "lens": "85mm T1.8"}),
})

# ─── BEAT 16: Molly on balcony/stairs — confrontation ────────────────────────

# f_051: Molly throws ring at Greg
frames_data.append({
    "frame_id": "f_051", "sequence_index": 51, "formula_tag": "F18",
    "narrative_beat": "BANG. Molly appears at the top of the stairs, face streaked with tears, fists clenched. 'You LIED, Papa!' She yanks the plastic ring off her finger and hurls it down at Greg. It bounces off his chest and clatters to the floor. 'I love him, Papa! You can't keep him from me!' She turns and runs. Her door SLAMS so hard the wall shakes.",
    "source_text": "'You lied, Papa!' Molly yanks ring off finger, throws it at Greg. 'I love him, Papa! You can't keep him from me!' Runs to room, door SLAMS.",
    "location_id": "loc_012_molly_house_living",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Molly storms to the top of the stairs screaming — yanks the ring off her finger and hurls it at Greg, declares her love for Drew, then runs and SLAMS her door",
    "emotional_arc": "peak", "visual_flow_element": "action",
    "env": build_env("ambient", "soft", "warm_single_lamp_harsh_stairway_light", "lamp_and_stairway_overhead", "dramatic_split_lighting_on_stairs",
                     temp_feel="volatile",
                     materials=["stair railing", "plastic ring", "carpet", "door frame"],
                     fg=["Molly at top of stairs, fists clenched, tears"], mg="ring in mid-air / bouncing off Greg's chest", bg="stairway, living room below"),
    "comp": build_comp("F18", {"shot": "low_angle_looking_up_stairs", "angle": "low", "movement": "handheld_reactive", "lens": "28mm T2.8"}),
})

# ─── BEAT 17: Greg picks up ring — sterilization line ────────────────────────

# f_052: Greg picks up ring, Julie pleads, Greg walks away
frames_data.append({
    "frame_id": "f_052", "sequence_index": 52, "formula_tag": "F11",
    "narrative_beat": "Silence after the slam. Greg bends down slowly and picks up the plastic ring from the carpet. He stares at it in his palm — this tiny, cheap, ridiculous thing that means everything. Julie's eyes plead from the couch. Greg, hollow: 'I want her sterilized before anything happens.' He closes his fist around the ring and walks away. Julie alone in the living room. Her hand covers her mouth. Her eyes close.",
    "source_text": "Greg picks up ring. Stares at it. Greg: 'I want her sterilized before anything happens.' Walks away. Julie alone. Hand covers mouth. Eyes close.",
    "location_id": "loc_012_molly_house_living",
    "is_dialogue": True,
    "suggested_duration": 15,
    "action_summary": "Greg bends and picks up the plastic ring from the carpet, stares at it — delivers the sterilization line hollow and walks away, leaving Julie alone, hand to mouth, eyes closing",
    "emotional_arc": "falling", "visual_flow_element": "weight",
    "env": build_env("side_left", "soft", "warm_single_lamp_fading", "single_lamp", "deepening_shadows_as_greg_walks_away",
                     temp_feel="cold",
                     materials=["plastic ring on carpet", "carpet fibers", "skin", "lamp light"],
                     fg=["plastic ring in Greg's palm"], mg="Julie on couch, hand to mouth", bg="Greg's back receding into dark hallway"),
    "comp": build_comp("F11", {"shot": "close_up_ring_to_wide", "movement": "slow_pull_back", "lens": "100mm T2.0 to 35mm T4.0"}),
})

# ═══════════════════════════════════════════════════════════════════════════════
# PROCESS FRAMES: Link, create FrameNodes, register in graph
# ═══════════════════════════════════════════════════════════════════════════════

for i, f in enumerate(frames_data):
    # Link to Scene 1 ending for first frame
    if i == 0:
        f["previous_frame_id"] = "f_028"
        # Update f_028's next pointer
        if "f_028" in graph.frames:
            graph.frames["f_028"].next_frame_id = "f_029"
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

print(f"Scene 2: {len(frames_data)} frames upserted (f_029-f_052)")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE NODES — d_025 through d_056
# ═══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    # f_029: Drew shouting on bike
    {"dialogue_id": "d_025", "order": 25, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_029", "end_frame": "f_029", "primary_visual_frame": "f_029",
     "line": "[shouting at sky, ecstatic, pedaling | ENV: outdoor, far, shouting] She said YES! I'm getting married!",
     "raw_line": "She said YES! I'm getting married!",
     "performance_direction": "shouting at the sky, ecstatic, pedaling wildly",
     "env_location": "outdoor", "env_distance": "far", "env_intensity": "shouting"},

    # f_031: Drew bursts in
    {"dialogue_id": "d_026", "order": 26, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_031", "end_frame": "f_031", "primary_visual_frame": "f_031",
     "line": "[bursting through door, arms wide, breathless | ENV: indoor, far, shouting] She said YES!!!",
     "raw_line": "She said YES!!!",
     "performance_direction": "bursting through door, breathless with joy",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "shouting"},

    # f_032: Tyler and Drew
    {"dialogue_id": "d_027", "order": 27, "speaker": "Tyler", "cast_id": "cast_005_tyler",
     "start_frame": "f_032", "end_frame": "f_032", "primary_visual_frame": "f_032",
     "line": "[scrambling upright, confused | ENV: indoor, close, normal] Slow down! Say it slow.",
     "raw_line": "Slow down! Say it slow.",
     "performance_direction": "scrambling upright from couch, shirt crooked, confused",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    # f_033: Tyler announces, Katie reacts
    {"dialogue_id": "d_028", "order": 28, "speaker": "Tyler", "cast_id": "cast_005_tyler",
     "start_frame": "f_033", "end_frame": "f_033", "primary_visual_frame": "f_033",
     "line": "[turning to Serena, grinning huge | ENV: indoor, medium, loud] Big brother's gettin' hitched!",
     "raw_line": "Big brother's gettin' hitched!",
     "performance_direction": "turning to Serena with huge grin",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "loud"},

    {"dialogue_id": "d_029", "order": 29, "speaker": "Katie", "cast_id": "cast_007_katie",
     "start_frame": "f_033", "end_frame": "f_033", "primary_visual_frame": "f_033",
     "line": "[clasping hands, warm and genuine | ENV: indoor, close, normal] That is so sweet!",
     "raw_line": "That is so sweet!",
     "performance_direction": "clasping hands together, warm and genuine",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    # f_034: Serena's challenge, Drew's group hug
    {"dialogue_id": "d_030", "order": 30, "speaker": "Serena", "cast_id": "cast_006_serena",
     "start_frame": "f_034", "end_frame": "f_034", "primary_visual_frame": "f_034",
     "line": "[trying to compose, alarm breaking through | ENV: indoor, close, tense] Do Molly's parents know about this?!",
     "raw_line": "Do Molly's parents know about this?!",
     "performance_direction": "trying to compose herself, alarm breaking through",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "tense"},

    {"dialogue_id": "d_031", "order": 31, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_034", "end_frame": "f_034", "primary_visual_frame": "f_034",
     "line": "[steamrolling past, explosive joy | ENV: indoor, close, shouting] I'M GETTING MARRIED! GROUP HUG!!!",
     "raw_line": "I'M GETTING MARRIED! GROUP HUG!!!",
     "performance_direction": "steamrolling past the question, explosive joy, grabbing everyone",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "shouting"},

    # f_036: Drew quoting Romeo
    {"dialogue_id": "d_032", "order": 32, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_036", "end_frame": "f_036", "primary_visual_frame": "f_036",
     "line": "[arms spread, theatrical, earnest | ENV: outdoor, far, projecting] But soft! What light through yonder window breaks!",
     "raw_line": "But soft! What light through yonder window breaks!",
     "performance_direction": "arms spread wide, theatrical but earnest, quoting Romeo",
     "env_location": "outdoor", "env_distance": "far", "env_intensity": "projecting"},

    # f_037: Drew and Molly backyard exchange
    {"dialogue_id": "d_033", "order": 33, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_037", "end_frame": "f_037", "primary_visual_frame": "f_037",
     "line": "[looking up, vulnerable and tender | ENV: outdoor, medium, soft] I couldn't sleep. I can't stop thinking about you.",
     "raw_line": "I couldn't sleep. I can't stop thinking about you.",
     "performance_direction": "looking up at her window, vulnerable and tender",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "soft"},

    {"dialogue_id": "d_034", "order": 34, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_037", "end_frame": "f_037", "primary_visual_frame": "f_037",
     "line": "[leaning out window, laughing, beckoning | ENV: outdoor, medium, warm] Get your cute little face up here Romeo.",
     "raw_line": "Get your cute little face up here Romeo.",
     "performance_direction": "leaning out window, laughing, beckoning",
     "env_location": "outdoor", "env_distance": "medium", "env_intensity": "warm"},

    {"dialogue_id": "d_035", "order": 35, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_037", "end_frame": "f_037", "primary_visual_frame": "f_037",
     "line": "[spotting ladder, pure innocent excitement | ENV: outdoor, close, normal] Awesome! I love Christmas!",
     "raw_line": "Awesome! I love Christmas!",
     "performance_direction": "spotting the ladder, eyes lighting up, pure innocent excitement",
     "env_location": "outdoor", "env_distance": "close", "env_intensity": "normal"},

    # f_039: Drew and Molly in tent — babies talk
    {"dialogue_id": "d_036", "order": 36, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_039", "end_frame": "f_039", "primary_visual_frame": "f_039",
     "line": "[whispering, awed, flashlight lit | ENV: indoor, intimate, whisper] How many babies should we have?",
     "raw_line": "How many babies should we have?",
     "performance_direction": "whispering with awe, flashlight casting upward shadows",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_037", "order": 37, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_039", "end_frame": "f_039", "primary_visual_frame": "f_039",
     "line": "[holding up two fingers, beaming | ENV: indoor, intimate, whisper] Maybe two!",
     "raw_line": "Maybe two!",
     "performance_direction": "holding up two fingers, beaming with delight",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    {"dialogue_id": "d_038", "order": 38, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_039", "end_frame": "f_039", "primary_visual_frame": "f_039",
     "line": "[excited, counting on fingers | ENV: indoor, intimate, whisper] We could name them after the Power Rangers!",
     "raw_line": "We could name them after the Power Rangers!",
     "performance_direction": "excited, counting on fingers",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    # f_040: Molly asks about Elvis
    {"dialogue_id": "d_039", "order": 39, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_040", "end_frame": "f_040", "primary_visual_frame": "f_040",
     "line": "[tilting head, dreamy | ENV: indoor, intimate, whisper] Drew... could we have Elvis at our wedding?",
     "raw_line": "Drew... could we have Elvis at our wedding?",
     "performance_direction": "tilting her head, dreamy and curious",
     "env_location": "indoor", "env_distance": "intimate", "env_intensity": "whisper"},

    # f_043: Drew singing Elvis
    {"dialogue_id": "d_040", "order": 40, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_043", "end_frame": "f_043", "primary_visual_frame": "f_043",
     "line": "[singing into karaoke mic, eyes closed, off-key but sincere | ENV: indoor, close, soft] Take my hand, take my whole life too... for I can't help falling in love with you.",
     "raw_line": "Take my hand, take my whole life too... for I can't help falling in love with you.",
     "performance_direction": "singing into toy karaoke mic, eyes closed, off-key but totally sincere",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "soft"},

    # f_044: Greg — "Oh my God"
    {"dialogue_id": "d_041", "order": 41, "speaker": "Greg", "cast_id": "cast_003_greg",
     "start_frame": "f_044", "end_frame": "f_044", "primary_visual_frame": "f_044",
     "line": "[in doorway, hand on switch, shock and anger | ENV: indoor, medium, sharp] Oh my God.",
     "raw_line": "Oh my God.",
     "performance_direction": "standing in doorway, hand on light switch, shock bleeding into anger",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "sharp"},

    # f_046: Serena and Drew in car
    {"dialogue_id": "d_042", "order": 42, "speaker": "Serena", "cast_id": "cast_006_serena",
     "start_frame": "f_046", "end_frame": "f_046", "primary_visual_frame": "f_046",
     "line": "[gripping wheel, measured pain | ENV: indoor, close, quiet] Drew... why?",
     "raw_line": "Drew... why?",
     "performance_direction": "gripping steering wheel, measured pain",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_043", "order": 43, "speaker": "Drew", "cast_id": "cast_001_drew",
     "start_frame": "f_046", "end_frame": "f_046", "primary_visual_frame": "f_046",
     "line": "[arms crossed, defensive, small | ENV: indoor, close, quiet] We were just playing a game.",
     "raw_line": "We were just playing a game.",
     "performance_direction": "arms crossed, defensive, voice small",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_044", "order": 44, "speaker": "Serena", "cast_id": "cast_006_serena",
     "start_frame": "f_046", "end_frame": "f_046", "primary_visual_frame": "f_046",
     "line": "[turning to face him, exhausted frustration | ENV: indoor, close, quiet] You don't get it, do you.",
     "raw_line": "You don't get it, do you.",
     "performance_direction": "turning to face him, exhausted frustration",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    # f_048: Greg and Julie — argument begins
    {"dialogue_id": "d_045", "order": 45, "speaker": "Greg", "cast_id": "cast_003_greg",
     "start_frame": "f_048", "end_frame": "f_048", "primary_visual_frame": "f_048",
     "line": "[pacing, hand in hair, furious | ENV: indoor, medium, loud] She's never seeing that boy again.",
     "raw_line": "She's never seeing that boy again.",
     "performance_direction": "pacing, hand in hair, furious and certain",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "loud"},

    {"dialogue_id": "d_046", "order": 46, "speaker": "Greg", "cast_id": "cast_003_greg",
     "start_frame": "f_048", "end_frame": "f_048", "primary_visual_frame": "f_048",
     "line": "[gesturing wildly, contempt | ENV: indoor, medium, loud] He gave her a TOY RING.",
     "raw_line": "He gave her a TOY RING.",
     "performance_direction": "gesturing wildly, voice dripping with contempt",
     "env_location": "indoor", "env_distance": "medium", "env_intensity": "loud"},

    # f_049: Julie pushes back, Greg fires back
    {"dialogue_id": "d_047", "order": 47, "speaker": "Julie", "cast_id": "cast_004_julie",
     "start_frame": "f_049", "end_frame": "f_049", "primary_visual_frame": "f_049",
     "line": "[steady, unflinching, cutting | ENV: indoor, close, measured] You're not talking like her father. You're talking like a man who's scared.",
     "raw_line": "You're not talking like her father. You're talking like a man who's scared.",
     "performance_direction": "steady, unflinching, cutting through his anger",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "measured"},

    {"dialogue_id": "d_048", "order": 48, "speaker": "Julie", "cast_id": "cast_004_julie",
     "start_frame": "f_049", "end_frame": "f_049", "primary_visual_frame": "f_049",
     "line": "[firm, gentle force | ENV: indoor, close, normal] She's twenty-seven years old.",
     "raw_line": "She's twenty-seven years old.",
     "performance_direction": "firm, letting the fact speak",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_049", "order": 49, "speaker": "Julie", "cast_id": "cast_004_julie",
     "start_frame": "f_049", "end_frame": "f_049", "primary_visual_frame": "f_049",
     "line": "[quiet conviction, pleading | ENV: indoor, close, quiet] I think he's capable of loving her.",
     "raw_line": "I think he's capable of loving her.",
     "performance_direction": "quiet conviction, almost pleading",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_050", "order": 50, "speaker": "Greg", "cast_id": "cast_003_greg",
     "start_frame": "f_049", "end_frame": "f_049", "primary_visual_frame": "f_049",
     "line": "[sharp, biting, defensive | ENV: indoor, close, loud] What he is capable of, is climbing through her damn window and getting our daughter pregnant.",
     "raw_line": "What he is capable of, is climbing through her damn window and getting our daughter pregnant.",
     "performance_direction": "sharp, biting, firing back defensively",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "loud"},

    # f_050: Greg cracks
    {"dialogue_id": "d_051", "order": 51, "speaker": "Greg", "cast_id": "cast_003_greg",
     "start_frame": "f_050", "end_frame": "f_050", "primary_visual_frame": "f_050",
     "line": "[voice dropping, raw, breaking | ENV: indoor, close, quiet] There's a day coming when we won't be here...",
     "raw_line": "There's a day coming when we won't be here...",
     "performance_direction": "voice dropping, raw, composure cracking to reveal terror underneath",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    # f_051: Molly confrontation
    {"dialogue_id": "d_052", "order": 52, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_051", "end_frame": "f_051", "primary_visual_frame": "f_051",
     "line": "[screaming, tears streaming, accusing | ENV: indoor, far, shouting] You LIED, Papa!",
     "raw_line": "You LIED, Papa!",
     "performance_direction": "screaming from top of stairs, tears streaming, accusing",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "shouting"},

    {"dialogue_id": "d_053", "order": 53, "speaker": "Molly", "cast_id": "cast_002_molly",
     "start_frame": "f_051", "end_frame": "f_051", "primary_visual_frame": "f_051",
     "line": "[fierce, broken, defiant | ENV: indoor, far, shouting] I love him, Papa! You can't keep him from me!",
     "raw_line": "I love him, Papa! You can't keep him from me!",
     "performance_direction": "fierce and broken, hurling ring, defiant through tears",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "shouting"},

    # f_052: Greg's sterilization line
    {"dialogue_id": "d_054", "order": 54, "speaker": "Greg", "cast_id": "cast_003_greg",
     "start_frame": "f_052", "end_frame": "f_052", "primary_visual_frame": "f_052",
     "line": "[hollow, drained, staring at ring | ENV: indoor, close, quiet] I want her sterilized before anything happens.",
     "raw_line": "I want her sterilized before anything happens.",
     "performance_direction": "hollow, drained of all anger, staring at ring in palm",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},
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

print(f"  Dialogue: {len(dialogue_data)} lines (d_025-d_054)")

# ═══════════════════════════════════════════════════════════════════════════════
# CAST FRAME STATES
# ═══════════════════════════════════════════════════════════════════════════════

# --- Drew states ---

drew_states = [
    ("f_029", {"frame_role": "subject", "posture": "sitting", "emotion": "ecstatic_uncontainable", "emotion_intensity": 1.0,
               "spatial_position": "center_frame", "facing_direction": "forward_down_street", "eye_direction": "skyward",
               "action": "pedals_wildly_shouting_engagement_news_at_sky",
               "clothing_state": "casual",
               "props_interacted": ["prop_004_drews_bike"]}),
    ("f_030", {"frame_role": "subject", "posture": "standing", "emotion": "buzzing_momentum", "emotion_intensity": 0.95,
               "action": "leaps_off_bike_sprints_for_door",
               "spatial_position": "foreground_moving", "facing_direction": "toward_house",
               "props_interacted": ["prop_004_drews_bike"]}),
    ("f_031", {"frame_role": "subject", "posture": "standing", "emotion": "explosive_joy", "emotion_intensity": 1.0,
               "action": "bursts_through_front_door_arms_wide",
               "spatial_position": "doorway_backlit", "facing_direction": "into_room"}),
    ("f_032", {"frame_role": "subject", "posture": "standing", "emotion": "vibrating_excitement", "emotion_intensity": 1.0,
               "action": "explains_ring_proposal_vibrating_in_place_gets_bro_hugged",
               "spatial_position": "center_frame", "facing_direction": "toward_tyler"}),
    ("f_033", {"frame_role": "subject", "posture": "standing", "emotion": "glowing_pride", "emotion_intensity": 0.95,
               "action": "bounces_on_toes_glowing_with_news",
               "spatial_position": "center_frame", "facing_direction": "toward_serena"}),
    ("f_034", {"frame_role": "subject", "posture": "standing", "emotion": "oblivious_joy", "emotion_intensity": 1.0,
               "action": "steamrolls_past_question_grabs_everyone_for_group_hug",
               "spatial_position": "center_of_group", "facing_direction": "toward_group"}),
    ("f_036", {"frame_role": "subject", "posture": "standing", "emotion": "theatrical_romance", "emotion_intensity": 0.9,
               "action": "stands_in_moonlight_arms_spread_quoting_romeo",
               "spatial_position": "center_frame_below", "facing_direction": "upward_toward_window",
               "eye_direction": "at_mollys_window"}),
    ("f_037", {"frame_role": "subject", "posture": "standing", "emotion": "tender_vulnerability", "emotion_intensity": 0.85,
               "action": "holds_up_turkey_sandwich_spots_ladder_celebrates_christmas",
               "spatial_position": "below_window", "facing_direction": "upward_toward_molly",
               "eye_direction": "at_molly_above",
               "props_held": ["prop_007_turkey_sandwich"]}),
    ("f_039", {"frame_role": "subject", "posture": "sitting", "emotion": "wonder_filled_planning", "emotion_intensity": 0.8,
               "action": "whispers_about_babies_counts_on_fingers_power_rangers",
               "spatial_position": "inside_tent_left", "facing_direction": "toward_molly",
               "eye_direction": "at_molly"}),
    ("f_040", {"frame_role": "subject", "posture": "sitting", "emotion": "delighted_wonder", "emotion_intensity": 0.85,
               "action": "eyes_widen_at_elvis_idea_grin_spreading",
               "spatial_position": "inside_tent_left", "facing_direction": "toward_molly",
               "eye_direction": "at_molly"}),
    ("f_043", {"frame_role": "subject", "posture": "sitting", "emotion": "total_sincerity", "emotion_intensity": 1.0,
               "action": "sings_elvis_into_karaoke_mic_eyes_closed",
               "spatial_position": "inside_tent", "facing_direction": "toward_molly",
               "eye_direction": "closed",
               "props_held": ["prop_006_karaoke_mic"]}),
    ("f_044", {"frame_role": "subject", "posture": "sitting", "emotion": "frozen_terror", "emotion_intensity": 0.9,
               "action": "freezes_mid_song_eyes_wide_caught",
               "spatial_position": "inside_tent", "facing_direction": "toward_door",
               "eye_direction": "at_greg_in_doorway",
               "props_held": ["prop_006_karaoke_mic"]}),
    ("f_046", {"frame_role": "subject", "posture": "sitting", "emotion": "defensive_confusion", "emotion_intensity": 0.7,
               "action": "sits_arms_crossed_chin_down_insists_it_was_a_game",
               "spatial_position": "passenger_seat", "facing_direction": "forward",
               "eye_direction": "downward"}),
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
    ("f_035", {"frame_role": "subject", "posture": "sitting", "emotion": "cozy_contentment", "emotion_intensity": 0.5,
               "spatial_position": "center_frame_on_bed", "facing_direction": "toward_tv",
               "eye_direction": "at_tv_screen",
               "action": "sits_cross_legged_eating_popcorn_mouthing_rom_com_dialogue",
               "clothing_state": "pajamas"}),
    ("f_036", {"frame_role": "subject", "posture": "leaning", "emotion": "surprised_delight", "emotion_intensity": 0.8,
               "action": "pushes_window_open_leans_out_grinning",
               "spatial_position": "upper_frame_window", "facing_direction": "downward_toward_drew",
               "eye_direction": "at_drew_below"}),
    ("f_037", {"frame_role": "subject", "posture": "leaning", "emotion": "playful_affection", "emotion_intensity": 0.85,
               "action": "laughs_beckons_drew_up_invites_him",
               "spatial_position": "upper_frame_window", "facing_direction": "downward_toward_drew",
               "eye_direction": "at_drew_below"}),
    ("f_039", {"frame_role": "subject", "posture": "sitting", "emotion": "dreamy_excitement", "emotion_intensity": 0.8,
               "action": "holds_up_two_fingers_beaming_discusses_babies",
               "spatial_position": "inside_tent_right", "facing_direction": "toward_drew",
               "eye_direction": "at_drew"}),
    ("f_040", {"frame_role": "subject", "posture": "sitting", "emotion": "dreamy_curiosity", "emotion_intensity": 0.75,
               "action": "tilts_head_asks_about_elvis_at_wedding",
               "spatial_position": "inside_tent_right", "facing_direction": "toward_drew",
               "eye_direction": "at_drew"}),
    ("f_043", {"frame_role": "subject", "posture": "sitting", "emotion": "love_struck_bliss", "emotion_intensity": 0.95,
               "action": "mouths_elvis_lyrics_alongside_drew_eyes_glistening",
               "spatial_position": "inside_tent_right", "facing_direction": "toward_drew",
               "eye_direction": "at_drew",
               "props_held": ["prop_001_plastic_ring"]}),
    ("f_044", {"frame_role": "subject", "posture": "sitting", "emotion": "frozen_terror", "emotion_intensity": 0.9,
               "action": "freezes_eyes_wide_caught_by_father",
               "spatial_position": "inside_tent", "facing_direction": "toward_door",
               "eye_direction": "at_greg_in_doorway",
               "props_held": ["prop_001_plastic_ring"]}),
    ("f_047", {"frame_role": "subject", "posture": "lying", "emotion": "devastated_sobbing", "emotion_intensity": 1.0,
               "action": "lies_face_down_pillow_over_head_shoulders_heaving_flinching_at_shouts",
               "spatial_position": "on_bed", "facing_direction": "face_down",
               "eye_direction": "hidden",
               "clothing_state": "pajamas"}),
    ("f_051", {"frame_role": "subject", "posture": "standing", "emotion": "furious_heartbreak", "emotion_intensity": 1.0,
               "action": "storms_to_stairs_screams_yanks_ring_off_hurls_at_greg_runs_slams_door",
               "spatial_position": "top_of_stairs", "facing_direction": "downward_toward_greg",
               "eye_direction": "at_greg_below",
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

print(f"  Molly: {len(molly_states)} frame states")

# --- Greg states ---

greg_states = [
    ("f_038", {"frame_role": "subject", "posture": "sitting", "emotion": "quiet_focus", "emotion_intensity": 0.3,
               "spatial_position": "propped_in_bed", "facing_direction": "toward_laptop",
               "eye_direction": "at_laptop_screen",
               "action": "types_on_laptop_pauses_at_thump_dismisses_it",
               "props_interacted": ["prop_laptop"]}),
    ("f_041", {"frame_role": "subject", "posture": "sitting", "emotion": "growing_suspicion", "emotion_intensity": 0.6,
               "action": "shuts_laptop_swings_legs_off_bed_bare_feet_on_floor",
               "spatial_position": "edge_of_bed", "facing_direction": "toward_door",
               "eye_direction": "toward_ceiling"}),
    ("f_042", {"frame_role": "subject", "posture": "walking", "emotion": "suspicious_dread", "emotion_intensity": 0.7,
               "action": "pads_barefoot_upstairs_deliberate_quiet_steps",
               "spatial_position": "ascending_stairs", "facing_direction": "upward",
               "eye_direction": "at_mollys_door"}),
    ("f_044", {"frame_role": "subject", "posture": "standing", "emotion": "shock_to_anger", "emotion_intensity": 0.9,
               "action": "stands_in_doorway_hand_on_light_switch_says_oh_my_god",
               "spatial_position": "doorway", "facing_direction": "into_room",
               "eye_direction": "at_drew_and_molly_in_tent"}),
    ("f_048", {"frame_role": "subject", "posture": "walking", "emotion": "furious_certainty", "emotion_intensity": 0.9,
               "action": "paces_carpet_hand_in_hair_declares_never_seeing_that_boy",
               "spatial_position": "pacing_center", "facing_direction": "varying",
               "eye_direction": "unfocused_pacing"}),
    ("f_049", {"frame_role": "subject", "posture": "standing", "emotion": "defensive_fury", "emotion_intensity": 0.95,
               "action": "stops_pacing_fires_back_about_window_and_pregnancy",
               "spatial_position": "center_frame_frozen", "facing_direction": "toward_julie",
               "eye_direction": "at_julie"}),
    ("f_050", {"frame_role": "subject", "posture": "standing", "emotion": "raw_terror_beneath_anger", "emotion_intensity": 1.0,
               "action": "composure_fractures_voice_drops_hand_covers_face",
               "spatial_position": "center_frame", "facing_direction": "toward_julie",
               "eye_direction": "at_floor_then_covered"}),
    ("f_051", {"frame_role": "object", "posture": "standing", "emotion": "stunned_impact", "emotion_intensity": 0.8,
               "action": "ring_bounces_off_chest_stands_frozen_as_molly_screams",
               "spatial_position": "bottom_of_stairs", "facing_direction": "upward_toward_molly",
               "eye_direction": "at_molly_on_stairs"}),
    ("f_052", {"frame_role": "subject", "posture": "kneeling", "emotion": "hollow_resolve", "emotion_intensity": 0.7,
               "action": "bends_picks_up_ring_stares_at_it_delivers_sterilization_line_walks_away",
               "spatial_position": "floor_then_walking_away", "facing_direction": "downward_then_away",
               "eye_direction": "at_ring_in_palm",
               "props_held": ["prop_001_plastic_ring"]}),
]

for fid, mutations in greg_states:
    state = CastFrameState(
        cast_id="cast_003_greg",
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
        provenance=prov(f"Greg state at {fid}"),
    )
    key = f"cast_003_greg@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Greg: {len(greg_states)} frame states")

# --- Julie states ---

julie_states = [
    ("f_048", {"frame_role": "subject", "posture": "sitting", "emotion": "steady_resolve", "emotion_intensity": 0.7,
               "spatial_position": "couch_edge", "facing_direction": "toward_greg",
               "eye_direction": "at_greg_pacing",
               "action": "sits_on_couch_edge_hands_clasped_watching_greg_pushing_back"}),
    ("f_049", {"frame_role": "subject", "posture": "sitting", "emotion": "unflinching_conviction", "emotion_intensity": 0.9,
               "action": "holds_gregs_gaze_calls_out_his_fear_argues_for_drew",
               "spatial_position": "couch_edge", "facing_direction": "toward_greg",
               "eye_direction": "at_greg"}),
    ("f_050", {"frame_role": "subject", "posture": "sitting", "emotion": "heartbreak_empathy", "emotion_intensity": 0.9,
               "action": "eyes_fill_with_tears_watching_greg_crack",
               "spatial_position": "couch", "facing_direction": "toward_greg",
               "eye_direction": "at_greg"}),
    ("f_051", {"frame_role": "background", "posture": "sitting", "emotion": "anguished_witness", "emotion_intensity": 0.8,
               "action": "watches_molly_and_greg_confrontation_from_couch",
               "spatial_position": "couch_background", "facing_direction": "toward_stairs",
               "eye_direction": "at_molly_on_stairs"}),
    ("f_052", {"frame_role": "subject", "posture": "sitting", "emotion": "devastated_silence", "emotion_intensity": 1.0,
               "action": "eyes_plead_then_hand_covers_mouth_eyes_close_alone",
               "spatial_position": "couch", "facing_direction": "toward_greg_then_alone",
               "eye_direction": "at_greg_then_closed"}),
]

for fid, mutations in julie_states:
    state = CastFrameState(
        cast_id="cast_004_julie",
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
        provenance=prov(f"Julie state at {fid}"),
    )
    key = f"cast_004_julie@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Julie: {len(julie_states)} frame states")

# --- Tyler states ---

tyler_states = [
    ("f_031", {"frame_role": "subject", "posture": "sitting", "emotion": "startled_mid_makeout", "emotion_intensity": 0.6,
               "spatial_position": "on_couch", "facing_direction": "toward_door",
               "action": "mid_makeout_snaps_apart_at_door_bang"}),
    ("f_032", {"frame_role": "subject", "posture": "standing", "emotion": "confusion_to_pure_joy", "emotion_intensity": 0.95,
               "action": "scrambles_upright_demands_slow_down_launches_into_bro_hug_lifts_drew",
               "spatial_position": "center_frame", "facing_direction": "toward_drew"}),
    ("f_033", {"frame_role": "partial", "posture": "standing", "emotion": "proud_excitement", "emotion_intensity": 0.9,
               "action": "turns_to_serena_announces_hitched",
               "spatial_position": "beside_drew", "facing_direction": "toward_serena"}),
    ("f_034", {"frame_role": "partial", "posture": "standing", "emotion": "enthusiastic_squeeze", "emotion_intensity": 0.85,
               "action": "squeezes_in_group_hug",
               "spatial_position": "in_group_hug", "facing_direction": "toward_group"}),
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

# --- Serena states ---

serena_states = [
    ("f_033", {"frame_role": "subject", "posture": "standing", "emotion": "forced_smile_alarm", "emotion_intensity": 0.6,
               "spatial_position": "hallway_entrance", "facing_direction": "toward_drew",
               "action": "appears_from_hallway_in_scrubs_towel_on_head_smile_half_beat_late",
               "clothing_state": "nurse_scrubs_towel"}),
    ("f_034", {"frame_role": "subject", "posture": "standing", "emotion": "deep_conflict_masked", "emotion_intensity": 0.8,
               "action": "asks_about_mollys_parents_pulled_into_group_hug_face_conflicted_over_shoulder",
               "spatial_position": "in_group_hug_edge", "facing_direction": "past_group",
               "eye_direction": "distant_conflicted",
               "clothing_state": "nurse_scrubs_towel"}),
    ("f_045", {"frame_role": "subject", "posture": "sitting", "emotion": "weary_dread", "emotion_intensity": 0.7,
               "action": "drives_car_into_driveway_cuts_engine",
               "spatial_position": "drivers_seat", "facing_direction": "forward"}),
    ("f_046", {"frame_role": "subject", "posture": "sitting", "emotion": "exhausted_frustration_love", "emotion_intensity": 0.85,
               "action": "grips_wheel_asks_why_tells_drew_he_doesnt_get_it_slams_door_exits",
               "spatial_position": "drivers_seat", "facing_direction": "toward_drew",
               "eye_direction": "at_drew"}),
]

for fid, mutations in serena_states:
    state = CastFrameState(
        cast_id="cast_006_serena",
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
        provenance=prov(f"Serena state at {fid}"),
    )
    key = f"cast_006_serena@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Serena: {len(serena_states)} frame states")

# --- Katie states ---

katie_states = [
    ("f_031", {"frame_role": "partial", "posture": "sitting", "emotion": "startled_amused", "emotion_intensity": 0.5,
               "spatial_position": "on_couch", "facing_direction": "toward_door",
               "action": "mid_makeout_snaps_apart_at_door_bang"}),
    ("f_032", {"frame_role": "partial", "posture": "sitting", "emotion": "warm_amusement", "emotion_intensity": 0.7,
               "action": "watches_from_couch_grinning_straightening_hair",
               "spatial_position": "on_couch", "facing_direction": "toward_drew_and_tyler"}),
    ("f_033", {"frame_role": "partial", "posture": "sitting", "emotion": "genuine_warmth", "emotion_intensity": 0.7,
               "action": "clasps_hands_says_thats_so_sweet",
               "spatial_position": "on_couch", "facing_direction": "toward_drew"}),
    ("f_034", {"frame_role": "partial", "posture": "standing", "emotion": "laughing_warmth", "emotion_intensity": 0.7,
               "action": "laughs_in_group_hug",
               "spatial_position": "in_group_hug", "facing_direction": "toward_group"}),
]

for fid, mutations in katie_states:
    state = CastFrameState(
        cast_id="cast_007_katie",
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
        provenance=prov(f"Katie state at {fid}"),
    )
    key = f"cast_007_katie@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print(f"  Katie: {len(katie_states)} frame states")

# ═══════════════════════════════════════════════════════════════════════════════
# PROP FRAME STATES
# ═══════════════════════════════════════════════════════════════════════════════

# Plastic ring — on Molly's finger through tent scenes
ring_tent = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_039",
    condition="intact", condition_detail="Plastic ring on Molly's finger, catching flashlight glow inside tent",
    holder_cast_id="cast_002_molly", spatial_position="on_molly_ring_finger",
    visibility="visible",
    frame_role="passive_present",
    provenance=Provenance(source_prose_chunk="Ring on Molly's finger in tent", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_001_plastic_ring@f_039"] = ring_tent

# Ring — flashlight catches it during Elvis song
ring_elvis = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_043",
    condition="intact", condition_detail="Flashlight catches the ring on Molly's finger, sparkling like a real diamond",
    holder_cast_id="cast_002_molly", spatial_position="on_molly_ring_finger",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Flashlight catching the ring on her finger", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_001_plastic_ring@f_043"] = ring_elvis
if "f_043" in graph.frames: graph.frames["f_043"].prop_states.append(ring_elvis)

# Ring — Molly yanks off and throws at Greg
ring_thrown = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_051",
    condition="intact", condition_detail="Ring yanked off finger and hurled at Greg, bounces off his chest",
    holder_cast_id=None, spatial_position="in_flight_then_on_floor",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Yanks ring off finger, throws it at Greg", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_001_plastic_ring@f_051"] = ring_thrown
if "f_051" in graph.frames: graph.frames["f_051"].prop_states.append(ring_thrown)

# Ring — Greg picks it up
ring_greg = PropFrameState(
    prop_id="prop_001_plastic_ring", frame_id="f_052",
    condition="intact", condition_detail="Plastic ring in Greg's palm — tiny, cheap, meaning everything",
    holder_cast_id="cast_003_greg", spatial_position="in_greg_palm",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Greg bends down and picks up the plastic ring", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_001_plastic_ring@f_052"] = ring_greg
if "f_052" in graph.frames: graph.frames["f_052"].prop_states.append(ring_greg)

# Drew's bike — neighborhood ride
bike_ride = PropFrameState(
    prop_id="prop_004_drews_bike", frame_id="f_029",
    condition="intact", condition_detail="Drew pedaling wildly down suburban street",
    holder_cast_id="cast_001_drew", spatial_position="being_ridden",
    visibility="visible",
    frame_role="active_held",
    provenance=Provenance(source_prose_chunk="Drew pedals wildly down the street", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_004_drews_bike@f_029"] = bike_ride
if "f_029" in graph.frames: graph.frames["f_029"].prop_states.append(bike_ride)

# Drew's bike — clattering in driveway
bike_clatter = PropFrameState(
    prop_id="prop_004_drews_bike", frame_id="f_030",
    condition="intact", condition_detail="Bike clattering against garage after Drew leaps off",
    holder_cast_id=None, spatial_position="clattering_against_garage",
    visibility="visible",
    frame_role="passive_present",
    provenance=Provenance(source_prose_chunk="He leaps off before the bike fully stops, letting it clatter", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_004_drews_bike@f_030"] = bike_clatter

# Karaoke mic — Drew singing Elvis
mic_elvis = PropFrameState(
    prop_id="prop_006_karaoke_mic", frame_id="f_043",
    condition="intact", condition_detail="Toy karaoke mic held to Drew's lips as he sings Elvis",
    holder_cast_id="cast_001_drew", spatial_position="at_drew_lips",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Drew holds the toy karaoke mic to his lips", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_006_karaoke_mic@f_043"] = mic_elvis
if "f_043" in graph.frames: graph.frames["f_043"].prop_states.append(mic_elvis)

# Karaoke mic — busted scene
mic_busted = PropFrameState(
    prop_id="prop_006_karaoke_mic", frame_id="f_044",
    condition="intact", condition_detail="Karaoke mic frozen in Drew's hand as lights blaze on",
    holder_cast_id="cast_001_drew", spatial_position="in_drew_hand_frozen",
    visibility="visible",
    frame_role="passive_present",
    provenance=Provenance(source_prose_chunk="Drew and Molly freeze mid-song", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_006_karaoke_mic@f_044"] = mic_busted

# Turkey sandwich — Drew offers to Molly
sandwich_offer = PropFrameState(
    prop_id="prop_007_turkey_sandwich", frame_id="f_037",
    condition="intact", condition_detail="Turkey sandwich wrapped in foil held up like sacred offering in moonlight",
    holder_cast_id="cast_001_drew", spatial_position="held_up_in_moonlight",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="He offers a turkey sandwich", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_007_turkey_sandwich@f_037"] = sandwich_offer
if "f_037" in graph.frames: graph.frames["f_037"].prop_states.append(sandwich_offer)

# Princess tent — tent scenes
tent_tent = PropFrameState(
    prop_id="prop_012_princess_tent", frame_id="f_039",
    condition="intact", condition_detail="Pink princess tent set up in Molly's room, fabric walls glowing with flashlight",
    holder_cast_id=None, spatial_position="on_mollys_bedroom_floor",
    visibility="visible",
    frame_role="active_focal",
    provenance=Provenance(source_prose_chunk="Princess tent, flashlight glow", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_012_princess_tent@f_039"] = tent_tent
if "f_039" in graph.frames: graph.frames["f_039"].prop_states.append(tent_tent)

# Princess tent — busted scene, sagging
tent_busted = PropFrameState(
    prop_id="prop_012_princess_tent", frame_id="f_044",
    condition="intact", condition_detail="Tent fabric sagging under harsh overhead light",
    holder_cast_id=None, spatial_position="on_mollys_bedroom_floor",
    visibility="visible",
    frame_role="passive_present",
    provenance=Provenance(source_prose_chunk="The tent fabric sags", generated_by="morpheus", confidence=1.0),
)
graph.prop_frame_states["prop_012_princess_tent@f_044"] = tent_busted

print(f"  Prop states: {len([k for k in graph.prop_frame_states if any(f'f_0{i:02d}' in k for i in range(29, 53))])} for scene 2")

# ═══════════════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════════════════════

total_cast_states = len(drew_states) + len(molly_states) + len(greg_states) + len(julie_states) + len(tyler_states) + len(serena_states) + len(katie_states)
print(f"\nScene 2 complete:")
print(f"  Frames: {len(frames_data)} (f_029-f_052)")
print(f"  Dialogue: {len(dialogue_data)} lines (d_025-d_054)")
print(f"  Cast states: {total_cast_states}")
print(f"  Total frames in graph: {len(graph.frames)}")
print(f"  Total dialogue in graph: {len(graph.dialogue)}")
