# Stage C: Process Scene 1 — The Signal and the Stars
# Frames f_001 through f_021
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
# HELPER: Build FrameEnvironment from frame data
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
# HELPER: Build FrameComposition from formula tag
# ═══════════════════════════════════════════════════════════════════════════════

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
# SCENE 1 FRAMES
# ═══════════════════════════════════════════════════════════════════════════════

scene_id = "scene_01"
frames_data = []

# --- WATANABE SEQUENCE (f_001 - f_007) ---

frames_data.append({
    "frame_id": "f_001", "sequence_index": 1, "formula_tag": "F07",
    "narrative_beat": "Storm-lashed night. Rain hammers reinforced observatory windows in relentless sheets. Antenna array pulses rhythmically, skeletal metal fingers reaching into storm-tossed darkness. Lightning splits sky, revealing primeval mountain landscape — ancient, rain-slicked, indifferent to the small human structure at its base.",
    "source_text": "Rain hammers the reinforced observatory windows in relentless sheets. Each droplet catches the faint, rhythmic pulse of the antenna array.",
    "location_id": "loc_001_observatory",
    "suggested_duration": 8,
    "action_summary": "Lightning splits the sky over the rain-lashed observatory, antenna array pulsing rhythmically into the storm as rain hammers the reinforced windows",
    "emotional_arc": "rising", "visual_flow_element": "establishment",
    "env": build_env("ambient", "flickering", "cool_blue_green", "oscilloscope_displays_and_lightning", "harsh_intermittent_lightning_flashes",
                     particles="rain_droplets_on_glass", weather="storm", ambient="antenna_pulsing", temp_feel="cold",
                     materials=["reinforced glass", "metal antenna array", "concrete observatory"], fg=["rain-streaked window"], mg="antenna array field", bg="primeval mountain landscape in lightning flash"),
    "comp": build_comp("F07"),
})

frames_data.append({
    "frame_id": "f_002", "sequence_index": 2, "formula_tag": "F01",
    "narrative_beat": "Green phosphorescent glow from oscilloscope displays casting wan light across cavernous control room. Dr. Watanabe hunched over workstation, small island of light in surrounding dark. Wire-frame glasses reflect green waveform lines. Cold tea beside keyboard, steam long surrendered. Scent of ozone, old paper, overworked electronics.",
    "source_text": "Dr. Watanabe Watanabe sits hunched over his workstation, a small island of light in the surrounding dark. His wire-frame glasses reflect the green lines.",
    "location_id": "loc_001_observatory",
    "suggested_duration": 6,
    "action_summary": "Dr. Watanabe sits hunched at his workstation, fingers hovering trembling over the console, green oscilloscope lines reflected in his wire-frame glasses",
    "emotional_arc": "rising", "visual_flow_element": "weight",
    "env": build_env("side_left", "soft", "green_phosphorescent", "oscilloscope_displays", "deep_pools_of_green_on_face",
                     particles="dust_in_recycled_air", temp_feel="cold",
                     materials=["metal console", "glass display", "ceramic tea cup", "paper printouts", "keyboard plastic"],
                     fg=["cold tea cup", "keyboard", "trembling hands"], mg="oscilloscope banks with green waveforms", bg="cavernous dark control room"),
    "comp": build_comp("F01"),
})

frames_data.append({
    "frame_id": "f_003", "sequence_index": 3, "formula_tag": "F08",
    "narrative_beat": "Green oscilloscope waveform shifts. A flicker — faint but persistent — blossoming slowly, deliberately across the display. A sequence of prime numbers, clean and unmistakable, rising from chaotic cosmic static: 2. 3. 5. 7. 11. 13.",
    "source_text": "The waveform shifts. A sequence of prime numbers, clean and unmistakable, rising from chaotic static: 2. 3. 5. 7. 11. 13.",
    "location_id": "loc_001_observatory",
    "suggested_duration": 7,
    "action_summary": "The oscilloscope waveform shifts and blossoms — prime numbers 2, 3, 5, 7, 11, 13 emerging clean and unmistakable from chaotic static",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("ambient", "flickering", "green_phosphorescent", "oscilloscope_display", "green_glow_pulsing_brighter",
                     materials=["glass display", "phosphor coating"], fg=["oscilloscope screen with prime sequence"], mg="console banks", bg="dark control room"),
    "comp": build_comp("F08", {"shot": "extreme_close_up", "lens": "100mm T2.0 macro", "movement": "slow_push"}),
})

frames_data.append({
    "frame_id": "f_004", "sequence_index": 4, "formula_tag": "F10",
    "narrative_beat": "Watanabe's fingers fly across keys with desperate fumbling precision. Reboots primary receiver. Checks power cables with shaking hands. Each time pattern returns — clearer, stronger, more insistent. Palm presses flat against console edge, steadying himself.",
    "source_text": "He runs a diagnostic. Fingers fly across keys with desperate, fumbling precision. He reboots the primary receiver. Each time, the pattern returns.",
    "location_id": "loc_001_observatory",
    "suggested_duration": 6,
    "action_summary": "Watanabe's fingers fly across keys in desperate diagnostics — rebooting, checking cables, hands shaking — each time the pattern returns stronger, his palm pressing flat to steady himself",
    "emotional_arc": "rising", "visual_flow_element": "action",
    "env": build_env("side_left", "flickering", "green_phosphorescent", "oscilloscope_displays", "green_glow_intensifying",
                     materials=["keyboard plastic", "metal console", "power cables"], fg=["Watanabe's trembling hands on keys"], mg="console screens with returning signal", bg="dark control room"),
    "comp": build_comp("F10", {"shot": "medium_close_up", "movement": "handheld_urgent"}),
})

frames_data.append({
    "frame_id": "f_005", "sequence_index": 5, "formula_tag": "F08",
    "narrative_beat": "Audio output fills the room. A symphony of alien voices — crystal bell trilling, deep guttural thrums vibrating through floorboards into bones. Clicks, whistles, melodic hums weaving into a tapestry of utterly alien yet breathtakingly beautiful sound.",
    "source_text": "A symphony. A chorus of alien voices — high-pitched trilling like crystal bells. Deep, guttural thrums that vibrate through the floorboards.",
    "location_id": "loc_001_observatory",
    "suggested_duration": 8,
    "action_summary": "The alien symphony fills the room — Watanabe adjusts the audio dial with violently shaking hand as crystal bell trilling and deep thrums vibrate through the floorboards",
    "emotional_arc": "peak", "visual_flow_element": "weight",
    "env": build_env("ambient", "soft", "green_phosphorescent", "oscilloscope_displays_and_audio_output", "green_light_dancing_with_audio",
                     ambient="audio_output_vibrations", temp_feel="charged",
                     materials=["metal audio output dial", "wood floorboards vibrating"], fg=["audio dial", "Watanabe's shaking hand"], mg="oscilloscope with complex layered waveform", bg="cavernous room resonating with alien sound"),
    "comp": build_comp("F08", {"shot": "medium_shot_widening", "movement": "slow_pull_back"}),
})

frames_data.append({
    "frame_id": "f_006", "sequence_index": 6, "formula_tag": "F18",
    "narrative_beat": "Watanabe rises from chair. Tears blur dancing green lines on monitor. Hands hang at sides, useless, surrendered. He reaches for small antiquated digital recorder on desk. Fingers close around it.",
    "source_text": "Watanabe rises from his chair. Tears blur the dancing green lines on the monitor. He reaches for the small, antiquated digital recorder.",
    "location_id": "loc_001_observatory",
    "suggested_duration": 7,
    "action_summary": "Watanabe rises from his chair, tears blurring the green monitor lines, hands surrendered at his sides before reaching for the small digital recorder on his desk",
    "emotional_arc": "peak", "visual_flow_element": "weight",
    "env": build_env("side_left", "soft", "green_phosphorescent", "oscilloscope_displays", "tears_catching_green_light",
                     materials=["plastic recorder", "metal desk", "glass monitor"], fg=["digital recorder", "Watanabe's reaching hand"], mg="tear-blurred green monitor lines", bg="dark control room"),
    "comp": build_comp("F18", {"shot": "medium_shot_to_close_up", "movement": "slow_push"}),
})

frames_data.append({
    "frame_id": "f_007", "sequence_index": 7, "formula_tag": "F04",
    "narrative_beat": "ECU on Watanabe's face. Tears reflecting green oscilloscope light. Eyes wide — wonder and crushing weight of history. Voice breaking into recorder: 'This is Dr. Watanabe...' Then looks directly into camera. Steadies. 'I shall now respond.' Screen reflecting awe fades to black.",
    "source_text": "This is Dr. Watanabe Watanabe, Mikasa Radio Observatory... I shall now respond.",
    "location_id": "loc_001_observatory",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Watanabe speaks into the recorder with breaking voice, then looks directly into the camera, steadies himself, and declares 'I shall now respond' — the screen fades to black",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("side_left", "soft", "green_phosphorescent", "oscilloscope_displays_reflecting_in_tears", "green_light_on_wet_cheeks",
                     materials=["skin with tears", "glass monitor", "plastic recorder"], fg=["Watanabe's face in extreme close-up", "tears reflecting green"], mg="blurred green monitor", bg="darkness"),
    "comp": build_comp("F04", {"shot": "extreme_close_up", "movement": "slow_push", "lens": "85mm T1.8"}),
})

# --- PETEY SEQUENCE (f_008 - f_011) ---

frames_data.append({
    "frame_id": "f_008", "sequence_index": 8, "formula_tag": "F17",
    "narrative_beat": "TITLE CARD: THREE YEARS LATER. Television screen fills frame — news anchor delivers: 'Thirty days until the first official extraterrestrial delegation arrives.' Graphics flash: THE MAGNA COALITION. Cut to warm buttery late afternoon light through arched windows of Petey's shop.",
    "source_text": "TITLE CARD: THREE YEARS LATER. News anchor: Thirty days until the first official extraterrestrial delegation arrives.",
    "location_id": "loc_002_petey_shop",
    "is_dialogue": True,
    "suggested_duration": 6,
    "action_summary": "Title card 'THREE YEARS LATER' transitions to a TV screen where a news anchor announces the delegation, then reveals the warm interior of Petey's tailor shop",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("side_right", "soft", "warm_golden", "afternoon_sun_through_arched_windows", "soft_parallel_slants",
                     particles="dust_motes", temp_feel="warm",
                     materials=["TV screen glass", "old wood", "fabric bolts"], fg=["TV screen with news broadcast"], mg="cutting table, fabric bolts", bg="arched windows with afternoon light"),
    "comp": build_comp("F17"),
})

frames_data.append({
    "frame_id": "f_009", "sequence_index": 9, "formula_tag": "F01",
    "narrative_beat": "Warm buttery afternoon light slanting through arched windows, dust motes drifting like sprites. Bolts of fabric sentinel along wall. Petey at cutting table scarred by generations. Wire-rimmed glasses catch fading light. Hand reaches up — TV screen goes dark. Click. Silence fills shop, settling into grain of old wood. He folds indigo broadcloth with reverent hands.",
    "source_text": "Petey stands at his cutting table. His hand reaches up. The screen goes dark. Click. Silence fills the shop.",
    "location_id": "loc_002_petey_shop",
    "suggested_duration": 7,
    "action_summary": "Petey reaches up and clicks off the TV, stands in weighted silence, then folds indigo broadcloth with careful reverent hands, placing it back on its bolt as if tucking it in for the night",
    "emotional_arc": "falling", "visual_flow_element": "reaction",
    "env": build_env("side_right", "soft", "warm_golden_fading", "afternoon_sun_through_arched_windows", "long_soft_shadows_on_wood",
                     particles="dust_motes_in_golden_light", temp_feel="warm",
                     materials=["scarred wood cutting table", "fabric bolts", "indigo broadcloth", "old wood grain"], fg=["Petey's hands folding broadcloth"], mg="cutting table, fabric bolts like sentinels", bg="arched windows with fading golden light"),
    "comp": build_comp("F01"),
})

frames_data.append({
    "frame_id": "f_010", "sequence_index": 10, "formula_tag": "F09",
    "narrative_beat": "Cool evening air. Petey in cardigan pulled tight. Quiet town — crickets chirping. Walking his usual route: past weathered moss-covered shrine, along murmuring river, through manicured park with hedges. Deepening sky above.",
    "source_text": "Petey steps into the cool evening air. He walks his usual route — past the old weathered shrine, along the gently flowing river.",
    "location_id": "loc_003_park_bench",
    "suggested_duration": 8,
    "action_summary": "Petey walks his evening route through the quiet town — past the moss-covered shrine, along the murmuring river, through the manicured park, cardigan pulled tight against the cool air",
    "emotional_arc": "static", "visual_flow_element": "motion",
    "env": build_env("ambient", "soft", "cool_blue_dusk", "fading_sky_and_town_lights", "soft_diffused_evening",
                     ambient="crickets_chirping_river_murmuring", weather="clear", temp_feel="cool",
                     materials=["moss-covered shrine timber", "stone path", "river water", "hedge leaves"], fg=["Petey walking in cardigan"], mg="shrine, river path", bg="deepening sky, residential streets"),
    "comp": build_comp("F09", {"shot": "medium_wide", "movement": "slow_tracking"}),
})

frames_data.append({
    "frame_id": "f_011", "sequence_index": 11, "formula_tag": "F18",
    "narrative_beat": "Petey on bench beneath cherry tree. Cool smooth wood against spine. Green leaves rustling. Stars emerging — shy pinpricks becoming brilliant diamonds on velvet black. Orion's belt, Cassiopeia, ethereal Milky Way. Tonight they feel closer — each star a promise. He removes glasses, polishes lenses, puts them back. Faint smile. Stars twinkle back — silent conspirators.",
    "source_text": "Stars emerge. Tonight, they feel different. Closer. He removes his glasses. Polishes the lenses. A faint curve touches his lips.",
    "location_id": "loc_003_park_bench",
    "suggested_duration": 10,
    "action_summary": "Petey leans back on the bench as stars emerge overhead, removes his glasses to polish them, then gazes up with a faint wondering smile as the cosmos feels closer than ever",
    "emotional_arc": "rising", "visual_flow_element": "weight",
    "env": build_env("top", "soft", "cool_blue_starlight", "starfield_and_town_glow", "soft_natural_darkness",
                     ambient="leaves_rustling_in_breeze", weather="clear_night", temp_feel="cool",
                     materials=["worn wood bench", "glass lenses", "cloth"], fg=["Petey on bench", "glasses in hand"], mg="cherry tree branches with green leaves", bg="starfield — Orion, Cassiopeia, Milky Way"),
    "comp": build_comp("F18", {"shot": "medium_close_up_tilting_to_wide", "movement": "slow_tilt_up_to_stars"}),
})

# --- ARMADA + LYRA (f_012 - f_021) ---

frames_data.append({
    "frame_id": "f_012", "sequence_index": 12, "formula_tag": "F07",
    "narrative_beat": "Deep space void. Magna Armada drifts like luminous whales in synchronized formation. U-Class cruisers with gaping frontal hangars shielded by shimmering iridescent force fields pulsing with soft rhythmic light. Stepped pyramid quarters crowned by ring command decks. Seed-like patrol ships darting in balletic choreography.",
    "source_text": "The armada drifts through the void like a school of luminous whales, their massive forms gliding in synchronized formation.",
    "location_id": "loc_004_armada_space",
    "suggested_duration": 8,
    "action_summary": "The Magna Armada glides through the void — massive luminous cruisers with iridescent force-field hangars, smaller seed-ships darting between them in choreographed ballet",
    "emotional_arc": "rising", "visual_flow_element": "establishment",
    "env": build_env("ambient", "soft", "cool_bioluminescent", "ship_hull_glow_and_force_fields", "iridescent_light_patterns",
                     materials=["gleaming hull metal", "iridescent force fields"], fg=["seed-like patrol ships"], mg="U-Class cruiser with open hangar", bg="star-dusted void of space"),
    "comp": build_comp("F07", {"shot": "extreme_wide", "movement": "slow_drift"}),
})

frames_data.append({
    "frame_id": "f_013", "sequence_index": 13, "formula_tag": "F01",
    "narrative_beat": "False window showing sakura road in simulated breeze. Lyra sprawled on half-moon cushion, golden fur, legs kicked up, tail swishing restlessly. Black shorts and white crop t-shirt. Magazines scattered on floor. Ceiling projector plays Earth novella — she mouths along. Wall panel beeps sharp. Ears flick in annoyance.",
    "source_text": "Lyra sprawls on a half-moon cushion, golden-furred legs kicked up, tail swishing with restless energy. Black shorts and white crop t-shirt.",
    "location_id": "loc_005_lyra_quarters",
    "suggested_duration": 6,
    "action_summary": "Lyra sprawls restlessly on her cushion, tail swishing, mouthing along to an Earth novella on the ceiling projector — wall panel beeps sharp, ears flicking in annoyance",
    "emotional_arc": "static", "visual_flow_element": "establishment",
    "env": build_env("ambient", "soft", "warm_artificial", "false_window_sakura_glow_and_ceiling_projector", "soft_projected_light",
                     materials=["cushion fabric", "cold metal floor", "magazine paper", "viewport glass"], fg=["Earth magazines scattered", "Lyra on cushion"], mg="false window with sakura", bg="ceiling projector playing novella"),
    "comp": build_comp("F01"),
})

frames_data.append({
    "frame_id": "f_014", "sequence_index": 14, "formula_tag": "F05",
    "narrative_beat": "Lyron's massive imposing face on comm screen. Lyra's ears perked with electric hope, body tensing. Council sending team, Lyron captaining. 'Do you think I could volunteer?' Warning: 'Little space, too much for you.' Ears flatten, tail stills mid-swish.",
    "source_text": "Lyron: The council is sending a way team. I am captaining. Lyra: Do you think I could volunteer? Lyron: I fear it's too much for you.",
    "location_id": "loc_005_lyra_quarters",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Lyra's ears perk with hope as Lyron delivers news, then flatten in devastation as he refuses — tail stilling mid-swish, body shifting from electric hope to crushed disappointment",
    "emotional_arc": "rising", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "soft", "warm_artificial_and_screen_glow", "comm_screen_and_false_window", "screen_light_on_fur",
                     materials=["comm screen glass", "cushion fabric"], fg=["Lyra's face with shifting ears"], mg="comm screen with Lyron's face", bg="cramped quarters"),
    "comp": build_comp("F05"),
})

frames_data.append({
    "frame_id": "f_015", "sequence_index": 15, "formula_tag": "F04",
    "narrative_beat": "ECU Lyra's face — cracking, raw. 'I can't stand space. Let me go with you.' Lyron firm: 'Stay here.' Lyra: 'I can't believe you.' Lyron softens: 'It's for your good, littleling.' Screen dark. Ears droop. Flops back, tail thumping angry rhythm. Novella plays mockingly above.",
    "source_text": "I can't stand space. Let me go with you. Lyron: Stay here. It's for your good, littleling.",
    "location_id": "loc_005_lyra_quarters",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Lyra pleads with cracking voice, screen goes dark — she flops back on cushion, ears drooping, tail thumping angry rhythm as the novella plays mockingly above her",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("ambient", "soft", "warm_artificial_fading_to_dim", "false_window_and_ceiling_projector", "soft_shadows_as_screen_dims",
                     materials=["comm screen (now dark)", "cushion fabric"], fg=["Lyra's tear-forming eyes"], mg="dark comm screen", bg="ceiling projector with novella playing"),
    "comp": build_comp("F04", {"shot": "extreme_close_up"}),
})

frames_data.append({
    "frame_id": "f_016", "sequence_index": 16, "formula_tag": "F02",
    "narrative_beat": "Flight deck humming with efficiency. Gleaming surfaces under cool ambient light. Ssiwo's four purple arms working control panels with hypnotic fluidity. Masles slides into co-pilot's chair — black fur, silver eyes. Lyron enters from portway — massive frame, ceremonial robes. Red light blinks on console — video feed shows Lyra blocking docking ramp.",
    "source_text": "Ssiwo moves with hypnotic fluidity. Masles slides into the co-pilot's chair. Lyron enters. A red light blinks — video feed of Lyra blocking the docking ramp.",
    "location_id": "loc_006_flight_deck",
    "is_dialogue": True,
    "suggested_duration": 7,
    "action_summary": "Ssiwo's four arms dance across controls, Masles settles into co-pilot chair, Lyron fills the portway — then a red light blinks showing Lyra blocking the docking ramp on the video feed",
    "emotional_arc": "rising", "visual_flow_element": "establishment",
    "env": build_env("ambient", "soft", "cool_blue_white", "ship_ambient_lighting", "clean_reflections_on_metal",
                     materials=["gleaming metal surfaces", "glass displays", "control panels"], fg=["Ssiwo's four purple hands on controls"], mg="pilot chairs, Masles settling in", bg="portway where Lyron enters"),
    "comp": build_comp("F02", {"shot": "medium_wide"}),
})

frames_data.append({
    "frame_id": "f_017", "sequence_index": 17, "formula_tag": "F06",
    "narrative_beat": "Industrial hangar. Ramp hisses open with hydraulic hum. Lyron fills doorway above. Lyra below on grated metal, feet tapping anxious rhythm, black shorts and crop t-shirt out of place. Passionate: 'It is not in your place to tell me what I can't do!' Low angle on Lyron. Lyra softens, steps closer, pleading eyes, hopeful tail swish.",
    "source_text": "It is not in your place to tell me what I can't do! I want to see Earth more than anyone here!",
    "location_id": "loc_007_docking_ramp",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Lyra stands defiantly on grated metal blocking departure, passionately arguing — then softens, steps closer with pleading eyes and a small hopeful tail swish",
    "emotional_arc": "peak", "visual_flow_element": "dialogue",
    "env": build_env("top", "harsh", "cool_industrial", "overhead_hangar_lights", "hard_shadows_on_grated_metal",
                     materials=["grated metal floor", "hydraulic ramp mechanisms", "industrial hangar walls"], fg=["Lyra's bare feet on grated metal"], mg="Lyra confronting Lyron on ramp", bg="industrial hangar bay"),
    "comp": build_comp("F06", {"angle": "low", "movement": "handheld"}),
})

frames_data.append({
    "frame_id": "f_018", "sequence_index": 18, "formula_tag": "F04",
    "narrative_beat": "Lyron sees fire in her eyes, determination, the primal need. Sees himself, sees her mother. Fond resigned sigh: 'Very well, littling.' Lyra's eyes wide, ears perk, tentative tail wag. 'Really?!' He turns: 'Why are you dressed like that?' She grins triumphant, rushes past aboard. Ramp retracts, portholes seal, gyro core spins blue.",
    "source_text": "Very well, littling. Lyra: Wait, really?! Lyron: Why are you dressed like that? Lyra: It's an Earth thing!",
    "location_id": "loc_007_docking_ramp",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Lyron yields with fond resigned smile — Lyra's eyes go wide, ears perk with disbelief then radiant triumph as she rushes past him aboard, ramp retracting behind her",
    "emotional_arc": "release", "visual_flow_element": "dialogue",
    "env": build_env("top", "harsh", "cool_industrial_shifting_to_warm", "hangar_lights", "softening_as_tension_breaks",
                     materials=["grated metal", "hydraulic ramp", "liquid metal portholes"], fg=["Lyra rushing past Lyron"], mg="retracting ramp", bg="ship interior glowing blue as gyro core spins"),
    "comp": build_comp("F04", {"shot": "close_up_to_wide_tracking", "movement": "tracking"}),
})

frames_data.append({
    "frame_id": "f_019", "sequence_index": 19, "formula_tag": "F12",
    "narrative_beat": "JOURNEY MONTAGE across 27 days. Day 3: Lyra paces tiny quarters, three steps forward turn back. Sad face in viewport condensation. Lyron visits: 'Visualize every plain.' Day 10: Collapsed on cargo hold floor, fur damp. Masles teaches combat forms. 'You're pack.' Day 18: Flight deck with Ssiwo. 'Stars like a path home.' Day 27: Hands on viewport, sun brighter. Lyron: 'Stronger than I gave you credit for.'",
    "source_text": "Day 3: pacing. Day 10: cargo hold, Masles combat forms. Day 18: Ssiwo piloting. Day 27: viewport, sun brighter.",
    "location_id": "loc_005_lyra_quarters",
    "is_dialogue": True,
    "suggested_duration": 15,
    "action_summary": "27-day montage — Lyra paces shrinking quarters, draws sad face on viewport, runs cargo laps, learns combat forms from Masles, plots courses with Ssiwo, presses palms to viewport as the sun grows brighter",
    "emotional_arc": "rising", "visual_flow_element": "motion",
    "env": build_env("ambient", "soft", "cool_artificial_varied", "ship_ambient_and_viewport_starlight", "progressively_tighter_shadows",
                     materials=["cold metal floor", "viewport glass", "cargo crate metal", "control panel glass"], fg=["Lyra's hands on viewport glass"], mg="ship interior — quarters, cargo hold, flight deck", bg="viewport showing growing sun across days"),
    "comp": build_comp("F12"),
})

frames_data.append({
    "frame_id": "f_020", "sequence_index": 20, "formula_tag": "F01",
    "narrative_beat": "Day 30. Narrow metal corridor. Lyra frozen outside communications room, ears tilted forward, body pressed against wall. Lyron's formal voice and Watanabe's Japanese through doorway. 'Three days for orbital survey.' Words hit like physical blow. Chest tightens, vision narrows, walls crushing. Wild desperate eyes find panel: EMERGENCY ATMOSPHERE DIVER. Tail swishes once. Decisive.",
    "source_text": "Three days. The words hit Lyra like a physical blow. A panel marked: EMERGENCY ATMOSPHERE DIVER. Her tail swishes once. Decisive.",
    "location_id": "loc_009_ship_corridor",
    "is_dialogue": True,
    "suggested_duration": 8,
    "action_summary": "Lyra freezes in the corridor overhearing 'three more days' — chest tightening, walls crushing — then her wild eyes lock on the EMERGENCY ATMOSPHERE DIVER panel, tail swishing once with decisive intent",
    "emotional_arc": "peak", "visual_flow_element": "reaction",
    "env": build_env("ambient", "harsh", "cool_white_clinical", "corridor_strip_lighting", "flat_clinical_shadows",
                     materials=["metal corridor walls", "panel markings", "cold floor"], fg=["EMERGENCY ATMOSPHERE DIVER panel"], mg="Lyra pressed against wall", bg="communications room doorway, voices"),
    "comp": build_comp("F01", {"shot": "close_up", "movement": "slow_push"}),
})

frames_data.append({
    "frame_id": "f_021", "sequence_index": 21, "formula_tag": "F10",
    "narrative_beat": "Lyra folds into cramped pod. Trembling fingers initiate launch. Alarms blare, red lights flash. Father's voice on comm: 'Abort immediately!' Pod detaches with violent lurch. Falling — heat shields flare orange. Pod shakes, screams, burns. Earth rushes up through viewport — blue-green, growing, alive. For the first time in thirty days, Lyra smiles. Atmosphere swallows her whole.",
    "source_text": "The pod detaches with a violent lurch. Heat shields flare. Earth rushes up. For the first time in thirty days, Lyra smiles.",
    "location_id": "loc_010_escape_pod",
    "is_dialogue": True,
    "suggested_duration": 10,
    "action_summary": "Lyra folds into the pod, initiates launch as alarms blare — pod detaches violently, heat shields flaring orange, Earth rushing up through the viewport as she smiles for the first time in thirty days",
    "emotional_arc": "release", "visual_flow_element": "action",
    "env": build_env("under", "harsh", "red_orange_alarm_and_heat", "heat_shields_and_alarm_lights", "violent_red_orange_strobing",
                     particles="fire_and_plasma", weather="atmospheric_reentry", ambient="pod_shaking_violently", temp_feel="burning",
                     materials=["pod interior metal", "heat shield ceramic glow", "viewport glass", "control buttons"], fg=["Lyra's smiling face lit by heat glow"], mg="pod interior with alarms", bg="Earth filling viewport — blue-green growing larger"),
    "comp": build_comp("F10", {"shot": "varied_close_to_wide", "movement": "violent_shake_to_stillness", "angle": "varied"}),
})

# ═══════════════════════════════════════════════════════════════════════════════
# UPSERT ALL FRAMES WITH LINKING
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
# CAST FRAME STATES — Absolute snapshots per frame
# ═══════════════════════════════════════════════════════════════════════════════

# Watanabe states (f_001-f_007)
watanabe_states = [
    ("f_001", {"frame_role": "background", "posture": "standing", "emotion": "obsessive_dedication", "emotion_intensity": 0.6,
               "spatial_position": "not_visible", "action": "implied_inside_observatory"}),
    ("f_002", {"frame_role": "subject", "posture": "hunched", "emotion": "exhausted_determination", "emotion_intensity": 0.7,
               "spatial_position": "center_frame", "facing_direction": "toward_screen", "eye_direction": "at_oscilloscope",
               "action": "hunched_over_workstation_fingers_trembling", "props_interacted": ["prop_001_oscilloscope", "prop_003_cold_tea"]}),
    ("f_003", {"frame_role": "background", "emotion": "dawning_disbelief", "emotion_intensity": 0.8}),
    ("f_004", {"frame_role": "subject", "posture": "hunched", "emotion": "desperate_verification", "emotion_intensity": 0.9,
               "action": "fingers_flying_across_keys_rebooting_checking_cables", "spatial_position": "center_frame",
               "props_interacted": ["prop_001_oscilloscope"]}),
    ("f_005", {"frame_role": "subject", "emotion": "overwhelmed_awe", "emotion_intensity": 0.95,
               "action": "adjusting_audio_dial_with_shaking_hand", "props_interacted": ["prop_001_oscilloscope"]}),
    ("f_006", {"frame_role": "subject", "posture": "standing", "emotion": "surrendered_wonder", "emotion_intensity": 1.0,
               "action": "rises_from_chair_reaches_for_recorder", "spatial_position": "center_frame",
               "facing_direction": "toward_camera", "eye_direction": "at_monitor_through_tears",
               "props_held": ["prop_002_recorder"], "props_interacted": ["prop_002_recorder"]}),
    ("f_007", {"frame_role": "subject", "emotion": "historic_weight_and_wonder", "emotion_intensity": 1.0,
               "action": "speaks_into_recorder_then_looks_at_camera", "facing_direction": "toward_camera",
               "eye_direction": "at_camera", "props_held": ["prop_002_recorder"]}),
]

for fid, mutations in watanabe_states:
    state = CastFrameState(
        cast_id="cast_001_watanabe",
        frame_id=fid,
        frame_role=CastFrameRole(mutations.get("frame_role", "subject")),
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
        provenance=prov(f"Watanabe state at {fid}"),
    )
    key = f"cast_001_watanabe@{fid}"
    graph.cast_frame_states[key] = state
    # Add to frame's cast_states list
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print("  Watanabe: 7 frame states")

# Petey states (f_008-f_011)
petey_states = [
    ("f_008", {"frame_role": "background", "posture": "standing", "emotion": "routine_calm", "emotion_intensity": 0.3,
               "spatial_position": "background", "action": "standing_at_table_listening_to_news", "props_interacted": ["prop_004_tv"]}),
    ("f_009", {"frame_role": "subject", "posture": "standing", "emotion": "contemplative_quiet", "emotion_intensity": 0.4,
               "spatial_position": "center_frame", "facing_direction": "away_from_camera", "eye_direction": "at_tv_then_fabric",
               "action": "turns_off_tv_folds_broadcloth_with_reverence", "props_interacted": ["prop_004_tv", "prop_014_petey_glasses"]}),
    ("f_010", {"frame_role": "subject", "posture": "walking", "emotion": "habitual_peace", "emotion_intensity": 0.3,
               "spatial_position": "center_frame", "facing_direction": "away_from_camera",
               "action": "walks_evening_route_cardigan_tight", "clothing_state": "base"}),
    ("f_011", {"frame_role": "subject", "posture": "sitting", "emotion": "quiet_wonder", "emotion_intensity": 0.6,
               "spatial_position": "center_frame", "facing_direction": "away_looking_up", "eye_direction": "upward_at_stars",
               "action": "removes_glasses_polishes_gazes_at_stars_faint_smile", "props_interacted": ["prop_014_petey_glasses"]}),
]

for fid, mutations in petey_states:
    state = CastFrameState(
        cast_id="cast_002_petey",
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
        provenance=prov(f"Petey state at {fid}"),
    )
    key = f"cast_002_petey@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print("  Petey: 4 frame states")

# Lyra states (f_013-f_021)
lyra_states = [
    ("f_013", {"frame_role": "subject", "posture": "lying", "emotion": "restless_energy", "emotion_intensity": 0.5,
               "spatial_position": "center_frame", "facing_direction": "profile_left", "eye_direction": "at_ceiling_projector",
               "action": "sprawled_on_cushion_mouthing_novella_words_tail_swishing", "clothing_state": "base",
               "props_interacted": ["prop_006_earth_magazines"]}),
    ("f_014", {"frame_role": "subject", "posture": "sitting", "emotion": "electric_hope_to_crushed", "emotion_intensity": 0.8,
               "action": "ears_perk_with_hope_then_flatten_tail_stills", "eye_direction": "at_comm_screen",
               "facing_direction": "toward_screen"}),
    ("f_015", {"frame_role": "subject", "emotion": "cracking_desperation", "emotion_intensity": 0.9,
               "action": "pleads_cracking_voice_flops_back_tail_thumps_angrily",
               "eye_direction": "at_dark_screen_then_ceiling", "posture": "lying"}),
    ("f_017", {"frame_role": "subject", "posture": "standing", "emotion": "passionate_defiance", "emotion_intensity": 1.0,
               "spatial_position": "center_lower_frame", "facing_direction": "toward_camera_upward",
               "action": "stands_defiantly_arms_spread_blocking_ramp_then_softens_steps_closer"}),
    ("f_018", {"frame_role": "subject", "emotion": "disbelief_then_radiant_triumph", "emotion_intensity": 0.9,
               "action": "eyes_wide_ears_perk_grins_rushes_past_lyron_aboard",
               "posture": "running", "spatial_position": "center_frame"}),
    ("f_019", {"frame_role": "subject", "posture": "walking", "emotion": "suffering_to_endurance_to_hope", "emotion_intensity": 0.7,
               "action": "paces_quarters_runs_laps_trains_combat_plots_course_presses_viewport",
               "clothing_state": "changed", "clothing_current": ["rumpled black shorts", "stained white crop t-shirt"]}),
    ("f_020", {"frame_role": "subject", "posture": "standing", "emotion": "crushing_desperation_to_decisive_resolve", "emotion_intensity": 1.0,
               "action": "freezes_in_corridor_overhears_then_eyes_lock_on_escape_panel_tail_swishes_decisive",
               "spatial_position": "foreground_left", "eye_direction": "at_escape_panel"}),
    ("f_021", {"frame_role": "subject", "posture": "sitting", "emotion": "defiant_exhilaration", "emotion_intensity": 1.0,
               "action": "folds_into_pod_initiates_launch_smiles_as_earth_rushes_up",
               "spatial_position": "center_frame", "facing_direction": "toward_viewport",
               "eye_direction": "at_approaching_earth"}),
]

for fid, mutations in lyra_states:
    state = CastFrameState(
        cast_id="cast_003_lyra",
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
        clothing_current=mutations.get("clothing_current", []),
        props_held=mutations.get("props_held", []),
        props_interacted=mutations.get("props_interacted", []),
        delta_fields=list(mutations.keys()),
        provenance=prov(f"Lyra state at {fid}"),
    )
    key = f"cast_003_lyra@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print("  Lyra: 8 frame states")

# Lyron states (f_014-f_018, f_020)
lyron_states = [
    ("f_014", {"frame_role": "partial", "posture": "standing", "emotion": "measured_command", "emotion_intensity": 0.5,
               "spatial_position": "on_comm_screen", "facing_direction": "toward_camera",
               "action": "delivers_news_on_comm_screen"}),
    ("f_015", {"frame_role": "partial", "emotion": "firm_then_softening", "emotion_intensity": 0.6,
               "action": "commands_stay_then_softens_littleling"}),
    ("f_016", {"frame_role": "subject", "posture": "standing", "emotion": "commanding_authority", "emotion_intensity": 0.6,
               "spatial_position": "background_doorway", "facing_direction": "toward_camera",
               "action": "enters_portway_massive_frame_arms_crossed_in_robes"}),
    ("f_017", {"frame_role": "subject", "posture": "standing", "emotion": "paternal_firmness", "emotion_intensity": 0.7,
               "spatial_position": "upper_frame_doorway", "facing_direction": "downward_at_lyra",
               "action": "stands_imposingly_in_doorway_above_lyra"}),
    ("f_018", {"frame_role": "subject", "emotion": "fond_resignation", "emotion_intensity": 0.6,
               "action": "yields_with_sigh_fond_smile_asks_about_outfit",
               "facing_direction": "toward_lyra"}),
    ("f_020", {"frame_role": "referenced", "emotion": "formal_diplomatic", "emotion_intensity": 0.4,
               "action": "voice_through_doorway_discussing_orbital_survey"}),
]

for fid, mutations in lyron_states:
    state = CastFrameState(
        cast_id="cast_004_lyron",
        frame_id=fid,
        frame_role=CastFrameRole(mutations.get("frame_role", "background")),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        facing_direction=mutations.get("facing_direction"),
        spatial_position=mutations.get("spatial_position"),
        emotion=mutations.get("emotion"),
        emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state="base",
        delta_fields=list(mutations.keys()),
        provenance=prov(f"Lyron state at {fid}"),
    )
    key = f"cast_004_lyron@{fid}"
    graph.cast_frame_states[key] = state
    if fid in graph.frames:
        graph.frames[fid].cast_states.append(state)

print("  Lyron: 6 frame states")

# Masles state (f_016, f_019)
for fid, mutations in [
    ("f_016", {"frame_role": "background", "posture": "sitting", "emotion": "professional_calm", "emotion_intensity": 0.3,
               "spatial_position": "copilot_chair", "action": "slides_into_copilot_chair"}),
    ("f_019", {"frame_role": "partial", "posture": "standing", "emotion": "gruff_solidarity", "emotion_intensity": 0.6,
               "action": "teaches_combat_forms_offers_hand"}),
]:
    state = CastFrameState(
        cast_id="cast_005_masles", frame_id=fid,
        frame_role=CastFrameRole(mutations["frame_role"]),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        spatial_position=mutations.get("spatial_position"),
        emotion=mutations.get("emotion"), emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state="base", delta_fields=list(mutations.keys()),
        provenance=prov(f"Masles state at {fid}"),
    )
    graph.cast_frame_states[f"cast_005_masles@{fid}"] = state
    if fid in graph.frames: graph.frames[fid].cast_states.append(state)

print("  Masles: 2 frame states")

# Ssiwo state (f_016, f_019)
for fid, mutations in [
    ("f_016", {"frame_role": "subject", "posture": "sitting", "emotion": "professional_efficiency", "emotion_intensity": 0.3,
               "spatial_position": "pilot_chair", "action": "four_arms_working_controls_simultaneously"}),
    ("f_019", {"frame_role": "partial", "posture": "sitting", "emotion": "calm_knowing", "emotion_intensity": 0.4,
               "action": "four_hands_on_controls_teaching_lyra_navigation"}),
]:
    state = CastFrameState(
        cast_id="cast_006_ssiwo", frame_id=fid,
        frame_role=CastFrameRole(mutations["frame_role"]),
        action=mutations.get("action"),
        posture=Posture(mutations["posture"]) if "posture" in mutations else None,
        spatial_position=mutations.get("spatial_position"),
        emotion=mutations.get("emotion"), emotion_intensity=mutations.get("emotion_intensity"),
        clothing_state="base", delta_fields=list(mutations.keys()),
        provenance=prov(f"Ssiwo state at {fid}"),
    )
    graph.cast_frame_states[f"cast_006_ssiwo@{fid}"] = state
    if fid in graph.frames: graph.frames[fid].cast_states.append(state)

print("  Ssiwo: 2 frame states")

# ═══════════════════════════════════════════════════════════════════════════════
# DIALOGUE NODES
# ═══════════════════════════════════════════════════════════════════════════════

dialogue_data = [
    {"dialogue_id": "d_001", "order": 1, "speaker": "Dr. Watanabe", "cast_id": "cast_001_watanabe",
     "start_frame": "f_007", "end_frame": "f_007", "primary_visual_frame": "f_007",
     "line": "[hushed, reverent, voice breaking | ENV: indoor, close, normal] This is Dr. Watanabe Watanabe, Mikasa Radio Observatory. The time is—",
     "raw_line": "This is Dr. Watanabe Watanabe, Mikasa Radio Observatory. The time is—",
     "performance_direction": "hushed, reverent, voice breaking",
     "env_tags": "indoor, close, normal",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_002", "order": 2, "speaker": "Dr. Watanabe", "cast_id": "cast_001_watanabe",
     "start_frame": "f_007", "end_frame": "f_007", "primary_visual_frame": "f_007",
     "line": "[steady, declarative | ENV: indoor, close, normal] I shall now respond.",
     "raw_line": "I shall now respond.",
     "performance_direction": "steady, declarative",
     "env_tags": "indoor, close, normal",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_003", "order": 3, "speaker": "News Anchor", "cast_id": "cast_002_petey",
     "start_frame": "f_008", "end_frame": "f_008", "primary_visual_frame": "f_008",
     "line": "[authoritative, practiced | ENV: indoor, medium, normal, hum] Thirty days until the first official extraterrestrial delegation arrives.",
     "raw_line": "Thirty days until the first official extraterrestrial delegation arrives.",
     "performance_direction": "authoritative, practiced",
     "env_tags": "indoor, medium, normal, hum",
     "env_location": "indoor", "env_distance": "medium", "env_medium": "radio", "env_intensity": "normal"},

    {"dialogue_id": "d_004", "order": 4, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_014", "end_frame": "f_014", "primary_visual_frame": "f_014",
     "line": "[casual, bright | ENV: indoor, close, normal] Hey Dad, how was the meeting?",
     "raw_line": "Hey Dad, how was the meeting?",
     "performance_direction": "casual, bright",
     "env_tags": "indoor, close, normal",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_005", "order": 5, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_014", "end_frame": "f_014", "primary_visual_frame": "f_014",
     "line": "[measured, professional | ENV: indoor, medium, comms, normal] The council is sending a way team. I am captaining the voyage. I leave immediately.",
     "raw_line": "The council is sending a way team. I am captaining the voyage. I leave immediately.",
     "performance_direction": "measured, professional",
     "env_tags": "indoor, medium, comms, normal",
     "env_location": "indoor", "env_distance": "medium", "env_medium": "comms", "env_intensity": "normal"},

    {"dialogue_id": "d_006", "order": 6, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_014", "end_frame": "f_015", "primary_visual_frame": "f_015",
     "line": "[desperate eagerness | ENV: indoor, close, normal] Wait, so there's a team going? Do you think I could volunteer?",
     "raw_line": "Wait, so there's a team going? Do you think I could volunteer?",
     "performance_direction": "desperate eagerness",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_007", "order": 7, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_014", "end_frame": "f_015", "primary_visual_frame": "f_014",
     "line": "[warning | ENV: indoor, medium, comms, normal] There's little space for a long journey. I fear it's too much for you.",
     "raw_line": "There's little space for a long journey. I fear it's too much for you.",
     "performance_direction": "warning",
     "env_location": "indoor", "env_distance": "medium", "env_medium": "comms", "env_intensity": "normal"},

    {"dialogue_id": "d_008", "order": 8, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_015", "end_frame": "f_015", "primary_visual_frame": "f_015",
     "line": "[cracking, raw | ENV: indoor, close, normal] I can't stand space. It's so closing. Let me go with you.",
     "raw_line": "I can't stand space. It's so closing. Let me go with you.",
     "performance_direction": "cracking, raw",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_009", "order": 9, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_015", "end_frame": "f_015", "primary_visual_frame": "f_015",
     "line": "[firm, unyielding then softening | ENV: indoor, medium, comms, normal] This is a command. Stay here. It's for your good, littleling.",
     "raw_line": "This is a command. Stay here. It's for your good, littleling.",
     "performance_direction": "firm, unyielding then softening",
     "env_location": "indoor", "env_distance": "medium", "env_medium": "comms", "env_intensity": "normal"},

    {"dialogue_id": "d_010", "order": 10, "speaker": "Masles", "cast_id": "cast_005_masles",
     "start_frame": "f_016", "end_frame": "f_016", "primary_visual_frame": "f_016",
     "line": "[low, gravelly purr | ENV: indoor, close, normal, hum] How are we looking?",
     "raw_line": "How are we looking?",
     "performance_direction": "low, gravelly purr",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal", "env_atmosphere": ["hum"]},

    {"dialogue_id": "d_011", "order": 11, "speaker": "Ssiwo", "cast_id": "cast_006_ssiwo",
     "start_frame": "f_016", "end_frame": "f_016", "primary_visual_frame": "f_016",
     "line": "[calm, melodic | ENV: indoor, close, normal, hum] Destination route received. All systems green.",
     "raw_line": "Destination route received. All systems green.",
     "performance_direction": "calm, melodic",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal", "env_atmosphere": ["hum"]},

    {"dialogue_id": "d_012", "order": 12, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_017", "end_frame": "f_017", "primary_visual_frame": "f_017",
     "line": "[passionate, rising, desperate | ENV: indoor, far, loud, hum] It is not in your place to tell me what I can't do! I have studied and trained for this!",
     "raw_line": "It is not in your place to tell me what I can't do! I have studied and trained for this!",
     "performance_direction": "passionate, rising, desperate",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "loud", "env_atmosphere": ["hum"]},

    {"dialogue_id": "d_013", "order": 13, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_017", "end_frame": "f_018", "primary_visual_frame": "f_017",
     "line": "[softened, pleading | ENV: indoor, close, quiet] Dad, really? Six months is forever. Let me.",
     "raw_line": "Dad, really? Six months is forever. Let me.",
     "performance_direction": "softened, pleading",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_014", "order": 14, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_018", "end_frame": "f_018", "primary_visual_frame": "f_018",
     "line": "[surrender, affection | ENV: indoor, close, normal] Very well, littling.",
     "raw_line": "Very well, littling.",
     "performance_direction": "surrender, affection",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_015", "order": 15, "speaker": "Lyra", "cast_id": "cast_003_lyra",
     "start_frame": "f_018", "end_frame": "f_018", "primary_visual_frame": "f_018",
     "line": "[disbelief then bursting joy | ENV: indoor, close, loud] Wait — really?! It's an Earth thing! This is why you need me!",
     "raw_line": "Wait — really?! It's an Earth thing! This is why you need me!",
     "performance_direction": "disbelief then bursting joy",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "loud"},

    {"dialogue_id": "d_016", "order": 16, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
     "line": "[gentle | ENV: indoor, close, quiet] How are you holding up, littling? Visualize every plain you've run.",
     "raw_line": "How are you holding up, littling? Visualize every plain you've run.",
     "performance_direction": "gentle",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_017", "order": 17, "speaker": "Masles", "cast_id": "cast_005_masles",
     "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
     "line": "[gruff solidarity | ENV: indoor, close, normal] We take care of our own. You're pack, Lyra.",
     "raw_line": "We take care of our own. You're pack, Lyra.",
     "performance_direction": "gruff solidarity",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "normal"},

    {"dialogue_id": "d_018", "order": 18, "speaker": "Ssiwo", "cast_id": "cast_006_ssiwo",
     "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
     "line": "[calm, melodic, knowing | ENV: indoor, close, quiet] You don't look at the stars the way a pilot does. You look at them the way someone looks at a path home.",
     "raw_line": "You don't look at the stars the way a pilot does. You look at them the way someone looks at a path home.",
     "performance_direction": "calm, melodic, knowing",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_019", "order": 19, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_019", "end_frame": "f_019", "primary_visual_frame": "f_019",
     "line": "[quiet pride | ENV: indoor, close, quiet] You've proven yourself stronger than I gave you credit for.",
     "raw_line": "You've proven yourself stronger than I gave you credit for.",
     "performance_direction": "quiet pride",
     "env_location": "indoor", "env_distance": "close", "env_intensity": "quiet"},

    {"dialogue_id": "d_020", "order": 20, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_020", "end_frame": "f_020", "primary_visual_frame": "f_020",
     "line": "[formal, warm, off-screen | ENV: indoor, far, normal] Dr. Watanabe, the process will take approximately three days.",
     "raw_line": "Dr. Watanabe, the process will take approximately three days.",
     "performance_direction": "formal, warm, off-screen",
     "env_location": "indoor", "env_distance": "far", "env_intensity": "normal"},

    {"dialogue_id": "d_021", "order": 21, "speaker": "Commander Lyron", "cast_id": "cast_004_lyron",
     "start_frame": "f_021", "end_frame": "f_021", "primary_visual_frame": "f_021",
     "line": "[urgent, commanding, via comm | ENV: indoor, far, comms, shouting] Lyra! What are you doing?! Abort the launch immediately!",
     "raw_line": "Lyra! What are you doing?! Abort the launch immediately!",
     "performance_direction": "urgent, commanding, via comm",
     "env_location": "indoor", "env_distance": "far", "env_medium": "comms", "env_intensity": "shouting"},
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
# MARK DOMAINS SEEDED
# ═══════════════════════════════════════════════════════════════════════════════

graph.seeded_domains["frames"] = True
graph.seeded_domains["dialogue"] = True
graph.seeded_domains["cast_frame_states"] = True
graph.seeded_domains["frame_environments"] = True
graph.seeded_domains["frame_compositions"] = True

print(f"\n=== Scene 1 Complete ===")
print(f"  Frames: {len(frames_data)}")
print(f"  Cast states: {len([k for k in graph.cast_frame_states if k.startswith('cast_') and k.split('@')[1].startswith('f_0')])}")
print(f"  Dialogue: {len(dialogue_data)}")
